from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, JsonValue, StrictStr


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
class TaskRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str
    request_id: str


class BalanceTask(TaskRecord):
    tool: Literal["balance"]
    source: str | None = None


class InstallmentPaymentTask(TaskRecord):
    tool: Literal["installment_payment"]
    destination: str | None = None


class MoneyTransferTask(TaskRecord):
    tool: Literal["money_transfer"]
    amount: str | None = None
    destination: str | None = None


class FailedTask(TaskRecord):
    tool: Literal[None]
    status: Literal["failed"]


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


class ToolSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    text: MessageText
    selected_tool: ToolName | None


class PlannerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_request: UserRequest | None
    chat_history: list[ChatMessage] = Field(max_length=3)
    state: State
    tools_catalog: list[ToolDefinition]
    tools_history: list[ToolSelection]
    experiment: JsonValue


class SessionResponse(BaseModel):
    session_id: str
    messages: list[ChatMessage]
    planner_input: PlannerInput
