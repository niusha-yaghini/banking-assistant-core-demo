"""Deterministic matching over customer-scoped banking references."""

from dataclasses import dataclass
from typing import Generic, Literal, TypeVar
from unicodedata import normalize

from .contracts import Contract, Identifier, ResponseOption, Text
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
    possessive: bool = False
    literal_aliases: tuple[str, ...] = ()


class ReferenceResolution(Contract):
    field: Identifier
    effective_reference: Text | None
    normalized_reference: str | None
    status: Literal["RESOLVED", "MISSING_REFERENCE", "AMBIGUOUS_REFERENCE", "NO_MATCH"]
    match_method: Literal["identifier", "label_or_alias", "possessive"] | None = None
    entity_id: Identifier | None = None
    entity_label: Text | None = None


def _possessive_forms(label: str) -> set[str]:
    words = label.split()
    if len(words) < 2 or any(
        not (character.isalpha() and "آ" <= character <= "ی")
        for word in words for character in word
    ):
        return set()
    forms = {label + " من", label + "م", label + " م"}
    if label[-1] in "ایوه":
        forms.update({label + "ام", label + " ام"})
    return forms


class NeedInput(Exception):
    def __init__(self, pending: PendingInput, status: ToolResultStatus) -> None:
        super().__init__(pending.reason)
        self.pending = pending
        self.status = status


def require_reference(
    field: str, raw: str | None, candidates: list[Reference[RecordT]],
    *, diagnostics: list[ReferenceResolution] | None = None,
) -> RecordT:
    matches = {}
    key = None
    if raw is not None:
        key = normalized_reference(raw)
        matches = {item.identifier: (item, "identifier") for item in candidates if raw.strip() == item.identifier}
        if not matches:
            for item in candidates:
                labels = {normalized_reference(label) for label in (item.label, *item.aliases)}
                if key in labels or any(key == normalized_reference(alias) for alias in item.literal_aliases):
                    matches[item.identifier] = (item, "label_or_alias")
                elif item.possessive and item.identifier not in matches and any(
                    key in _possessive_forms(label) for label in labels
                ):
                    matches[item.identifier] = (item, "possessive")
        if len(matches) == 1:
            item, method = next(iter(matches.values()))
            if diagnostics is not None:
                diagnostics.append(ReferenceResolution(field=field, effective_reference=raw, normalized_reference=key,
                                                       status="RESOLVED", match_method=method,
                                                       entity_id=item.identifier, entity_label=item.label))
            return item.record
    choices = [item for item, _ in matches.values()] if matches else list(
        {item.identifier: item for item in candidates}.values()
    )
    reason = "MISSING_REFERENCE" if raw is None else "AMBIGUOUS_REFERENCE" if matches else "NO_MATCH"
    if diagnostics is not None:
        diagnostics.append(ReferenceResolution(field=field, effective_reference=raw, normalized_reference=key, status=reason))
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
