"""Bounded, request-scoped references projected from committed State, never from text intent rules."""

from contextvars import ContextVar
from dataclasses import dataclass

from .banking import BankingError, transfer_source_type
from .banking_models import Card
from .destination_collection import contains_private_destination_number
from .reference_resolution import (
    loan_references, matching_references, recipient_candidates, scoped_installment_candidates, source_candidates,
)
from .state import FieldEvidence, TaskStatus
from .tools import LoanInquiryInput
from .transfer_method_evidence import METHOD_REAFFIRMATION_REQUIRED


HISTORY_LIMIT = 32
REFERENCE_LIMIT = 12
active_references = ContextVar("active_recent_references", default=None)


@dataclass(frozen=True)
class RecentReference:
    kind: str
    value: str
    label: str
    role: str
    tool: str
    turn: str
    group: str
    task_status: str
    value_status: str
    parent: str | None = None
    linked_resource: str | None = None

    def model_view(self, index):
        item = {"type": self.kind, "value": self.model_value(index), "label": self.label,
                "role": self.role, "tool": self.tool, "group": self.group,
                "task_status": self.task_status, "value_status": self.value_status}
        if self.parent:
            item["loan"] = self.parent
        if self.linked_resource:
            item["linked_resource"] = self.linked_resource
        return item

    def model_value(self, index):
        # Do not expose private destination identifiers as reusable model-facing IDs.
        return f"ref_{index + 1}" if self.kind in {"beneficiary", "destination"} else self.value


@dataclass(frozen=True)
class ResourceOrigin:
    kind: str
    identifier: str
    request_id: str
    call_id: str | None = None


_FIELDS = {
    "source": {"account", "card"}, "source_reference": {"account", "card"},
    "recipient": {"beneficiary", "destination"}, "loan_reference": {"loan"},
    "installment_reference": {"installment"}, "amount": {"amount"}, "transfer_method": {"method"},
}


def _scoped_task(task, scope):
    return (task.session_id, task.customer_id) == (scope.session_id, scope.customer_id)


def _unique(raw, candidates, **options):
    if raw is None:
        return None
    matches = matching_references(raw, candidates, **options)
    if len(matches) != 1:
        return None
    candidate = next(iter(matches.values()))[0]
    return candidate if candidate.selectable else None


def recent_references(state, bank, scope):
    """Derive a bounded reference view of completed/cancelled tasks from State.

    This is not a second memory store. Bank reads are scoped, lazily cached for this
    projection, and used only to establish current canonical identity/labels.
    No terminal task ID, old prepared operation, authorization, or execution key is exposed.
    """
    if (state.session_id, state.customer_id) != (scope.session_id, scope.customer_id):
        return ()
    cache = {}

    def candidates(kind, parent=None):
        key = (kind, parent)
        if key not in cache:
            try:
                if kind in {"account", "card", "funding"}:
                    if ("funding", None) not in cache:
                        cache[("funding", None)] = source_candidates(bank, scope, None, linked_cards=True)
                    cache[key] = [item for item in cache[("funding", None)] if kind == "funding" or (
                        isinstance(item.record, Card) == (kind == "card")
                    )]
                elif kind == "recipient":
                    cache[key] = recipient_candidates(bank, scope)
                elif kind == "loan":
                    cache[key] = loan_references(bank.get_customer_loans(scope), read_only=True)
                else:
                    cache[key] = scoped_installment_candidates(bank, scope, parent, read_only=True) or []
            except BankingError:
                cache[key] = []
        return cache[key]

    found = []
    groups = {}
    for task in reversed(state.tasks[-HISTORY_LIMIT:]):
        if (task.status not in {TaskStatus.COMPLETED, TaskStatus.CANCELLED}
                or not _scoped_task(task, scope) or not task.state_changes):
            continue
        data = task.data
        latest = task.latest_field_changes()
        terminal_turn = task.state_changes[-1].request_id
        group = groups.setdefault(terminal_turn, f"history_{len(groups) + 1}")
        items = []

        def accepted(field):
            change = latest.get(field)
            if (change is None or change.value is None or change.value != getattr(data, field, None)
                    or change.status not in {"VALIDATED", "UNRESOLVED"}):
                return None
            if change.status != "VALIDATED" and (change.evidence is None or change.evidence.value != change.value):
                return None
            return change

        def add(kind, value, label, role, field, parent=None, *, validated=False, linked_resource=None):
            if not value:
                return
            change = accepted(field)
            if not validated and change is None:
                return
            # Labels come from scoped resources or accepted raw amount/method values.
            if not label or contains_private_destination_number(label):
                label = value if kind not in {"beneficiary", "destination"} else "گیرندهٔ ثبت‌شده"
            if contains_private_destination_number(label):
                return
            status = "VALIDATED" if validated else change.status
            items.append(RecentReference(kind, value, label, role, task.tool, terminal_turn,
                                         group, str(task.status), status, parent, linked_resource))

        def funding(raw, field, kind="funding", *, validated=False):
            if not raw or (not validated and accepted(field) is None):
                return
            target = _unique(raw, candidates(kind), source_type=None if kind == "funding" else kind)
            if target is not None:
                actual_kind = "card" if isinstance(target.record, Card) else "account"
                counterparts = [item.identifier for item in candidates("account" if actual_kind == "card" else "card")
                                if item.selectable and item.record.account_id == target.record.account_id]
                linked = counterparts[0] if len(counterparts) == 1 else None
                add(actual_kind, target.identifier, target.label, "source", field, validated=validated,
                    linked_resource=linked)

        if task.tool in {"balance", "transaction_inquiry", "banking_details"}:
            if task.status == TaskStatus.COMPLETED:
                card = data.resolved_card_id is not None
                funding(data.resolved_card_id if card else data.resolved_account_id,
                        "source_reference", "card" if card else "account", validated=True)
        elif task.tool in {"loan_inquiry", "installment_payment"}:
            loan_raw = data.resolved_loan_id or (data.loan_reference if accepted("loan_reference") else None)
            loan = _unique(loan_raw, candidates("loan"))
            if loan is not None:
                add("loan", loan.identifier, loan.label, "loan", "loan_reference",
                    validated=data.resolved_loan_id == loan.identifier)
                installment_raw = data.resolved_installment_id or (
                    data.installment_reference if accepted("installment_reference") else None
                )
                installment = _unique(installment_raw, candidates("installment", loan.identifier))
                if installment is not None:
                    add("installment", installment.identifier, installment.label, "installment",
                        "installment_reference", loan.identifier,
                        validated=data.resolved_installment_id == installment.identifier)
            if task.tool == "installment_payment":
                # Preserve the selected card/account, not just its linked account balance.
                funding(data.source_reference, "source_reference")
        elif task.tool == "money_transfer":
            add("amount", data.amount, data.amount, "amount", "amount")
            method = accepted("transfer_method")
            if method is not None and method.status == "VALIDATED":
                add("method", data.transfer_method, data.transfer_method, "transfer_method", "transfer_method")
            if data.destination_collection is None and (accepted("recipient") or data.resolved_destination_reference_id):
                raw = data.resolved_destination_reference_id or data.recipient
                target = _unique(raw, candidates("recipient"), qualified_recipient=True)
                if target is not None:
                    kind = "destination" if target.registered_destination is not None else "beneficiary"
                    add(kind, target.identifier, target.label, "recipient", "recipient",
                        validated=data.resolved_destination_reference_id == target.identifier)
            identity = data.funding_identity
            source_evidence = task.evidence.get("source")
            if source_evidence is not None and source_evidence.value == data.source:
                if identity is not None and identity.reference == data.source:
                    funding(identity.resource_id, "source", identity.resource_type)
                else:
                    funding(data.source, "source", transfer_source_type(data.transfer_method) if data.transfer_method else "funding")
        # Keep each historical operation together where possible; do not silently mix groups.
        if len(found) + len(items) > REFERENCE_LIMIT:
            break
        found.extend(items)
        if len(found) == REFERENCE_LIMIT:
            break
    return tuple(found)


def _read_only(args, task):
    return isinstance(args, LoanInquiryInput) or getattr(args, "tool", None) == "loan_inquiry" or (
        task is not None and task.tool == "loan_inquiry"
    )


def _target_candidates(bank, scope, args, task, field, item):
    """Resolve identity in the requested operation's current, compatible scope."""
    if item.kind in {"account", "card"}:
        expected = getattr(args, "source_type", None)
        if expected is None and task is not None:
            expected = getattr(task.active_data(), "source_type", None)
        if expected not in (None, item.kind):
            return None, "context_reference_type_conflict"
        if field == "source":
            method = getattr(args, "transfer_method", None) or (
                getattr(task.active_data(), "transfer_method", None) if task is not None else None
            )
            if method and transfer_source_type(method) != item.kind:
                return None, "context_reference_type_conflict"
        return source_candidates(bank, scope, item.kind, linked_cards=True), None
    if item.kind in {"beneficiary", "destination"}:
        return recipient_candidates(bank, scope), None
    if item.kind == "loan":
        return loan_references(bank.get_customer_loans(scope), read_only=_read_only(args, task)), None
    if item.kind == "installment":
        parent = getattr(args, "loan_reference", None) or (
            getattr(task.active_data(), "loan_reference", None) if task is not None else None
        )
        read_only = _read_only(args, task)
        if parent is None and not read_only:
            return None, "context_loan_scope_required"
        scoped = scoped_installment_candidates(bank, scope, parent, read_only=read_only)
        if scoped is None:
            return None, "context_loan_scope_required"
        return [candidate for candidate in scoped if candidate.record.loan_id == item.parent], None
    return None, None


def ground_related_source(bank, request, args, task, field, value, origins, *, verified_target=None, exact_id=False):
    """Prove the selected identity is the origin or its unique permitted counterpart."""
    if field not in {"source", "source_reference"} or value is None or not origins:
        return None
    kind = getattr(args, "source_type", None) or getattr(getattr(task, "data", None), "source_type", None)
    if field == "source":
        method = getattr(args, "transfer_method", None) or getattr(getattr(task, "data", None), "transfer_method", None)
        kind = transfer_source_type(method) if method is not None else kind
    if kind not in {None, "account", "card"}:
        return None
    try:
        resources = source_candidates(bank, request.context, None, linked_cards=True)
        candidates = [item for item in resources if kind is None or
                      isinstance(item.record, Card) == (kind == "card")]
        target = _unique(value, candidates, source_type=kind, compose_balance=True)
    except BankingError:
        return None
    if (target is None or (verified_target is not None and target.identifier != verified_target)
            or (exact_id and target.identifier != value)):
        return None
    source_by_id = {item.identifier: item for item in resources if item.selectable}
    target_is_card = isinstance(target.record, Card)
    linked_cards = [item.identifier for item in resources if item.selectable and isinstance(item.record, Card)
                    and item.record.account_id == target.record.account_id]
    matches = {}
    for origin in origins:
        source = source_by_id.get(origin.identifier)
        if source is None or isinstance(source.record, Card) != (origin.kind == "card"):
            continue
        if source.identifier == target.identifier:
            relation = "same_resource"
        elif isinstance(source.record, Card) == target_is_card or source.record.account_id != target.record.account_id:
            continue
        elif target_is_card:
            if linked_cards != [target.identifier]:
                continue
            relation = "linked_card"
        else:
            relation = "linked_account"
        matches.setdefault(origin.identifier, (origin, relation))
    if len(matches) != 1:
        return None
    origin, relation = next(iter(matches.values()))
    return FieldEvidence(
        value=value, original=request.message, request_id=request.context.request_id, source="relationship",
        origin_turn=origin.request_id, origin_call_id=origin.call_id, origin_reference=origin.identifier,
        relationship=relation,
    )


def ground_contextual_argument(request, args, task, field, proposed):
    """Validate the model's explicit value selection, not the wording of its user request.

    Equal value selections have the same executable identity; choose the newest matching
    provenance. Never infer a field, select a different value, or revive a terminal task.
    """
    current = active_references.get()
    if current is None or current[0] != request.context:
        return None, None, None
    _, references, bank = current
    matches = [(index, item) for index, item in enumerate(references)
               if proposed in {item.model_value(index), item.value}]
    if not matches:
        origins = [ResourceOrigin(item.kind, item.value, item.turn) for item in references
                   if item.kind in {"account", "card"} and item.value_status == "VALIDATED"]
        related = None
        if getattr(args, "condition", None) is None and (task is None or task.condition is None):
            related = ground_related_source(bank, request, args, task, field, proposed, origins, exact_id=True)
        if related is not None:
            return related, None, "matched"
        if isinstance(proposed, str) and proposed.startswith("ref_") and proposed[4:].isdigit():
            return None, None, "context_reference_unavailable"
        return None, None, None
    compatible = [item for _, item in matches if item.kind in _FIELDS.get(field, ())]
    if not compatible:
        return None, None, "context_reference_role_conflict"
    if field == "transfer_method" and task and any(
        item.reason == METHOD_REAFFIRMATION_REQUIRED for item in task.pending_inputs
    ):
        return None, None, "context_method_reaffirmation_required"
    item = compatible[0]
    if item.kind not in {"amount", "method"}:
        try:
            candidates, reason = _target_candidates(bank, request.context, args, task, field, item)
        except BankingError:
            return None, None, "context_reference_unavailable"
        if reason:
            return None, None, reason
        target = next((candidate for candidate in candidates or ()
                       if candidate.identifier == item.value and candidate.selectable), None)
        if target is None:
            return None, None, "context_reference_ineligible"
    return FieldEvidence(value=item.value, original=request.message, request_id=request.context.request_id,
                         source="context", origin_turn=item.turn), None, "matched"
