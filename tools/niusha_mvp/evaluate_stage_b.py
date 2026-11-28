"""Evaluate a frozen joint MiniLM checkpoint through the deployed inference interface."""
import argparse
import hashlib
import json
import platform
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from time import perf_counter

import psutil
import torch

from niusha.nlu import MiniLM
from .prepare import LABELS, OUT, key, write_json
from .train import encode, load_rows, run_epoch, scores

DATA = OUT.with_name("v0.3")
FOCUSED = [
    ("چقد پول تو کارتمه؟", "BALANCE_INQUIRY"),
    ("چقدر پول تو کارتم دارم؟", "BALANCE_INQUIRY"),
    ("چقدر پول تو حسابمه؟", "BALANCE_INQUIRY"),
    ("موجودی کارتم چقدره؟", "BALANCE_INQUIRY"),
    ("برای علی ۵۰ هزار تومن پول بزن.", "CARD_TO_CARD_TRANSFER"),
    ("از حساب اولم به حساب دومم پول منتقل کن.", "ACCOUNT_TO_ACCOUNT_TRANSFER"),
    ("کارمزد کارت به کارت چقدره؟", "BANKING_QUESTION"),
    ("آخرین تراکنشم رو بگو.", "ACCOUNT_CARD_INQUIRY"),
]


def evaluate(model, rows):
    counts = {label: [0, 0, 0] for label in LABELS}
    exact = eligible = 0
    matrix = defaultdict(Counter)
    errors = []
    for row in rows:
        result = model.infer(row["original_text"])
        supervised = {label for label, include in zip(LABELS, row["intent_supervision_mask"]) if include}
        gold = set(row["intent_labels"]) & supervised
        predicted = set(result.predicted_capabilities) & supervised
        for label in supervised:
            counts[label][0] += label in gold and label in predicted
            counts[label][1] += label not in gold and label in predicted
            counts[label][2] += label in gold and label not in predicted
        if len(supervised) == len(LABELS):
            exact += gold == predicted
            eligible += 1
            matrix["+".join(sorted(gold)) or "NONE"]["+".join(sorted(predicted)) or "NONE"] += 1
        if gold != predicted:
            errors.append({"id": row["sample_id"], "text": row["original_text"],
                           "expected": sorted(gold), "predicted": sorted(predicted),
                           "scores": result.intent_scores})
    per_class = {label: scores(*value) for label, value in counts.items()}
    projected = [(row, *encode(row, model.tokenizer)) for row in rows]
    with torch.inference_mode():
        bio = run_epoch(model.model, projected, LABELS, 12, model.tokenizer, torch.device("cpu"))
    return {
        "rows": len(rows), "per_class": per_class,
        "macro_f1": sum(value["f1"] for value in per_class.values()) / len(LABELS),
        "micro": scores(*(sum(value[i] for value in counts.values()) for i in range(3))),
        "exact": {"correct": exact, "eligible": eligible, "accuracy": exact / eligible},
        "confusion": dict(matrix), "errors": errors,
        **{field: bio[field] for field in ("bio_token_accuracy", "bio_non_o_micro", "entity_spans")},
    }


def verify_data(model):
    custom = DATA / "custom"
    report = json.loads((DATA / "report.json").read_text(encoding="utf-8"))
    assert report["banking77_contribution"] == 0
    for name, expected in report["sha256"].items():
        assert hashlib.sha256((custom / name).read_bytes()).hexdigest() == expected, name
    challenge_path = DATA / "challenge.jsonl"
    assert hashlib.sha256(challenge_path.read_bytes()).hexdigest() == report["challenge_sha256"]
    manifest = json.loads((custom / "split_manifest.json").read_text(encoding="utf-8"))
    assigned, ids, texts = {}, set(), {}
    for split, total in (("train", 457), ("validation", 32), ("test", 29), ("challenge", 25)):
        rows = load_rows(challenge_path if split == "challenge" else custom / f"{split}.jsonl")
        assert len(rows) == total
        for row in rows:
            assert row["sample_id"] not in ids
            ids.add(row["sample_id"])
            assert assigned.setdefault(row["conversation_id"], split) == split
            assert texts.setdefault(key(row["original_text"]), split) == split
            assert set(row["intent_labels"]) <= set(LABELS)
            assert len(row["intent_supervision_mask"]) == len(LABELS)
            assert row["source_provenance"]["source"] == "niusha_custom"
            if split != "challenge":
                encode(row, model.tokenizer)
    assert {cid: split for cid, split in assigned.items() if split != "challenge"} == manifest
    return {"rows": 543, "conversations": len(assigned), "split_hashes_valid": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--challenge", action="store_true")
    parser.add_argument("--verify-data", action="store_true")
    args = parser.parse_args()

    start = perf_counter()
    model = MiniLM(args.checkpoint, cpu_threads=4)
    load_seconds = perf_counter() - start
    process = psutil.Process()
    rss_after_load = process.memory_info().rss
    probe = FOCUSED[0][0]
    for _ in range(6):
        model.infer(probe)
    latencies = [model.infer(text).inference_ms for _ in range(12) for text, _ in FOCUSED]
    latencies.sort()
    memory = process.memory_info()
    details = {
        "checkpoint": args.checkpoint.as_posix(),
        "checkpoint_bytes": sum(p.stat().st_size for p in (args.checkpoint / "encoder").iterdir() if p.is_file())
        + (args.checkpoint / "heads.pt").stat().st_size,
        "tokenizer_sha256": hashlib.sha256((args.checkpoint / "encoder/tokenizer.json").read_bytes()).hexdigest(),
        "heads_sha256": hashlib.sha256((args.checkpoint / "heads.pt").read_bytes()).hexdigest(),
        "performance": {"load_seconds": load_seconds, "latency_ms_median": median(latencies),
                        "latency_ms_p95": latencies[(95 * len(latencies) + 99) // 100 - 1],
                        "latency_turns": len(latencies), "warmup_turns": 6,
                        "rss_after_load_bytes": rss_after_load, "rss_after_probes_bytes": memory.rss,
                        "peak_working_set_bytes": getattr(memory, "peak_wset", None),
                        "cpu_threads": torch.get_num_threads(), "device": "cpu",
                        "processor": platform.processor(), "python": platform.python_version(),
                        "torch": str(torch.__version__)},
        "threshold": 0.5,
    }
    if args.verify_data:
        details["preflight"] = verify_data(model)
    splits = {"validation": DATA / "custom/validation.jsonl", "test": DATA / "custom/test.jsonl"}
    if args.challenge:
        splits["challenge"] = DATA / "challenge.jsonl"
    details["evaluation"] = {name: evaluate(model, load_rows(path)) for name, path in splits.items()}
    details["focused"] = []
    for text, expected in FOCUSED:
        output = model.infer(text)
        assert tuple(output.intent_scores) == LABELS
        assert all(value == 0.5 for value in output.intent_thresholds.values())
        details["focused"].append({"text": text, "expected": expected, **output.model_dump()})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write_json(args.output, details)
    print(f"Saved {args.output}", flush=True)


if __name__ == "__main__":
    main()
