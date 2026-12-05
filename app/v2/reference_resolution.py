"""Deterministic matching over customer-scoped banking references."""

from dataclasses import dataclass
from typing import Generic, Literal, TypeVar
from unicodedata import normalize

from .contracts import Contract, Identifier, ResponseOption, SourceType, Text
from .state import PendingInput
from .tools import ToolResultStatus


RecordT = TypeVar("RecordT")
_TRANSLITERATION = str.maketrans("يك۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩\u200c", "یک01234567890123456789 ")
_TYPE_LABELS = {"account": "حساب", "card": "کارت"}
_GENERIC_SOURCES = {"حساب", "کارتم", "حسابم", "کارت", "حساب من", "کارت من", "حساب م", "کارت م"}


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
    destination_types: tuple[SourceType, ...] = ()


class ReferenceResolution(Contract):
    field: Identifier
    effective_reference: Text | None
    normalized_reference: str | None
    status: Literal["RESOLVED", "MISSING_REFERENCE", "AMBIGUOUS_REFERENCE", "NO_MATCH"]
    match_method: Literal["identifier", "label_or_alias", "possessive", "scoped_short", "destination_qualifier"] | None = None
    entity_id: Identifier | None = None
    entity_label: Text | None = None


def _persian_words(value: str) -> bool:
    return bool(value) and all(character == " " or (character.isalpha() and "آ" <= character <= "ی")
                               for character in value)


def _possessive_forms(label: str) -> set[str]:
    if " " not in label or not _persian_words(label):
        return set()
    forms = {label + " من", label + "م", label + " م"}
    if label[-1] in "ایوه":
        forms.update({label + "ام", label + " ام"})
    return forms


def _match_text(item, key, source_type, qualified_recipient):
    labels = {normalized_reference(label) for label in (item.label, *item.aliases)}
    if qualified_recipient:
        prefix, _, remainder = key.partition(" ")
        for destination_type, label in _TYPE_LABELS.items():
            if prefix == label and remainder:
                if destination_type in item.destination_types and remainder in labels:
                    return "destination_qualifier"
                return None
    if key in labels or any(key == normalized_reference(alias) for alias in item.literal_aliases):
        return "label_or_alias"
    if item.possessive and any(key in _possessive_forms(label) for label in labels):
        return "possessive"
    if (source_type is not None and _persian_words(key) and key not in _GENERIC_SOURCES
            and key.split()[0] not in _TYPE_LABELS.values()):
        prefix = _TYPE_LABELS[source_type] + " "
        if prefix + key in labels:
            return "scoped_short"
    return None


class NeedInput(Exception):
    def __init__(self, pending: PendingInput, status: ToolResultStatus) -> None:
        super().__init__(pending.reason)
        self.pending = pending
        self.status = status


def require_reference(
    field: str, raw: str | None, candidates: list[Reference[RecordT]],
    *, diagnostics: list[ReferenceResolution] | None = None,
    source_type: SourceType | None = None, qualified_recipient: bool = False,
) -> RecordT:
    matches = {}
    key = None
    if raw is not None:
        key = normalized_reference(raw)
        matches = {item.identifier: (item, "identifier") for item in candidates if raw.strip() == item.identifier}
        if not matches:
            for item in candidates:
                method = _match_text(item, key, source_type, qualified_recipient)
                if method is not None:
                    matches.setdefault(item.identifier, (item, method))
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
