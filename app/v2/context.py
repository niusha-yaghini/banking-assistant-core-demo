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


class SelectedInteraction(Contract):
    task_id: Identifier
    field: Identifier
    selected_value: Text | None = None


class ContextState(Contract):
    tasks: list[ContextTask] = Field(default_factory=list)
    focus: TaskFocus | None = None
    selected_interaction: SelectedInteraction | None = None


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

    def model_facing(self):
        interaction = self.state.selected_interaction
        projection = self.model_dump(mode="json", exclude={"experiment"})
        if interaction is None:
            del projection["state"]["selected_interaction"]
        elif interaction.selected_value is None:
            del projection["state"]["selected_interaction"]["selected_value"]
        return projection
