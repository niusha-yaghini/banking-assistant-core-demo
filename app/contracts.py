from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, JsonValue, StrictStr, ValidationInfo, field_validator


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


class BalanceSlots(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str | None


class InstallmentPaymentSlots(BaseModel):
    model_config = ConfigDict(extra="forbid")
    destination: str | None


class MoneyTransferSlots(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: str | None
    destination: str | None


class EmptySlots(BaseModel):
    model_config = ConfigDict(extra="forbid")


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


PlannerOutput = Annotated[FinalAnswer | ToolRequest, Field(discriminator="type")]


class TaskRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str
    request_id: str


class BalanceTask(TaskRecord):
    tool: Literal["balance"]
    status: Literal["selected"]
    slots: BalanceSlots


class InstallmentPaymentTask(TaskRecord):
    tool: Literal["installment_payment"]
    status: Literal["selected"]
    slots: InstallmentPaymentSlots


class MoneyTransferTask(TaskRecord):
    tool: Literal["money_transfer"]
    status: Literal["selected"]
    slots: MoneyTransferSlots


class FailedTask(TaskRecord):
    tool: Literal[None]
    status: Literal["failed"]
    slots: EmptySlots


Task = Annotated[
    BalanceTask | InstallmentPaymentTask | MoneyTransferTask | FailedTask,
    Field(discriminator="tool"),
]


class State(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tasks: list[Task] = Field(default_factory=list)


class ToolDefinition(BaseModel):
    name: ToolName
    description: str
    parameters: dict[str, JsonValue]


class ToolCallRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    call_id: str
    step: int = Field(gt=0, strict=True)
    tool: ToolName
    arguments: ToolArguments
    status: Literal["selected", "running", "success", "failed", "skipped"]
    result: dict[str, JsonValue] | None

    _validate_arguments = field_validator("arguments", mode="before")(validate_tool_arguments)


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


class InteractiveSubmission(MessageSubmission):
    acknowledge_synthetic: bool = Field(default=False, strict=True)
