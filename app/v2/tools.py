"""Typed native tool declarations, argument validation, and registry."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Generic, Literal, TypeVar
from typing import TYPE_CHECKING

from pydantic import Field, model_validator

from .banking import AuthorizedExecution, ExecutionOutcome, ExecutionStatus
from .contracts import Contract, Identifier, RequestContext, SourceType, StructuredError, Text, TransferMethod
from .intelligence import ToolDefinition
from .state import PendingInput, TaskRevision, TaskState

if TYPE_CHECKING:
    from .workflows import VerifiedApproval, WorkflowResult


class BalanceFields(Contract):
    source_type: SourceType | None = None
    source_reference: Text | None = None


class TransferFields(Contract):
    amount: Text | None = Field(default=None, description="Verbatim monetary phrase including any stated unit and scale.")
    recipient: Text | None = Field(default=None, description="User-provided recipient or destination reference.")
    transfer_method: TransferMethod | None = Field(default=None, description="Explicitly selected rail. A destination card reference alone does not select a rail.")
    source: Text | None = None


class InstallmentFields(Contract):
    loan_reference: Text | None = None
    installment_reference: Text | None = None
    source_reference: Text | None = None


class BalanceInput(BalanceFields):
    task_id: Identifier | None = None


class MoneyTransferInput(TransferFields):
    task_id: Identifier | None = None


class InstallmentPaymentInput(InstallmentFields):
    task_id: Identifier | None = None


class BalanceChanges(BalanceFields):
    tool: Literal["balance"]


class TransferChanges(TransferFields):
    tool: Literal["money_transfer"]


class InstallmentChanges(InstallmentFields):
    tool: Literal["installment_payment"]


TaskChanges = Annotated[BalanceChanges | TransferChanges | InstallmentChanges, Field(discriminator="tool")]


class UpdateTaskInput(Contract):
    task_id: Identifier
    changes: TaskChanges

    @model_validator(mode="after")
    def require_change(self):
        if not self.changes.model_dump(exclude={"tool"}, exclude_none=True):
            raise ValueError("Provide at least one editable value.")
        return self


class TaskReferenceInput(Contract):
    task_id: Identifier


class ToolResultStatus(StrEnum):
    NEEDS_INPUT = "NEEDS_INPUT"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    NEEDS_CONFIRMATION = "NEEDS_CONFIRMATION"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"


class BalanceResultData(Contract):
    kind: Literal["balance"] = "balance"
    source_label: Text
    balance_rial: int


class TransferResultData(Contract):
    kind: Literal["money_transfer"] = "money_transfer"
    execution: ExecutionOutcome


class InstallmentResultData(Contract):
    kind: Literal["installment_payment"] = "installment_payment"
    execution: ExecutionOutcome


class TaskActionResultData(Contract):
    kind: Literal["task_action"] = "task_action"
    execution: ExecutionOutcome | None = None
    balance: BalanceResultData | None = None


ToolResultData = Annotated[
    BalanceResultData | TransferResultData | InstallmentResultData | TaskActionResultData, Field(discriminator="kind"),
]
InputT = TypeVar("InputT", bound=Contract)
OutputT = TypeVar("OutputT", bound=Contract)


class ConfirmationRequirement(Contract):
    confirmation_id: Identifier | None = None
    task_revision: TaskRevision | None = None
    prepared_operation_id: Identifier | None = None

    @model_validator(mode="after")
    def check_reference(self):
        if (self.confirmation_id is None) != (self.task_revision is None):
            raise ValueError("A presented confirmation requires its revision.")
        if self.confirmation_id is None and self.prepared_operation_id is None:
            raise ValueError("A preparation requires an operation reference.")
        return self


class ToolResult(Contract, Generic[OutputT]):
    call_id: Identifier
    tool: Identifier
    task_id: Identifier | None = None
    status: ToolResultStatus
    data: OutputT | None = None
    required_inputs: list[PendingInput] = Field(default_factory=list)
    confirmation: ConfirmationRequirement | None = None
    error: StructuredError | None = None

    @model_validator(mode="after")
    def check_execution_outcome(self):
        needs_confirmation = self.status == ToolResultStatus.NEEDS_CONFIRMATION
        if needs_confirmation != (self.confirmation is not None) or (needs_confirmation and self.task_id is None):
            raise ValueError("A confirmation requirement belongs to a task awaiting confirmation.")
        execution = getattr(self.data, "execution", None)
        unresolved = execution is not None and execution.status in (ExecutionStatus.PENDING, ExecutionStatus.UNKNOWN)
        if unresolved != (self.status == ToolResultStatus.RECONCILIATION_REQUIRED):
            raise ValueError("An unresolved execution requires a reconciliation result.")
        if execution is not None and self.status == ToolResultStatus.COMPLETED and execution.status != ExecutionStatus.SUCCEEDED:
            raise ValueError("A completed financial result requires verified success.")
        return self


@dataclass(frozen=True)
class ToolMetadata:
    effect: Literal["read", "financial_workflow", "task_management"]
    may_require_confirmation: bool = False


@dataclass(frozen=True)
class BaseTool(Generic[InputT, OutputT]):
    name: Identifier
    description: Text
    input_model: type[InputT]
    output_model: type[OutputT]
    metadata: ToolMetadata

    def get_definition(self) -> ToolDefinition:
        return ToolDefinition(
            name=self.name, description=self.description, parameters=self.input_model.model_json_schema(),
        )

    def validate_arguments(self, arguments: object) -> InputT:
        return self.input_model.model_validate(arguments)

    def invoke(
        self, arguments: InputT, context: RequestContext, *, call_id: Identifier,
        task: TaskState | None = None, new_task_id: Identifier | None = None,
        approval: "VerifiedApproval | None" = None, authorization: AuthorizedExecution | None = None,
    ) -> "WorkflowResult":
        raise NotImplementedError("A tool declaration requires an executable workflow binding.")


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name}")
        # Validate the declaration at registration, before it becomes model-visible.
        tool.get_definition()
        self._tools[tool.name] = tool

    def get(self, name: str) -> BaseTool:
        return self._tools[name]

    def tools(self) -> tuple[BaseTool, ...]:
        return tuple(self._tools.values())

    def definitions(self) -> tuple[ToolDefinition, ...]:
        return tuple(tool.get_definition() for tool in self.tools())


def initial_registry() -> ToolRegistry:
    registry = ToolRegistry()
    tools = (
        BaseTool("balance", "Start a balance inquiry or fill missing information using an existing task ID.",
                 BalanceInput, BalanceResultData, ToolMetadata("read")),
        BaseTool("money_transfer", "Start a transfer or fill missing information using an existing task ID. A recipient reference does not select a transfer method.",
                 MoneyTransferInput, TransferResultData, ToolMetadata("financial_workflow", True)),
        BaseTool("installment_payment", "Start an installment payment task or fill missing information using an existing task ID.",
                 InstallmentPaymentInput, InstallmentResultData, ToolMetadata("financial_workflow", True)),
        BaseTool("update_task", "Request an explicit correction to editable input on an existing task.",
                 UpdateTaskInput, TaskActionResultData, ToolMetadata("task_management")),
        BaseTool("confirm_task", "Propose confirmation of a previously presented summary for an existing task. This does not authorize execution.",
                 TaskReferenceInput, TaskActionResultData, ToolMetadata("task_management", True)),
        BaseTool("cancel_task", "Request cancellation of an existing task.",
                 TaskReferenceInput, TaskActionResultData, ToolMetadata("task_management")),
    )
    for tool in tools:
        registry.register(tool)
    return registry
