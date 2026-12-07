"""Sensitive-text screening used at the Playground response boundary."""

import re

SENSITIVE = re.compile(
    r"\d(?:[ \t-]*\d){9,}|\b(?:IR[ \t]*(?:\d[ \t-]*){8,}|"
    r"(?:password|api[_ -]?key|token|authorization)\s*[:=]|sk-[a-z0-9_-]{8,})",
    re.IGNORECASE,
)


def has_sensitive_text(value: object) -> bool:
    if isinstance(value, dict):
        return any(has_sensitive_text(item) for item in value.values())
    if isinstance(value, list):
        return any(has_sensitive_text(item) for item in value)
    return isinstance(value, str) and bool(SENSITIVE.search(value))
