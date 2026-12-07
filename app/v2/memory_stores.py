"""Owner-scoped, single-process storage for the V2 runtime."""

from dataclasses import dataclass, field
from threading import Lock

from .contracts import AgentResponse, RequestContext
from .state import SessionState, TaskStatus
from .state_events import MemoryStateEvents, TaskRevisionEvent, publication_event, snapshot_only
from .storage import ChatRecord, SessionRecord, ToolHistoryRecord, TraceRecord


@dataclass
class _Session:
    state: SessionState
    events: MemoryStateEvents = field(default_factory=MemoryStateEvents)
    chat: list[ChatRecord] = field(default_factory=list)
    tools: list[ToolHistoryRecord] = field(default_factory=list)
    responses: dict[str, AgentResponse] = field(default_factory=dict)
    traces: dict[str, TraceRecord] = field(default_factory=dict)
    attempted: set[str] = field(default_factory=set)
    turn_lock: Lock = field(default_factory=Lock)


class MemoryStores:
    """One authoritative state copy and one publication lock for related records."""

    def __init__(self):
        self._lock = Lock()
        self._sessions: dict[str, _Session] = {}

    def _owned(self, context):
        entry = self._sessions.get(context.session_id)
        if entry is None or entry.state.customer_id != context.customer_id:
            raise PermissionError("Session unavailable.")
        return entry

    def create(self, context: RequestContext) -> SessionRecord:
        with self._lock:
            if context.session_id not in self._sessions:
                self._sessions[context.session_id] = _Session(
                    SessionState(session_id=context.session_id, customer_id=context.customer_id),
                )
            self._owned(context)
            return SessionRecord(session_id=context.session_id, customer_id=context.customer_id)

    def get(self, context: RequestContext) -> SessionRecord | None:
        with self._lock:
            try:
                self._owned(context)
            except PermissionError:
                return None
            return SessionRecord(session_id=context.session_id, customer_id=context.customer_id)

    def discard(self, context: RequestContext) -> None:
        """Host-only disposal of a retired session, serialized by the caller."""
        with self._lock:
            self._owned(context)
            del self._sessions[context.session_id]

    def coordinate(self, context: RequestContext):
        with self._lock:
            return self._owned(context).turn_lock

    def load(self, context: RequestContext) -> SessionState | None:
        with self._lock:
            try:
                entry = self._owned(context)
                return entry.events.hydrate(entry.state)
            except PermissionError:
                return None

    def state_events(self, context: RequestContext, *, after_version: int = 0,
                     limit: int = 100):
        """Owner-scoped, detached publication history; no mutable log is exposed."""
        with self._lock:
            return self._owned(context).events.list(after_version=after_version, limit=limit)

    def conversation_facts(self, context: RequestContext, *, before_version: int | None = None,
                           limit: int = 32):
        """Read historical facts through the owner-scoped event index."""
        with self._lock:
            return self._owned(context).events.fact_groups(before_version=before_version, limit=limit)

    def conversation_fact_window(self, context: RequestContext, *, limit: int = 32):
        """Read both memory windows under the same owner-scoped lock."""
        with self._lock:
            return self._owned(context).events.fact_window(limit=limit)

    def begin(self, context: RequestContext) -> bool:
        with self._lock:
            entry = self._owned(context)
            if context.request_id in entry.attempted:
                return False
            entry.attempted.add(context.request_id)
            return True

    def response(self, context: RequestContext) -> AgentResponse | None:
        with self._lock:
            response = self._owned(context).responses.get(context.request_id)
            return response.model_copy(deep=True) if response is not None else None

    def compare_and_set(self, context: RequestContext, *, expected_version: int, next_state: SessionState) -> bool:
        return self.publish(context, expected_version, next_state)

    def publish(self, context, expected_version, state, *, chat=(), tools=(), response=None):
        state = SessionState.model_validate(state.model_dump())
        with self._lock:
            entry = self._owned(context)
            if entry.state.version != expected_version:
                return False
            if ((state.session_id, state.customer_id) != (context.session_id, context.customer_id)
                    or state.version != expected_version + 1):
                raise ValueError("Invalid session publication.")
            before = entry.events.hydrate(entry.state)
            previous = {item.task_id: item for item in before.tasks}
            changes: list[TaskRevisionEvent] = []
            for task in state.tasks:
                old = previous.pop(task.task_id, None)
                expected = 1 if old is None else old.revision + (old != task)
                if expected != task.revision:
                    raise ValueError("Invalid task revision.")
                task.validate_committed_changes()
                if old is None or old != task:
                    prefix = old.state_changes if old is not None else []
                    if (task.state_changes[:-1] != prefix
                            or task.state_changes[-1].request_id != context.request_id):
                        raise ValueError("Task changes must append exactly one scoped revision.")
                    changes.append(TaskRevisionEvent(task_id=task.task_id, change=task.state_changes[-1]))
                if old is not None and old != task:
                    if (task.tool, task.origin_request_id) != (old.tool, old.origin_request_id):
                        raise ValueError("Immutable task identity changed.")
                    if old.status in {TaskStatus.COMPLETED, TaskStatus.CANCELLED, TaskStatus.FAILED}:
                        raise ValueError("Terminal tasks cannot be changed.")
                    if old.status == TaskStatus.RECONCILIATION_REQUIRED and (
                        task.status not in {TaskStatus.RECONCILIATION_REQUIRED, TaskStatus.COMPLETED, TaskStatus.FAILED}
                        or task.execution is None or task.data != old.data
                        or task.prepared_operation != old.prepared_operation
                    ):
                        raise ValueError("Unresolved tasks may only be reconciled.")
                    if old.execution is not None and task.execution is not None:
                        if (old.execution.operation_id, old.execution.idempotency_key) != (
                            task.execution.operation_id, task.execution.idempotency_key,
                        ):
                            raise ValueError("Immutable execution identity changed.")
            if previous:
                raise ValueError("Tasks cannot disappear during publication.")
            if any((item.session_id, item.request_id) != (context.session_id, context.request_id)
                   for item in (*chat, *tools)):
                raise ValueError("Invalid history scope.")
            if response is not None and response.request_id != context.request_id:
                raise ValueError("Invalid response correlation.")
            chat_records = [item.model_copy(deep=True) for item in chat]
            tool_records = [item.model_copy(deep=True) for item in tools]
            stored_response = response.model_copy(deep=True) if response is not None else None
            event = publication_event(context, before, state, changes)
            snapshot = snapshot_only(state)
            # Both records are published under the same lock, only after validation.
            entry.events.append(event)
            entry.state = snapshot
            entry.chat.extend(chat_records)
            entry.tools.extend(tool_records)
            if stored_response is not None:
                entry.responses[context.request_id] = stored_response
            return True

    def history(self, context):
        with self._lock:
            entry = self._owned(context)
            return (tuple(item.model_copy(deep=True) for item in entry.chat),
                    tuple(item.model_copy(deep=True) for item in entry.tools))

    def trace(self, context: RequestContext) -> TraceRecord | None:
        with self._lock:
            trace = self._owned(context).traces.get(context.request_id)
            return trace.model_copy(deep=True) if trace is not None else None

    def confirmation_request_id(self, context: RequestContext, operation_id: str, execution_key: str) -> str | None:
        """Find the original checkpoint in this session without exporting its private correlation."""
        with self._lock:
            for trace in reversed(self._owned(context).traces.values()):
                attempt = trace.stages.get("financial_attempt")
                if isinstance(attempt, dict) and (attempt.get("operation_id"), attempt.get("idempotency_key")) == (
                    operation_id, execution_key,
                ):
                    return trace.request_id
        return None

    def record(self, context: RequestContext, trace: TraceRecord) -> None:
        if (trace.session_id, trace.request_id) != (context.session_id, context.request_id):
            raise ValueError("Invalid trace scope.")
        with self._lock:
            traces = self._owned(context).traces
            traces[context.request_id] = trace.model_copy(deep=True)
            captured = [item for item in traces.values()
                        if item.raw_request_body is not None or item.raw_response_body is not None]
            for old in captured[:-12]:
                for direction in ("request", "response"):
                    if old.stages.get(f"transport_{direction}") == "captured":
                        old.stages[f"transport_{direction}"] = "expired"
                old.raw_request_body = None
                old.raw_response_body = None

    def latest_trace(self, context: RequestContext) -> TraceRecord | None:
        with self._lock:
            traces = self._owned(context).traces
            trace = traces[next(reversed(traces))] if traces else None
            return trace.model_copy(deep=True) if trace is not None else None

    def retained_traces(self, context: RequestContext) -> tuple[tuple[TraceRecord, ...], int]:
        with self._lock:
            entry = self._owned(context)
            return (tuple(record.model_copy(deep=True) for record in entry.traces.values()),
                    len(entry.attempted.difference(entry.traces)))

    @property
    def chat_history(self):
        return MemoryHistory(self, ChatRecord)

    @property
    def tool_history(self):
        return MemoryHistory(self, ToolHistoryRecord)

    @property
    def traces(self):
        return MemoryTraces(self)


@dataclass(frozen=True)
class MemoryHistory:
    stores: MemoryStores
    record_type: type[ChatRecord] | type[ToolHistoryRecord]

    def list(self, context):
        chat, tools = self.stores.history(context)
        return chat if self.record_type is ChatRecord else tools

    def append(self, context, record):
        if not isinstance(record, self.record_type):
            raise ValueError("Unexpected history record.")
        with self.stores.coordinate(context):
            state = self.stores.load(context)
            records = {"chat" if self.record_type is ChatRecord else "tools": (record,)}
            if not self.stores.publish(context, state.version,
                                       state.model_copy(update={"version": state.version + 1}), **records):
                raise ValueError("Stale history publication.")


@dataclass(frozen=True)
class MemoryTraces:
    stores: MemoryStores

    def get(self, context):
        return self.stores.trace(context)

    def record(self, context, trace):
        self.stores.record(context, trace)
