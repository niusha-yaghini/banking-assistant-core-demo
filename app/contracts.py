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


ToolArguments = BalanceSlots | InstallmentPaymentSlots | MoneyTransferSlots
TOOL_ARGUMENT_MODELS = {
    "balance": BalanceSlots,
    "installment_payment": InstallmentPaymentSlots,
    "money_transfer": MoneyTransferSlots,
}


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


class ToolCallRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    call_id: str
    step: int = Field(gt=0, strict=True)
    tool: ToolName
    arguments: ToolArguments
    status: Literal["selected", "running", "success", "failed", "skipped"]
    result: dict[str, JsonValue] | None

    @field_validator("arguments", mode="before")
    @classmethod
    def validate_arguments(cls, value: object, info: ValidationInfo) -> object:
        tool = info.data.get("tool")
        if tool is None:
            return value  # The tool field already has a validation error.
        return TOOL_ARGUMENT_MODELS[tool].model_validate(value)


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
