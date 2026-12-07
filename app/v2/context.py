"""Logical context and allowlisted projections for model-facing task data."""

import re
from copy import deepcopy
from datetime import datetime
from enum import StrEnum
from itertools import groupby, islice
from typing import Literal

from pydantic import Field, JsonValue

from .banking import ExecutionStatus
from .contracts import BankingTool, Contract, Identifier, Text
from .intelligence import LLMMessage, ToolDefinition
from .state import EDITABLE_PARAMETERS, SessionState, TaskRevision, TaskStatus
from .storage import ChatRecord, ToolHistoryRecord
from .task_manager import EDITABLE
from .task_alternatives import focused_pending_input, visible_pending_options
from .tools import BalanceResultData, LoanInquiryResultData, ToolResultStatus
from .transaction_history import TransactionInquiryResultData
from .banking_details import BankingDetailsResultData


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


# Playground replaces raw destination entries with this canonical masked label.
# Retain the suffix for the user-facing history, but do not expose even the
# masked digits to Intelligence, where they can be mistaken for a recipient.
_MASKED_DESTINATION_ENTRY = re.compile(r"شماره مقصد: (?:IR )?••••(?: [0-9]{4})?")


def project_user_text(text: str) -> str:
    if _MASKED_DESTINATION_ENTRY.fullmatch(text):
        return "شماره مقصد به‌صورت محرمانه وارد شد."
    return _PRESENTATION_REPLY.sub("تأیید عملیات [کد حذف شد]", text)


# Bound optional history independently of authoritative task state, schemas and
# current user input. Character budgets are deterministic, not tokenizer estimates.
CHAT_TURN_LIMIT = 3
CHAT_CHAR_BUDGET = 2400
FULL_CHAT_CHAR_BUDGET = 6000


def project_chat(chat: tuple[ChatRecord, ...], profile: InputProfile = InputProfile.COMPACT) -> list[LLMMessage]:
    budget = FULL_CHAT_CHAR_BUDGET if profile is InputProfile.FULL else CHAT_CHAR_BUDGET
    groups = groupby(reversed(chat), key=lambda item: item.request_id)
    selected = []
    for _, records in islice(groups, CHAT_TURN_LIMIT):
        group = tuple(reversed(tuple(records)))
        messages = [LLMMessage(role=item.role, content=project_user_text(item.content)
                               if item.role == "user" else item.content) for item in group]
        cost = sum(len(item.content) for item in messages)
        if cost > budget:
            break
        budget -= cost
        selected.append(messages)
    return [message for group in reversed(selected) for message in group]


class ContextPendingInput(Contract):
    field: Identifier
    reason: Identifier


class ContextFieldChange(Contract):
    value: Text | int | None
    status: Literal["UNRESOLVED", "VALIDATED", "INVALID", "INACTIVE", "INVALIDATED"]


class ContextStateChange(Contract):
    revision: TaskRevision
    changes: dict[Identifier, ContextFieldChange]


class ContextInactiveField(Contract):
    value: Text | int
    reason: Identifier


class ContextTask(Contract):
    task_id: Identifier
    tool: BankingTool
    revision: TaskRevision
    status: TaskStatus
    eligible_tools: list[Identifier]
    collected_fields: dict[Identifier, Text | int]
    pending_candidates: dict[Identifier, Text | int] = Field(default_factory=dict)
    inactive_fields: dict[Identifier, ContextInactiveField] = Field(default_factory=dict)
    state_changes: list[ContextStateChange] = Field(default_factory=list)
    business_error: Identifier | None = None
    condition: dict[Identifier, JsonValue] = Field(default_factory=dict)
    pending_inputs: list[ContextPendingInput] = Field(default_factory=list)


class SelectedInteraction(Contract):
    task_id: Identifier
    interaction_type: Literal["field_selection", "confirmation", "cancellation", "edit_field"]
    field: Identifier | None = None
    selected_value: Text | None = None
    task_tool: BankingTool | None = None


class ContextChoice(Contract):
    label: Text
    value: Text


class ContextFocus(Contract):
    task_id: Identifier
    awaiting_field: Identifier
    choices: list[ContextChoice] = Field(default_factory=list)
    choice_count: int = 0


class ContextUnresolvedOperation(Contract):
    tool: BankingTool
    status: TaskStatus
    execution_status: ExecutionStatus | None = None


class ContextState(Contract):
    tasks: list[ContextTask] = Field(default_factory=list)
    resources: list[dict[Identifier, JsonValue]] = Field(default_factory=list)
    focus: ContextFocus | None = None
    selected_interaction: SelectedInteraction | None = None
    confirmation_target: Identifier | None = None
    unresolved_operations: list[ContextUnresolvedOperation] = Field(default_factory=list)
    recent_references: list[dict[str, str]] = Field(default_factory=list)
    recent_transaction_query: dict[Identifier, JsonValue] = Field(default_factory=dict)
    history_coverage: dict[Identifier, JsonValue] = Field(default_factory=dict)


class ContextToolOutcome(Contract):
    tool: Identifier
    status: ToolResultStatus
    scope: Literal["historical"] = "historical"
    result: dict[str, JsonValue] | None = None
    error_code: Identifier | None = None


def project_state(state: SessionState, interaction: SelectedInteraction | None, now: datetime, *, history=()) -> ContextState:
    eligible = {task.task_id: task for task in state.tasks if task.status in EDITABLE and task.execution is None}
    tasks = []
    for task in eligible.values():
        fields = {name: getattr(task.data, name) for name in EDITABLE_PARAMETERS[task.tool]}
        pending = {item.field: item.reason for item in task.pending_inputs}
        latest = task.latest_field_changes()
        unresolved = (set(pending) - latest.keys()) | {
            name for name, change in latest.items() if change.status in {"UNRESOLVED", "INVALID"}
        }
        inactive = {name: ContextInactiveField(value=fields[name], reason=reason)
                    for name, reason in task.inactive_parameters.items()}
        candidates = {name: value for name, value in fields.items()
                      if value is not None and name in unresolved and name not in inactive}
        collected = {name: value for name, value in fields.items()
                     if value is not None and name not in unresolved and name not in inactive}
        changes = []
        for entry in task.model_state_changes():
            earlier = {name: ContextFieldChange(value=change.value, status=change.status)
                       for name, change in entry.changes.items() if change.value != fields[name]}
            if earlier:
                changes.append(ContextStateChange(revision=entry.revision, changes=earlier))
        tools = [task.tool, "cancel_task"]
        if (task.status == TaskStatus.AWAITING_CONFIRMATION and task.confirmation is not None
              and task.confirmation.consumed_at is None
              and task.confirmation.presented_at <= now < task.confirmation.expires_at):
            tools.append("confirm_task")
        tasks.append(ContextTask(
            task_id=task.task_id, tool=task.tool, revision=task.revision, status=task.status, eligible_tools=tools,
            collected_fields=collected,
            pending_candidates=candidates, inactive_fields=inactive, state_changes=changes,
            business_error=task.business_error,
            condition=({
                "source": task.condition.source_label, "operator": task.condition.predicate.operator,
                "threshold_rial": task.condition.predicate.threshold_rial, "met": task.condition.met,
            } if task.condition else {
                "status": "awaiting_balance", "balance_task_id": task.pending_condition.balance_task_id,
                "operator": task.pending_condition.operator, "threshold_rial": task.pending_condition.threshold_rial,
            } if task.pending_condition else {}),
            pending_inputs=[ContextPendingInput(field=name, reason=reason) for name, reason in pending.items()],
        ))
    focus = state.focus
    if focus is not None and focus.task_id in eligible:
        _, pending = focused_pending_input(state)
        focus = ContextFocus(task_id=focus.task_id, awaiting_field=focus.awaiting_field,
                             choices=[ContextChoice(label=o.label, value=o.value)
                                      for o in visible_pending_options(pending)],
                             choice_count=len(pending.options) if pending else 0)
    else:
        focus = None
    if interaction is not None:
        task = eligible.get(interaction.task_id)
        if task is None:
            interaction = None
        else:
            interaction = interaction.model_copy(update={"task_tool": task.tool})
    recent_query = {}
    completed = {task.task_id: task for task in state.tasks
                 if task.tool == "transaction_inquiry" and task.status == TaskStatus.COMPLETED}
    for record in reversed(history):
        if (record.session_id != state.session_id or record.task_id not in completed or record.result is None
                or record.result.status != ToolResultStatus.COMPLETED
                or not isinstance(record.result.data, TransactionInquiryResultData)):
            continue
        data = completed[record.task_id].active_data()
        recent_query = {name: getattr(data, name) for name in EDITABLE_PARAMETERS["transaction_inquiry"]
                        if getattr(data, name) is not None}
        recent_query["query_type"] = record.result.data.query_type
        if data.resolved_card_id:
            recent_query.update(source_type="card", source_reference=data.resolved_card_id)
        elif data.resolved_account_id:
            recent_query.update(source_type="account", source_reference=data.resolved_account_id)
        elif data.source_reference == "ALL_TRANSACTIONS" or data.source_type is None:
            recent_query.update(source_type="all")
        break
    return ContextState(tasks=tasks, focus=focus, selected_interaction=interaction,
                        recent_transaction_query=recent_query, unresolved_operations=[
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
        elif isinstance(data, BankingDetailsResultData):
            # No card/account numbers, CVV2 or expiry reach even the full model history profile.
            payload = data.model_dump(mode="json", include={"query_type", "source_label", "source_type"})
        elif isinstance(data, TransactionInquiryResultData):
            payload = data.model_dump(mode="json", exclude={"rows"}, exclude_none=True)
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
            for field in ("collected_fields", "pending_candidates", "inactive_fields", "pending_inputs", "state_changes",
                          "business_error", "condition"):
                if not task[field]:
                    del task[field]
        for field in ("focus", "recent_references", "unresolved_operations", "resources", "recent_transaction_query", "history_coverage"):
            if not projection["state"][field]:
                del projection["state"][field]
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
