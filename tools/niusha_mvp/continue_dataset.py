"""Build the continuation release without rewriting the previous dataset."""
import json
import re
from collections import Counter
from decimal import Decimal

from prepare import LABELS, MARKER, OUT, ROOT, canonicalize, key, normalize, partition
from prepare import write_json, write_rows

RELEASE = OUT.with_name("v0.2")
STYLES = {"C": "colloquial", "S": "semi_formal", "F": "formal"}
CONTROLS = {"thanks": "GRATITUDE", "provide": "PROVIDE_INFORMATION",
            "correct": "CORRECT_INFORMATION", "affirm": "AFFIRM",
            "deny": "DENY", "cancel": "CANCEL_TASK", "resume": "RESUME_TASK",
            "interrupt": "INTERRUPT"}
TASKS = {
    "balance": ("BALANCE_INQUIRY", "get_balance", ["owned_resource"]),
    "history": ("ACCOUNT_CARD_INQUIRY", "get_recent_transactions", []),
    "accounts": ("ACCOUNT_CARD_INQUIRY", "list_user_accounts", []),
    "cards": ("ACCOUNT_CARD_INQUIRY", "list_user_cards", []),
    "faq": ("BANKING_QUESTION", "verified_knowledge_lookup", []),
    "card": ("CARD_TO_CARD_TRANSFER", "execute_transfer", ["source", "destination", "amount", "currency"]),
    "account": ("ACCOUNT_TO_ACCOUNT_TRANSFER", "execute_transfer", ["source", "destination", "amount", "currency"]),
}
AMBIGUOUS = {"50", "پنجاه", "دو"}
AMOUNT_WORDS = {"پنجاه": "50", "دو": "2", "پنجاه هزار": "50000"}


def make_turn(line, cid, turn, prior):
    meta, *clauses = line.split("|")
    style, group, control = meta.split(";")
    text, entities, tasks = "", [], []
    values, raw, checks = {}, {}, {}
    prior_refs = [{"prior_turn_id": prior["turn_id"], "task_id": prior["candidate_id"],
                   "slot": None, "carried": None}] if prior else []
    refs = prior_refs if control not in ("none", "thanks") else []
    for clause in clauses:
        op, marked = clause.split("~", 1)
        start, cursor, ids = len(text), 0, []
        for match in MARKER.finditer(marked):
            text += marked[cursor:match.start()]
            kind, literal = match.groups()
            eid = f"e{len(entities) + 1}"
            entities.append({"id": eid, "type": kind, "original_span": [len(text), len(text) + len(literal)]})
            text += literal
            raw[eid] = literal
            values[eid] = normalize(literal)[0]
            if kind == "CURRENCY":
                values[eid] = "IRR" if values[eid] == "ریال" else "TOMAN"
            checks[eid] = {"status": "NOT_CHECKED", "validated_value": None}
            if kind == "RECIPIENT_NAME" and literal == "حسن":
                checks[eid]["status"] = "UNRESOLVED"
            ids.append(eid)
            cursor = match.end()
        text += marked[cursor:]
        if op:
            label, operation, slots = TASKS[op]
            candidate = {"candidate_id": f"t{turn}-{len(tasks) + 1}", "intent": label,
                         "source_span": [start, len(text)], "entity_ids": ids,
                         "requested_order": len(tasks) + 1, "depends_on": [],
                         "required_slots": slots, "expected_operation": operation,
                         "context_refs": [], "referenced_task_id": None}
            clause_text = text[start:]
            antecedent = tasks[-1] if tasks else prior
            if antecedent and any(phrase in clause_text for phrase in
                                  ("کدومشون", "همین کارت", "آن کارت", "همان حساب")):
                candidate["depends_on"] = [{"kind": "REQUIRES_SUCCESS",
                                            "predecessor_candidate_id": antecedent["candidate_id"]}]
                candidate["referenced_task_id"] = antecedent["candidate_id"]
                if antecedent not in tasks:
                    candidate["context_refs"] = prior_refs
                    refs = prior_refs
            if op in ("card", "account"):
                candidate["transfer_method"] = "CARD_TO_CARD" if op == "card" else "ACCOUNT_TO_ACCOUNT"
            tasks.append(candidate)
    units = {values[e["id"]] for e in entities if e["type"] == "CURRENCY"}
    for entity in entities:
        eid = entity["id"]
        if entity["type"] != "AMOUNT":
            continue
        source = values[eid]
        decimal = AMOUNT_WORDS.get(source, source.replace(" هزار", "000"))
        unit = next(iter(units)) if len(units) == 1 else None
        ambiguous = source in AMBIGUOUS
        values[eid] = {"decimal": decimal, "unit": unit, "ambiguous": ambiguous or not unit}
        if ambiguous or not unit:
            checks[eid]["status"] = "UNRESOLVED"
        else:
            irr = Decimal(decimal) * (10 if unit == "TOMAN" else 1)
            assert 0 < irr < 2**63 and irr == irr.to_integral_value()
            checks[eid] = {"status": "VALID", "validated_value": {"amount_irr": int(irr)}}
    labels = [label for label in LABELS if any(t["intent"] == label for t in tasks)]
    row = {"sample_id": f"{cid}-{turn:02}", "conversation_id": cid, "turn_id": turn,
           "original_text": text, "intent_labels": labels, "intent_supervision_mask": [1] * 5,
           "entity_spans": entities, "raw_entities": raw, "normalized_entities": values,
           "validation_status": checks, "task_associations": tasks, "operation_outcome": None,
           "dialogue_annotations": {"control_labels": [CONTROLS[control]] if control != "none" else [],
                                    "ood": "IN_DOMAIN", "context_refs": refs},
           "annotation_status": "DRAFT",
           "source_provenance": {"source": "niusha_custom", "release": "mvp-v0.2",
                                 "origin": "llm_assisted_authoring", "family": cid,
                                 "language_style": STYLES[style], "dataset_group": group,
                                 "semantic_review": "ACCEPT", "reviewer": "Codex",
                                 "human_review": "NOT_REVIEWED"}}
    canonicalize(row)
    # Adjacent punctuation is one canonical token, including a closing quote plus comma.
    merged = []
    for token in row["token_labels"]:
        a, b = token["span"]
        if merged and token["bio"] == merged[-1]["bio"] == "O":
            previous_start, previous_end = merged[-1]["span"]
            if a == previous_end and not any(ch.isalnum() for ch in row["normalized_text"][previous_start:b]):
                merged[-1]["span"] = [previous_start, b]
                continue
        merged.append(token)
    row["token_labels"] = merged
    return row, tasks


def validate(records):
    seen = {}
    for row in records:
        text = row["original_text"]
        entities = {e["id"]: e for e in row["entity_spans"]}
        order = 0
        tasks = seen.setdefault(row["conversation_id"], {})
        for task in row["task_associations"]:
            a, b = task["source_span"]
            assert order <= a < b <= len(text)
            order = b
            assert task["candidate_id"] not in tasks
            for eid in task["entity_ids"]:
                start, end = entities[eid]["original_span"]
                assert a <= start < end <= b and text[start:end] == row["raw_entities"][eid]
            for dep in task["depends_on"]:
                assert dep["predecessor_candidate_id"] in tasks
            assert task["expected_operation"] in {contract[1] for contract in TASKS.values()}
            tasks[task["candidate_id"]] = row["turn_id"]
        for ref in row["dialogue_annotations"]["context_refs"]:
            assert tasks[ref["task_id"]] == ref["prior_turn_id"] < row["turn_id"]
        assert row["operation_outcome"] is None


def main():
    previous = OUT / "custom"
    old = [json.loads(line) for split in ("train", "validation", "test")
           for line in (previous / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()]
    source = (RELEASE / "reviewed_turns.txt").read_text(encoding="utf-8-sig").strip()
    new = []
    first_dialogue = re.search(r"(?m)^[CSF];D;", source)
    if first_dialogue is None:
        raise ValueError("Continuation source lacks group D conversations")
    boundary = first_dialogue.start()
    conversations = source[:boundary].strip().splitlines()
    conversations.extend(re.split(r"\n\s*\n", source[boundary:]))
    for i, paragraph in enumerate(conversations, 1):
        prior = None
        for turn, line in enumerate(paragraph.splitlines(), 1):
            row, tasks = make_turn(line, f"continuation-{i:03}", turn, prior)
            new.append(row)
            if tasks and (not prior or tasks[0]["expected_operation"] == "execute_transfer"):
                prior = {**tasks[0], "turn_id": turn}
    validate(new)
    all_rows = old + new
    reference = (ROOT / "docs/requirements/conversation_scenarios.md").read_text(encoding="utf-8")
    assert not {key(s) for s in re.findall(r"User «([^»]+)»", reference)} & {
        key(r["original_text"]) for r in all_rows}
    assert len({r["sample_id"] for r in all_rows}) == len(all_rows)
    parts, pairs = partition(all_rows)
    target = RELEASE / "custom"
    target.mkdir(exist_ok=True)
    manifest = {}
    for split, rows in parts.items():
        for r in rows:
            assert manifest.setdefault(r["conversation_id"], split) == split
        write_rows(target / f"{split}.jsonl", rows)
    assert all(manifest[a] == manifest[b] for a, b in pairs)
    write_json(target / "split_manifest.json", manifest)
    write_json(target / "legacy_replay_fixtures.json",
               json.loads((previous / "replay_fixtures.json").read_text(encoding="utf-8")))
    write_json(target / "report.json", {
        "reused": len(old), "new": len(new), "total": len(all_rows), "conversations": len(manifest),
        "styles_new": dict(Counter(r["source_provenance"]["language_style"] for r in new)),
        "groups_new": dict(Counter(r["source_provenance"]["dataset_group"] for r in new)),
        "review": {"ACCEPT": len(new), "REJECT": 0, "UNCERTAIN": 0, "human_reviewed": 0},
        "new_compounds": sum(len(r["task_associations"]) > 1 for r in new),
        "new_long_turns_at_least_100_chars": sum(len(r["original_text"]) >= 100 for r in new),
        "new_gratitude": sum("GRATITUDE" in r["dialogue_annotations"]["control_labels"] for r in new),
        "new_history_tasks": sum(t["expected_operation"] == "get_recent_transactions"
                                 for r in new for t in r["task_associations"]),
        "new_same_capability_compounds": sum(len({t["intent"] for t in r["task_associations"]})
                                            < len(r["task_associations"]) for r in new),
        "grouped_duplicate_pairs": len(pairs),
        "splits": {s: len(rows) for s, rows in parts.items()},
        "split_intents": {s: dict(Counter(x for r in rows for x in r["intent_labels"]))
                          for s, rows in parts.items()},
    })


if __name__ == "__main__":
    main()
