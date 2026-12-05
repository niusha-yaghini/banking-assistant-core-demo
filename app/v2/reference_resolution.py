"""Deterministic matching over customer-scoped banking references."""

from dataclasses import dataclass
from typing import Generic, Literal, TypeVar
from .banking_models import Account, Card
from .contracts import Contract, Identifier, ResponseOption, SourceType, Text
from .persian_text import persian_words, possessive_forms, reference_key
from .state import PendingInput
from .tools import ToolResultStatus


RecordT = TypeVar("RecordT")
_TYPE_LABELS = {"account": "حساب", "card": "کارت"}
_GENERIC_SOURCES = {"حساب", "کارتم", "حسابم", "کارت", "حساب من", "کارت من", "حساب م", "کارت م"}


def generic_source_type(raw: str | None) -> SourceType | None:
    if raw is None:
        return None
    key = normalized_reference(raw)
    for source_type, label in (("account", "حساب"), ("card", "کارت")):
        if key in {label, label + " من", label + " م", label + "م", label + "مه", label + "مو"}:
            return source_type
    return None


def normalized_reference(text: str) -> str:
    return reference_key(text)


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
    status: Literal[
        "RESOLVED", "MISSING_REFERENCE", "GENERIC_REFERENCE", "AMBIGUOUS_REFERENCE", "NO_MATCH", "INELIGIBLE_REFERENCE",
    ]
    match_method: Literal["identifier", "label_or_alias", "possessive", "scoped_short", "destination_qualifier"] | None = None
    entity_id: Identifier | None = None
    entity_label: Text | None = None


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
    if item.possessive and any(key in possessive_forms(label) for label in labels):
        return "possessive"
    if (source_type is not None and persian_words(key) and key not in _GENERIC_SOURCES
            and key.split()[0] not in _TYPE_LABELS.values()):
        prefix = _TYPE_LABELS[source_type] + " "
        if prefix + key in labels:
            return "scoped_short"
    return None


def source_candidates(
    bank, request, source_type: SourceType | None, *, check_linked_accounts: bool = False,
) -> list[Reference[Account | Card]]:
    candidates: list[Reference[Account | Card]] = []
    accounts = bank.get_customer_accounts(request) if source_type != "card" or check_linked_accounts else ()
    if source_type in (None, "account"):
        candidates.extend(Reference(item.account_id, item.alias, item, item.reference_aliases,
                                    selectable=item.status == "ACTIVE", possessive=True)
                          for item in accounts)
    if source_type in (None, "card"):
        active_accounts = {item.account_id for item in accounts if item.status == "ACTIVE"}
        candidates.extend(Reference(item.card_id, item.alias, item, item.reference_aliases,
                                    selectable=item.status == "ACTIVE" and (
                                        not check_linked_accounts or item.account_id in active_accounts
                                    ), possessive=True,
                                    literal_aliases=(item.masked_reference,))
                          for item in bank.get_customer_cards(request))
    return candidates


def matching_references(raw, candidates, *, source_type=None, qualified_recipient=False):
    matches = {item.identifier: (item, "identifier") for item in candidates if raw.strip() == item.identifier}
    if matches:
        return matches
    key = normalized_reference(raw)
    for item in candidates:
        method = _match_text(item, key, source_type, qualified_recipient)
        if method is not None:
            matches.setdefault(item.identifier, (item, method))
    return matches


class NeedInput(Exception):
    def __init__(self, pending: PendingInput, status: ToolResultStatus) -> None:
        super().__init__(pending.reason)
        self.pending = pending
        self.status = status


def require_reference(
    field: str, raw: str | None, candidates: list[Reference[RecordT]],
    *, diagnostics: list[ReferenceResolution] | None = None,
    source_type: SourceType | None = None, qualified_recipient: bool = False,
    generic_source: bool = False,
) -> RecordT:
    matches = {}
    key = None
    if raw is not None:
        key = normalized_reference(raw)
        matches = matching_references(raw, candidates, source_type=source_type, qualified_recipient=qualified_recipient)
        if generic_source:
            matches = {identifier: match for identifier, match in matches.items() if match[1] == "identifier"}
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
    if raw is None:
        reason = "MISSING_REFERENCE"
    elif generic_source:
        reason = "GENERIC_REFERENCE"
    else:
        reason = "AMBIGUOUS_REFERENCE" if matches else "NO_MATCH"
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
