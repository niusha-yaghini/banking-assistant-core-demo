"""Export individually reviewed original Banking77 labels, with leakage quarantine."""
import re
import unicodedata
from collections import Counter
from pathlib import Path

import pyarrow as pa

from prepare import OUT, write_json, write_rows

REVISION = "d68a6a04d93b2372ca306993bcff5f676c497e7a"
REVIEW = {
    "card_arrival": {
        17: ("ACCEPT", "Asks when an ordered card will arrive and what to do if missing."),
        250: ("ACCEPT", "Asks for tracking code for a card already on its way."),
        311: ("ACCEPT", "Clear question about arrival of a new card."),
        341: ("UNCERTAIN", "Tracking question does not say this is a shipped card."),
        439: ("ACCEPT", "Card was issued last week and is missing."),
        578: ("ACCEPT", "Expected new card has not arrived."),
        580: ("ACCEPT", "Ordered card has not arrived after two weeks."),
        699: ("ACCEPT", "Asks whether card should already have arrived."),
        737: ("ACCEPT", "Explicitly says card has not arrived by post."),
        910: ("ACCEPT", "Asks why new card has not arrived."),
    },
    "transfer_fee_charged": {
        40: ("ACCEPT", "Unexpected transfer charge and request to correct it."),
        44: ("ACCEPT", "Asks why a transfer fee is charged."),
        109: ("ACCEPT", "Questions whether an already charged transfer fee is correct."),
        124: ("ACCEPT", "Objects to being charged a transfer fee."),
        155: ("ACCEPT", "Clear complaint about charge for their transfer."),
        174: ("ACCEPT", "Explicitly links extra charge to completed transfer."),
        182: ("UNCERTAIN", "Deduction could be the principal rather than a fee."),
        241: ("ACCEPT", "Explicit extra charge at transfer time."),
        285: ("ACCEPT", "Explicit unexpected transfer fee."),
        291: ("REJECT", "Overseas purchase conflicts with transfer framing."),
    },
    "pending_transfer": {
        21: ("ACCEPT", "Asks when own outstanding transfer will go through; wording is awkward but clear."),
        120: ("ACCEPT", "Explicitly asks why transaction is still pending."),
        206: ("UNCERTAIN", "Refers to a pending payment and possible fee; transfer not established."),
        427: ("ACCEPT", "Explicit overseas money transfer stuck pending."),
        520: ("ACCEPT", "Clear completed initiation with status still pending."),
        602: ("ACCEPT", "Asks about money sent that has yet to arrive."),
        649: ("ACCEPT", "States that own transfer is pending."),
        695: ("ACCEPT", "Transfer accepted but stuck in pending status."),
        740: ("ACCEPT", "Clear report of pending transfer."),
        761: ("ACCEPT", "Asks about timing after a transfer has been accepted."),
    },
}
RELATION = {
    "card_arrival": "Domain only: card inquiry vocabulary, while delivery tracking is deferred.",
    "transfer_fee_charged": "Partial: transfer and fee vocabulary for Q&A; fee disputes are deferred.",
    "pending_transfer": "Partial: transfer lifecycle language; not an initiation label or proof of status.",
}


def fa_key(text):
    folded = unicodedata.normalize("NFKC", text).translate(str.maketrans(
        "يك۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩\u200c", "یک01234567890123456789 "))
    return " ".join(folded.split())


def keys(row):
    return {("fa", fa_key(row["text_fa"])), ("en", row["text_en"])}


def export(row, split):
    return {"source_id": row["id"], "source_label": row["intent"], "source_split": split,
            "source_revision": REVISION, "original_text": row["text_fa"],
            "original_english_text": row["text_en"], "source_dataset": "salioneme/persian-banking77"}


def main():
    cache = (Path.home() / ".cache/huggingface/datasets/salioneme___persian-banking77"
             / "default/0.0.0" / REVISION)
    rows = {}
    for split in ("train", "validation", "test"):
        with pa.memory_map(str(cache / f"persian-banking77-{split}.arrow")) as source:
            rows[split] = pa.ipc.open_stream(source).read_all().to_pylist()
    assert [len(x) for x in rows.values()] == [9003, 1000, 3080]
    assert all(len({r["intent"] for r in x}) == 77 for x in rows.values())
    held = set().union(*(keys(r) for s in ("validation", "test") for r in rows[s]))
    original_train = set().union(*(keys(r) for r in rows["train"]))
    leaking = [r for r in rows["train"] if keys(r) & held]
    train, quarantine, reviewed = [], [], []
    used = set()
    for r in rows["train"]:
        label = r["intent"]
        outcome = REVIEW.get(label, {}).get(r["id"])
        if outcome is None:
            continue
        decision, rationale = outcome
        item = {**export(r, "train"), "review": decision, "rationale": rationale,
                "sampling": "First ten publisher train examples per selected class",
                "reviewer": "Codex"}
        leakage = bool(keys(r) & held)
        duplicate = bool(keys(r) & used)
        item["quarantine_reason"] = ("CROSS_SPLIT_MATCH" if leakage else
                                     "SELECTED_TRAIN_DUPLICATE" if duplicate else
                                     decision if decision != "ACCEPT" else None)
        reviewed.append(item)
        if item["quarantine_reason"] is None:
            train.append(item)
            used.update(keys(r))
        else:
            quarantine.append(item)
    assert len(reviewed) == sum(map(len, REVIEW.values()))
    folder = OUT / "banking77"
    folder.mkdir(parents=True, exist_ok=True)
    write_rows(folder / "train.jsonl", train)
    write_rows(folder / "review.jsonl", reviewed)
    write_rows(folder / "quarantine.jsonl", quarantine)
    excluded = {}
    for split in ("validation", "test"):
        selected = [r for r in rows[split] if r["intent"] in REVIEW]
        clean = [export(r, split) for r in selected if not keys(r) & original_train]
        write_rows(folder / f"{split}.jsonl", clean)
        excluded[split] = len(selected) - len(clean)
    write_json(folder / "report.json", {
        "publisher_split_sizes": {s: len(v) for s, v in rows.items()}, "publisher_label_count": 77,
        "publisher_train_leakage_rows": len(leaking), "heldout_rows_excluded": excluded,
        "review_counts": dict(Counter(r["review"] for r in reviewed)),
        "selected_classes": {label: {"relationship": RELATION[label],
            "suitable_for": "Temporary original-label source classifier after row review",
            "publisher_counts": {s: sum(r["intent"] == label for r in part) for s, part in rows.items()},
            "accepted_for_training": sum(r["source_label"] == label for r in train)} for label in REVIEW},
        "usable_train": len(train), "quarantined": len(quarantine),
        "near_duplicate_analysis": "Exact English and folded Persian only",
    })


if __name__ == "__main__":
    main()
