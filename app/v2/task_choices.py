"""Read-only task choices from current scoped banking resources."""

from contextvars import ContextVar
from typing import get_args

from .amount_normalization import normalize_amount, scale_options
from .banking import BankingError, TransferExecutionArguments, transfer_destination_compatible, transfer_source_type
from .banking_models import Card, InternalDestination
from .destination_collection import contains_private_destination_number
from .contracts import BalanceQuery, BalanceScope, Contract, InstallmentStatus, LoanQuery, ResponseOption
from .reference_resolution import (
    generic_source_type, loan_candidates, loan_references, matching_references, recipient_candidates, reference_options,
    scoped_installment_candidates, source_candidates,
)
from .state import EDITABLE_PARAMETERS, PendingInput, TransferTaskData
from .task_lifecycle import current_focus
from .transfer_method_evidence import METHOD_LABELS
from .transaction_history import ALL_TRANSACTIONS, PERIOD_LABELS, TransactionQuery, is_directional_report
from .banking_details import DETAIL_LABELS, default_details_scope


class TaskChoices(Contract):
    """Transient options for a single active question; never a state field."""

    options: list[ResponseOption]


active_pending_choices = ContextVar("v2_pending_choices", default=None)

RECOVERABLE_FIELDS = {
    "TRANSFER_LIMIT": ("amount", "transfer_method"),
    "INSUFFICIENT_FUNDS": ("amount", "source", "source_reference"),
    "INVALID_DESTINATION": ("recipient", "transfer_method"),
    "UNSUPPORTED_METHOD": ("transfer_method", "recipient"),
    "ACCOUNT_RESTRICTED": ("source", "source_reference"),
    "CARD_BLOCKED": ("source", "source_reference"),
    "INCOMPATIBLE_FUNDING_SOURCE": ("source", "source_reference", "transfer_method"),
    "INSTALLMENT_ALREADY_PAID": ("installment_reference", "loan_reference"),
    "RESOURCE_UNAVAILABLE": ("recipient", "source", "loan_reference", "installment_reference", "source_reference"),
}
_FIELD_LABELS = {
    "amount": "مبلغ انتقال", "recipient": "مقصد انتقال", "transfer_method": "نحوه انتقال",
    "source": "حساب مبدأ", "loan_reference": "وام", "installment_reference": "قسط",
    "source_reference": "حساب یا کارت مبدأ",
    "query_type": "نوع استعلام", "source_type": "نوع حساب یا کارت", "period": "بازه زمانی",
    "days": "تعداد روزها", "start_date": "تاریخ شروع", "end_date": "تاریخ پایان", "date_calendar": "تقویم",
    "direction": "واریز یا برداشت", "min_amount": "حداقل مبلغ", "max_amount": "حداکثر مبلغ",
}


def field_choice_options(task, fields, *, correction=False):
    labels = _FIELD_LABELS
    if isinstance(task.data, TransferTaskData) and task.active_data().transfer_method == "CARD_TO_CARD":
        labels = labels | {"recipient": "کارت مقصد", "source": "کارت مبدأ"}
    if correction:
        labels = labels | {"amount": "مبلغ", "transfer_method": "روش انتقال"}
    return [ResponseOption(label=labels[name], value=name) for name in fields if name in EDITABLE_PARAMETERS[task.tool]]


def correction_input(task, code):
    options = field_choice_options(task, RECOVERABLE_FIELDS.get(code, ()), correction=True)
    return PendingInput(field="clarify", reason="BUSINESS_CORRECTION", options=options) if options else None


MODEL_CHOICE_LIMIT = 12


def focused_pending_input(state):
    focus = current_focus(state.tasks, state.focus)
    if focus is None:
        return None, None
    task = next((item for item in state.tasks if item.task_id == focus.task_id), None)
    if task is None:
        return None, None
    pending = next((item for item in task.pending_inputs if item.field == focus.awaiting_field), None)
    return task, pending


def visible_pending_options(pending):
    if pending is None:
        return []
    visible = []
    for option in pending.options[:MODEL_CHOICE_LIMIT]:
        # Do not shift positional references by dropping a private entry in the middle.
        if contains_private_destination_number(option.value) or contains_private_destination_number(option.label):
            break
        visible.append(option)
    return visible


def pending_choice_index(state):
    """Index only model-visible choices already presented at the focused revision.

    No enumeration of unrelated fields or banking calls at inference time.
    The index is request-local and never serialized to the model.
    """
    task, pending = focused_pending_input(state)
    options = visible_pending_options(pending)
    if task is None or pending is None or pending.field not in EDITABLE_PARAMETERS[task.tool] or not options:
        return {}
    return {task.task_id: {pending.field: TaskChoices(options=options)}}


def _funding_with_available_balance(bank, scope, task, candidates):
    if task.business_error != "INSUFFICIENT_FUNDS":
        return candidates
    data = task.active_data()
    destination = None
    if task.tool == "installment_payment":
        installments = scoped_installment_candidates(bank, scope, data.loan_reference, read_only=False)
        matches = matching_references(data.installment_reference, installments or []) if data.installment_reference else {}
        amount = next(iter(matches.values()))[0].record.amount_rial if len(matches) == 1 else None
    else:
        amount = normalize_amount(data.amount).amount_rial if data.amount else None
        recipients = recipient_candidates(bank, scope)
        matches = matching_references(data.recipient, recipients, qualified_recipient=True) if data.recipient else {}
        if len(matches) != 1:
            return candidates
        recipient = next(iter(matches.values()))[0]
        destinations = ([recipient.registered_destination] if recipient.registered_destination else
                        list(recipient.record.destinations()))
        eligible = [item for item in destinations if item.active and transfer_destination_compatible(
            data.transfer_method, item.destination_type, internal=isinstance(item.settlement, InternalDestination),
        )]
        if len(eligible) != 1:
            return candidates
        destination = eligible[0]
    if amount is None:
        return candidates
    balances = ({item.account_id: item.available_balance_rial for item in bank.get_customer_accounts(scope)}
                if destination is None else {})
    funded = []
    for candidate in candidates:
        if not candidate.selectable:
            continue
        resource = candidate.record
        if destination is not None:
            try:
                bank.validate_transfer(scope, TransferExecutionArguments(
                    source_account_id=resource.account_id,
                    source_card_id=resource.card_id if isinstance(resource, Card) else None,
                    destination_id=recipient.record.recipient_id, destination_reference_id=destination.reference_id,
                    destination_binding=destination.binding(), amount_rial=amount, method=data.transfer_method,
                ))
            except BankingError:
                continue
            funded.append(candidate)
        elif balances.get(resource.account_id, 0) >= amount:
            funded.append(candidate)
    return funded


def transaction_scope_options(bank, scope, data, *, kind=None):
    """Use the same scoped choices for workflow clarification and current choices."""
    directional = is_directional_report(data.query_type, data.direction)
    if kind is None:
        kind = data.source_type if data.source_type in {"card", "account"} else None
    if kind is None:
        kind = "account" if directional else "card" if data.query_type in {"LATEST", "LIST", "LIST_WITH_TOTAL"} else None
    options = reference_options(source_candidates(bank, scope, kind, balance_lookup=True))
    label = "آخرین تراکنش کلی" if data.query_type == "LATEST" else "در کل"
    return [*options, ResponseOption(label=label, value=ALL_TRANSACTIONS)]


def transfer_method_options():
    """All supported rails for an unresolved method; selection is not authorization."""
    return [ResponseOption(label=label, value=method) for method, label in METHOD_LABELS.items()]


def field_choices(bank, scope, task, field):
    data = task.active_data()
    value = getattr(data, field)
    # Evidence collection is not a request to change an established value.
    # The current candidate is still unverified and must remain selectable
    # when it belongs to the currently eligible choices.
    reselect_current = any(
        item.field == field and item.reason == "PREPARATION_EVIDENCE_REQUIRED"
        for item in task.pending_inputs
    )
    if task.tool == "transaction_inquiry" and field == "query_type" and value is None:
        intent_choice = next((pending for pending in task.pending_inputs
                              if pending.field == field and any(
                                  option.value == "DECLINE_INQUIRY" for option in pending.options
                              )), None)
        if intent_choice is not None:
            return TaskChoices(options=intent_choice.options)
    group_funding = task.tool == "installment_payment" and field == "source_reference"
    candidates = None
    options = []
    if task.tool == "banking_details":
        if field == "source_reference":
            kind = data.source_type or generic_source_type(data.source_reference)
            if kind is None and data.source_reference is None:
                kind = default_details_scope(data.query_type)
            candidates = source_candidates(bank, scope, kind, balance_lookup=True)
            if any(item.reason == "DETAILS_LINKED_CARD_REQUIRED" for item in task.pending_inputs):
                candidates = [item for item in candidates if item.record.account_id == data.resolved_account_id]
            options = reference_options(candidates)
            return TaskChoices(options=[item for item in options if item.value != value])
        labels = DETAIL_LABELS if field == "query_type" else {"card": "کارت", "account": "حساب"} if field == "source_type" else {}
        return TaskChoices(options=[ResponseOption(label=label, value=key)
                                                        for key, label in labels.items() if key != value])
    if field in {"source", "source_reference"}:
        balance = task.tool == "balance"
        if task.tool == "transaction_inquiry":
            options = transaction_scope_options(bank, scope, data)
            return TaskChoices(options=[item for item in options if item.value != value])
        if balance and data.query_type in {"TOTAL", "LIST"}:
            return TaskChoices(options=[])
        method = data.transfer_method if field == "source" else None
        if field == "source" and method is None:
            return TaskChoices(options=[])
        kind = transfer_source_type(method) if method else getattr(data, "source_type", None)
        candidates = source_candidates(bank, scope, kind, balance_lookup=balance, linked_cards=not balance)
    elif field == "period" and task.tool == "transaction_inquiry":
        options = [ResponseOption(label=label, value=period) for period, label in PERIOD_LABELS.items()]
    elif field == "loan_reference":
        if task.tool == "loan_inquiry":
            if data.query_type != "TOTAL_DEBT":
                candidates = loan_references(bank.get_customer_loan_records(scope)[0], read_only=True)
        else:
            candidates = loan_candidates(bank, scope)
    elif field == "installment_reference":
        read_only = task.tool == "loan_inquiry"
        if not read_only or data.query_type == "INSTALLMENT_DETAILS":
            candidates = scoped_installment_candidates(bank, scope, data.loan_reference, read_only=read_only)
    elif field == "recipient":
        candidates = recipient_candidates(bank, scope)
        if any(item.field == field and item.reason == "AMBIGUOUS_REFERENCE" for item in task.pending_inputs):
            matches = matching_references(value, candidates, qualified_recipient=True) if value else {}
            owners = {item.record.recipient_id for item, _ in matches.values()}
            return TaskChoices(options=reference_options([
                item for item in candidates if item.registered_destination is None and item.identifier in owners
            ]))
        if data.transfer_method:
            candidates = [item for item in candidates if item.registered_destination and
                          transfer_destination_compatible(
                              data.transfer_method, item.registered_destination.destination_type,
                              internal=isinstance(item.registered_destination.settlement, InternalDestination),
                          )]
        else:
            candidates = [item for item in candidates if item.registered_destination is None]
    elif field == "amount" and value:
        options = scale_options(normalize_amount(value))
    elif field == "transfer_method":
        if value is None or reselect_current or any(
            item.field == field and item.reason == "MISSING_METHOD" for item in task.pending_inputs
        ):
            # The user has not selected a rail. Destination qualifiers and a
            # model candidate cannot restrict the initial choice. Validate the
            # actual rail, amount and endpoints only after explicit selection.
            return TaskChoices(options=transfer_method_options())
        recipients = recipient_candidates(bank, scope) if data.recipient else []
        matches = matching_references(data.recipient, recipients, qualified_recipient=True) if recipients else {}
        selected = next(iter(matches.values()))[0] if len(matches) == 1 else None
        destinations = ([selected.registered_destination] if selected and selected.registered_destination else
                        list(selected.record.destinations()) if selected else [])
        correcting_method = field in RECOVERABLE_FIELDS.get(task.business_error, ())
        amount = normalize_amount(data.amount).amount_rial if data.amount and not correcting_method else None
        for method, label in METHOD_LABELS.items():
            if destinations and not any(
                item.active and transfer_destination_compatible(
                    method, item.destination_type, internal=isinstance(item.settlement, InternalDestination),
                ) for item in destinations
            ):
                continue
            if amount is not None:
                try:
                    bank.validate_transfer_amount(scope, method, amount)
                except BankingError:
                    continue
            options.append(ResponseOption(label=label, value=method))
        if correcting_method:
            return TaskChoices(options=options)
    else:
        enum = {
            "query_type": (TransactionQuery if task.tool == "transaction_inquiry" else
                           BalanceQuery if task.tool == "balance" else LoanQuery),
            "source_type": BalanceScope,
            "installment_status": InstallmentStatus,
        }.get(field)
        if task.tool == "transaction_inquiry":
            labels = {
                "query_type": {"LATEST": "آخرین تراکنش", "LIST": "فهرست تراکنش‌ها", "COUNT": "تعداد تراکنش‌ها",
                               "TOTAL": "مجموع مبالغ", "LIST_WITH_TOTAL": "فهرست و مجموع"},
                "source_type": {"card": "کارت", "account": "حساب", "all": "همه منابع"},
                "direction": {"CREDIT": "واریزی‌ها", "DEBIT": "برداشت‌ها", "ALL": "همه تراکنش‌ها"},
                "date_calendar": {"PERSIAN": "شمسی", "GREGORIAN": "میلادی"},
            }.get(field, {})
            return TaskChoices(options=[ResponseOption(label=label, value=key)
                                                            for key, label in labels.items() if key != value])
        if enum and (field != "installment_status" or data.query_type in {"LIST_INSTALLMENTS", "COUNT_INSTALLMENTS"}):
            options = [ResponseOption(label=item, value=item) for item in get_args(enum)
                       if item != "combined" or data.query_type in {"TOTAL", "LIST"}]

    if candidates is not None:
        matches = matching_references(value, candidates, qualified_recipient=field == "recipient") if value else {}
        current = next(iter(matches.values()))[0] if len(matches) == 1 else None
        if field == "recipient" and data.resolved_destination_reference_id:
            current = next((item for item in candidates if item.identifier == data.resolved_destination_reference_id),
                           current)
        if field == "source":
            execution_id = (data.resolved_source_card_id if data.transfer_method == "CARD_TO_CARD"
                            else data.resolved_source_account_id)
            if execution_id is not None:
                current = next((item for item in candidates if item.identifier == execution_id), current)
        if current and not reselect_current:
            value = current.identifier
            candidates = [item for item in candidates if item.identifier != value
                          and (not group_funding or item.record.account_id != current.record.account_id)]
        if field == "source" or group_funding:
            candidates = _funding_with_available_balance(bank, scope, task, candidates)
        options = reference_options(candidates, group_funding=group_funding)
    return TaskChoices(options=options if reselect_current else [option for option in options if option.value != value])


def evidence_pending_choices(bank, scope, task):
    """Populate evidence questions using the same scoped choice authority as edits.

    This is read-only: presenting a candidate does not grant evidence or approval.
    Free-text fields and unavailable inventories may legitimately have no options.
    """
    pending = []
    for item in task.pending_inputs:
        if item.reason != "PREPARATION_EVIDENCE_REQUIRED":
            pending.append(item)
            continue
        try:
            options = field_choices(bank, scope, task, item.field).options
        except BankingError:
            options = []
        pending.append(item.model_copy(update={"options": options}))
    return pending


def advertised_option(scope, task, field, value, *, refresh=False):
    active = active_pending_choices.get()
    if active is None or scope != active[0] or task is None:
        return False
    options = active[1].get(task.task_id, {}).get(field)
    if options is None or all(item.value != value for item in options.options):
        return False
    if not refresh:
        return True
    try:
        return any(item.value == value for item in field_choices(active[2], scope, task, field).options)
    except BankingError:
        return False
