"""Train the source classifier or the joint five-capability MiniLM model."""
import argparse
import json
import random
import time
from pathlib import Path

import torch
from torch import nn
from transformers import AutoModel, AutoTokenizer

if __package__:
    from .prepare import BIO, LABELS, OUT, normalize, write_json
else:
    from prepare import BIO, LABELS, OUT, normalize, write_json

MODEL = "microsoft/Multilingual-MiniLM-L12-H384"
REVISION = "6e8c1ec6b4ec4e3fc6eb7d2cd834fcd582b61daf"


def encode(row, tokenizer):
    annotation = row["token_labels"]
    text = row["normalized_text"]
    batch = tokenizer(text, return_offsets_mapping=True, return_special_tokens_mask=True)
    links = []
    observed = set()
    for i, (left, right) in enumerate(batch["offset_mapping"]):
        if batch["special_tokens_mask"][i]:
            assert (left, right) == (0, 0)
            continue
        while left < right and text[left].isspace():
            left += 1
        if left == right:
            continue
        candidates = [j for j, item in enumerate(annotation)
                      if left < item["span"][1] and item["span"][0] < right]
        if len(candidates) != 1:
            raise ValueError((row["sample_id"], left, right, candidates))
        word_id, = candidates
        if word_id not in observed:
            links.append((i, word_id))
            observed.add(word_id)
    for word_id, item in enumerate(annotation):
        if item["bio"] is not None and word_id not in observed:
            raise ValueError((row["sample_id"], "unmapped token", word_id))
    labels = [-100] * len(batch["input_ids"])
    for i, word_id in links:
        if annotation[word_id]["bio"] is not None:
            labels[i] = BIO.index(annotation[word_id]["bio"])
    return batch["input_ids"], labels


class Classifier(nn.Module):
    def __init__(self, encoder, output_size, joint):
        super().__init__()
        self.encoder = encoder
        hidden = encoder.config.hidden_size
        self.intent = nn.Linear(hidden, output_size)
        self.bio = nn.Linear(hidden, len(BIO)) if joint else None

    def forward(self, ids, attention, prefix=None):
        if prefix is None:
            encoded = self.encoder(input_ids=ids, attention_mask=attention).last_hidden_state
        else:
            extended_mask = self.encoder.get_extended_attention_mask(attention, ids.shape)
            encoded = self.encoder.encoder.layer[-1](prefix, attention_mask=extended_mask)[0]
        mask = attention.unsqueeze(-1)
        pooled = (encoded * mask).sum(1) / mask.sum(1).clamp(min=1)
        return self.intent(pooled), self.bio(encoded) if self.bio is not None else None


def load_rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def span_set(tags, tokens):
    result, active = set(), None
    for tag, token in zip(tags, tokens):
        kind = None if tag in (None, "O") else tag[2:]
        a, b = token["span"]
        if active and (kind != active[0] or tag.startswith("B-")):
            result.add(active)
            active = None
        if kind:
            active = (kind, active[1] if active else a, b)
    if active:
        result.add(active)
    return result


def scores(tp, fp, fn):
    p = tp / max(1, tp + fp)
    r = tp / max(1, tp + fn)
    return {"precision": p, "recall": r, "f1": 2 * p * r / max(1e-12, p + r),
            "support": tp + fn}


def count_sets(counter, expected, predicted):
    for label in expected & predicted:
        counter[label][0] += 1
    for label in predicted - expected:
        counter[label][1] += 1
    for label in expected - predicted:
        counter[label][2] += 1


def run_epoch(model, items, labels, batch_size, tokenizer, device, optimizer=None,
              positive_weights=None, prefix_cache=None):
    joint = model.bio is not None
    model.train(optimizer is not None)
    counts = {x: [0, 0, 0] for x in labels}
    bio = {x: [0, 0, 0] for x in BIO}
    spans = {"span": [0, 0, 0]}
    correct = count = bio_correct = bio_n = 0
    losses = []
    negatives = {"unsupported": [0, 0], "out_of_domain": [0, 0]}
    for start in range(0, len(items), batch_size):
        batch = items[start:start + batch_size]
        width = max(len(ids) for _, ids, _ in batch)
        ids = torch.tensor([ids + [tokenizer.pad_token_id] * (width - len(ids))
                            for _, ids, _ in batch], device=device)
        attention = ids.ne(tokenizer.pad_token_id)
        with torch.set_grad_enabled(optimizer is not None):
            prefix = None
            if prefix_cache is not None:
                prefix = nn.utils.rnn.pad_sequence(
                    [prefix_cache[r["sample_id"]] for r, _, _ in batch], batch_first=True).to(device)
            intent, entity = model(ids, attention, prefix)
            if joint:
                target = torch.tensor([[float(label in r["intent_labels"]) for label in labels]
                                       for r, _, _ in batch], device=device)
                mask = torch.tensor([r["intent_supervision_mask"] for r, _, _ in batch], device=device)
                loss = (nn.functional.binary_cross_entropy_with_logits(
                    intent, target, reduction="none", pos_weight=positive_weights)
                        * mask).sum() / mask.sum().clamp(min=1)
                gold_bio = torch.tensor([tags + [-100] * (width - len(tags))
                                         for _, _, tags in batch], device=device)
                if gold_bio.ne(-100).any():
                    loss = loss + nn.functional.cross_entropy(entity.transpose(1, 2), gold_bio,
                                                              ignore_index=-100)
            else:
                target = torch.tensor([labels.index(r["source_label"]) for r, _, _ in batch], device=device)
                loss = nn.functional.cross_entropy(intent, target)
            if optimizer is not None:
                optimizer.zero_grad()
                loss.backward()
                optimizer.step()
        losses.extend([loss.item()] * len(batch))
        if joint:
            for i, (r, _, tags) in enumerate(batch):
                p = {x for j, x in enumerate(labels) if r["intent_supervision_mask"][j] and intent[i, j] >= 0}
                count_sets(counts, set(r["intent_labels"]), p)
                dialogue = r["dialogue_annotations"]
                if dialogue.get("ood") == "OUT_OF_DOMAIN":
                    negatives["out_of_domain"][0] += 1
                    negatives["out_of_domain"][1] += bool(p)
                if "UNSUPPORTED" in dialogue["control_labels"]:
                    negatives["unsupported"][0] += 1
                    negatives["unsupported"][1] += bool(p)
                selected = [(j, g) for j, g in enumerate(tags) if g != -100]
                predictions = iter(BIO[entity[i, j].argmax().item()] for j, _ in selected)
                expected, actual = [], []
                for t in r["token_labels"]:
                    g = t["bio"]
                    ptag = None if g is None else next(predictions, "O")
                    expected.append(g)
                    actual.append(ptag)
                    if g is not None:
                        count_sets(bio, {g}, {ptag})
                        bio_correct += g == ptag
                        bio_n += 1
                gsp = span_set(expected, r["token_labels"])
                psp = span_set(actual, r["token_labels"])
                spans["span"][0] += len(gsp & psp)
                spans["span"][1] += len(psp - gsp)
                spans["span"][2] += len(gsp - psp)
        else:
            for predicted, expected in zip(intent.argmax(dim=-1).tolist(), target.tolist()):
                count_sets(counts, {labels[expected]}, {labels[predicted]})
                correct += predicted == expected
                count += 1
    per_class = {x: scores(*v) for x, v in counts.items()}
    result = {"loss": sum(losses) / len(losses), "per_class": per_class,
              "macro_f1": sum(x["f1"] for x in per_class.values()) / len(labels),
              "micro": scores(*(sum(v[j] for v in counts.values()) for j in range(3)))}
    if joint:
        result.update({"negative_turns_predicted_positive": negatives, "bio_token_accuracy": bio_correct / max(1, bio_n),
                       "bio_per_tag": {x: scores(*v) for x, v in bio.items()},
                       "bio_non_o_micro": scores(*(sum(v[j] for x, v in bio.items() if x != "O") for j in range(3))),
                       "entity_spans": scores(*spans["span"])})
    else:
        result["accuracy"] = correct / count
    return result


def cache_prefix(encoder, parts, tokenizer, batch_size, device):
    """Cache the fixed, evaluation-mode prefix once for final-layer training."""
    encoder.eval()
    cache = {}
    with torch.no_grad():
        for items in parts:
            for start in range(0, len(items), batch_size):
                batch = items[start:start + batch_size]
                width = max(len(ids) for _, ids, _ in batch)
                ids = torch.tensor([seq + [tokenizer.pad_token_id] * (width - len(seq))
                                    for _, seq, _ in batch], device=device)
                states = encoder(input_ids=ids, attention_mask=ids.ne(tokenizer.pad_token_id),
                                 output_hidden_states=True).hidden_states[-2]
                for i, (r, seq, _) in enumerate(batch):
                    cache[r["sample_id"]] = states[i, :len(seq)].detach().cpu().clone()
    return cache


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("a", "b"))
    parser.add_argument("--encoder", default=MODEL)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=12)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--seed", type=int, default=77)
    parser.add_argument("--lr", type=float, default=0.0007)
    parser.add_argument("--encoder-lr", type=float, default=0.00005)
    parser.add_argument("--freeze-encoder", action="store_true")
    parser.add_argument("--balance-intents", action="store_true")
    parser.add_argument("--cache-prefix", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--data-dir")
    parser.add_argument("--min-epochs", type=int, default=3)
    parser.add_argument("--patience", type=int, default=4)
    args = parser.parse_args()
    if args.cache_prefix and args.stage != "b":
        parser.error("prefix caching is available for the joint stage")
    if min(args.epochs, args.batch_size, args.threads) < 1:
        parser.error("epochs, batch size and threads must be positive")
    torch.set_num_threads(args.threads)
    torch.manual_seed(args.seed)
    rng = random.Random(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    joint = args.stage == "b"
    folder = Path(args.data_dir) if args.data_dir else OUT / ("custom" if joint else "banking77")
    destination = args.output or Path("models/weights/niusha_mvp/v0.1") / f"stage_{args.stage}"
    destination.mkdir(parents=True, exist_ok=True)
    revision = {"revision": REVISION} if args.encoder == MODEL else {}
    tokenizer = AutoTokenizer.from_pretrained(args.encoder, use_fast=True, **revision)
    encoder = AutoModel.from_pretrained(args.encoder, **revision)
    assert tokenizer.is_fast
    names = ("train", "validation", "test") if joint else ("train", "validation")
    rows = {name: load_rows(folder / f"{name}.jsonl") for name in names}
    labels = LABELS if joint else sorted({r["source_label"] for r in rows["train"]})
    prepared = {}
    for name, part in rows.items():
        prepared[name] = [(r, *encode(r, tokenizer)) if joint else
                          (r, tokenizer(normalize(r["original_text"])[0])["input_ids"], [])
                          for r in part]
    for p in encoder.parameters():
        p.requires_grad_(False)
    if not args.freeze_encoder:
        for p in encoder.encoder.layer[-1].parameters():
            p.requires_grad_(True)
    model = Classifier(encoder, len(labels), joint).to(device)
    head_parameters = list(model.intent.parameters()) + (list(model.bio.parameters()) if joint else [])
    optimizer = torch.optim.AdamW([{"params": head_parameters, "lr": args.lr},
                                   {"params": [p for p in encoder.parameters() if p.requires_grad],
                                    "lr": args.encoder_lr}])
    positive_weights = None
    if joint and args.balance_intents:
        weights = []
        for i, label in enumerate(labels):
            eligible = [r for r in rows["train"] if r["intent_supervision_mask"][i]]
            positive = sum(label in r["intent_labels"] for r in eligible)
            weights.append(((len(eligible) - positive) / max(1, positive)) ** 0.5)
        positive_weights = torch.tensor(weights, device=device)
    clock = time.perf_counter()
    prefix_cache = (cache_prefix(encoder, prepared.values(), tokenizer, args.batch_size, device)
                    if args.cache_prefix else None)
    history, best, best_parameters, stale = [], float("-inf"), {}, 0
    with torch.no_grad():
        baseline = run_epoch(model, prepared["validation"], labels, args.batch_size, tokenizer, device,
                                 prefix_cache=prefix_cache)
    for epoch in range(1, args.epochs + 1):
        rng.shuffle(prepared["train"])
        train = run_epoch(model, prepared["train"], labels, args.batch_size, tokenizer, device, optimizer,
                          positive_weights, prefix_cache)
        with torch.no_grad():
            validation = run_epoch(model, prepared["validation"], labels, args.batch_size, tokenizer, device,
                                 prefix_cache=prefix_cache)
        history.append({"epoch": epoch, "train": train, "validation": validation})
        metric = validation["macro_f1"] + (validation["entity_spans"]["f1"] if joint else 0)
        print(f"Epoch {epoch}: train loss {train['loss']:.4f}, validation loss {validation['loss']:.4f}, "
              f"validation macro F1 {validation['macro_f1']:.4f}", flush=True)
        if metric > best:
            best = metric
            best_parameters = {name: p.detach().cpu().clone() for name, p in model.named_parameters()
                               if p.requires_grad}
            best_epoch = epoch
            stale = 0
        else:
            stale += 1
            if epoch >= args.min_epochs and stale >= args.patience:
                break
    with torch.no_grad():
        for name, param in model.named_parameters():
            if name in best_parameters:
                param.copy_(best_parameters[name])
        test = run_epoch(model, prepared["test"], labels, args.batch_size, tokenizer, device,
                                 prefix_cache=prefix_cache) if joint else None
    duration = time.perf_counter() - clock
    encoder.save_pretrained(destination / "encoder")
    tokenizer.save_pretrained(destination / "encoder")
    torch.save({"intent": model.intent.state_dict(), "bio": model.bio.state_dict() if joint else None,
                "intent_labels": list(labels), "bio_labels": list(BIO) if joint else None},
               destination / "heads.pt")
    peak = torch.cuda.max_memory_allocated() if device.type == "cuda" else None
    try:
        import psutil
        cpu_peak = getattr(psutil.Process().memory_info(), "peak_wset", None)
    except ImportError:
        cpu_peak = None
    report = {"checkpoint": str(destination), "checkpoint_bytes": sum(
        p.stat().st_size for p in destination.rglob("*") if p.is_file() and p.name != "report.json"),
        "configuration": {**vars(args), "output": str(args.output) if args.output else None}, "base_checkpoint": MODEL, "base_revision": REVISION,
        "intent_positive_weights": positive_weights.tolist() if positive_weights is not None else None,
        "hardware": str(device), "duration_seconds": duration, "peak_gpu_bytes": peak,
        "peak_process_working_set_bytes": cpu_peak, "labels": list(labels),
        "baseline_validation": baseline, "best_epoch": best_epoch, "history": history, "test": test}
    write_json(destination / "report.json", report)


if __name__ == "__main__":
    main()
