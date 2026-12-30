"""Rank catalog metadata only. No dispatch, classification or external service."""
from collections import Counter
from math import log

from app.v3.domain.queries.catalog import CATALOG


def terms(text):
    text = text.casefold().translate(str.maketrans("يك", "یک"))
    return {word for word in "".join(c if c.isalnum() else " " for c in text).split() if len(word) > 1}


def field_labels(name):
    """Index the actual localized schema even for generic data workflows."""
    if name not in ('query_and_present', 'aggregate_and_present', 'count_and_present'):
        return ''
    labels = (field.label for entity in CATALOG.values() for field in entity.fields.values()
              if field.displayable and (name != 'aggregate_and_present' or field.kind in ('money', 'integer')))
    return '، '.join(dict.fromkeys(labels))


def shortlist(catalog, titles, request, count):
    query = terms(request)
    documents = {name: terms(f"{name} {titles.get(name, '')} {cap.description} {field_labels(name)}")
                 for name, cap in catalog.items()}
    frequency = Counter(term for doc in documents.values() for term in doc)
    def score(name):
        overlap = query.intersection(documents[name])
        return int(terms(titles.get(name, '')) == query) + sum(log(1 + len(documents) / frequency[t]) for t in sorted(overlap))
    # No match still leaves explicit discovery available. Registry order breaks ties.
    hits = [name for name, doc in documents.items() if query.intersection(doc)]
    return sorted(hits, key=score, reverse=True)[:count]


def compact_tool(tool):
    """Project schema hints, never modify the executable contract or required fields."""
    def compact(node):
        if isinstance(node, list):
            return [compact(value) for value in node]
        if not isinstance(node, dict):
            return node
        result = {}
        for key, value in node.items():
            if key in ("properties", "$defs"):
                result[key] = {k: compact(v) for k, v in value.items()}
            elif key in ("type", "enum", "const", "items", "required", "anyOf", "oneOf", "allOf", "$ref"):
                result[key] = compact(value)
        if "enum" in result or "const" in result:
            result.pop("type", None)
        if "anyOf" in result:
            choices = [v for v in result["anyOf"] if v != {"type": "null"}]
            if len(choices) == 1:
                return choices[0]
        return result

    fn = tool["function"]
    description = fn["description"]
    if len(description) > 140 and not fn["name"].startswith("continue_"):
        description = description.partition(". ")[0][:140]
    return {"type": "function", "function": {**fn, "description": description,
                                              "parameters": compact(fn["parameters"])}}
