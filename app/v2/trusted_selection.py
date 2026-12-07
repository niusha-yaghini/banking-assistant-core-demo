"""Field-aware equivalence for trusted choices and evidenced task arguments."""

from .amount_normalization import normalize_amount
from .banking import transfer_source_type
from .banking_models import Card
from .destination_collection import DESTINATION_INPUT, IDENTIFIER_REASONS, REGISTRATION_CHOICES, destination_submission
from .reference_resolution import (
    explicit_source_type, loan_candidates, loan_references, matching_references, recipient_candidates,
    scoped_installment_candidates, source_candidates, transfer_source_candidates,
)
from .state import TaskStatus
from .task_lifecycle import is_editable
from .transaction_history import ALL_TRANSACTIONS


def choice_is_current(choice, task):
    return bool(
        is_editable(task) and task.task_id == choice.task_id and task.revision == choice.revision
        and task.status == TaskStatus.COLLECTING_INFORMATION
        and any(
            pending.field == choice.field and (
                (choice.value == DESTINATION_INPUT and pending.reason in IDENTIFIER_REASONS
                 and (submitted := destination_submission.get()) is not None
                 and (submitted.task_id, submitted.revision) == (task.task_id, task.revision)
                 and submitted.identifier is not None)
                or any(option.value == choice.value and option.label == choice.label for option in pending.options)
            )
            for pending in task.pending_inputs
        )
    )


def selection_equivalence(bank, context, task, arguments, field, selected, proposed):
    if field == "clarify" or (field == "recipient" and selected in REGISTRATION_CHOICES):
        return ("exact", "equivalent") if selected == proposed else (None, "different_field")
    if task.tool == "transaction_inquiry" and (
        field in {"period", "direction", "date_calendar", "query_type", "source_type"} or (field == "source_reference" and selected == ALL_TRANSACTIONS)
    ):
        return ("exact", "equivalent") if selected == proposed else (None, "different_" + field)
    return argument_equivalence(bank, context, task, arguments, field, selected, proposed, selected_id=True)


def argument_equivalence(bank, context, task, arguments, field, established, proposed, *, selected_id=False):
    """Compare two representations against the same field-specific authority."""
    if proposed is None:
        return None, "selected_argument_missing"
    exact = established == proposed
    if field == "amount":
        left, right = normalize_amount(established), normalize_amount(proposed)
        if left.status != "RESOLVED" or right.status != "RESOLVED":
            return None, "amount_not_unambiguous"
        if left.amount_rial != right.amount_rial:
            return None, "different_amount"
        return ("exact" if exact else "equal_normalized_rial"), "equivalent"
    if task.tool == "banking_details" and field == "query_type":
        return ("exact", "equivalent") if exact else (None, "different_query_type")
    if task.tool == "transaction_inquiry" and field in {"period", "direction", "date_calendar", "query_type", "days", "start_date", "end_date", "min_amount", "max_amount"}:
        return ("exact", "equivalent") if exact else (None, "different_" + field)
    if field in {"transfer_method", "source_type"}:
        return ("exact", "equivalent") if exact else (None, "different_" + field)
    if bank is None:
        return None, "resolver_unavailable"

    data = task.active_data()
    scope = None
    bound_identity = None
    balance_lookup = task.tool in {"balance", "banking_details"}
    if field == "recipient":
        candidates = recipient_candidates(bank, context)
    elif field in {"source", "source_reference"}:
        transfer_method = data.transfer_method if field == "source" else None
        if balance_lookup:
            established_type, proposed_type = data.source_type, arguments.source_type
            if established_type and proposed_type and established_type != proposed_type:
                return None, "source_type_conflict"
            scope = established_type or proposed_type
        if task.tool == "transaction_inquiry":
            scope = data.source_type if data.source_type in {"card", "account"} else None
        identity = getattr(data, "funding_identity", None) if field == "source" and not selected_id else None
        if identity is not None and identity.reference == established:
            scope = identity.resource_type
            if explicit_source_type(proposed) not in (None, scope):
                return None, "source_type_conflict"
            candidates = source_candidates(bank, context, scope, linked_cards=True)
            # Compare the proposal against the already identified resource, not
            # a potentially reassigned alias or the current executable type.
            established = identity.resource_id
            bound_identity = identity
        elif transfer_method is not None:
            scope = transfer_source_type(transfer_method)
            if any(explicit_source_type(value) not in (None, scope) for value in (established, proposed)):
                return None, "source_type_conflict"
            candidates = transfer_source_candidates(bank, context, transfer_method)
        else:
            candidates = source_candidates(bank, context, scope,
                                           balance_lookup=balance_lookup or task.tool == "transaction_inquiry")
        if task.tool == "banking_details" and selected_id and any(
            item.reason == "DETAILS_LINKED_CARD_REQUIRED" for item in task.pending_inputs
        ):
            candidates = [item for item in candidates if isinstance(item.record, Card)
                          and item.record.account_id == data.resolved_account_id]
    elif field == "loan_reference":
        candidates = (loan_references(bank.get_customer_loans(context), read_only=True)
                      if task.tool == "loan_inquiry" else loan_candidates(bank, context))
    elif field == "installment_reference":
        if any(pending.field == "loan_reference" for pending in task.pending_inputs):
            return None, "loan_scope_unresolved"
        candidates = scoped_installment_candidates(
            bank, context, getattr(data, "resolved_loan_id", None) or data.loan_reference,
            read_only=task.tool == "loan_inquiry",
        )
        if candidates is None:
            return None, "loan_scope_unresolved"
    else:
        return None, "unsupported_selection_field"

    rules = {"source_type": scope, "qualified_recipient": field == "recipient", "compose_balance": balance_lookup or task.tool == "transaction_inquiry"}
    if selected_id or bound_identity is not None:
        target = next((item for item in candidates if item.identifier == established), None)
    else:
        baseline = matching_references(established, candidates, **rules)
        if len(baseline) != 1:
            return None, "ambiguous_established_reference" if baseline else "unknown_established_reference"
        target = next(iter(baseline.values()))[0]
    if target is None or not target.selectable:
        return None, "selected_reference_unavailable"
    if bound_identity is not None and target.record.account_id != bound_identity.account_id:
        return None, "selected_reference_unavailable"
    if isinstance(target.record, Card) and not balance_lookup:
        if not any(
            account.account_id == target.record.account_id and account.status == "ACTIVE"
            for account in bank.get_customer_accounts(context)
        ):
            return None, "selected_reference_unavailable"
    if exact:
        return "exact", "equivalent"
    matches = matching_references(proposed, candidates, **rules)
    if len(matches) != 1:
        return None, "ambiguous_reference" if matches else "unknown_reference"
    if target.identifier not in matches:
        return None, "different_reference"
    return matches[target.identifier][1], "equivalent"
