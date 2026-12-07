"""Authoritative conversation and task records, separate from banking data."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AwareDatetime, ConfigDict, Field, model_validator

from .banking import ExecutionOutcome, ExecutionStatus, PreparedOperation
from .conditions import BalanceConditionEvaluation, PendingBalanceCondition
from .contracts import (
    BalanceQuery, BalanceScope, BankingTool, Contract, DestinationType, Identifier, InstallmentStatus, LoanQuery,
    ResponseOption, Text, TransferMethod,
)
from .transaction_history import TransactionInquiryFields
from .banking_details import BankingDetailsFields


TaskRevision = Annotated[int, Field(ge=1)]
SessionVersion = Annotated[int, Field(ge=0)]
MODEL_STATE_CHANGE_LIMIT = 12


class TaskStatus(StrEnum):
    CREATED = "CREATED"
    COLLECTING_INFORMATION = "COLLECTING_INFORMATION"
    VALIDATING = "VALIDATING"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    EXECUTING = "EXECUTING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"


class PendingInput(Contract):
    field: Identifier
    reason: Identifier
    options: list[ResponseOption] = Field(default_factory=list)
    requires_explicit_replacement: bool = False


class TaskFocus(Contract):
    task_id: Identifier
    task_revision: TaskRevision
    awaiting_field: Identifier
    assistant_message_id: Identifier


class ConfirmationState(Contract):
    """A binding to a rendered summary. Authorization is a runtime responsibility."""

    model_config = ConfigDict(frozen=True)

    confirmation_id: Identifier
    customer_id: Identifier
    session_id: Identifier
    task_id: Identifier
    task_revision: TaskRevision
    assistant_message_id: Identifier
    prepared_operation: PreparedOperation
    presented_at: AwareDatetime
    expires_at: AwareDatetime
    consumed_at: AwareDatetime | None = None


class BalanceTaskData(Contract):
    tool: Literal["balance"] = "balance"
    query_type: BalanceQuery | None = None
    source_type: BalanceScope | None = None
    source_reference: Text | None = None
    resolved_account_id: Identifier | None = None
    resolved_card_id: Identifier | None = None


class DestinationCollection(Contract):
    recipient_id: Identifier | None = None
    recipient_name: Text
    registered_types: tuple[DestinationType, ...] = ()
    selected_type: DestinationType | None = None
    status: Literal["CONSENT", "TYPE", "CHANGE_TYPE", "IDENTIFIER", "DECLINED"] = "CONSENT"


class FundingIdentity(Contract):
    """Bank-resolved identity of the user's funding reference, independent of the rail."""

    reference: Text
    resource_type: Literal["account", "card"]
    resource_id: Identifier
    account_id: Identifier

    @model_validator(mode="after")
    def check_account_identity(self):
        if self.resource_type == "account" and self.resource_id != self.account_id:
            raise ValueError("An account reference must identify its own account.")
        return self


class TransferTaskData(Contract):
    tool: Literal["money_transfer"] = "money_transfer"
    amount: Text | None = None
    amount_rial: int | None = Field(default=None, gt=0)
    recipient: Text | None = None
    recipient_destination_type: DestinationType | None = None
    transfer_method: TransferMethod | None = None
    source: Text | None = None
    funding_identity: FundingIdentity | None = None
    resolved_source_account_id: Identifier | None = None
    resolved_source_card_id: Identifier | None = None
    resolved_destination_id: Identifier | None = None
    resolved_destination_reference_id: Identifier | None = None
    destination_collection: DestinationCollection | None = None


class InstallmentTaskData(Contract):
    tool: Literal["installment_payment"] = "installment_payment"
    loan_reference: Text | None = None
    installment_reference: Text | None = None
    source_reference: Text | None = None
    resolved_loan_id: Identifier | None = None
    resolved_installment_id: Identifier | None = None
    resolved_source_account_id: Identifier | None = None


class LoanInquiryTaskData(Contract):
    tool: Literal["loan_inquiry"] = "loan_inquiry"
    query_type: LoanQuery | None = None
    loan_reference: Text | None = None
    installment_status: InstallmentStatus | None = None
    installment_reference: Text | None = None
    resolved_loan_id: Identifier | None = None
    resolved_installment_id: Identifier | None = None


class TransactionInquiryTaskData(TransactionInquiryFields):
    tool: Literal["transaction_inquiry"] = "transaction_inquiry"
    resolved_account_id: Identifier | None = None
    resolved_card_id: Identifier | None = None


class BankingDetailsTaskData(BankingDetailsFields):
    tool: Literal["banking_details"] = "banking_details"
    resolved_account_id: Identifier | None = None
    resolved_card_id: Identifier | None = None


TaskData = Annotated[
    BalanceTaskData | TransferTaskData | InstallmentTaskData | LoanInquiryTaskData | TransactionInquiryTaskData | BankingDetailsTaskData,
    Field(discriminator="tool"),
]


class FieldEvidence(Contract):
    value: Text
    original: Text
    request_id: Identifier
    source: Literal["span", "choice", "context", "alternative", "relationship", "registration", "destination_policy"]
    origin_turn: Identifier | None = None
    origin_call_id: Identifier | None = None
    origin_reference: Identifier | None = None
    relationship: Literal["same_resource", "linked_account", "linked_card"] | None = None

    @model_validator(mode="after")
    def check_relationship_provenance(self):
        if self.source == "relationship" and not (self.origin_turn and self.origin_reference and self.relationship):
            raise ValueError("Relationship evidence requires a verified origin and relationship.")
        if self.source == "destination_policy" and not self.origin_reference:
            raise ValueError("A policy-derived method requires a registered destination reference.")
        return self


ParameterName = Literal[
    "query_type", "source_type", "source_reference", "amount", "recipient", "transfer_method", "source",
    "loan_reference", "installment_reference", "installment_status",
    "period", "days", "start_date", "end_date", "date_calendar", "direction", "min_amount", "max_amount",
]
EDITABLE_PARAMETERS = {
    "balance": ("query_type", "source_type", "source_reference"),
    "money_transfer": ("amount", "recipient", "transfer_method", "source"),
    "installment_payment": ("loan_reference", "installment_reference", "source_reference"),
    "loan_inquiry": ("query_type", "loan_reference", "installment_status", "installment_reference"),
    "transaction_inquiry": tuple(TransactionInquiryFields.model_fields),
    "banking_details": tuple(BankingDetailsFields.model_fields),
}


class StateFieldChange(Contract):
    value: Text | int | None
    status: Literal["UNRESOLVED", "VALIDATED", "INVALID", "INACTIVE", "INVALIDATED"]
    evidence: FieldEvidence | None = None
    restored_from_revision: TaskRevision | None = None


class TaskStateChange(Contract):
    """One accepted revision: only changed editable fields, not a task snapshot."""

    revision: TaskRevision
    request_id: Identifier
    status: TaskStatus
    changes: dict[ParameterName, StateFieldChange] = Field(default_factory=dict)
    condition_evaluation: BalanceConditionEvaluation | None = None
    pending_condition: PendingBalanceCondition | None = None


class HistoricalFieldValue(StateFieldChange):
    """A transient selected field from the authoritative change log."""

    revision: TaskRevision
    request_id: Identifier


class TaskState(Contract):
    task_id: Identifier
    origin_request_id: Identifier
    session_id: Identifier
    customer_id: Identifier
    tool: BankingTool
    status: TaskStatus
    revision: TaskRevision
    data: TaskData
    pending_inputs: list[PendingInput] = Field(default_factory=list)
    prepared_operation: PreparedOperation | None = None
    confirmation: ConfirmationState | None = None
    execution: ExecutionOutcome | None = None
    evidence: dict[Identifier, FieldEvidence] = Field(default_factory=dict)
    inactive_parameters: dict[ParameterName, Identifier] = Field(default_factory=dict)
    state_changes: list[TaskStateChange] = Field(default_factory=list)
    business_error: Identifier | None = None
    condition: BalanceConditionEvaluation | None = None
    pending_condition: PendingBalanceCondition | None = None

    def active_data(self) -> TaskData:
        """The operation view omits retained but currently inapplicable values."""
        return self.data.model_copy(update=dict.fromkeys(self.inactive_parameters))

    def parameter_views(self) -> dict:
        """Logical partition of the current snapshot; no duplicate persisted values."""
        editable = set(EDITABLE_PARAMETERS[self.tool])
        method = self.evidence.get("transfer_method")
        if self.tool == "money_transfer" and method is not None and method.source == "destination_policy":
            editable.discard("transfer_method")
        values = self.data.model_dump(mode="json")
        return {
            "parameters": {key: value for key, value in values.items() if key in editable},
            "derived_parameters": {key: value for key, value in values.items()
                                   if key not in editable | {"tool", "destination_collection"}},
        }

    def latest_field_changes(self) -> dict[ParameterName, StateFieldChange]:
        """Latest accepted value/status/evidence for each field; not a stored history."""
        return {field: change for entry in self.state_changes for field, change in entry.changes.items()}

    def model_state_changes(self) -> list[TaskStateChange]:
        """Bound the model-visible deltas, without truncating the authoritative log."""
        return [entry for entry in self.state_changes if entry.changes][-MODEL_STATE_CHANGE_LIMIT:]

    def historical_value(self, field: ParameterName, value: Text) -> HistoricalFieldValue | None:
        """Match a model-selected exact value to a prior visible, accepted field change."""
        if field not in EDITABLE_PARAMETERS[self.tool] or value is None or value == getattr(self.data, field):
            return None
        for entry in reversed(self.model_state_changes()):
            change = entry.changes.get(field)
            if change is not None and change.value == value:
                if change.status not in {"VALIDATED", "UNRESOLVED"}:
                    return None
                return HistoricalFieldValue(**change.model_dump(), revision=entry.revision,
                                            request_id=entry.request_id)
        return None

    def effective_parameters(self) -> dict[str, Text | None]:
        """Fold the accepted deltas, including explicit null invalidations."""
        values = {field: None for field in EDITABLE_PARAMETERS[self.tool]}
        for entry in self.state_changes:
            values.update({field: change.value for field, change in entry.changes.items()})
        return values

    def validate_committed_changes(self) -> None:
        """Only committed tasks must agree with the log; drafts may differ."""
        if [item.revision for item in self.state_changes] != list(range(1, self.revision + 1)):
            raise ValueError("Task change revisions must be contiguous.")
        if self.state_changes[-1].status != self.status:
            raise ValueError("Task change status does not match the committed task.")
        allowed = set(EDITABLE_PARAMETERS[self.tool])
        if any(set(item.changes) - allowed for item in self.state_changes):
            raise ValueError("Task change contains an incompatible field.")
        if self.effective_parameters() != {field: getattr(self.data, field) for field in allowed}:
            raise ValueError("Effective task parameters do not match committed changes.")
        if {field for field, change in self.latest_field_changes().items() if change.status == "INACTIVE"} != set(self.inactive_parameters):
            raise ValueError("Inactive parameters must match committed change history.")

    @model_validator(mode="after")
    def check_binding(self):
        if self.data.tool != self.tool:
            raise ValueError("Task data must match the banking tool.")
        if (set(self.inactive_parameters) - set(EDITABLE_PARAMETERS[self.tool])
                or any(getattr(self.data, field) is None for field in self.inactive_parameters)):
            raise ValueError("Inactive parameters must retain an applicable field value.")
        if self.prepared_operation is not None and self.inactive_parameters:
            raise ValueError("A financial operation cannot prepare with inactive parameters.")
        if self.tool in {"loan_inquiry", "transaction_inquiry", "banking_details"} and (
            self.status in {TaskStatus.AWAITING_CONFIRMATION, TaskStatus.EXECUTING, TaskStatus.RECONCILIATION_REQUIRED}
            or any(item is not None for item in (self.prepared_operation, self.confirmation, self.execution))
        ):
            raise ValueError("Read-only inquiries cannot enter a financial execution lifecycle.")
        if isinstance(self.data, TransferTaskData) and self.data.funding_identity is not None:
            identity = self.data.funding_identity
            if identity.reference != self.data.source:
                raise ValueError("Funding identity must bind to the current source reference.")
            if self.data.resolved_source_account_id not in (None, identity.account_id):
                raise ValueError("Execution funding account must match the selected identity.")
            if self.data.resolved_source_card_id is not None and (
                self.data.transfer_method != "CARD_TO_CARD" or self.data.resolved_source_account_id is None
                or (identity.resource_type == "card" and self.data.resolved_source_card_id != identity.resource_id)
            ):
                raise ValueError("Execution card must match the current funding identity and rail.")
        if isinstance(self.data, TransferTaskData) and self.data.destination_collection is not None:
            if (self.data.recipient is None or self.data.resolved_destination_id is not None
                    or self.data.resolved_destination_reference_id is not None
                    or self.status not in {TaskStatus.COLLECTING_INFORMATION, TaskStatus.CANCELLED}
                    or any(item is not None for item in (self.prepared_operation, self.confirmation, self.execution))):
                raise ValueError("An unverified destination can only be collected or cancelled.")
        if self.execution is not None and (
            self.execution.status == ExecutionStatus.UNKNOWN and self.status != TaskStatus.RECONCILIATION_REQUIRED
            or self.execution.status == ExecutionStatus.PENDING
            and self.status not in (TaskStatus.EXECUTING, TaskStatus.RECONCILIATION_REQUIRED)
        ):
            raise ValueError("An unresolved financial operation cannot have a terminal task status.")
        binding = self.confirmation
        if self.prepared_operation is not None and self.prepared_operation.arguments.tool != self.tool:
            raise ValueError("The prepared operation must match the task capability.")
        if self.condition is not None and self.tool != "money_transfer":
            raise ValueError("A balance condition can only bind a transfer task.")
        if self.pending_condition is not None and (
            self.tool != "money_transfer" or self.condition is not None or self.prepared_operation is not None
            or self.confirmation is not None or self.execution is not None
        ):
            raise ValueError("A deferred condition cannot bind a prepared or executing operation.")
        if self.prepared_operation is not None and self.prepared_operation.condition != (
            self.condition.predicate if self.condition is not None else None
        ):
            raise ValueError("The prepared operation must match the task condition.")
        if binding is not None:
            if (binding.task_id, binding.task_revision, binding.session_id, binding.customer_id,
                binding.prepared_operation.arguments.tool) != (
                self.task_id, self.revision, self.session_id, self.customer_id, self.tool,
            ):
                raise ValueError("Confirmation must bind to this task revision and owner.")
            if self.prepared_operation is not None and binding.prepared_operation != self.prepared_operation:
                raise ValueError("Confirmation must match the prepared operation.")
            if self.execution is not None and self.execution.operation_id != binding.prepared_operation.operation_id:
                raise ValueError("Execution must reference the prepared operation.")
        return self


class SessionState(Contract):
    session_id: Identifier
    customer_id: Identifier
    version: SessionVersion = 0
    tasks: list[TaskState] = Field(default_factory=list)
    focus: TaskFocus | None = None

    @model_validator(mode="after")
    def check_task_scope(self):
        tasks = {task.task_id: task for task in self.tasks}
        if len(tasks) != len(self.tasks):
            raise ValueError("Task IDs must be unique within a session.")
        if any((task.session_id, task.customer_id) != (self.session_id, self.customer_id) for task in self.tasks):
            raise ValueError("Tasks must belong to the session owner.")
        if self.focus is not None:
            task = tasks.get(self.focus.task_id)
            if task is None or task.revision != self.focus.task_revision:
                raise ValueError("Focus must refer to a task in this snapshot at the same revision.")
        return self
