"""Task binding and authoritative transition checks."""

from collections import Counter, defaultdict
from datetime import timedelta
from uuid import uuid4

from pydantic import ValidationError

from .banking import ExecutionStatus
from .contracts import ErrorCategory, StructuredError
from .state import (
    EDITABLE_PARAMETERS, ConfirmationState, StateFieldChange, TaskStateChange, SessionState, TaskFocus, TaskState,
    TaskStatus as Status, TransferTaskData,
)

EDITABLE = {Status.CREATED, Status.COLLECTING_INFORMATION, Status.VALIDATING, Status.AWAITING_CONFIRMATION}
MANAGEMENT = {"cancel_task", "confirm_task"}


def error(category, code, message):
    return StructuredError(category=category, code=code, message=message)


def preflight(state, calls, registry):
    tasks = {task.task_id: task for task in state.tasks}
    counts = Counter(call.call_id for call in calls)
    targets = defaultdict(list)
    stateless = {tool.name for tool in registry.tools() if tool.metadata.effect == "stateless"}
    for call in calls:
        reference = call.arguments.get("task_id")
        if call.name not in stateless and isinstance(reference, str):
            targets[reference].append(call.name)
    for call in calls:
        try:
            tool = registry.get(call.name)
        except KeyError:
            yield call, None, None, error(ErrorCategory.UNKNOWN_TOOL, "UNKNOWN_TOOL", "ابزار در دسترس نیست.")
            continue
        try:
            args = tool.validate_arguments(call.arguments)
        except ValidationError:
            yield call, None, None, error(ErrorCategory.INVALID_ARGUMENTS, "INVALID_ARGUMENTS",
                                          "اطلاعات ابزار نامعتبر است.")
            continue
        ref = None if call.name in stateless else args.task_id
        task = tasks.get(ref)
        if counts[call.call_id] > 1 or (ref is not None and len(targets[ref]) > 1):
            issue = error(ErrorCategory.STATE_CONFLICT, "BATCH_CONFLICT", "درخواست‌های این کار با هم ناسازگارند.")
        elif ref is not None and (task is None or task.status not in EDITABLE
                                  or (call.name not in MANAGEMENT and task.tool != call.name)
                                  or (call.name == "confirm_task" and task.status != Status.AWAITING_CONFIRMATION)):
            issue = error(ErrorCategory.INVALID_TASK_REFERENCE, "TASK_UNAVAILABLE", "این کار در دسترس نیست.")
        else:
            issue = None
        yield call, args, task, issue


def _state_change(previous, proposed, result, context, revision, historical):
    latest_fields = previous.latest_field_changes() if previous else {}
    changes = {}
    pending = {item.field: item.reason for item in proposed.pending_inputs}
    resolutions = {item.field: item for item in result.reference_resolutions}
    invalid_reasons = {
        "TRANSFER_LIMIT", "NO_MATCH", "INELIGIBLE_REFERENCE", "INCOMPATIBLE_FUNDING_SOURCE",
        "INVALID_DESTINATION_DETAILS", "INCOMPATIBLE_DESTINATION", "DESTINATION_UNAVAILABLE",
        "DESTINATION_METHOD_CONFLICT", "INVALID_TRANSACTION_DATE", "INVALID_TRANSACTION_RANGE",
        "INVALID_TRANSACTION_AMOUNT", "INVALID_TRANSACTION_AMOUNT_RANGE", "TRANSACTION_SCOPE_CONFLICT",
    }
    for field in EDITABLE_PARAMETERS[proposed.tool]:
        value = getattr(proposed.data, field)
        evidence = proposed.evidence.get(field)
        latest = latest_fields.get(field)
        origin = historical.get(field)
        source_revision = (origin.revision if origin and origin.value == value and (
            evidence is None or (evidence.source == "context" and evidence.origin_turn == origin.request_id)
        ) else None)
        if field in proposed.inactive_parameters:
            status = "INACTIVE"
        elif value is None:
            if (not latest or latest.value is None) and (previous is None or getattr(previous.data, field) is None):
                continue
            status = "INVALIDATED"
        elif (field == "amount" and proposed.business_error == "TRANSFER_LIMIT") or pending.get(field) in invalid_reasons or (
            field in resolutions and resolutions[field].status in invalid_reasons
        ):
            status = "INVALID"
        elif latest and latest.value == value and pending.get(field) in {"ALTERNATIVE_SELECTION", "NO_ELIGIBLE_ALTERNATIVE"}:
            status = latest.status
        elif field in pending:
            status = "UNRESOLVED"
        elif (
            (field in resolutions and resolutions[field].status == "RESOLVED")
            or field in {"query_type", "source_type", "installment_status"}
            or (proposed.tool == "transaction_inquiry" and (
                proposed.status == Status.COMPLETED
                or field in {"period", "direction", "date_calendar", "days"}
            ))
            or (isinstance(proposed.data, TransferTaskData) and (
                (field == "amount" and proposed.data.amount_rial is not None)
                or (field == "transfer_method" and evidence is not None and evidence.value == value)
                or (field == "source" and proposed.data.funding_identity is not None
                    and proposed.data.funding_identity.reference == value
                    and evidence is not None and evidence.value == value)
            ))
            or (getattr(proposed.data, {
                "recipient": "resolved_destination_reference_id", "source": "resolved_source_account_id",
                "source_reference": ("resolved_account_id" if proposed.tool in {"balance", "transaction_inquiry", "banking_details"}
                                     else "resolved_source_account_id"),
                "loan_reference": "resolved_loan_id", "installment_reference": "resolved_installment_id",
            }.get(field, ""), None) is not None)
        ):
            status = "VALIDATED"
        elif latest and latest.value == value and proposed.status in {
            Status.CANCELLED, Status.FAILED, Status.RECONCILIATION_REQUIRED,
        }:
            status = latest.status
        else:
            status = "UNRESOLVED"
        if source_revision is None and latest and (latest.value, latest.status, latest.evidence) == (value, status, evidence):
            continue
        changes[field] = StateFieldChange(
            value=value, status=status, evidence=evidence, restored_from_revision=source_revision,
        )
    return [*(previous.state_changes if previous else []), TaskStateChange(
        revision=revision, request_id=context.request_id, status=proposed.status, changes=changes,
        condition_evaluation=proposed.condition if previous is None or previous.condition != proposed.condition else None,
        pending_condition=proposed.pending_condition if previous is None else None,
    )]


def apply_transition(state, previous, result, context, message_id, now, *, new_task_id=None, historical=None):
    proposed = result.proposed_task
    if proposed is None:
        return state
    expected = previous.revision if previous else None
    if (result.expected_task_revision != expected or result.result.task_id != proposed.task_id
            or (proposed.session_id, proposed.customer_id) != (context.session_id, context.customer_id)):
        raise ValueError("Invalid task binding.")
    if previous:
        if (previous not in state.tasks or proposed.task_id != previous.task_id
                or proposed.tool != previous.tool or proposed.origin_request_id != previous.origin_request_id
                or proposed.revision != previous.revision):
            raise ValueError("Stale or incompatible task transition.")
        allowed = ({Status.COMPLETED, Status.FAILED, Status.RECONCILIATION_REQUIRED}
                   if previous.status == Status.EXECUTING else
                   {Status.COLLECTING_INFORMATION, Status.AWAITING_CONFIRMATION, Status.COMPLETED, Status.CANCELLED}
                   if previous.status in EDITABLE else set())
    else:
        if (proposed.task_id != new_task_id or proposed.origin_request_id != context.request_id
                or proposed.revision != 1 or any(item.task_id == proposed.task_id for item in state.tasks)):
            raise ValueError("Invalid new task.")
        allowed = {Status.COLLECTING_INFORMATION, Status.AWAITING_CONFIRMATION, Status.COMPLETED}
    if proposed.status not in allowed:
        raise ValueError("Invalid lifecycle transition.")
    summary = result.prepared_summary
    if ((proposed.status == Status.AWAITING_CONFIRMATION) != (summary is not None)
            or (summary is not None and summary.operation != proposed.prepared_operation)):
        raise ValueError("Missing or inconsistent preparation.")
    if previous and previous.status == Status.EXECUTING:
        if (proposed.execution is None or previous.execution is None
                or (proposed.execution.operation_id, proposed.execution.idempotency_key)
                != (previous.execution.operation_id, previous.execution.idempotency_key)
                or proposed.prepared_operation != previous.prepared_operation or proposed.data != previous.data):
            raise ValueError("Invalid execution outcome.")
        status = {
            ExecutionStatus.SUCCEEDED: Status.COMPLETED,
            ExecutionStatus.FAILED: Status.FAILED,
            ExecutionStatus.UNKNOWN: Status.RECONCILIATION_REQUIRED,
            ExecutionStatus.PENDING: Status.RECONCILIATION_REQUIRED,
        }[proposed.execution.status]
        if proposed.status != status or getattr(result.result.data, "execution", None) != proposed.execution:
            raise ValueError("Inconsistent financial outcome.")
    elif proposed.execution is not None:
        raise ValueError("Unexpected execution outcome.")
    if proposed == previous and not historical:
        return state
    revision = expected + 1 if expected is not None else 1
    binding = None
    if summary is not None:
        binding = ConfirmationState(
            confirmation_id=uuid4().hex, customer_id=context.customer_id, session_id=context.session_id,
            task_id=proposed.task_id, task_revision=revision, assistant_message_id=message_id,
            prepared_operation=summary.operation, presented_at=now, expires_at=now + timedelta(minutes=10),
        )
    changes = _state_change(previous, proposed, result, context, revision, historical or {})
    updated = with_task(proposed, revision=revision, confirmation=binding, state_changes=changes)
    focus = state.focus
    if focus and focus.task_id == updated.task_id:
        focus = None
    if updated.pending_inputs:
        focus = TaskFocus(task_id=updated.task_id, task_revision=revision,
                          awaiting_field=updated.pending_inputs[0].field, assistant_message_id=message_id)
    return replace_task(state, updated, focus)


def with_task(task, **changes):
    return TaskState.model_validate(task.model_copy(update=changes).model_dump())


def replace_task(state, task, focus=None, *, request_id=None):
    # Direct runtime lifecycle transitions (checkpoint, rejection, reconciliation)
    # do not modify editable parameters, but must preserve the same revision log.
    if request_id is not None:
        previous = next((item for item in state.tasks if item.task_id == task.task_id), None)
        if (previous is None or task.revision != previous.revision + 1
                or task.state_changes != previous.state_changes
                or task.inactive_parameters != previous.inactive_parameters
                or any(getattr(task.data, field) != getattr(previous.data, field)
                       for field in EDITABLE_PARAMETERS[task.tool])):
            raise ValueError("Invalid direct task lifecycle change.")
        task = with_task(task, state_changes=[*previous.state_changes, TaskStateChange(
            revision=task.revision, request_id=request_id, status=task.status,
            condition_evaluation=task.condition if task.condition != previous.condition else None,
        )])
    task.validate_committed_changes()
    tasks = [item for item in state.tasks if item.task_id != task.task_id] + [task]
    return SessionState.model_validate(state.model_copy(update={"tasks": tasks, "focus": focus}).model_dump())
