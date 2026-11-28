"""Compile and validate the reviewed v0.3 supplement over the frozen v0.2 split."""
import hashlib
import json
import re
from collections import Counter
from decimal import Decimal
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path

from continue_dataset import TASKS, make_turn, validate
from prepare import BIO, ENTITIES, LABELS, OUT, ROOT, key, normalize, project_span, write_json, write_rows

RELEASE = OUT.with_name("v0.3")
PREVIOUS = OUT.with_name("v0.2") / "custom"
SPLITS = ("train", "validation", "test")
ORDINALS = {"اولم": 1, "اولی": 1, "دومم": 2, "سومم": 3}
WRITTEN_AMOUNTS = {"دو": 2, "پنجاه هزار": 50000}
REFERENCE_CASES = ROOT / "docs/requirements/conversation_scenarios.md"
CHECKPOINT = ROOT / "models/weights/niusha_mvp/v0.2/stage_b/encoder"


def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines()]


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def similarity(left: str, right: str) -> str | None:
    if left == right:
        return "EXACT"
    if min(len(left), len(right)) < 15 or min(len(left), len(right)) / max(len(left), len(right)) < .77:
        return None
    matcher = SequenceMatcher(None, left, right, autojunk=False)
    if matcher.quick_ratio() >= .87 and matcher.ratio() >= .87:
        return "NEAR"
    return None


def conversations(path: Path, prefix: str):
    blocks = re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig").strip())
    serial = 0
    for block in blocks:
        lines = block.splitlines()
        grouped = lines[0].split(";", 2)[1] == "D"
        for group in ([lines] if grouped else ([line] for line in lines)):
            serial += 1
            cid = f"{prefix}-{serial:03}"
            prior = None
            rows = []
            for turn, line in enumerate(group, 1):
                metadata, clauses = line.split("|", 1)
                style, category, control, *review = metadata.split(";", 4)
                decision, reason = review if review else ("ACCEPT", None)
                assert decision in {"ACCEPT", "REJECT", "UNCERTAIN"} and (decision == "ACCEPT" or reason)
                row, tasks = make_turn(f"{style};{category};{control}|{clauses}", cid, turn, prior)
                provenance = row["source_provenance"]
                provenance.update(release="mvp-v0.3", semantic_review=decision,
                                  review_reason=reason, review_mode="offline_codex_annotation_review")
                if category == "O":
                    row["dialogue_annotations"]["ood"] = "OUT_OF_DOMAIN"
                for entity in row["entity_spans"]:
                    eid, kind = entity["id"], entity["type"]
                    if kind == "ORDINAL":
                        row["normalized_entities"][eid] = ORDINALS[normalize(row["raw_entities"][eid])[0]]
                    if kind == "TRANSFER_METHOD":
                        literal = row["raw_entities"][eid]
                        row["normalized_entities"][eid] = "ACCOUNT_TO_ACCOUNT" if "حساب" in literal else "CARD_TO_CARD"
                references = [e for e in row["entity_spans"] if e["type"] == "CONTEXT_REFERENCE"]
                if references:
                    assert prior
                    completed = tasks and tasks[0]["expected_operation"] == "execute_transfer"
                    ref = {"prior_turn_id": prior["turn_id"], "task_id": prior["candidate_id"],
                           "slot": "DESTINATION" if completed else "OWNED_RESOURCE", "carried": None,
                           "prior_state": "COMPLETED" if completed else "OPTIONS_PRESENTED"}
                    row["dialogue_annotations"]["context_refs"] = [ref]
                    for task in tasks:
                        if any(e["id"] in task["entity_ids"] for e in references):
                            task.update(context_refs=[ref], referenced_task_id=ref["task_id"])
                if tasks:
                    prior = {**tasks[-1], "turn_id": turn}
                rows.append(row)
            yield rows


def validate_sample(row: dict, tokenizer, encode) -> None:
    for field, kind in (("sample_id", str), ("conversation_id", str), ("turn_id", int),
                        ("original_text", str), ("normalized_text", str), ("alignment", list),
                        ("intent_labels", list), ("intent_supervision_mask", list), ("token_labels", list),
                        ("entity_spans", list), ("task_associations", list), ("source_provenance", dict),
                        ("dialogue_annotations", dict), ("raw_entities", dict), ("normalized_entities", dict),
                        ("validation_status", dict), ("annotation_status", str)):
        assert type(row[field]) is kind, field
    assert row["schema_version"] == "mvp-0.1"
    assert row["turn_id"] >= 1 and row["intent_supervision_mask"] == [1] * len(LABELS)
    text = row["original_text"]
    assert text and not re.search(r"\d{6,}|SUBMIT_MOCK_OTP", normalize(text)[0])
    normalized, alignment = normalize(text)
    assert (row["normalized_text"], row["alignment"]) == (normalized, alignment)
    tasks = row["task_associations"]
    assert row["intent_labels"] == [label for label in LABELS if any(t["intent"] == label for t in tasks)]
    assert all(t["requested_order"] == i for i, t in enumerate(tasks, 1))
    assert {(t["intent"], t["expected_operation"]) for t in tasks} <= {
        (label, op) for label, op, _ in TASKS.values()
    }
    entities = {e["id"]: e for e in row["entity_spans"]}
    assert len(entities) == len(row["entity_spans"])
    assert all(entities.keys() == row[field].keys() for field in
               ("raw_entities", "normalized_entities", "validation_status"))
    end = 0
    for eid, e in entities.items():
        a, b = e["original_span"]
        assert end <= a < b <= len(text) and text[a:b] == row["raw_entities"][eid]
        end = b
        assert e["type"] in ENTITIES and e["normalized_span"] == project_span((a, b), alignment)
        value = row["normalized_entities"][eid]
        normalized_raw = normalize(text[a:b])[0]
        if e["type"] == "CURRENCY":
            assert value == {"ریال": "IRR", "تومان": "TOMAN", "تومن": "TOMAN"}[normalized_raw]
        if e["type"] == "AMOUNT":
            number = WRITTEN_AMOUNTS.get(normalized_raw)
            if number is None:
                number = Decimal(normalized_raw.removesuffix(" هزار")) * (1000 if normalized_raw.endswith(" هزار") else 1)
            assert Decimal(value["decimal"]) == number
            scope = next((task["entity_ids"] for task in tasks if eid in task["entity_ids"]), entities)
            unit = {row["normalized_entities"][i] for i in scope if entities[i]["type"] == "CURRENCY"}
            assert value["unit"] == (next(iter(unit)) if len(unit) == 1 else None)
            status = row["validation_status"][eid]
            if value["ambiguous"]:
                assert status == {"status": "UNRESOLVED", "validated_value": None}
            else:
                irr = number * (10 if value["unit"] == "TOMAN" else 1)
                amount_irr = status["validated_value"]["amount_irr"]
                assert value["unit"] and 0 < irr < 2**63 and type(amount_irr) is int
                assert status["status"] == "VALID" and amount_irr == irr
    seen = set()
    end = 0
    for token in row["token_labels"]:
        a, b = token["span"]
        assert end <= a < b <= len(normalized)
        end = b
        covering = [e for e in entities.values() if e["normalized_span"][0] <= a < b <= e["normalized_span"][1]]
        if covering:
            entity, = covering
            eid = entity["id"]
            assert token["bio"] == f"{'I' if eid in seen else 'B'}-{entity['type']}"
            seen.add(eid)
        else:
            assert token["bio"] == "O"
    assert seen == entities.keys()
    ids, pieces = encode(row, tokenizer)
    assert len(ids) == len(pieces) and len(ids) <= 512
    assert [t for t in pieces if t != -100] == [BIO.index(t["bio"]) for t in row["token_labels"]]
    p = row["source_provenance"]
    assert p["source"] == "niusha_custom" and p["origin"] == "llm_assisted_authoring"
    assert p["reviewer"] == "Codex" and p["human_review"] == "NOT_REVIEWED"
    assert p["family"] == row["conversation_id"]


def select(source, known, tokenizer, encode):
    accepted, decisions = [], []
    for group in source:
        validate(group)
        for row in group:
            try:
                validate_sample(row, tokenizer, encode)
            except (AssertionError, ValueError, KeyError) as error:
                raise ValueError(f"{row['sample_id']}: {error!r}") from error
        review = [row["source_provenance"] for row in group]
        group_issue = next((r for r in review if r["semantic_review"] != "ACCEPT"), None)
        normalized = [(row["sample_id"], key(row["original_text"])) for row in group]
        duplicate = next(((sid, other_id, relation) for sid, text in normalized
                          for other_id, other in known if (relation := similarity(text, other))), None)
        for row, p in zip(group, review):
            decision = p["semantic_review"]
            reason = p["review_reason"]
            if decision == "ACCEPT" and group_issue:
                decision, reason = "REJECT", "Excluded with a non-accepted turn from the same conversation."
            if decision == "ACCEPT" and duplicate:
                sid, other_id, relation = duplicate
                decision, reason = "REJECT", f"{relation} match: {sid} overlaps {other_id}; exclude complete conversation."
            decisions.append({"sample_id": row["sample_id"], "conversation_id": row["conversation_id"],
                              "text": row["original_text"], "proposed_intents": row["intent_labels"],
                              "semantic_review": p["semantic_review"], "decision": decision, "reason": reason,
                              "reviewer": p["reviewer"], "human_review": p["human_review"]})
        if not group_issue and not duplicate:
            known.extend(normalized)
            accepted.extend(group)
    return accepted, decisions


def describe(rows: list[dict]) -> dict:
    return {
        "turns": len(rows),
        "conversations": len({r["conversation_id"] for r in rows}),
        "intents": {label: sum(label in r["intent_labels"] for r in rows) for label in LABELS},
        "styles": dict(Counter(r["source_provenance"].get("language_style", "unannotated") for r in rows)),
        "no_primary_label": sum(not r["intent_labels"] for r in rows),
        "multi_label_turns": sum(len(r["intent_labels"]) > 1 for r in rows),
        "compound_turns": sum(len(r["task_associations"]) > 1 for r in rows),
        "compound_conversations": len({r["conversation_id"] for r in rows if len(r["task_associations"]) > 1}),
        "multi_turn_conversations": sum(n > 1 for n in Counter(r["conversation_id"] for r in rows).values()),
        "contextual_turns": sum(bool(r["dialogue_annotations"].get("context_refs")) for r in rows),
    }


def main() -> None:
    from transformers import AutoTokenizer
    from train import encode

    tokenizer = AutoTokenizer.from_pretrained(CHECKPOINT, use_fast=True, local_files_only=True)
    inherited = {name: read_rows(PREVIOUS / f"{name}.jsonl") for name in SPLITS}
    previous_hashes = {name: digest((PREVIOUS / name).read_bytes()) for name in
                       (*(f"{split}.jsonl" for split in SPLITS), "split_manifest.json")}
    manifest = json.loads((PREVIOUS / "split_manifest.json").read_text(encoding="utf-8"))
    legacy_known = [(r["sample_id"], key(r["original_text"])) for rows in inherited.values() for r in rows]
    existing_keys = [text for _, text in legacy_known]
    legacy_repeats = sum(n - 1 for n in Counter(existing_keys).values() if n > 1)
    exact_labels = {}
    for rows in inherited.values():
        for row in rows:
            assert row["schema_version"] == "mvp-0.1"
            assert set(row["intent_labels"]) <= set(LABELS)
            assert len(row["intent_supervision_mask"]) == len(LABELS)
            ids, pieces = encode(row, tokenizer)
            assert len(ids) == len(pieces) and len(ids) <= 512
            if all(row["intent_supervision_mask"]):
                exact_labels.setdefault(key(row["original_text"]), set()).add(tuple(row["intent_labels"]))
    reserved = [(f"{path.stem}:{i}", key(r["text"]))
                for path in Path(__file__).parent.glob("*probes.json")
                for i, r in enumerate(json.loads(path.read_text(encoding="utf-8-sig")), 1)]
    fixed = Path(__file__).with_name("probe_cases.json")
    reserved.extend((f"probe_cases:{i}", key(r["text"]))
                    for i, r in enumerate(json.loads(fixed.read_text(encoding="utf-8-sig")), 1))
    reserved.extend((f"requirements:{i}", key(text)) for i, text in enumerate(
        re.findall(r"User «([^»]+)»", REFERENCE_CASES.read_text(encoding="utf-8")), 1))

    # Lock the independently authored challenge before selecting the training additions.
    challenge, challenge_review = select(conversations(RELEASE / "reviewed_challenge.txt", "challenge-v03"),
                                         legacy_known + reserved, tokenizer, encode)
    challenge_keys = [(r["sample_id"], key(r["original_text"])) for r in challenge]
    additions, review = select(conversations(RELEASE / "reviewed_candidates.txt", "targeted-v03"),
                               legacy_known + reserved + challenge_keys, tokenizer, encode)
    final = {**inherited, "train": inherited["train"] + additions, "challenge": challenge}
    allocated, sample_ids = {}, set()
    for name, rows in final.items():
        for row in rows:
            assert row["sample_id"] not in sample_ids and allocated.setdefault(row["conversation_id"], name) == name
            sample_ids.add(row["sample_id"])
    assert all(allocated[cid] == split for cid, split in manifest.items())
    assert len(additions) >= 150 and all(describe(challenge)["intents"].values())
    for (a, rows), (b, others) in combinations(final.items(), 2):
        for row in rows:
            for peer in others:
                relation = similarity(key(row["original_text"]), key(peer["original_text"]))
                assert not relation, (a, b, relation, row["sample_id"], peer["sample_id"])

    custom = RELEASE / "custom"
    custom.mkdir(exist_ok=True)
    write_rows(RELEASE / "accepted_additions.jsonl", additions)
    for name in SPLITS:
        baseline = (PREVIOUS / f"{name}.jsonl").read_bytes()
        supplement = (RELEASE / "accepted_additions.jsonl").read_bytes() if name == "train" else b""
        assert not supplement or baseline.endswith(b"\n")
        (custom / f"{name}.jsonl").write_bytes(baseline + supplement)
        assert read_rows(custom / f"{name}.jsonl") == final[name]
    write_rows(RELEASE / "challenge.jsonl", challenge)
    assert read_rows(RELEASE / "challenge.jsonl") == challenge
    write_rows(RELEASE / "review.jsonl", review)
    write_rows(RELEASE / "challenge_review.jsonl", challenge_review)
    write_json(custom / "split_manifest.json", {cid: split for cid, split in allocated.items() if split != "challenge"})
    write_json(RELEASE / "challenge_manifest.json", {cid: split for cid, split in allocated.items() if split == "challenge"})
    for name, sha in previous_hashes.items():
        assert digest((PREVIOUS / name).read_bytes()) == sha
    report = {
        "release": "v0.3", "baseline": "v0.2", "baseline_hashes": previous_hashes,
        "automated_validation": {"status": "PASSED", "failures": [], "new_rows_checked": len(review) + len(challenge_review),
                                 "inherited_rows_tokenized": len(legacy_known),
                                 "schema": "mvp-0.1", "tokenizer": str(CHECKPOINT.relative_to(ROOT)),
                                 "cross_split_exact_hits": 0, "cross_split_near_hits": 0,
                                 "inherited_exact_repeat_rows": legacy_repeats,
                                 "inherited_conflicting_exact_labels": sum(len(v) > 1 for v in exact_labels.values())},
        "banking77_contribution": 0, "human_reviews": 0,
        "review": dict(Counter(r["decision"] for r in review)),
        "semantic_review": dict(Counter(r["semantic_review"] for r in review)),
        "challenge_review": dict(Counter(r["decision"] for r in challenge_review)),
        "new_training": describe(additions),
        "splits": {split: describe(rows) for split, rows in final.items()},
        "sha256": {name: digest((custom / name).read_bytes()) for name in
                   (*(f"{split}.jsonl" for split in SPLITS), "split_manifest.json")},
        "challenge_sha256": digest((RELEASE / "challenge.jsonl").read_bytes()),
    }
    write_json(RELEASE / "report.json", report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
