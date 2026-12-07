"""Deterministic parameter dependencies and revisions, independent of language and banking IO.

The snapshot keeps the last accepted user value. A field that cannot participate
in the current operation is marked inactive, not erased. Only the execution view
omits inactive fields. A new accepted value reactivates the field.
"""

from dataclasses import dataclass

from .state import EDITABLE_PARAMETERS, TaskState
from .banking_details import CARD_QUERIES
from .transaction_history import ALL_TRANSACTIONS


_RESOURCE_IDS = ("resolved_account_id", "resolved_card_id")
_LOAN_IDS = ("resolved_loan_id", "resolved_installment_id")
DEPENDENCIES = {
    "balance": dict.fromkeys(("query_type", "source_type", "source_reference"), _RESOURCE_IDS),
    "banking_details": dict.fromkeys(("query_type", "source_type", "source_reference"), _RESOURCE_IDS),
    "transaction_inquiry": dict.fromkeys(("source_type", "source_reference"), _RESOURCE_IDS),
    "loan_inquiry": {
        "query_type": _LOAN_IDS, "loan_reference": _LOAN_IDS,
        "installment_reference": ("resolved_installment_id",),
    },
    "installment_payment": {
        "loan_reference": _LOAN_IDS, "installment_reference": ("resolved_installment_id",),
        "source_reference": ("resolved_source_account_id",),
    },
    "money_transfer": {
        "amount": ("amount_rial",),
        "recipient": ("resolved_destination_id", "resolved_destination_reference_id", "recipient_destination_type"),
        "source": ("funding_identity", "resolved_source_account_id", "resolved_source_card_id"),
        "transfer_method": ("resolved_source_account_id", "resolved_source_card_id", "resolved_destination_reference_id"),
    },
}


@dataclass(frozen=True)
class Applicability:
    controller: str
    field: str
    allowed: frozenset[str]
    reason: str
    exclude: bool = False

    def applies(self, data):
        return (getattr(data, self.controller) in self.allowed) != self.exclude


# Applicability is an operation contract, not a set of conversation scenarios.
# Only inherited fields are suspended when a controller changes. A newly supplied
# incompatible combination remains subject to ordinary workflow validation.
APPLICABILITY = {
    "balance": (
        Applicability("query_type", "source_reference", frozenset({"TOTAL", "LIST"}), "AGGREGATE_SCOPE", True),
    ),
    "loan_inquiry": (
        Applicability("query_type", "installment_status", frozenset({"LIST_INSTALLMENTS", "COUNT_INSTALLMENTS"}), "QUERY_SCOPE"),
        Applicability("query_type", "installment_reference", frozenset({"INSTALLMENT_DETAILS"}), "QUERY_SCOPE"),
        Applicability("query_type", "loan_reference", frozenset({"TOTAL_DEBT"}), "QUERY_SCOPE", True),
    ),
    "transaction_inquiry": (
        Applicability("period", "days", frozenset({"ROLLING_DAYS"}), "PERIOD_SCOPE"),
        *(Applicability("period", field, frozenset({"CUSTOM"}), "PERIOD_SCOPE")
          for field in ("start_date", "end_date", "date_calendar")),
    ),
}

# Parent-scoped references must be explicitly selected again if their parent
# changes. Never reinterpret an old ordinal as permission to pay another loan.
RESELECT_ON_CHANGE = {
    "loan_inquiry": {"loan_reference": ("installment_reference",)},
    "installment_payment": {"loan_reference": ("installment_reference",)},
    "transaction_inquiry": {"source_type": ("source_reference",)},
    "balance": {"source_type": ("source_reference",)},
    "banking_details": {"source_type": ("source_reference",)},
}


def _invalidate(data, fields, dependencies):
    return data.model_copy(update={name: None for field in fields for name in dependencies.get(field, ())})


def merge_parameter_delta(task: TaskState, changes: dict, dependencies: dict[str, tuple[str, ...]] | None = None):
    """Apply a backend delta; invalidate only declared derived fields.

    Omitted keys are preserved. None here is an explicit backend invalidation,
    never a model null (BusinessTaskInput.parameter_values excludes those).
    """
    dependencies = DEPENDENCIES[task.tool] if dependencies is None else dependencies
    editable = set(EDITABLE_PARAMETERS[task.tool])
    if set(changes) - editable:
        raise ValueError("Parameter delta contains a non-editable field.")
    declared = {name for names in dependencies.values() for name in names}
    if set(dependencies) - editable or declared & editable or declared - set(type(task.data).model_fields):
        raise ValueError("Invalid derived parameter dependencies.")
    changed = {field: value for field, value in changes.items() if getattr(task.data, field) != value}
    return _invalidate(task.data.model_copy(update=changed), changed, dependencies)


def changed_reference_dependencies(task: TaskState, changes: dict) -> set[str]:
    """References whose previously accepted evidence belongs to a changed scope."""
    return {field for controller, fields in RESELECT_ON_CHANGE.get(task.tool, {}).items()
            if controller in changes and getattr(task.data, controller) is not None
            and changes[controller] != getattr(task.active_data(), controller)
            for field in fields}


def merge_task_delta(task: TaskState, changes: dict) -> TaskState:
    """Keep canonical values, update applicability and invalidate dependent caches."""
    changes = dict(changes)
    old = task.data
    inactive = dict(task.inactive_parameters)
    # The explicit overall option establishes an overall scope. A subsequent
    # specific reference supersedes that scope for execution, not history.
    specific_after_all = (task.tool == "transaction_inquiry"
                          and changes.get("source_reference") not in (None, ALL_TRANSACTIONS)
                          and old.source_type == "all" and "source_type" not in changes)
    if task.tool == "transaction_inquiry" and changes.get("source_reference") == ALL_TRANSACTIONS:
        changes["source_type"] = "all"
    data = merge_parameter_delta(task, changes)
    changed = {field for field, value in changes.items() if getattr(old, field) != value
               or field in task.inactive_parameters}
    for field in changes:
        inactive.pop(field, None)
    for field in changed_reference_dependencies(task, changes):
        if field not in changes and getattr(data, field) is not None:
            inactive[field] = "DEPENDENCY_CHANGED"
    for rule in APPLICABILITY.get(task.tool, ()):
        if rule.field in changes or getattr(data, rule.field) is None:
            continue
        # Do not reactivate a field blocked by a changed parent.
        if rule.controller in changed:
            if not rule.applies(data):
                inactive.setdefault(rule.field, rule.reason)
            elif inactive.get(rule.field) == rule.reason:
                inactive.pop(rule.field)
    if (task.tool == "banking_details" and "query_type" in changed and data.query_type not in CARD_QUERIES
            and inactive.get("source_reference") == "LINKED_CARD_SELECTION_REQUIRED"
            and "source_type" not in changes):
        for field in ("source_reference", "source_type"):
            if inactive.get(field) == "LINKED_CARD_SELECTION_REQUIRED":
                inactive.pop(field)
    if specific_after_all:
        inactive["source_type"] = "DEPENDENCY_CHANGED"
    if (task.tool == "balance" and "query_type" in changed and "source_type" not in changes
            and data.query_type not in {"TOTAL", "LIST"} and data.source_type == "combined"):
        inactive["source_type"] = "AGGREGATE_SCOPE"
    elif (task.tool == "balance" and "query_type" in changed and data.query_type in {"TOTAL", "LIST"}
          and inactive.get("source_type") == "AGGREGATE_SCOPE"):
        inactive.pop("source_type")
    # A same-value explicit selection may reactivate a field; invalidate its
    # derived identity just as for a changed value.
    activity_changed = set(task.inactive_parameters) ^ set(inactive)
    data = _invalidate(data, activity_changed, DEPENDENCIES[task.tool])
    return task.model_copy(update={"data": data, "inactive_parameters": inactive})


def suspend_parameters(task: TaskState, fields, reason: str) -> TaskState:
    """Backend-resolved incompatibility; keep accepted values and their evidence."""
    if set(fields) - set(EDITABLE_PARAMETERS[task.tool]):
        raise ValueError("Only editable parameters can be suspended.")
    fields = {field for field in fields if getattr(task.data, field) is not None}
    return task.model_copy(update={
        "data": _invalidate(task.data, fields, DEPENDENCIES[task.tool]),
        "inactive_parameters": {**task.inactive_parameters, **dict.fromkeys(fields, reason)},
    })


def execution_view(task: TaskState) -> TaskState:
    """Transient projection; never commit this lossy view to storage."""
    if not task.inactive_parameters:
        return task
    return task.model_copy(update={
        "data": task.active_data(), "inactive_parameters": {},
        "evidence": {key: value for key, value in task.evidence.items() if key not in task.inactive_parameters},
    })


def restore_canonical_parameters(canonical: TaskState, proposed: TaskState) -> TaskState:
    """Restore suspended values after evaluation, retaining fresh derived results."""
    if not canonical.inactive_parameters:
        return proposed
    return proposed.model_copy(update={
        "data": proposed.data.model_copy(update={field: getattr(canonical.data, field)
                                                 for field in canonical.inactive_parameters}),
        "evidence": {**proposed.evidence, **{field: canonical.evidence[field]
                      for field in canonical.inactive_parameters if field in canonical.evidence}},
        "inactive_parameters": {**canonical.inactive_parameters, **proposed.inactive_parameters},
    })
