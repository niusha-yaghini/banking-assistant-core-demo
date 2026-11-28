"""Prepare and validate the five-capability Niusha dataset."""
import json
import random
import re
import unicodedata
from collections import Counter, defaultdict
from decimal import Decimal
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/generated/niusha_mvp/v0.1"
PILOT = ROOT / "data/generated/niusha_custom/pilot_v0.1"
LABELS = ("BALANCE_INQUIRY", "CARD_TO_CARD_TRANSFER", "ACCOUNT_TO_ACCOUNT_TRANSFER",
          "BANKING_QUESTION", "ACCOUNT_CARD_INQUIRY")
ENTITIES = ("AMOUNT", "CURRENCY", "RECIPIENT_NAME", "SOURCE_ACCOUNT", "SOURCE_CARD",
            "DESTINATION_ACCOUNT", "DESTINATION_CARD", "TRANSFER_METHOD",
            "CONTEXT_REFERENCE", "TASK_REFERENCE", "ORDINAL")
BIO = ("O",) + tuple(f"{prefix}-{name}" for name in ENTITIES for prefix in ("B", "I"))
ALIASES = {"CURRENCY_UNIT": "CURRENCY", "RECIPIENT": "RECIPIENT_NAME"}
FOLD = str.maketrans("يكۀ۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩−?;,", "یکه01234567890123456789-؟؛،")
MARKER = re.compile(r"\[([A-Z_]+):([^\]]+)\]")


def normalize(text):
    """Return normalized text and original index range for each output character."""
    chars, alignment = [], []
    for match in re.finditer(r"\s+|\u200c+|\S", text):
        token = match.group()
        folded = " " if token.isspace() else unicodedata.normalize("NFKC", token).translate(FOLD)
        if folded == " " and (not chars or match.end() == len(text)):
            continue
        if token.startswith("\u200c"):
            end = match.end()
            if not chars or not chars[-1].isalnum() or end == len(text) or not text[end].isalnum():
                continue
            folded = "\u200c"
        for char in folded:
            chars.append(char)
            alignment.append([match.start(), match.end()])
    return "".join(chars), alignment


def project_span(span, alignment):
    start, end = span
    indices = [i for i, (left, right) in enumerate(alignment) if left < end and start < right]
    if not indices or any(alignment[i][0] < start or alignment[i][1] > end for i in indices):
        raise ValueError(f"Cannot project original span {span}")
    return [indices[0], indices[-1] + 1]


def tokens(text, entities):
    boundaries = sorted({0, len(text), *(i for e in entities for i in e["normalized_span"])})
    seen = set()
    items = []
    for left, right in zip(boundaries, boundaries[1:]):
        for m in re.finditer(r"-?\d+(?:[.٫]\d+)?|[^\W_]+(?:[\u200c-][^\W_]+)*|[^\s]", text[left:right]):
            a, b = left + m.start(), left + m.end()
            entity = next((e for e in entities if e["normalized_span"][0] <= a
                           and b <= e["normalized_span"][1]), None)
            tag = "O"
            if entity:
                kind = entity["type"]
                tag = f"{'I' if entity['id'] in seen else 'B'}-{kind}" if kind in ENTITIES else None
                seen.add(entity["id"])
            items.append({"span": [a, b], "bio": tag})
    if seen != {e["id"] for e in entities}:
        raise ValueError("An entity lacks annotation tokens")
    return items


def transfer_kind(entities, values):
    evidence = set()
    for entity in entities:
        kind = entity["type"]
        if kind in {"SOURCE_CARD", "DESTINATION_CARD"}:
            evidence.add("CARD_TO_CARD_TRANSFER")
        elif kind in {"SOURCE_ACCOUNT", "DESTINATION_ACCOUNT"}:
            evidence.add("ACCOUNT_TO_ACCOUNT_TRANSFER")
        elif kind == "TRANSFER_METHOD":
            method = values[entity["id"]]
            if method in ("CARD_TO_CARD", "ACCOUNT_TO_ACCOUNT"):
                evidence.add(method + "_TRANSFER")
    return next(iter(evidence)) if len(evidence) == 1 else None


def canonicalize(row):
    normalized, alignment = normalize(row["original_text"])
    row["normalized_text"] = normalized
    row["alignment"] = alignment
    row["schema_version"] = "mvp-0.1"
    for entity in row["entity_spans"]:
        entity["type"] = ALIASES.get(entity["type"], entity["type"])
        entity["normalized_span"] = project_span(entity["original_span"], alignment)
    row["token_labels"] = tokens(normalized, row["entity_spans"])


def migrate(row):
    old = row["intent_labels"]
    labels, mask = {x for x in old if x in LABELS}, [1] * len(LABELS)
    row["dialogue_annotations"]["control_labels"] = [
        x for x in old if x not in LABELS and x != "MONEY_TRANSFER"]
    for task in row["task_associations"]:
        if task["intent"] != "MONEY_TRANSFER":
            continue
        evidence = [e for e in row["entity_spans"] if e["id"] in task["entity_ids"]]
        rail = transfer_kind(evidence, row["normalized_entities"])
        row["dialogue_annotations"].setdefault("transfer_routes", {})[task["candidate_id"]] = (
            rail or "CLARIFY")
        if rail:
            labels.add(rail)
        else:
            for i in (1, 2):
                mask[i] = 0
    if not old and row["dialogue_annotations"]["ood"] != "OUT_OF_DOMAIN":
        mask = [0] * len(LABELS)
    row["intent_labels"] = [label for label in LABELS if label in labels]
    row["intent_supervision_mask"] = [int(label in labels) or mask[i] for i, label in enumerate(LABELS)]
    row["source_provenance"]["parent_release"] = row["source_provenance"]["release"]
    row["source_provenance"]["release"] = "mvp-v0.1"
    canonicalize(row)
    return row


def supplement():
    for index, line in enumerate((OUT / "custom" / "supplement.txt").read_text(
            encoding="utf-8-sig").splitlines(), 1):
        label, marked = line.split("|", 1)
        original, end, entities, raw, values, checks = "", 0, [], {}, {}, {}
        for match in MARKER.finditer(marked):
            original += marked[end:match.start()]
            kind, literal = match.groups()
            ident = f"e{len(entities) + 1}"
            entities.append({"id": ident, "type": kind,
                             "original_span": [len(original), len(original) + len(literal)]})
            original += literal
            raw[ident] = literal
            value = normalize(literal)[0]
            if kind == "CURRENCY":
                value = "IRR" if value == "ریال" else "TOMAN"
            if kind == "TRANSFER_METHOD":
                value = label.removesuffix("_TRANSFER")
            values[ident] = value
            checks[ident] = {"status": "NOT_CHECKED", "validated_value": None}
            end = match.end()
        original += marked[end:]
        units = {values[e["id"]] for e in entities if e["type"] == "CURRENCY"}
        amounts = [e["id"] for e in entities if e["type"] == "AMOUNT"]
        for ident in amounts:
            unit = next(iter(units)) if len(units) == 1 else None
            decimal = values[ident]
            values[ident] = {"decimal": decimal, "unit": unit}
            if unit:
                irr = Decimal(decimal) * (10 if unit == "TOMAN" else 1)
                assert irr == irr.to_integral_value() and 0 < irr < 2**63
                checks[ident] = {"status": "VALID", "validated_value": {"amount_irr": int(irr)}}
            else:
                checks[ident]["status"] = "UNRESOLVED"
        cid = f"mvp-{index:03}"
        row = {"sample_id": f"{cid}-01", "conversation_id": cid, "turn_id": 1,
               "original_text": original, "intent_labels": [label], "intent_supervision_mask": [1] * 5,
               "entity_spans": entities, "raw_entities": raw, "normalized_entities": values,
               "validation_status": checks,
               "task_associations": [{"candidate_id": "t1-1", "intent": label,
                                      "source_span": [0, len(original)], "entity_ids": list(raw),
                                      "requested_order": 1, "depends_on": [], "referenced_task_id": None}],
               "dialogue_annotations": {"control_labels": [], "context_refs": [], "ood": "IN_DOMAIN"},
               "operation_outcome": None, "annotation_status": "DRAFT",
               "source_provenance": {"source": "niusha_custom", "release": "mvp-v0.1",
                                     "family": cid, "origin": "llm_assisted_authoring",
                                     "semantic_review": "LLM_REVIEWED", "human_review": "NOT_REVIEWED"}}
        canonicalize(row)
        yield row


def key(text):
    return " ".join(re.findall(r"[^\W_]+", normalize(text)[0]))


def partition(rows):
    parent = {r["conversation_id"]: r["conversation_id"] for r in rows}

    def find(cid):
        while parent[cid] != cid:
            cid = parent[cid]
        return cid

    pairs = []
    for (a, text), (b, other) in combinations(
            [(r["conversation_id"], key(r["original_text"])) for r in rows], 2):
        if a != b and (text == other or min(len(text), len(other)) >= 15 and
                       SequenceMatcher(None, text, other, autojunk=False).ratio() >= 0.87):
            parent[find(a)] = find(b)
            pairs.append([a, b])
    groups = defaultdict(list)
    for row in rows:
        groups[find(row["conversation_id"])].append(row)
    rng = random.Random(77)
    strata = defaultdict(list)
    for group in groups.values():
        labelset = {label for row in group for label in row["intent_labels"]}
        strata[tuple(sorted(labelset))].append(group)
    splits = {name: [] for name in ("train", "validation", "test")}
    for stratum in strata.values():
        rng.shuffle(stratum)
        hold = max(1, round(len(stratum) * .1)) if len(stratum) >= 5 else 0
        for i, group in enumerate(stratum):
            name = "validation" if i < hold else "test" if i < 2 * hold else "train"
            splits[name].extend(group)
    return splits, pairs


def write_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_rows(path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def main():
    pilot = [migrate(json.loads(line)) for line in (PILOT / "samples.jsonl").read_text(
        encoding="utf-8").splitlines()]
    extra = list(supplement())
    rows = pilot + extra
    reference = (ROOT / "docs/requirements/conversation_scenarios.md").read_text(encoding="utf-8")
    reference_keys = {key(x) for x in re.findall(r"User «([^»]+)»", reference)}
    assert not reference_keys.intersection(key(r["original_text"]) for r in rows)
    assert len({r["sample_id"] for r in rows}) == len(rows)
    splits, pairs = partition(rows)
    folder = OUT / "custom"
    folder.mkdir(parents=True, exist_ok=True)
    for name, part in splits.items():
        assert {label for row in part for label in row["intent_labels"]} == set(LABELS), name
        write_rows(folder / f"{name}.jsonl", part)
    assignments = {r["conversation_id"]: name for name, part in splits.items() for r in part}
    assert all(assignments[a] == assignments[b] for a, b in pairs)
    write_json(folder / "split_manifest.json", assignments)
    write_json(folder / "replay_fixtures.json", json.loads((PILOT / "replay_fixtures.json").read_text(encoding="utf-8")))
    write_json(folder / "report.json", {
        "reused": len(pilot), "supplement": len(extra), "turns": len(rows),
        "conversations": len(assignments), "grouped_near_duplicate_pairs": len(pairs),
        "split_turn_counts": {k: len(v) for k, v in splits.items()},
        "split_intents": {k: dict(Counter(x for r in v for x in r["intent_labels"])) for k, v in splits.items()},
        "intent_totals": dict(Counter(x for r in rows for x in r["intent_labels"])),
        "entities": dict(Counter(e["type"] for r in rows for e in r["entity_spans"])),
        "canonical_bio_tags_observed": sorted({t["bio"] for r in rows for t in r["token_labels"] if t["bio"]}),
        "supplement_review": "Codex semantic review, no human verification",
    })


if __name__ == "__main__":
    main()
