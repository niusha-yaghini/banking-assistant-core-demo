"""Typed native tool declarations, argument validation, and registry."""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Annotated, Generic, Literal, TypeVar
from typing import TYPE_CHECKING

from pydantic import Field, model_validator

from .banking import AuthorizedExecution, ExecutionOutcome, ExecutionStatus
from .contracts import (
    BalanceQuery, BalanceScope, Contract, Identifier, InstallmentStatus, LoanQuery, RequestContext,
    StructuredError, Text, TransferMethod,
)
from .intelligence import ToolDefinition
from .state import EDITABLE_PARAMETERS, ParameterName, PendingInput, TaskRevision, TaskState

if TYPE_CHECKING:
    from .workflows import VerifiedApproval, WorkflowResult


_FUNDING_REFERENCE = (
    "Identifying funding account or card. Keep meaningful qualifiers, exact IDs, and masked references. "
    "Drop only non-identifying grammar. The backend resolves identity."
)


class BalanceFields(Contract):
    query_type: BalanceQuery | None = Field(
        default=None, description="SINGLE reads one account or card and is the default. TOTAL requests an aggregate. "
        "LIST requests itemized balances. Use TOTAL or LIST for the requested scope, including an aggregate follow-up "
        "on a pending balance task. Omit source_reference for TOTAL and LIST.",
    )
    source_type: BalanceScope | None = Field(
        default=None, description="Account or card, when established by the request or the targeted task. Omit if unknown. "
        "Use combined for explicit account-and-card TOTAL or LIST scope.",
    )
    source_reference: Text | None = Field(
        default=None,
        description="Account or card name, alias, exact ID, or masked reference. Prefer a concise base, dropping "
        "non-identifying possessive and conversational grammar. Keep identifying qualifiers. "
        "The backend resolves identity and existence.",
    )


class TransferFields(Contract):
    amount: Text | None = Field(
        default=None,
        description="Original monetary phrase, including its stated amount, unit, scale, and ambiguity. Do not "
        "calculate, convert, reinterpret, or guess it.",
    )
    recipient: Text | None = Field(
        default=None,
        description="Identifying recipient or destination. Preserve exact personal names, identifiers, and "
        "card or account qualifiers that identify the destination.",
    )
    transfer_method: TransferMethod | None = Field(
        default=None,
        description="Transfer method enum when established by the request or targeted task. Recipient and funding "
        "account or card references alone do not establish the method.",
    )
    source: Text | None = Field(default=None, description=_FUNDING_REFERENCE)


class InstallmentFields(Contract):
    loan_reference: Text | None = Field(
        default=None,
        description="Identifying loan name, alias, or exact identifier. Keep distinctions between loans and remove "
        "only non-identifying grammar.",
    )
    installment_reference: Text | None = Field(
        default=None,
        description="Identifying installment date, number, ordinal, or exact identifier. Preserve relevant wording "
        "and do not reinterpret dates or derive identifiers.",
    )
    source_reference: Text | None = Field(default=None, description=_FUNDING_REFERENCE)


class LoanInquiryFields(Contract):
    query_type: LoanQuery | None = Field(
        default=None,
        description="Select the requested read: list or count all loans or loans with remaining debt, specific loan "
        "debt or total loan debt, list or count installments, next unpaid installment, or details of an identified "
        "installment. Remaining debt and unpaid installments do not imply overdue. Omit only when the query is unclear.",
    )
    loan_reference: Text | None = Field(
        default=None, description="Specific loan name, alias, or exact reference if requested. Required for LOAN_DEBT. "
        "Omit for a customer-wide query.",
    )
    installment_status: InstallmentStatus | None = Field(
        default=None, description="For LIST_INSTALLMENTS or COUNT_INSTALLMENTS only. PAID or UNPAID when requested. "
        "Omit for all statuses. NEXT_UNPAID_INSTALLMENT already implies UNPAID.",
    )
    installment_reference: Text | None = Field(
        default=None, description="For INSTALLMENT_DETAILS only. Preserve the requested due date or exact installment "
        "identifier. Use NEXT_UNPAID_INSTALLMENT for the next amount or due date.",
    )


class LoanInquiryInput(LoanInquiryFields):
    task_id: Identifier | None = Field(default=None, description="Exact existing loan inquiry task ID. Omit for a new inquiry.")


class BalanceInput(BalanceFields):
    task_id: Identifier | None = Field(default=None, description="Exact targeted balance task ID from State. Omit for a new inquiry.")


class MoneyTransferInput(TransferFields):
    task_id: Identifier | None = Field(
        default=None,
        description="Exact targeted money transfer task ID from State. Omit for a new transfer.",
    )


class InstallmentPaymentInput(InstallmentFields):
    task_id: Identifier | None = Field(default=None, description="Exact targeted installment payment task ID from State. Omit for a new payment.")


class BalanceChanges(BalanceFields):
    tool: Literal["balance"] = Field(description="The existing task's tool, balance.")


class TransferChanges(TransferFields):
    tool: Literal["money_transfer"] = Field(description="The existing task's tool, money_transfer.")


class InstallmentChanges(InstallmentFields):
    tool: Literal["installment_payment"] = Field(description="The existing task's tool, installment_payment.")


class LoanInquiryChanges(LoanInquiryFields):
    tool: Literal["loan_inquiry"] = Field(description="The existing read-only loan inquiry task, loan_inquiry.")


TaskChanges = Annotated[
    BalanceChanges | TransferChanges | InstallmentChanges | LoanInquiryChanges, Field(discriminator="tool"),
]


class ParameterChanges(TransferFields, InstallmentFields, BalanceFields):
    query_type: BalanceQuery | LoanQuery | None = Field(
        default=None, description="A balance or loan query type supported by the targeted task.",
    )
    installment_status: InstallmentStatus | None = Field(default=None, description="Loan inquiry installment status.")


_TASK_CHANGE_MODELS = {
    "balance": BalanceChanges, "money_transfer": TransferChanges,
    "installment_payment": InstallmentChanges, "loan_inquiry": LoanInquiryChanges,
}


class UpdateTaskInput(Contract):
    task_id: Identifier = Field(description="Exact targeted task ID from State for the requested correction.")
    changes: ParameterChanges | None = Field(
        default=None, description="Object of explicitly changed established parameters only. Omit unchanged fields and do not include a tool discriminator. Not for structured field selections.",
    )
    restore: dict[ParameterName, TaskRevision] | None = Field(
        default=None, description="Map editable parameters to explicitly selected historical revisions on this task.",
    )
    clarify: ParameterName | None = Field(
        default=None, description="Offer current alternatives for this parameter when the intended choice is unclear.",
    )

    @model_validator(mode="after")
    def require_change(self):
        changes = self.new_values()
        if self.clarify and (changes or self.restore):
            raise ValueError("Clarify a parameter separately from changing or restoring it.")
        if not changes and not self.restore and not self.clarify:
            raise ValueError("Provide at least one change or restoration.")
        if any(value is None for value in changes.values()):
            raise ValueError("Supply non-null values for changed parameters.")
        if changes.keys() & (self.restore or {}).keys():
            raise ValueError("A parameter cannot be changed and restored together.")
        return self

    def new_values(self):
        return self.changes.model_dump(exclude_unset=True) if self.changes else {}

    def new_changes(self, task: TaskState):
        return _TASK_CHANGE_MODELS[task.tool].model_validate({"tool": task.tool, **self.new_values()})

    def amendment(self, task: TaskState):
        values = self.new_values()
        fields = values.keys() | (self.restore or {}).keys() | ({self.clarify} if self.clarify else set())
        if fields - set(EDITABLE_PARAMETERS[task.tool]):
            raise ValueError("Unsupported task parameter.")
        restored = {}
        for field, revision in (self.restore or {}).items():
            entries = task.parameter_history.get(field, [])
            entry = next((item for item in entries[:-1] if item.revision == revision), None)
            if entry is None or entry.value is None or entry.status not in {"VALIDATED", "UNRESOLVED"}:
                raise ValueError("Historical parameter is unavailable for restoration.")
            restored[field] = entry
        values.update({field: entry.value for field, entry in restored.items()})
        return _TASK_CHANGE_MODELS[task.tool].model_validate({"tool": task.tool, **values}), restored


class TaskReferenceInput(Contract):
    task_id: Identifier = Field(description="Exact task ID from State explicitly targeted for confirmation or cancellation.")


class ConversationType(StrEnum):
    GREETING = "GREETING"
    FAREWELL = "FAREWELL"
    GRATITUDE = "GRATITUDE"
    INTRODUCTION = "INTRODUCTION"
    CAPABILITIES = "CAPABILITIES"


class ConversationInput(Contract):
    type: ConversationType = Field(
        strict=False, description="Routine conversational interaction type selected from the user's intended meaning.",
    )


class ToolResultStatus(StrEnum):
    NEEDS_INPUT = "NEEDS_INPUT"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"
    NEEDS_CONFIRMATION = "NEEDS_CONFIRMATION"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"


class BalanceItem(Contract):
    label: Text
    balance_rial: int


class BalanceResultData(Contract):
    kind: Literal["balance"] = "balance"
    source_label: Text
    balance_rial: int
    query_type: BalanceQuery | None = None
    scope: Literal["account", "card", "combined"] | None = None
    resource_count: int | None = Field(default=None, ge=0)
    unique_account_count: int | None = Field(default=None, ge=0)
    excluded_resource_count: int | None = Field(default=None, ge=0)
    items: list[BalanceItem] = Field(default_factory=list)


class LoanInstallmentRow(Contract):
    amount_rial: int = Field(gt=0)
    due_date: date
    status: InstallmentStatus


class LoanInquiryLoan(Contract):
    label: Text
    remaining_debt_rial: int = Field(ge=0)
    loan_id: Identifier | None = None
    installments: list[LoanInstallmentRow] | None = None


class LoanInquiryInstallment(LoanInstallmentRow):
    loan_label: Text


class LoanInquiryResultData(Contract):
    kind: Literal["loan_inquiry"] = "loan_inquiry"
    query_type: LoanQuery
    loan_label: Text | None = None
    installment_status: InstallmentStatus | None = None
    count: int | None = Field(default=None, ge=0)
    debt_rial: int | None = Field(default=None, ge=0)
    loans: list[LoanInquiryLoan] = Field(default_factory=list)
    installments: list[LoanInquiryInstallment] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_result_shape(self):
        query = self.query_type
        debt_query = query in ("LOAN_DEBT", "TOTAL_DEBT")
        if debt_query != (self.debt_rial is not None) or debt_query == (self.count is not None):
            raise ValueError("An inquiry reports either recorded debt or a record count according to its query.")
        if query == "LOAN_DEBT" and self.loan_label is None:
            raise ValueError("A specific debt result requires its loan label.")
        if query in ("LIST_LOANS", "COUNT_LOANS", "LIST_OUTSTANDING_LOANS", "COUNT_OUTSTANDING_LOANS"):
            if self.installments or self.count != len(self.loans):
                raise ValueError("Loan results must match their loan count.")
        elif query in ("LIST_INSTALLMENTS", "INSTALLMENT_DETAILS", "NEXT_UNPAID_INSTALLMENT"):
            if self.loans or self.count != len(self.installments):
                raise ValueError("Installment results must match their installment count.")
        elif self.loans or self.installments:
            raise ValueError("This inquiry result does not carry detailed records.")
        if query == "INSTALLMENT_DETAILS" and self.count != 1:
            raise ValueError("Installment details require a single matched installment.")
        if query == "NEXT_UNPAID_INSTALLMENT" and (
            self.count not in (0, 1) or any(item.status != "UNPAID" for item in self.installments)
        ):
            raise ValueError("The next installment result may only carry one unpaid item.")
        return self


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
    loan_inquiry: LoanInquiryResultData | None = None


class ConversationResultData(Contract):
    kind: Literal["conversation"] = "conversation"
    type: ConversationType
    text: Text


ToolResultData = Annotated[
    BalanceResultData | LoanInquiryResultData | TransferResultData | InstallmentResultData | TaskActionResultData
    | ConversationResultData,
    Field(discriminator="kind"),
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
    effect: Literal["read", "financial_workflow", "task_management", "stateless"]
    may_require_confirmation: bool = False
    capability_label: str | None = None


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
        BaseTool("balance", "Start or continue an inquiry for the current balance of an account or card, even with an "
                 "unspecified source. Use TOTAL for a total and LIST for itemized balances. For aggregates, source_type "
                 "scopes the read to accounts or cards. Omit source_type for combined or unspecified scope. "
                 "Use this tool for bound balance field selections. Transaction retrieval and history are outside this tool.",
                 BalanceInput, BalanceResultData, ToolMetadata("read", capability_label="استعلام موجودی حساب و کارت")),
        BaseTool("money_transfer", "Start or continue an intended money transfer, even if all business fields are "
                 "missing. Fill pending fields and answer clarifications. For a bound field_selection with task_tool=money_transfer, use this tool with the exact task_id "
                 "and selected field/value as a top-level argument, not update_task. The proposal does not authorize execution.",
                 MoneyTransferInput, TransferResultData, ToolMetadata("financial_workflow", True, "انتقال وجه")),
        BaseTool("installment_payment", "Start or continue an intended loan installment payment, even with missing "
                 "loan, installment, or funding details. Use this tool for bound installment_payment field selections and "
                 "pending clarifications. General loan and account inquiries are outside this tool.",
                 InstallmentPaymentInput, InstallmentResultData, ToolMetadata("financial_workflow", True, "پرداخت قسط")),
        BaseTool("loan_inquiry", "Read-only inquiry: list or count loans, count loans with remaining debt, read loan "
                 "debt, list or count paid or unpaid installments, or read an installment's amount and due date. "
                 "Use for requests for information and bound loan_inquiry field selections, never for a payment.",
                 LoanInquiryInput, LoanInquiryResultData, ToolMetadata("read", capability_label="استعلام وام و اقساط")),
        BaseTool("update_task", "Propose an explicit correction to an established value in the targeted task. Use the "
                 "original banking tool to fill missing fields, resolve pending clarifications, or process any structured "
                 "field_selection. Never use update_task for a structured field_selection.",
                 UpdateTaskInput, TaskActionResultData, ToolMetadata("task_management")),
        BaseTool("confirm_task", "Propose confirmation of the targeted task after explicit user approval of its "
                 "previously presented operation summary. The backend independently verifies authorization.",
                 TaskReferenceInput, TaskActionResultData, ToolMetadata("task_management", True)),
        BaseTool("cancel_task", "Propose cancellation only when the user explicitly requests cancellation of that "
                 "existing task. Negation alone does not establish cancellation.",
                 TaskReferenceInput, TaskActionResultData, ToolMetadata("task_management")),
        BaseTool("conversation", "Handle a routine social interaction or capability inquiry. Select the type based on "
                 "the user's intended meaning. Use a separate banking tool for any independent supported banking request.",
                 ConversationInput, ConversationResultData, ToolMetadata("stateless")),
    )
    for tool in tools:
        registry.register(tool)
    return registry
