"""Bounded, request-scoped references projected from committed conversation facts."""

import json
from contextvars import ContextVar
from dataclasses import dataclass

from .banking import BankingError, transfer_source_type
from .banking_models import Card
from .destination_collection import contains_private_destination_number
from .reference_resolution import (
    loan_references, matching_references, recipient_candidates, scoped_installment_candidates, source_candidates,
)
from .state import FieldEvidence
from .tools import LoanInquiryInput
from .transfer_method_evidence import METHOD_REAFFIRMATION_REQUIRED


HISTORY_LIMIT = 32
REFERENCE_LIMIT = 12
REFERENCE_CHAR_BUDGET = 3200
FIRST_OBSERVATION_LIMIT = 4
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
    origin_turn: str | None = None
    origin_revision: int | None = None
    observed_revision: int | None = None

    def model_view(self, index):
        item = {"type": self.kind, "value": self.model_value(index), "label": self.label,
                "role": self.role, "tool": self.tool, "group": self.group,
                "task_status": self.task_status, "value_status": self.value_status}
        if self.parent and self.value_status != "UNAVAILABLE":
            item["loan"] = self.parent
        if self.linked_resource:
            item["linked_resource"] = self.linked_resource
        return item

    def model_value(self, index):
        # Do not expose private destination identifiers as reusable model-facing IDs.
        return (f"ref_{index + 1}" if self.kind in {"beneficiary", "destination"}
                or self.value_status == "UNAVAILABLE" else self.value)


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


def _unique(raw, candidates, **options):
    if raw is None:
        return None
    matches = matching_references(raw, candidates, **options)
    if len(matches) != 1:
        return None
    candidate = next(iter(matches.values()))[0]
    return candidate if candidate.selectable else None


def recent_references(fact_groups, bank, scope, *, first_group=None):
    """Project a bounded window of owner-scoped, previously committed facts.

    Resolve exact IDs against current bank data only to obtain safe labels and
    current eligibility. Never reinterpret a historical alias against today's
    inventory. Group by observation turn, not by task creation order.
    """
    cache = {}

    def candidates(kind, parent=None):
        key = (kind, parent)
        if key not in cache:
            try:
                if kind in {"account", "card"}:
                    if ("funding", None) not in cache:
                        cache[("funding", None)] = source_candidates(bank, scope, None, linked_cards=True)
                    cache[key] = [item for item in cache[("funding", None)] if
                                  isinstance(item.record, Card) == (kind == "card")]
                elif kind in {"beneficiary", "destination"}:
                    if ("recipient", None) not in cache:
                        cache[("recipient", None)] = recipient_candidates(bank, scope)
                    cache[key] = [item for item in cache[("recipient", None)] if
                                  (item.registered_destination is not None) == (kind == "destination")]
                elif kind == "loan":
                    cache[key] = loan_references(bank.get_customer_loans(scope), read_only=True)
                else:
                    cache[key] = scoped_installment_candidates(bank, scope, parent, read_only=True) or []
            except BankingError:
                cache[key] = []
        return cache[key]

    def project_group(group, group_name):
        if (group.session_id, group.customer_id) != (scope.session_id, scope.customer_id):
            return ()
        items = []
        for fact in group.facts:
            kind = fact.kind
            linked = None
            status = "VALIDATED"
            if kind in {"amount", "method"}:
                label = fact.value
            else:
                target = next((item for item in candidates(kind, fact.parent)
                               if item.identifier == fact.value), None)
                if target is None or not target.selectable:
                    # Keep the observation's position and type without exposing
                    # an identity which is no longer available to this customer.
                    # Dropping it would make an older topic look like the latest.
                    status = "UNAVAILABLE"
                    label = "مرجع قبلی در دسترس نیست"
                else:
                    label = target.label
                if status == "VALIDATED" and kind in {"account", "card"}:
                    counterparts = [item.identifier for item in candidates("account" if kind == "card" else "card")
                                    if item.selectable and item.record.account_id == target.record.account_id
                                    and not contains_private_destination_number(item.identifier)]
                    linked = counterparts[0] if len(counterparts) == 1 else None
            if not label or contains_private_destination_number(label):
                label = ("گیرندهٔ ثبت‌شده" if kind in {"beneficiary", "destination"}
                         else fact.value)
            if contains_private_destination_number(label) or contains_private_destination_number(fact.value):
                return ()
            role = {"source_reference": "source", "loan_reference": "loan",
                    "installment_reference": "installment"}.get(fact.field, fact.field)
            items.append(RecentReference(
                kind=kind, value=fact.value, label=label, role=role, tool=fact.tool,
                turn=group.request_id, group=group_name,
                task_status=str(fact.task_status), value_status=status,
                parent=fact.parent, linked_resource=linked,
                origin_turn=fact.origin_turn, origin_revision=fact.origin_revision,
                observed_revision=fact.task_revision,
            ))
        return tuple(items)

    def fits(items):
        if len(items) > REFERENCE_LIMIT:
            return False
        payload = [item.model_view(index) for index, item in enumerate(items)]
        return len(json.dumps(payload, ensure_ascii=False, separators=(",", ":"))) <= REFERENCE_CHAR_BUDGET

    groups = []
    found = ()
    for group in fact_groups:
        items = project_group(group, f"history_{len(groups) + 1}")
        # Never split an observation or jump past an unprojectable recent topic.
        if not items or not fits(found + items):
            break
        groups.append(items)
        found += items

    # Keep a small, explicitly labeled earliest observation when the window has
    # a gap. Do not sacrifice the latest group or split any observation to do so.
    # Its label is not a claim that all intervening groups are visible.
    if (groups and first_group is not None
            and all(item.turn != first_group.request_id for item in found)):
        anchor = project_group(first_group, "first_observation")
        if anchor and len(anchor) <= FIRST_OBSERVATION_LIMIT:
            retained = list(groups)
            while len(retained) > 1 and not fits(tuple(item for g in retained for item in g) + anchor):
                retained.pop()
            prefix = tuple(item for group in retained for item in group)
            if fits(prefix + anchor):
                found = prefix + anchor
    return found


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
    # Protected destination IDs can only be reused through the exact token in
    # this request's reference view, not an unadvertised historical identifier.
    matches = [(index, item) for index, item in enumerate(references)
               if proposed == item.model_value(index)]
    if not matches:
        # A linked ID is admissible only if it was explicitly advertised on a
        # visible fact. Recheck the unique bank relationship before grounding it.
        if getattr(args, "condition", None) is None and (task is None or task.condition is None):
            for item in references:
                if (item.kind not in {"account", "card"} or item.value_status != "VALIDATED"
                        or item.linked_resource != proposed):
                    continue
                origin = ResourceOrigin(item.kind, item.value, item.turn)
                related = ground_related_source(bank, request, args, task, field, proposed,
                                                (origin,), exact_id=True)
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
    if item.value_status != "VALIDATED":
        return None, None, "context_reference_ineligible"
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
