"""Validate the Niusha v0.4 dataset without loading a model or tokenizer."""
import argparse
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

from prepare import BIO, ENTITIES, LABELS, normalize, project_span, tokens

OPERATIONS = {
    "BALANCE_INQUIRY": {"get_balance"},
    "CARD_TO_CARD_TRANSFER": {"execute_transfer"},
    "ACCOUNT_TO_ACCOUNT_TRANSFER": {"execute_transfer"},
    "BANKING_QUESTION": {"verified_knowledge_lookup"},
    "ACCOUNT_CARD_INQUIRY": {
        "get_recent_transactions", "list_user_accounts", "list_user_cards"
    },
}


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def expected_tokens(text, entities):
    result = tokens(text, entities)
    merged = []
    for token in result:
        a, b = token["span"]
        if merged and token["bio"] == merged[-1]["bio"] == "O":
            pa, pb = merged[-1]["span"]
            if a == pb and not any(ch.isalnum() for ch in text[pa:b]):
                merged[-1]["span"] = [pa, b]
                continue
        merged.append(token)
    return merged


def validate_new_record(row):
    assert row["schema_version"] == "mvp-0.1"
    assert len(row["intent_supervision_mask"]) == len(LABELS) == 5
    assert row["intent_supervision_mask"] == [1, 1, 1, 1, 1]
    assert len(row["intent_labels"]) == 1 and row["intent_labels"][0] in LABELS
    assert row["annotation_status"] == "DRAFT"
    text = row["original_text"]
    normalized, alignment = normalize(text)
    assert normalized == row["normalized_text"]
    assert alignment == row["alignment"]
    assert row["turn_id"] == 1
    provenance = row["source_provenance"]
    assert provenance["release"] == "mvp-v0.4"
    assert provenance["family"] == row["conversation_id"]
    assert provenance["human_review"] == "NOT_REVIEWED"

    entities = {item["id"]: item for item in row["entity_spans"]}
    assert len(entities) == len(row["entity_spans"])
    for field in ("raw_entities", "normalized_entities", "validation_status"):
        assert set(entities) == set(row[field])
    previous_end = -1
    for eid, entity in entities.items():
        start, end = entity["original_span"]
        assert previous_end <= start < end <= len(text)
        previous_end = end
        assert text[start:end] == row["raw_entities"][eid]
        assert entity["type"] in ENTITIES
        assert entity["normalized_span"] == project_span((start, end), alignment)
        value = row["normalized_entities"][eid]
        if entity["type"] == "CURRENCY":
            assert value in {"IRR", "TOMAN"}
        elif entity["type"] == "TRANSFER_METHOD":
            assert value in {"CARD_TO_CARD", "ACCOUNT_TO_ACCOUNT"}
        elif entity["type"] == "ORDINAL":
            assert value in {1, 2, 3, 4}
        elif entity["type"] == "AMOUNT":
            assert isinstance(value, dict)
            assert set(value) == {"decimal", "unit", "ambiguous"}
            status = row["validation_status"][eid]
            if value["ambiguous"] or value["unit"] is None:
                assert status == {"status": "UNRESOLVED", "validated_value": None}
            else:
                assert value["unit"] in {"IRR", "TOMAN"}
                irr = Decimal(value["decimal"]) * (10 if value["unit"] == "TOMAN" else 1)
                assert irr == irr.to_integral_value() and 0 < irr < 2**63
                assert status == {
                    "status": "VALID",
                    "validated_value": {"amount_irr": int(irr)}
                }

    assert expected_tokens(normalized, row["entity_spans"]) == row["token_labels"]
    for token in row["token_labels"]:
        assert token["bio"] is None or token["bio"] == "O" or token["bio"] in BIO

    assert row["task_associations"]
    label = row["intent_labels"][0]
    for task in row["task_associations"]:
        assert task["intent"] == label
        assert task["expected_operation"] in OPERATIONS[label]
        start, end = task["source_span"]
        assert 0 <= start < end <= len(text)
        assert set(task["entity_ids"]) <= set(entities)
        for eid in task["entity_ids"]:
            ea, eb = entities[eid]["original_span"]
            assert start <= ea < eb <= end
    assert row["operation_outcome"] is None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data/generated/niusha_mvp/v0.4/custom"),
    )
    args = parser.parse_args()
    data_dir = args.data_dir.resolve()
    release_dir = data_dir.parent
    splits = {
        name: read_jsonl(data_dir / f"{name}.jsonl")
        for name in ("train", "validation", "test")
    }
    manifest = json.loads((data_dir / "split_manifest.json").read_text(encoding="utf-8"))
    ids = set()
    conversations = {}
    new_rows = []
    for split, rows in splits.items():
        for row in rows:
            assert row["sample_id"] not in ids, f"duplicate sample_id: {row['sample_id']}"
            ids.add(row["sample_id"])
            cid = row["conversation_id"]
            assert manifest.get(cid) == split, f"wrong manifest assignment: {cid}"
            conversations.setdefault(split, set()).add(cid)
            assert len(row["intent_supervision_mask"]) == 5
            assert set(row["intent_labels"]) <= set(LABELS)
            if row.get("source_provenance", {}).get("release") == "mvp-v0.4":
                assert split == "train"
                validate_new_record(row)
                new_rows.append(row)

    assert conversations["train"].isdisjoint(conversations["validation"])
    assert conversations["train"].isdisjoint(conversations["test"])
    assert conversations["validation"].isdisjoint(conversations["test"])
    assert set(manifest) == set().union(*conversations.values())

    counts = {
        label: sum(
            label in row["intent_labels"]
            and row["intent_supervision_mask"][i] == 1
            for row in splits["train"]
        )
        for i, label in enumerate(LABELS)
    }
    assert counts == {label: 500 for label in LABELS}, counts
    assert len(new_rows) == 2139, len(new_rows)

    challenge_path = release_dir / "challenge.jsonl"
    challenge = read_jsonl(challenge_path) if challenge_path.exists() else []
    train_texts = {normalize(row["original_text"])[0] for row in splits["train"]}
    challenge_texts = {normalize(row["original_text"])[0] for row in challenge}
    assert not train_texts.intersection(challenge_texts)

    probes_path = release_dir / "evaluation" / "known_failure_probes.jsonl"
    probes = read_jsonl(probes_path) if probes_path.exists() else []
    assert not train_texts.intersection(normalize(row["text"])[0] for row in probes)

    summary = {
        "status": "PASSED",
        "train_turns": len(splits["train"]),
        "validation_turns": len(splits["validation"]),
        "test_turns": len(splits["test"]),
        "new_v04_turns": len(new_rows),
        "train_positive_intent_counts": counts,
        "challenge_turns": len(challenge),
        "manual_failure_probes": len(probes),
        "new_rows_deep_validated": len(new_rows),
        "tokenizer_projection": "not run; train.py encode() performs this check during training",
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
