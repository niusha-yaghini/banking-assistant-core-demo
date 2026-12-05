"""Field-aware equivalence for an already bound, server-issued choice."""

from .amount_normalization import normalize_amount
from .banking_models import Card
from .reference_resolution import (
    installment_candidates, loan_candidates, matching_references, recipient_candidates, source_candidates,
)
from .state import TaskStatus


def choice_is_current(choice, task):
    return bool(
        task and task.task_id == choice.task_id and task.revision == choice.revision
        and task.status == TaskStatus.COLLECTING_INFORMATION
        and any(
            pending.field == choice.field and any(
                option.value == choice.value and option.label == choice.label for option in pending.options
            )
            for pending in task.pending_inputs
        )
    )


def selection_equivalence(bank, context, task, arguments, field, selected, proposed):
    """Return a comparison method and reason without inventing or resolving a proposal by label alone."""
    if proposed is None:
        return None, "selected_argument_missing"
    exact = selected == proposed
    if field == "amount":
        left, right = normalize_amount(selected), normalize_amount(proposed)
        if left.status != "RESOLVED" or right.status != "RESOLVED":
            return None, "amount_not_unambiguous"
        if left.amount_rial != right.amount_rial:
            return None, "different_amount"
        return ("exact" if exact else "equal_normalized_rial"), "equivalent"
    if field == "transfer_method":
        return ("exact", "equivalent") if exact else (None, "different_transfer_method")
    if bank is None:
        return None, "resolver_unavailable"

    scope = None
    balance_lookup = task.tool == "balance"
    if field == "recipient":
        candidates = recipient_candidates(bank, context)
    elif field in {"source", "source_reference"}:
        if balance_lookup:
            established, proposed_type = task.data.source_type, arguments.source_type
            if established and proposed_type and established != proposed_type:
                return None, "source_type_conflict"
            scope = established or proposed_type
        candidates = source_candidates(bank, context, scope, balance_lookup=balance_lookup)
    elif field == "loan_reference":
        candidates = loan_candidates(bank, context)
    elif field == "installment_reference":
        loan = task.data.resolved_loan_id or task.data.loan_reference
        loans = matching_references(loan, loan_candidates(bank, context)) if loan else {}
        if len(loans) != 1 or not next(iter(loans.values()))[0].selectable:
            return None, "loan_scope_unresolved"
        candidates = installment_candidates(bank, context, next(iter(loans)))
    else:
        return None, "unsupported_selection_field"

    target = next((item for item in candidates if item.identifier == selected), None)
    if target is None or not target.selectable:
        return None, "selected_reference_unavailable"
    if isinstance(target.record, Card) and not balance_lookup:
        if not any(
            account.account_id == target.record.account_id and account.status == "ACTIVE"
            for account in bank.get_customer_accounts(context)
        ):
            return None, "selected_reference_unavailable"
    if exact:
        return "exact", "equivalent"
    matches = matching_references(proposed, candidates, source_type=scope,
                                  qualified_recipient=field == "recipient", compose_balance=balance_lookup)
    if len(matches) != 1:
        return None, "ambiguous_reference" if matches else "unknown_reference"
    if selected not in matches:
        return None, "different_reference"
    return matches[selected][1], "equivalent"
