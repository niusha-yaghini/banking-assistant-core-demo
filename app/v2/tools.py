"""Typed native tool declarations, argument validation, and registry."""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Annotated, Generic, Literal, TypeVar
from typing import TYPE_CHECKING

from pydantic import Field, model_validator

from .banking import AuthorizedExecution, ExecutionOutcome, ExecutionStatus
from .conditions import BalanceConditionInput, PendingBalanceCondition
from .contracts import (
    BalanceQuery, BalanceScope, Contract, Identifier, InstallmentStatus, LoanQuery, RequestContext,
    StructuredError, Text, TransferMethod,
)
from .intelligence import ToolDefinition
from .state import ParameterName, PendingInput, TaskRevision, TaskState
from .transaction_history import TransactionInquiryFields, TransactionInquiryResultData, TransactionQuery
from .banking_details import BankingDetailsFields, BankingDetailsResultData

if TYPE_CHECKING:
    from .workflows import VerifiedApproval, WorkflowResult


_FUNDING_REFERENCE = (
    "Identifying funding account or card. Keep meaningful qualifiers, exact IDs, and masked references. "
    "Drop only non-identifying grammar. For an explicit reference to a prior resource, copy the exact value or unique linked_resource ID from recent_references; resolve the intended recent topic before filtering by type. Omit if ambiguous. The backend resolves identity."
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
        description="Complete identifying destination phrase, including any explicitly stated card or account qualifier. "
        "For «به کارت علی رضایی» use «کارت علی رضایی»; for «به حساب علی رضایی» use «حساب علی رضایی». "
        "Never reduce a qualified destination to a bare name, even if transfer_method is known. "
        "Do not infer transfer_method from destination wording. "
        "Preserve exact canonical recipient or destination IDs and historical references. Use the user's name wording "
        "when several recipients may match. For a bound registration interaction, "
        "use only the selected recipient value with task_id. During DESTINATION_REGISTRATION_CONSENT, use "
        "REGISTER_DESTINATION or DECLINE_DESTINATION with task_id for clear consent or refusal.",
    )
    transfer_method: TransferMethod | None = Field(
        default=None,
        description="Explicitly selected rail only: کارت به کارت/CARD_TO_CARD, پایا/PAYA, ساتنا/SATNA, "
        "انتقال داخلی or حساب به حساب/INTERNAL_TRANSFER, or a valid bound choice/reference. "
        "Omit when unspecified, even for transfers from a card to a card or from an account to an account. "
        "Source and recipient types never establish the method. Do not guess or repeat unchanged fields.",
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


_CLARIFY = "Existing editable task only: request alternatives for one field with its exact task_id and no other parameter values. Omit for new tasks; omit unknown values instead."
EDIT_FIELD_MENU = "editable_fields"


class BusinessTaskInput(Contract):
    task_id: Identifier | None = Field(default=None, description="Exact editable task ID. Omit to start a new task.")
    clarify: ParameterName | None = Field(default=None, description=_CLARIFY)

    def parameter_values(self):
        return self.model_dump(exclude={"task_id", "clarify", "condition", "balance_relation"}, exclude_none=True)

    @model_validator(mode="after")
    def check_clarification(self):
        if self.clarify is not None and (
            self.task_id is None or self.parameter_values()
            or (self.clarify != EDIT_FIELD_MENU and self.clarify not in type(self).model_fields)
        ):
            raise ValueError("Clarification requires an existing task and one applicable field without parameter values.")
        return self


class LoanInquiryInput(LoanInquiryFields, BusinessTaskInput):
    clarify: Literal["query_type", "loan_reference", "installment_status", "installment_reference"] | None = Field(
        default=None, description=_CLARIFY,
    )


class TransactionInquiryInput(TransactionInquiryFields, BusinessTaskInput):
    query_type: Literal[TransactionQuery, "DECLINE_INQUIRY"] | None = Field(
        default=None, description="Explicit result shape. Use LIST_WITH_TOTAL for income/spending reports. "
        "Omit when only a time filter is stated and transaction intent is unclear; this requests clarification. "
        "For pending TRANSACTION_INTENT_CONFIRMATION use LIST on acceptance or DECLINE_INQUIRY on refusal, "
        "with the exact task_id. DECLINE_INQUIRY is a response to that question, not a query type.",
    )
    clarify: Literal["query_type", "source_type", "source_reference", "period", "days", "start_date", "end_date",
                     "date_calendar", "direction", "min_amount", "max_amount"] | None = Field(default=None, description=_CLARIFY)

    @model_validator(mode="after")
    def check_inquiry_decline(self):
        if self.query_type == "DECLINE_INQUIRY" and (
            self.task_id is None or self.clarify is not None
            or self.parameter_values() != {"query_type": "DECLINE_INQUIRY"}
        ):
            raise ValueError("Declining an inquiry requires only its exact task ID and decline choice.")
        return self


class BankingDetailsInput(BankingDetailsFields, BusinessTaskInput):
    clarify: Literal["query_type", "source_type", "source_reference"] | None = Field(default=None, description=_CLARIFY)


class BalanceInput(BalanceFields, BusinessTaskInput):
    clarify: Literal["query_type", "source_type", "source_reference"] | None = Field(default=None, description=_CLARIFY)


class FinancialTaskInput(BusinessTaskInput):
    balance_relation: Literal["INDEPENDENT"] | None = Field(
        default=None,
        description="When the same response also includes a balance inquiry, set INDEPENDENT only if the user "
        "requests this financial operation regardless of the inquiry result. Omit for a conditional, unclear, "
        "or unsupported dependency, and for standalone requests. This is batch metadata, not a funding "
        "selection, approval, or removal of any existing task condition.",
    )


class MoneyTransferInput(TransferFields, FinancialTaskInput):
    condition: BalanceConditionInput | None = Field(
        default=None, description="Required for a new transfer conditional on a balance result. "
        "Do not combine with balance_relation=INDEPENDENT. An unconditional transfer with a separate "
        "balance inquiry uses balance_relation=INDEPENDENT instead.",
    )
    clarify: Literal["amount", "recipient", "transfer_method", "source", "editable_fields"] | None = Field(
        default=None, description=_CLARIFY + " Use editable_fields for a structured Edit action.",
    )

    @model_validator(mode="after")
    def new_condition_only(self):
        if self.condition is not None and self.balance_relation is not None:
            raise ValueError("An independent operation cannot declare a balance predicate.")
        if self.condition is not None and (self.task_id is not None or self.clarify is not None):
            raise ValueError("A condition must accompany a new transfer.")
        return self


class InstallmentPaymentInput(InstallmentFields, FinancialTaskInput):
    clarify: Literal["loan_reference", "installment_reference", "source_reference", "editable_fields"] | None = Field(
        default=None, description=_CLARIFY + " Use editable_fields for a structured Edit action.",
    )


class TaskReferenceInput(Contract):
    task_id: Identifier = Field(description="Exact task ID from State explicitly targeted for confirmation or cancellation.")


class ConversationType(StrEnum):
    UNSUPPORTED_LANGUAGE = "UNSUPPORTED_LANGUAGE"
    GREETING = "GREETING"
    WELLBEING_INQUIRY = "WELLBEING_INQUIRY"
    FAREWELL = "FAREWELL"
    GRATITUDE = "GRATITUDE"
    INTRODUCTION = "INTRODUCTION"
    CAPABILITIES = "CAPABILITIES"


class ConversationInput(Contract):
    type: ConversationType = Field(
        strict=False, description="Non-Persian takes precedence. GREETING is a salutation alone; WELLBEING_INQUIRY asks how Niusha is and includes any accompanying greeting. Never emit both types together.",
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
    | ConversationResultData | TransactionInquiryResultData | BankingDetailsResultData,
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
        pending_condition: PendingBalanceCondition | None = None,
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
        BaseTool("balance", "Read current account or card balances, including totals and itemized lists.",
                 BalanceInput, BalanceResultData, ToolMetadata("read", capability_label="استعلام موجودی حساب و کارت")),
        BaseTool("money_transfer", "Prepare a money transfer.",
                 MoneyTransferInput, TransferResultData, ToolMetadata("financial_workflow", True, "انتقال وجه")),
        BaseTool("installment_payment", "Prepare payment of a loan installment.",
                 InstallmentPaymentInput, InstallmentResultData, ToolMetadata("financial_workflow", True, "پرداخت قسط")),
        BaseTool("loan_inquiry", "Read loan, debt, and installment information.",
                 LoanInquiryInput, LoanInquiryResultData, ToolMetadata("read", capability_label="استعلام وام و اقساط")),
        BaseTool("transaction_inquiry", "Read posted transactions: latest, lists, counts or totals. "
                 "Use date, direction and amount filters only as requested.",
                 TransactionInquiryInput, TransactionInquiryResultData, ToolMetadata("read", capability_label="گردش حساب و کارت")),
        BaseTool("banking_details", "Read details of an owned account or card, including a requested identifier or expiry. "
                 "Use for resource display requests, not transaction history or standalone balance inquiries.",
                 BankingDetailsInput, BankingDetailsResultData, ToolMetadata("read", capability_label="مشاهده جزئیات حساب و کارت")),
        BaseTool("confirm_task", "Propose confirmation of the targeted task after explicit user approval of its "
                 "previously presented operation summary. The backend independently verifies authorization.",
                 TaskReferenceInput, TaskActionResultData, ToolMetadata("task_management", True)),
        BaseTool("cancel_task", "Propose cancellation only when the user explicitly requests cancellation of that "
                 "existing task. Negation alone does not establish cancellation.",
                 TaskReferenceInput, TaskActionResultData, ToolMetadata("task_management")),
        BaseTool("conversation", "Handle a routine social interaction or capability inquiry. Select the type based on "
                 "the user's intended meaning. Required also for a social act accompanying a banking request; emit both this call and the applicable banking call(s) in the same response. Never discard a greeting because banking is the main intent. Combine a greeting and wellbeing inquiry into one WELLBEING_INQUIRY call; do not duplicate social types.",
                 ConversationInput, ConversationResultData, ToolMetadata("stateless")),
    )
    for tool in tools:
        registry.register(tool)
    return registry
