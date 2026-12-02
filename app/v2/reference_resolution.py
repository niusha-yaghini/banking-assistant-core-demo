"""Exact matching over customer-scoped records and normalized display references."""

from dataclasses import dataclass
from typing import Generic, TypeVar
from unicodedata import normalize

from .contracts import ResponseOption
from .state import PendingInput
from .tools import ToolResultStatus


RecordT = TypeVar("RecordT")
_TRANSLITERATION = str.maketrans("يك۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩\u200c", "یک01234567890123456789 ")


def normalized_reference(text: str) -> str:
    return " ".join(normalize("NFKC", text).translate(_TRANSLITERATION).casefold().split())


@dataclass(frozen=True)
class Reference(Generic[RecordT]):
    identifier: str
    label: str
    record: RecordT
    aliases: tuple[str, ...] = ()
    selectable: bool = True


class NeedInput(Exception):
    def __init__(self, pending: PendingInput, status: ToolResultStatus) -> None:
        super().__init__(pending.reason)
        self.pending = pending
        self.status = status


def require_reference(field: str, raw: str | None, candidates: list[Reference[RecordT]]) -> RecordT:
    matches = []
    if raw is not None:
        key = normalized_reference(raw)
        matches = [item for item in candidates if raw.strip() == item.identifier]
        if not matches:
            matches = [item for item in candidates if any(
                key == normalized_reference(label) for label in (item.label, *item.aliases)
            )]
        if len(matches) == 1:
            return matches[0].record
    choices = matches or candidates
    reason = "MISSING_REFERENCE" if raw is None else "AMBIGUOUS_REFERENCE" if matches else "NO_MATCH"
    options = [
        ResponseOption(label=f"{item.label} ({item.identifier})"
                       if sum(other.label == item.label for other in choices) > 1 else item.label,
                       value=item.identifier)
        for item in choices if item.selectable
    ]
    raise NeedInput(
        PendingInput(field=field, reason=reason, options=options),
        ToolResultStatus.NEEDS_INPUT if raw is None else ToolResultStatus.NEEDS_CLARIFICATION,
    )
