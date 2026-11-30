from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, JsonValue, StrictStr, model_validator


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
SelectionStatus = Literal["selected", "failed"]


class BalanceSlots(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source: str | None = None


class InstallmentPaymentSlots(BaseModel):
    model_config = ConfigDict(extra="forbid")

    destination: str | None = None


class MoneyTransferSlots(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: str | None = None
    destination: str | None = None


class TaskRecord(BaseModel):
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
    slots: dict[str, JsonValue] = Field(max_length=0)


Task = Annotated[
    BalanceTask | InstallmentPaymentTask | MoneyTransferTask | FailedTask,
    Field(discriminator="tool"),
]


class WorkingState(BaseModel):
    session_id: str
    state_version: int = Field(default=0, ge=0)
    active_task_id: str | None = None
    tasks: dict[str, Task] = Field(default_factory=dict)


class ToolDefinition(BaseModel):
    name: ToolName
    description: str


class ToolSelection(BaseModel):
    request_id: str
    task_id: str
    selected_tool: ToolName | None
    status: SelectionStatus

    @model_validator(mode="after")
    def validate_status(self) -> "ToolSelection":
        if (self.selected_tool is None) != (self.status == "failed"):
            raise ValueError("Tool and selection status must agree")
        return self


class PlannerInput(BaseModel):
    user_request: UserRequest | None
    chat_history: list[ChatMessage] = Field(max_length=3)
    working_state: WorkingState
    tools_catalog: list[ToolDefinition]
    tools_history: list[ToolSelection]
    experiment: JsonValue


class SessionResponse(BaseModel):
    session_id: str
    messages: list[ChatMessage]
    planner_input: PlannerInput
