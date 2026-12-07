"""Shared task revision primitives. No natural-language interpretation or banking IO."""

from .state import EDITABLE_PARAMETERS, TaskState


def merge_parameter_delta(task: TaskState, changes: dict, dependencies: dict[str, tuple[str, ...]]):
    """Apply an explicit backend delta; invalidate only declared derived fields.

    Omitted keys are preserved. None here is an explicit backend invalidation,
    never a model null (BusinessTaskInput.parameter_values excludes those).
    Workflow-specific semantic scope changes remain the caller's responsibility.
    """
    editable = set(EDITABLE_PARAMETERS[task.tool])
    if set(changes) - editable:
        raise ValueError("Parameter delta contains a non-editable field.")
    declared = {name for names in dependencies.values() for name in names}
    if set(dependencies) - editable or declared & editable or declared - set(type(task.data).model_fields):
        raise ValueError("Invalid derived parameter dependencies.")
    changed = {field: value for field, value in changes.items() if getattr(task.data, field) != value}
    derived = {name: None for field in changed for name in dependencies.get(field, ())}
    return task.data.model_copy(update={**changed, **derived})
