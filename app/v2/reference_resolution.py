"""Deterministic matching over customer-scoped banking references."""

from dataclasses import dataclass
import re
from typing import Generic, Literal, TypeVar

from pydantic import Field

from .banking import transfer_source_type
from .banking_models import Account, Card, Installment, Loan, Recipient, RegisteredDestination
from .contracts import Contract, DestinationType, Identifier, ResponseOption, SourceType, Text
from .destination_collection import DESTINATION_LABELS
from .persian_text import (
    compound_possessive_suffix, eligible_reference_text, load_persian_text, persian_words, possessive_forms,
    reference_key,
)
from .state import PendingInput
from .tools import ToolResultStatus


RecordT = TypeVar("RecordT")
_TYPE_LABELS = {"account": "حساب", "card": "کارت"}
_GENERIC_SOURCES = {"حساب", "کارتم", "حسابم", "کارت", "حساب من", "کارت من", "حساب م", "کارت م"}
_COMPARISON_OPERATIONS = {
    "scoped_possessive": ["scoped_short", "possessive"],
    "scoped_informal_possessive": ["scoped_short", "informal_possessive"],
}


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


def explicit_source_type(raw: str) -> SourceType | None:
    prefix = normalized_reference(raw).partition(" ")[0]
    return generic_source_type(raw) or {"حساب": "account", "کارت": "card"}.get(prefix)


@dataclass(frozen=True)
class Reference(Generic[RecordT]):
    identifier: str
    label: str
    record: RecordT
    aliases: tuple[str, ...] = ()
    selectable: bool = True
    possessive: bool = False
    literal_aliases: tuple[str, ...] = ()
    destination_types: tuple[DestinationType, ...] = ()
    registered_destination: RegisteredDestination | None = None
    bounded_compounds: bool = False


class ReferenceResolution(Contract):
    field: Identifier
    effective_reference: Text | None
    normalized_reference: str | None
    status: Literal[
        "RESOLVED", "MISSING_REFERENCE", "GENERIC_REFERENCE", "AMBIGUOUS_REFERENCE", "NO_MATCH", "INELIGIBLE_REFERENCE",
        "UNREGISTERED_RECIPIENT", "INCOMPATIBLE_DESTINATION", "DESTINATION_DETAILS_REQUIRED", "INVALID_DESTINATION_DETAILS",
        "DESTINATION_VALIDATION_UNAVAILABLE", "DESTINATION_METHOD_CONFLICT", "DESTINATION_UNAVAILABLE",
        "AMBIGUOUS_DESTINATION",
    ]
    match_method: Literal[
        "identifier", "label_or_alias", "possessive", "scoped_short", "destination_qualifier",
        "informal_possessive", "scoped_possessive", "scoped_informal_possessive",
    ] | None = None
    comparison_operations: list[str] = Field(default_factory=list)
    entity_id: Identifier | None = None
    entity_label: Text | None = None


def _match_text(item, key, source_type, qualified_recipient):
    labels = {normalized_reference(label) for label in (item.label, *item.aliases)}
    if qualified_recipient:
        name, destination_type = recipient_name_and_qualifier(key)
        if destination_type is not None:
            return "destination_qualifier" if destination_type in item.destination_types and name in labels else None
        if item.registered_destination is not None:
            return None
        key = name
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


def recipient_name_and_qualifier(reference: str) -> tuple[str, DestinationType | None]:
    """Parse only a proposed reference; preserve its name text."""
    raw = reference.strip()
    without_preposition = re.sub(r"^به[\s\u200c]+", "", raw, count=1)
    if without_preposition != raw:
        without_preposition = re.sub(r"[\s\u200c]+(?:بزن|بفرست|انتقال بده|منتقل کن)[.!؟]?$", "", without_preposition)
    pieces = re.split(r"[\s\u200c]+", without_preposition, maxsplit=1)
    if len(pieces) == 2:
        prefix = reference_key(pieces[0])
        for kind, label in DESTINATION_LABELS.items():
            if prefix == label:
                return pieces[1], kind
    return without_preposition, None


def _composed_reference_match(item, key, source_type):
    if not item.possessive or not eligible_reference_text(key) or generic_source_type(key):
        return None
    labels = tuple(dict.fromkeys(normalized_reference(label) for label in (item.label, *item.aliases)))
    prefix = _TYPE_LABELS[source_type] + " " if source_type is not None else None
    scoped = tuple(label[len(prefix):] for label in labels if label.startswith(prefix)) if prefix else ()
    if any(key in possessive_forms(label, allow_short=True) for label in labels if " " not in label):
        return "possessive"
    if any(key in possessive_forms(label, allow_short=True) for label in scoped):
        return "scoped_possessive"
    for bases, method in ((labels, "informal_possessive"), (scoped, "scoped_informal_possessive")):
        for base in bases:
            suffix = compound_possessive_suffix(key, base)
            if suffix:
                terminal = base.rsplit(" ", 1)[-1]
                if load_persian_text().supports_informal_suffix(terminal + suffix, terminal, suffix):
                    return method
    return None


def source_candidates(
    bank, request, source_type: SourceType | None, *, balance_lookup: bool = False, linked_cards: bool = False,
) -> list[Reference[Account | Card]]:
    candidates: list[Reference[Account | Card]] = []
    accounts = bank.get_customer_accounts(request)
    if source_type in (None, "account"):
        candidates.extend(Reference(item.account_id, item.alias, item,
                                    item.reference_aliases + (item.balance_reference_aliases if balance_lookup else ()),
                                    selectable=item.status == "ACTIVE", possessive=True)
                          for item in accounts)
    if source_type in (None, "card"):
        account_by_id = {item.account_id: item for item in accounts}
        for item in bank.get_customer_cards(request):
            account = account_by_id.get(item.account_id)
            aliases = item.reference_aliases
            if account is not None:
                # Translate only the registered resource qualifier, keeping the linked identity's label.
                prefix = _TYPE_LABELS["account"] + " "
                aliases += tuple(
                    _TYPE_LABELS["card"] + " " + key.removeprefix(prefix)
                    for label in (account.alias, *account.reference_aliases)
                    if (key := normalized_reference(label)) and key != _TYPE_LABELS["account"]
                )
            candidates.append(Reference(
                item.card_id, item.alias, item, tuple(dict.fromkeys(aliases)),
                selectable=item.status == "ACTIVE" and (
                    not (balance_lookup or linked_cards) or (account is not None and account.status == "ACTIVE")
                ),
                possessive=True, literal_aliases=(item.masked_reference,),
            ))
    return candidates


def transfer_source_candidates(bank, request, method):
    return source_candidates(bank, request, transfer_source_type(method), linked_cards=True)


def reference_options(choices, *, group_funding=False):
    eligible = {item.identifier: item for item in choices if item.selectable}
    if group_funding:
        grouped = {}
        for item in eligible.values():
            account_id = item.record.account_id
            if account_id not in grouped or isinstance(item.record, Account):
                grouped[account_id] = item
        eligible = {item.identifier: item for item in grouped.values()}
    return [
        ResponseOption(label=f"{item.label} ({item.identifier})"
                       if sum(other.label == item.label for other in eligible.values()) > 1 else item.label,
                       value=item.identifier)
        for item in eligible.values()
    ]


def recipient_candidates(bank, request) -> list[Reference[Recipient]]:
    candidates = []
    for item in bank.get_customer_recipients(request):
        words = normalized_reference(item.name).split()
        # Match complete name tokens, including contiguous parts of multi-part names.
        aliases = tuple(dict.fromkeys(" ".join(words[start:end]) for start in range(len(words))
                                     for end in range(start + 1, len(words) + 1)
                                     if end - start < len(words)))
        candidates.append(Reference(item.recipient_id, item.name, item, aliases=aliases, selectable=item.active))
        for destination in item.destinations():
            kind = destination.destination_type
            if kind is not None:
                candidates.append(Reference(
                    destination.reference_id, " ".join(filter(None, (
                        DESTINATION_LABELS[kind], item.name, destination.masked_reference,
                    ))), item, aliases=(item.name, *aliases),
                    selectable=item.active and destination.active, destination_types=(kind,),
                    registered_destination=destination,
                ))
    return candidates


def loan_candidates(bank, request) -> list[Reference[Loan]]:
    return loan_references(bank.get_customer_loans(request))


def loan_references(loans, *, read_only=False) -> list[Reference[Loan]]:
    return [Reference(item.loan_id, item.alias, item, item.reference_aliases,
                      selectable=read_only or item.status == "ACTIVE", possessive=True, bounded_compounds=True)
            for item in loans]


def installment_label(item: Installment) -> str:
    return f"{item.due_date.isoformat()} · {item.amount_rial:,} ریال"


def installment_candidates(bank, request, loan_id) -> list[Reference[Installment]]:
    return [Reference(item.installment_id, installment_label(item), item,
                      (item.due_date.isoformat(), *item.reference_aliases), item.status == "UNPAID",
                      possessive=True, bounded_compounds=True)
            for item in bank.get_loan_installments(request, loan_id)]


def inquiry_installment_references(loans, installments) -> list[Reference[Installment]]:
    labels = {item.loan_id: item.alias for item in loans}
    return [Reference(item.installment_id, f"{labels[item.loan_id]} · {installment_label(item)}", item,
                      (item.due_date.isoformat(), *(item.reference_aliases if len(labels) == 1 else ())),
                      possessive=True, bounded_compounds=True) for item in installments if item.loan_id in labels]


def scoped_installment_candidates(bank, request, loan_reference, *, read_only):
    if read_only:
        loans, installments = bank.get_customer_loan_records(request)
        if loan_reference is None:
            return inquiry_installment_references(loans, installments)
        matches = matching_references(loan_reference, loan_references(loans, read_only=True))
        if len(matches) == 1:
            return inquiry_installment_references((next(iter(matches.values()))[0].record,), installments)
    elif loan_reference is not None:
        matches = matching_references(loan_reference, loan_candidates(bank, request))
        if len(matches) == 1 and next(iter(matches.values()))[0].selectable:
            return installment_candidates(bank, request, next(iter(matches)))
    return None


def matching_references(raw, candidates, *, source_type=None, qualified_recipient=False, compose_balance=False):
    matches = {item.identifier: (item, "identifier") for item in candidates if raw.strip() == item.identifier}
    if matches:
        return matches
    key = normalized_reference(raw)
    if qualified_recipient:
        name, kind = recipient_name_and_qualifier(key)
        if kind is not None:
            owners = {item.identifier: (item, "label_or_alias") for item in candidates
                      if item.registered_destination is None
                      and _match_text(item, name, None, False) == "label_or_alias"}
            if len(owners) > 1:
                return owners
    if compose_balance and source_type is not None:
        qualifier = key.partition(" ")[0]
        if qualifier in _TYPE_LABELS.values() and qualifier != _TYPE_LABELS[source_type]:
            return {}
    for item in candidates:
        method = _match_text(item, key, source_type, qualified_recipient)
        if method is None and (compose_balance or item.bounded_compounds):
            method = _composed_reference_match(item, key, source_type)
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
    generic_source: bool = False, compose_balance: bool = False, selectable_only: bool = False,
    group_funding: bool = False,
) -> RecordT:
    matches = {}
    key = None
    reason = "MISSING_REFERENCE"
    if raw is not None:
        key = normalized_reference(raw)
        matches = matching_references(raw, candidates, source_type=source_type, qualified_recipient=qualified_recipient,
                                      compose_balance=compose_balance)
        if generic_source:
            matches = {identifier: match for identifier, match in matches.items() if match[1] == "identifier"}
        if len(matches) == 1:
            item, method = next(iter(matches.values()))
            if selectable_only and not item.selectable:
                reason = "INELIGIBLE_REFERENCE"
            else:
                if diagnostics is not None:
                    operations = _COMPARISON_OPERATIONS.get(method, [])
                    if item.bounded_compounds and method in {"possessive", "informal_possessive"}:
                        operations = ["possessive"]
                        if method == "informal_possessive":
                            operations.append("attached_colloquial_marker")
                    diagnostics.append(ReferenceResolution(field=field, effective_reference=raw, normalized_reference=key,
                                                           status="RESOLVED", match_method=method,
                                                           comparison_operations=operations,
                                                           entity_id=item.identifier, entity_label=item.label))
                return item.record
            matches = {}
        else:
            reason = "AMBIGUOUS_REFERENCE" if matches else "NO_MATCH"
    if generic_source:
        reason = "GENERIC_REFERENCE"
    choices = [item for item, _ in matches.values()] if matches else list(
        {item.identifier: item for item in candidates}.values()
    )
    if diagnostics is not None:
        diagnostics.append(ReferenceResolution(field=field, effective_reference=raw, normalized_reference=key, status=reason))
    options = reference_options(choices, group_funding=group_funding)
    raise NeedInput(
        PendingInput(field=field, reason=reason, options=options),
        ToolResultStatus.NEEDS_INPUT if raw is None else ToolResultStatus.NEEDS_CLARIFICATION,
    )
