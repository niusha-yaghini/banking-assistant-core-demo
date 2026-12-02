"""Logical context agreed by the architecture, separate from the provider request."""

from pydantic import Field, JsonValue

from .contracts import BankingTool, Contract, Identifier, Text
from .intelligence import LLMMessage, ToolDefinition
from .state import TaskFocus, TaskRevision, TaskStatus
from .tools import ToolResultStatus


class ContextTask(Contract):
    task_id: Identifier
    tool: BankingTool
    revision: TaskRevision
    status: TaskStatus
    awaiting_fields: list[Identifier] = Field(default_factory=list)


class ContextState(Contract):
    tasks: list[ContextTask] = Field(default_factory=list)
    focus: TaskFocus | None = None


class ContextToolOutcome(Contract):
    call_id: Identifier
    tool: Identifier
    task_id: Identifier | None = None
    status: ToolResultStatus
    awaiting_fields: list[Identifier] = Field(default_factory=list)


class AgentContext(Contract):
    user_request: Text
    chat_history: list[LLMMessage] = Field(default_factory=list)
    state: ContextState = Field(default_factory=ContextState)
    tools_catalog: list[ToolDefinition] = Field(default_factory=list)
    tools_history: list[ContextToolOutcome] = Field(default_factory=list)
    experiment: dict[str, JsonValue] | None = None
