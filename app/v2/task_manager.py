"""Task binding and authoritative transition checks."""

from collections import Counter, defaultdict
from datetime import timedelta
from uuid import uuid4

from pydantic import ValidationError

from .banking import ExecutionStatus
from .contracts import ErrorCategory, StructuredError
from .state import ConfirmationState, SessionState, TaskFocus, TaskState, TaskStatus as Status

EDITABLE = {Status.CREATED, Status.COLLECTING_INFORMATION, Status.VALIDATING, Status.AWAITING_CONFIRMATION}
MANAGEMENT = {"update_task", "cancel_task", "confirm_task"}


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
            yield call, None, None, error(ErrorCategory.INVALID_ARGUMENTS, "INVALID_ARGUMENTS", "اطلاعات ابزار نامعتبر است.")
            continue
        ref = None if call.name in stateless else args.task_id
        task = tasks.get(ref)
        # A single explicit amendment can proceed, but the paired confirmation is blocked.
        amend_pair = call.name == "update_task" and sorted(targets[ref]) == ["confirm_task", "update_task"]
        if counts[call.call_id] > 1 or (ref is not None and len(targets[ref]) > 1 and not amend_pair):
            issue = error(ErrorCategory.STATE_CONFLICT, "BATCH_CONFLICT", "درخواست‌های این کار با هم ناسازگارند.")
        elif ref is not None and (task is None or task.status not in EDITABLE
                                  or (call.name not in MANAGEMENT
                                      and (task.tool != call.name or task.status == Status.AWAITING_CONFIRMATION))
                                  or (call.name == "confirm_task" and task.status != Status.AWAITING_CONFIRMATION)
                                  or (call.name == "update_task" and task.tool != args.changes.tool)):
            issue = error(ErrorCategory.INVALID_TASK_REFERENCE, "TASK_UNAVAILABLE", "این کار در دسترس نیست.")
        elif ref is None and any(item.tool == call.name and item.status in EDITABLE for item in tasks.values()):
            issue = error(ErrorCategory.INVALID_TASK_REFERENCE, "TASK_REFERENCE_REQUIRED", "مشخص کنید منظورتان کدام کار است.")
        else:
            issue = None
        yield call, args, task, issue


def apply_transition(state, previous, result, context, message_id, now, *, new_task_id=None):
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
    if proposed == previous:
        return state
    revision = expected + 1 if expected is not None else 1
    binding = None
    if summary is not None:
        binding = ConfirmationState(
            confirmation_id=uuid4().hex, customer_id=context.customer_id, session_id=context.session_id,
            task_id=proposed.task_id, task_revision=revision, assistant_message_id=message_id,
            prepared_operation=summary.operation, presented_at=now, expires_at=now + timedelta(minutes=10),
        )
    updated = with_task(proposed, revision=revision, confirmation=binding)
    focus = state.focus
    if focus and focus.task_id == updated.task_id:
        focus = None
    if updated.pending_inputs:
        focus = TaskFocus(task_id=updated.task_id, task_revision=revision,
                          awaiting_field=updated.pending_inputs[0].field, assistant_message_id=message_id)
    return replace_task(state, updated, focus)


def with_task(task, **changes):
    return TaskState.model_validate(task.model_copy(update=changes).model_dump())


def replace_task(state, task, focus=None):
    tasks = [item for item in state.tasks if item.task_id != task.task_id] + [task]
    return SessionState.model_validate(state.model_copy(update={"tasks": tasks, "focus": focus}).model_dump())
