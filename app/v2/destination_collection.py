"""Phase A format checks for unverified, synthetic-only destination collection."""

import re

from .contracts import SourceType


_SYNTHETIC_TOKEN = re.compile(r"SYN-DEST-(CARD|ACCOUNT)-[A-Z0-9]{1,8}")
_SYNTHETIC_SPAN = re.compile(rf"(?<![\w-]){_SYNTHETIC_TOKEN.pattern}(?![\w-])")
_POTENTIAL_PRIVATE_NUMBER = re.compile(r"\d(?:[\s.\-/٬،\u200c–—]*\d){3,}")
_POTENTIAL_LABELED_NUMBER = re.compile(r"\d(?:[\s.\-/٬،\u200c–—]*\d){7,}")
_DESTINATION_LABEL = re.compile(
    r"(?<!\w)(?:[کك]ارت|حساب|شبا|iban|card|account)(?:\s+(?:مقصد|بانکی|number))?\s*[:：#-]?\s*(?:IR\s*)?$",
    re.I,
)


def synthetic_destination_type(value: str) -> SourceType | None:
    token = _SYNTHETIC_TOKEN.fullmatch(value)
    if token is None:
        return None
    return "card" if token[1] == "CARD" else "account"


def synthetic_destination_span(message: str, value: str) -> tuple[int, int] | None:
    matches = [match.span() for match in _SYNTHETIC_SPAN.finditer(message) if match.group() == value]
    return matches[0] if len(matches) == 1 else None


def contains_private_destination_number(text: str, *, require_label: bool = False) -> bool:
    remaining = _SYNTHETIC_SPAN.sub(" ", text)
    pattern = _POTENTIAL_LABELED_NUMBER if require_label else _POTENTIAL_PRIVATE_NUMBER
    return any(
        not require_label or _DESTINATION_LABEL.search(remaining[max(0, match.start() - 40):match.start()])
        for match in pattern.finditer(remaining)
    )
