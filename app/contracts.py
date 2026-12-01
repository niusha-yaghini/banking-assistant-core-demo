from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, JsonValue, StrictStr, ValidationInfo, field_serializer, field_validator


def require_nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("Message must contain non-whitespace characters")
    return value


MessageText = Annotated[StrictStr, AfterValidator(require_nonblank)]


class MessageSubmission(BaseModel):
    message: MessageText


class UserRequest(MessageSubmission):
    request_id: str
    locale: str = "fa-IR"


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


ToolName = Literal["balance", "installment_payment", "money_transfer"]


class StrictContract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class BalanceSlots(StrictContract):
    source_type: Literal["account", "card"] | None
    source_reference: MessageText | None


class InstallmentPaymentSlots(StrictContract):
    loan_reference: MessageText | None
    installment_reference: MessageText | None
    source_reference: MessageText | None


class TransferAmount(StrictContract):
    raw_text: MessageText
    number_text: MessageText | None
    digit: int | None
    unit_text: MessageText | None
    unit: Literal["rial", "toman"] | None
    scale: Literal[1, 1000, 1000000] | None
    normalized_amount: int | None = Field(gt=0)
    amount_rial: int | None = Field(gt=0)
    status: Literal["MENTIONED", "MISSING_NUMBER", "MISSING_UNIT", "AMBIGUOUS_SCALE", "RESOLVED", "INVALID"]


class MoneyTransferSlots(StrictContract):
    amount: TransferAmount | None
    transfer_method: Literal["card", "account", "recipient"] | None
    source_reference: MessageText | None
    recipient_name: MessageText | None
    destination_reference: MessageText | None


class BalanceArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str | None = Field(
        description="The account or card referred to by the user. Use null when unspecified."
    )


class InstallmentPaymentArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    destination: str | None = Field(
        description="The loan or installment referred to by the user. Use null when unspecified."
    )


class MoneyTransferArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: str | None = Field(
        description="The raw monetary amount expressed by the user, including its unit when provided."
    )
    destination: str | None = Field(description="The intended recipient or destination.")


ToolArguments = BalanceArguments | InstallmentPaymentArguments | MoneyTransferArguments
TOOL_ARGUMENT_MODELS = {
    "balance": BalanceArguments,
    "installment_payment": InstallmentPaymentArguments,
    "money_transfer": MoneyTransferArguments,
}


def validate_tool_arguments(value: object, info: ValidationInfo) -> object:
    tool = info.data.get("tool")
    if tool is None:
        return value  # The tool field already has a validation error.
    return TOOL_ARGUMENT_MODELS[tool].model_validate(value)


class FinalAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["FINAL_ANSWER"]
    message: MessageText


class ToolRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["TOOL_REQUEST"]
    tool: ToolName
    arguments: ToolArguments

    _validate_arguments = field_validator("arguments", mode="before")(validate_tool_arguments)


LegacyDecision = Annotated[FinalAnswer | ToolRequest, Field(discriminator="type")]

SlotName = Literal[
    "source_type", "source_reference", "loan_reference", "installment_reference",
    "amount", "transfer_method", "recipient_name", "destination_reference",
]
ClarificationTarget = SlotName | Literal["amount.number", "amount.unit", "amount.scale"]
TaskStatus = Literal["COLLECTING_SLOTS", "READY", "SELECTED", "CANCELLED"]
TaskSlots = BalanceSlots | InstallmentPaymentSlots | MoneyTransferSlots
TASK_SLOT_MODELS = {
    "balance": BalanceSlots,
    "installment_payment": InstallmentPaymentSlots,
    "money_transfer": MoneyTransferSlots,
}


def validate_task_slots(value: object, info: ValidationInfo) -> object:
    tool = info.data.get("tool")
    return TASK_SLOT_MODELS[tool].model_validate(value) if tool is not None else value


class TaskRecord(StrictContract):
    task_id: str
    request_id: str
    status: TaskStatus
    required_slots: list[SlotName]
    missing_slots: list[ClarificationTarget]
    ambiguous_slots: list[ClarificationTarget] = Field(default_factory=list)
    awaiting_clarification_slot: ClarificationTarget | None
    state_version: int = Field(ge=1)
    verification: Literal["UNVERIFIED"] = "UNVERIFIED"
    amount_evidence: list["AmountEvidence"] = Field(default_factory=list)


class AmountEvidence(StrictContract):
    request_id: str
    text: MessageText


class BalanceTask(TaskRecord):
    tool: Literal["balance"]
    slots: BalanceSlots


class InstallmentPaymentTask(TaskRecord):
    tool: Literal["installment_payment"]
    slots: InstallmentPaymentSlots


class MoneyTransferTask(TaskRecord):
    tool: Literal["money_transfer"]
    slots: MoneyTransferSlots


Task = Annotated[
    BalanceTask | InstallmentPaymentTask | MoneyTransferTask,
    Field(discriminator="tool"),
]


class State(StrictContract):
    version: int = Field(default=0, ge=0)
    tasks: list[Task] = Field(default_factory=list)


class StateProposal(StrictContract):
    expected_version: int = Field(ge=0)


class TaskSlotsProposal(StateProposal):
    tool: ToolName
    slots: TaskSlots

    _validate_slots = field_validator("slots", mode="before")(validate_task_slots)


class CreateTask(TaskSlotsProposal):
    operation: Literal["CREATE_TASK"]


class UpdateTask(TaskSlotsProposal):
    operation: Literal["UPDATE_TASK"]
    task_id: MessageText


class CancelTask(StateProposal):
    operation: Literal["CANCEL_TASK"]
    task_id: MessageText


class NoChange(StateProposal):
    operation: Literal["NO_CHANGE"]


class SelectTool(StrictContract):
    type: Literal["TOOL_REQUEST"]
    tool: ToolName


class AskClarification(StrictContract):
    type: Literal["ASK_CLARIFICATION"]
    slot: ClarificationTarget


class SocialResponse(StrictContract):
    type: Literal["SOCIAL_RESPONSE"]
    response_id: Literal["greeting", "thanks", "goodbye"] = Field(
        description="For a social turn only. Use greeting for greetings, thanks for gratitude, "
        "and goodbye only for an actual farewell.",
    )


class UnsupportedRequest(StrictContract):
    type: Literal["UNSUPPORTED_REQUEST"]


class CancelDecision(StrictContract):
    type: Literal["CANCEL_TASK"]


class Understanding(StrictContract):
    classification: Literal["BANKING", "SOCIAL", "UNSUPPORTED", "CANCELLATION"]
    banking_intent: ToolName | None


class EntityEvidence(StrictContract):
    slot: ClarificationTarget
    source: Literal["CURRENT_MESSAGE", "PRIOR_STATE", "INFERRED"]
    text: MessageText | None
    start: int | None = Field(ge=0)
    end: int | None = Field(ge=0)


class PlannerOutput(StrictContract):
    understanding: Understanding
    entities: list[EntityEvidence] = Field(max_length=16)
    state_update: Annotated[CreateTask | UpdateTask | CancelTask | NoChange, Field(discriminator="operation")]
    decision: Annotated[
        SelectTool | AskClarification | SocialResponse | UnsupportedRequest | CancelDecision,
        Field(discriminator="type"),
    ]


class SparseSlots(StrictContract):
    source_type: Literal["account", "card"] | None = None
    source_reference: MessageText | None = None
    loan_reference: MessageText | None = None
    installment_reference: MessageText | None = None
    amount: MessageText | None = None
    transfer_method: Literal["card", "account", "recipient"] | None = None
    recipient_name: MessageText | None = None
    destination_reference: MessageText | None = None


class CompactProposal(StrictContract):
    action: Literal["CALL_TOOL", "ASK_USER", "RESPOND", "CANCEL_TASK"]
    tool: ToolName | None = None
    task_id: MessageText | None = None
    slots: SparseSlots | None = None
    target: ClarificationTarget | None = None
    question: Annotated[MessageText, Field(max_length=160)] | None = None
    response: Literal["greeting", "thanks", "goodbye", "unsupported"] | None = None


class ToolDefinition(BaseModel):
    name: ToolName
    description: str
    parameters: dict[str, JsonValue]


class ToolCallRecord(StrictContract):
    call_id: str
    step: int = Field(gt=0, strict=True)
    tool: ToolName
    arguments: TaskSlots
    status: Literal["selected", "running", "success", "failed", "skipped"]
    result: dict[str, JsonValue] | None

    _validate_arguments = field_validator("arguments", mode="before")(validate_task_slots)


class RequestToolHistory(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    text: MessageText
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)


class PlannerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_request: UserRequest | None
    chat_history: list[ChatMessage] = Field(max_length=3)
    state: State
    tools_catalog: list[ToolDefinition]
    tools_history: list[RequestToolHistory]
    experiment: JsonValue


class SessionResponse(BaseModel):
    session_id: str
    messages: list[ChatMessage]
    planner_input: PlannerInput
    full_tools_history: list[RequestToolHistory]
    inference: "InferenceInspection | None" = None
    synthetic_development_mode: bool = False
    acknowledgement_required: bool = False


class InferenceInspection(BaseModel):
    pre_inference: PlannerInput
    output: PlannerOutput
    diagnostics: dict[str, JsonValue]
    compact_proposal: CompactProposal | None = None
    committed_task: Task | None = None

    @field_serializer("compact_proposal")
    def serialize_compact_proposal(self, proposal: CompactProposal | None) -> dict | None:
        return proposal.model_dump(exclude_unset=True) if proposal is not None else None


class InteractiveSubmission(MessageSubmission):
    acknowledge_synthetic: bool = Field(default=False, strict=True)
