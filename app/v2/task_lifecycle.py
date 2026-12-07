"""Shared, deterministic lifecycle and presentation eligibility rules."""
from .state import TaskStatus as Status, TaskFocus

EDITABLE = frozenset({Status.CREATED, Status.COLLECTING_INFORMATION, Status.VALIDATING,
                      Status.AWAITING_CONFIRMATION})


def is_editable(task):
    return task is not None and task.status in EDITABLE and task.execution is None


def current_confirmation(task, now, *, allow_expired=False):
    """Return a current binding, not authorization to execute it."""
    if not is_editable(task) or task.status != Status.AWAITING_CONFIRMATION:
        return None
    binding = task.confirmation
    if (binding is None or binding.consumed_at is not None
            or task.prepared_operation is None or binding.prepared_operation != task.prepared_operation
            or (binding.task_id, binding.task_revision, binding.session_id, binding.customer_id)
            != (task.task_id, task.revision, task.session_id, task.customer_id)
            or not binding.presented_at <= now
            or (not allow_expired and now >= binding.expires_at)):
        return None
    return binding


def current_focus(tasks, focus):
    """Never transfer a presentation to another task or revision implicitly."""
    if focus is None:
        return None
    task = next((t for t in tasks if t.task_id == focus.task_id), None)
    if (not is_editable(task) or task.status != Status.COLLECTING_INFORMATION
            or task.revision != focus.task_revision
            or not any(p.field == focus.awaiting_field for p in task.pending_inputs)):
        return None
    return focus


def focus_for_question(task, message_id, field):
    if (not is_editable(task) or task.status != Status.COLLECTING_INFORMATION
            or not any(p.field == field for p in task.pending_inputs)):
        return None
    return TaskFocus(task_id=task.task_id, task_revision=task.revision,
                     awaiting_field=field, assistant_message_id=message_id)
