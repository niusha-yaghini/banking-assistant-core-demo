"""Logical context and allowlisted projections for model-facing task data."""

import re
from copy import deepcopy
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import Field, JsonValue

from .banking import ExecutionStatus
from .contracts import BankingTool, Contract, Identifier, Text
from .intelligence import LLMMessage, ToolDefinition
from .state import EDITABLE_PARAMETERS, SessionState, TaskRevision, TaskStatus
from .task_alternatives import TaskAlternatives
from .storage import ChatRecord, ToolHistoryRecord
from .task_manager import EDITABLE
from .tools import BalanceResultData, LoanInquiryResultData, ToolResultStatus


class InputProfile(StrEnum):
    FULL = "full"
    NO_HISTORY = "no_history"
    COMPACT = "compact"

    @property
    def transmits_history(self) -> bool:
        return self is InputProfile.FULL

    @property
    def active_inputs(self) -> list[str]:
        inputs = ["user_request", "chat_history", "state", "tools_catalog"]
        if self.transmits_history:
            inputs.append("tools_history")
        return inputs


def _strip_schema_annotations(node):
    if not isinstance(node, dict):
        return
    node.pop("title", None)
    if node.get("default") is None:
        node.pop("default", None)
    for keyword in ("properties", "patternProperties", "$defs", "definitions", "dependentSchemas"):
        for schema in node.get(keyword, {}).values():
            _strip_schema_annotations(schema)
    for keyword in ("anyOf", "oneOf", "allOf", "prefixItems"):
        for schema in node.get(keyword, ()):
            _strip_schema_annotations(schema)
    for keyword in ("items", "additionalProperties", "unevaluatedProperties", "unevaluatedItems", "contains",
                    "propertyNames", "not", "if", "then", "else"):
        _strip_schema_annotations(node.get(keyword))


def project_tool_catalog(definitions: tuple[ToolDefinition, ...], profile: InputProfile) -> list[ToolDefinition]:
    catalog = []
    for definition in definitions:
        if profile is InputProfile.COMPACT:
            parameters = deepcopy(definition.parameters)
            _strip_schema_annotations(parameters)
            definition = definition.model_copy(update={"parameters": parameters})
        catalog.append(definition)
    return catalog


CONFIRMATION_PHRASE_PREFIX = "تأیید عملیات "
_PRESENTATION_REPLY = re.compile(re.escape(CONFIRMATION_PHRASE_PREFIX) + "[a-p]{32}")


def project_user_text(text: str) -> str:
    return _PRESENTATION_REPLY.sub("تأیید عملیات [کد حذف شد]", text)


def project_chat(chat: tuple[ChatRecord, ...]) -> list[LLMMessage]:
    return [
        LLMMessage(
            role=item.role,
            content=project_user_text(item.content) if item.role == "user" else item.content,
        )
        for item in chat[-6:]
    ]


class ContextPendingInput(Contract):
    field: Identifier
    reason: Identifier


class ContextParameterVersion(Contract):
    value: Text
    revision: TaskRevision
    status: Literal["UNRESOLVED", "VALIDATED", "INVALID", "INVALIDATED"]


class ContextTask(Contract):
    task_id: Identifier
    tool: BankingTool
    revision: TaskRevision
    status: TaskStatus
    eligible_tools: list[Identifier]
    collected_fields: dict[Identifier, Text]
    pending_candidates: dict[Identifier, Text] = Field(default_factory=dict)
    parameter_history: dict[Identifier, list[ContextParameterVersion]] = Field(default_factory=dict)
    alternatives: dict[Identifier, TaskAlternatives] = Field(default_factory=dict)
    business_error: Identifier | None = None
    missing_fields: list[Identifier]
    unresolved_fields: list[Identifier]
    awaiting_fields: list[Identifier] = Field(default_factory=list)
    pending_inputs: list[ContextPendingInput]


class SelectedInteraction(Contract):
    task_id: Identifier
    interaction_type: Literal["field_selection", "confirmation", "cancellation"]
    field: Identifier | None = None
    selected_value: Text | None = None
    task_tool: BankingTool | None = None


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
    confirmation_target: Identifier | None = None
    unresolved_operations: list[ContextUnresolvedOperation] = Field(default_factory=list)
    recent_references: list[dict[str, str]] = Field(default_factory=list)


class ContextToolOutcome(Contract):
    tool: Identifier
    status: ToolResultStatus
    scope: Literal["historical"] = "historical"
    result: dict[str, JsonValue] | None = None
    error_code: Identifier | None = None


def project_state(state: SessionState, interaction: SelectedInteraction | None, now: datetime, *, alternatives=None) -> ContextState:
    eligible = {task.task_id: task for task in state.tasks if task.status in EDITABLE and task.execution is None}
    tasks = []
    for task in eligible.values():
        fields = {name: getattr(task.data, name) for name in EDITABLE_PARAMETERS[task.tool]}
        pending = {item.field: item.reason for item in task.pending_inputs}
        unresolved = set(pending) | {name for name, entries in task.parameter_history.items()
                                     if entries and entries[-1].status != "VALIDATED"}
        candidates = {name: value for name, value in fields.items() if value is not None and name in unresolved}
        collected = {name: value for name, value in fields.items() if value is not None and name not in unresolved}
        history = {}
        for name, entries in task.parameter_history.items():
            versions = [ContextParameterVersion(value=item.value, revision=item.revision, status=item.status)
                        for item in entries[:-1] if item.value is not None
                        and (item.value, item.status) != (entries[-1].value, entries[-1].status)]
            if versions:
                history[name] = versions[-3:]
        tools = ["update_task", "cancel_task"]
        if task.status != TaskStatus.AWAITING_CONFIRMATION:
            tools.insert(0, task.tool)
        elif (task.confirmation is not None and task.confirmation.consumed_at is None
              and task.confirmation.presented_at <= now < task.confirmation.expires_at):
            tools.append("confirm_task")
        tasks.append(ContextTask(
            task_id=task.task_id, tool=task.tool, revision=task.revision, status=task.status, eligible_tools=tools,
            collected_fields=collected,
            pending_candidates=candidates, parameter_history=history,
            alternatives=(alternatives or {}).get(task.task_id, {}), business_error=task.business_error,
            missing_fields=[name for name, value in fields.items() if value is None and name != "source_type"
                            and (task.tool != "balance" or name != "query_type")
                            and (task.tool != "loan_inquiry" or name in pending)],
            unresolved_fields=[name for name in fields if name in candidates
                               or (name in pending and not pending[name].startswith("MISSING"))],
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
            interaction = interaction.model_copy(update={"task_tool": task.tool})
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
        inquiry = data if isinstance(data, LoanInquiryResultData) else getattr(data, "loan_inquiry", None)
        key = ("execution", execution.operation_id) if execution else ("task", record.task_id)
        if key in seen:
            continue
        if not execution and not balance and not inquiry and task is not None and task.status in EDITABLE:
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
            if balance.query_type in {"TOTAL", "LIST"}:
                payload.update(query_type=balance.query_type, scope=balance.scope,
                               excluded_resource_count=balance.excluded_resource_count)
        elif inquiry:
            payload = inquiry.model_dump(mode="json", include={
                "query_type", "loan_label", "installment_status", "count", "debt_rial",
            }, exclude_none=True)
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

    def model_facing(self, profile: InputProfile = InputProfile.FULL):
        interaction = self.state.selected_interaction
        excluded = {"experiment"} if profile.transmits_history else {"experiment", "tools_history"}
        projection = self.model_dump(mode="json", exclude=excluded)
        for task in projection["state"]["tasks"]:
            for field in ("pending_candidates", "parameter_history", "alternatives", "business_error"):
                if not task[field]:
                    del task[field]
        if not self.state.recent_references:
            del projection["state"]["recent_references"]
        if self.state.confirmation_target is None:
            del projection["state"]["confirmation_target"]
        if interaction is None:
            del projection["state"]["selected_interaction"]
        else:
            projected = projection["state"]["selected_interaction"]
            for field in ("field", "selected_value", "task_tool"):
                if projected[field] is None:
                    del projected[field]
        for outcome in projection.get("tools_history", ()):
            for field in ("result", "error_code"):
                if outcome[field] is None:
                    del outcome[field]
        return projection
