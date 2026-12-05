"""Logical context and allowlisted projections for model-facing task data."""

import re
from datetime import datetime
from typing import Literal

from pydantic import Field, JsonValue

from .banking import ExecutionStatus
from .contracts import BankingTool, Contract, Identifier, Text
from .intelligence import LLMMessage, ToolDefinition
from .state import SessionState, TaskRevision, TaskStatus
from .storage import ChatRecord, ToolHistoryRecord
from .task_manager import EDITABLE
from .tools import BalanceResultData, ToolResultStatus


_COLLECTION_FIELDS = {
    "balance": ("source_type", "source_reference"),
    "money_transfer": ("amount", "recipient", "transfer_method", "source"),
    "installment_payment": ("loan_reference", "installment_reference", "source_reference"),
}
CONFIRMATION_PHRASE_PREFIX = "تأیید عملیات "
_PRESENTATION_REPLY = re.compile(re.escape(CONFIRMATION_PHRASE_PREFIX) + "[a-p]{32}")


def project_chat(chat: tuple[ChatRecord, ...]) -> list[LLMMessage]:
    return [
        LLMMessage(
            role=item.role,
            content="تأیید عملیات [کد حذف شد]"
            if item.role == "user" and _PRESENTATION_REPLY.fullmatch(item.content) else item.content,
        )
        for item in chat[-6:]
    ]


class ContextPendingInput(Contract):
    field: Identifier
    reason: Identifier


class ContextTask(Contract):
    task_id: Identifier
    tool: BankingTool
    revision: TaskRevision
    status: TaskStatus
    eligible_tools: list[Identifier]
    collected_fields: dict[Identifier, Text]
    missing_fields: list[Identifier]
    unresolved_fields: list[Identifier]
    awaiting_fields: list[Identifier] = Field(default_factory=list)
    pending_inputs: list[ContextPendingInput]


class SelectedInteraction(Contract):
    task_id: Identifier
    field: Identifier
    selected_value: Text | None = None
    tool: BankingTool | None = None
    pending_reason: Identifier | None = None


class ContextFocus(Contract):
    task_id: Identifier
    awaiting_field: Identifier


class ContextUnresolvedOperation(Contract):
    tool: BankingTool
    status: TaskStatus
    execution_status: ExecutionStatus | None = None


class ContextState(Contract):
    tasks: list[ContextTask] = Field(default_factory=list)
    focus: ContextFocus | None = None
    selected_interaction: SelectedInteraction | None = None
    unresolved_operations: list[ContextUnresolvedOperation] = Field(default_factory=list)


class ContextToolOutcome(Contract):
    tool: Identifier
    status: ToolResultStatus
    scope: Literal["historical"] = "historical"
    result: dict[str, JsonValue] | None = None
    error_code: Identifier | None = None


def project_state(state: SessionState, interaction: SelectedInteraction | None, now: datetime) -> ContextState:
    eligible = {task.task_id: task for task in state.tasks if task.status in EDITABLE and task.execution is None}
    tasks = []
    for task in eligible.values():
        fields = {name: getattr(task.data, name) for name in _COLLECTION_FIELDS[task.tool]}
        pending = {item.field: item.reason for item in task.pending_inputs}
        tools = ["update_task", "cancel_task"]
        if task.status != TaskStatus.AWAITING_CONFIRMATION:
            tools.insert(0, task.tool)
        elif (task.confirmation is not None and task.confirmation.consumed_at is None
              and task.confirmation.presented_at <= now < task.confirmation.expires_at):
            tools.append("confirm_task")
        tasks.append(ContextTask(
            task_id=task.task_id, tool=task.tool, revision=task.revision, status=task.status, eligible_tools=tools,
            collected_fields={name: value for name, value in fields.items() if value is not None and name not in pending},
            missing_fields=[name for name, value in fields.items() if value is None and name != "source_type"],
            unresolved_fields=[name for name in pending if fields.get(name) is not None
                               or not pending[name].startswith("MISSING")],
            awaiting_fields=list(pending),
            pending_inputs=[ContextPendingInput(field=name, reason=reason) for name, reason in pending.items()],
        ))
    focus = state.focus
    if focus is not None and focus.task_id in eligible:
        focus = ContextFocus(task_id=focus.task_id, awaiting_field=focus.awaiting_field)
    else:
        focus = None
    if interaction is not None:
        task = eligible.get(interaction.task_id)
        if task is None:
            interaction = None
        else:
            reason = next((item.reason for item in task.pending_inputs if item.field == interaction.field), None)
            interaction = interaction.model_copy(update={"tool": task.tool, "pending_reason": reason})
    return ContextState(tasks=tasks, focus=focus, selected_interaction=interaction, unresolved_operations=[
        ContextUnresolvedOperation(tool=task.tool, status=task.status,
                                   execution_status=task.execution.status if task.execution else None)
        for task in state.tasks if task.status in {TaskStatus.EXECUTING, TaskStatus.RECONCILIATION_REQUIRED}
    ])


def project_history(history: tuple[ToolHistoryRecord, ...], state: SessionState) -> list[ContextToolOutcome]:
    tasks = {task.task_id: task for task in state.tasks}
    seen = set()
    outcomes = []
    intermediate = {ToolResultStatus.NEEDS_INPUT, ToolResultStatus.NEEDS_CLARIFICATION, ToolResultStatus.NEEDS_CONFIRMATION}
    for record in reversed(history):
        result = record.result
        if result is None or result.status in intermediate:
            continue
        task = tasks.get(record.task_id)
        data = result.data
        execution = getattr(data, "execution", None)
        balance = data if isinstance(data, BalanceResultData) else getattr(data, "balance", None)
        key = ("execution", execution.operation_id) if execution else ("task", record.task_id)
        if key in seen:
            continue
        if not execution and not balance and task is not None and task.status in EDITABLE:
            continue
        status, payload, issue = result.status, None, result.error
        if execution:
            current = task.execution if task else None
            if current is not None and current.operation_id == execution.operation_id:
                execution = current
            status = {
                ExecutionStatus.SUCCEEDED: ToolResultStatus.COMPLETED,
                ExecutionStatus.FAILED: ToolResultStatus.FAILED,
                ExecutionStatus.PENDING: ToolResultStatus.RECONCILIATION_REQUIRED,
                ExecutionStatus.UNKNOWN: ToolResultStatus.RECONCILIATION_REQUIRED,
            }[execution.status]
            payload = {"execution_status": execution.status.value}
            issue = execution.error
        elif balance:
            payload = {"source": balance.source_label, "balance_rial": balance.balance_rial}
        outcomes.append(ContextToolOutcome(tool=task.tool if task else result.tool, status=status,
                                           result=payload, error_code=issue.code if issue else None))
        if execution or record.task_id is not None:
            seen.add(key)
        if len(outcomes) == 6:
            break
    return list(reversed(outcomes))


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
        else:
            projected = projection["state"]["selected_interaction"]
            for field in ("selected_value", "tool", "pending_reason"):
                if projected[field] is None:
                    del projected[field]
        for outcome in projection["tools_history"]:
            for field in ("result", "error_code"):
                if outcome[field] is None:
                    del outcome[field]
        return projection
