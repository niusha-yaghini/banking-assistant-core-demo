"""Storage interfaces. Implementations return detached, owner-scoped snapshots."""

from enum import StrEnum
from typing import Literal, Protocol

from pydantic import AwareDatetime, Field, JsonValue, model_validator

from .contracts import AgentResponse, Contract, Identifier, RequestContext, StructuredError, Text
from .intelligence import LLMResponse, LLMToolCall
from .conversation_facts import ConversationFactGroup, ConversationFactWindow
from .state import SessionState, SessionVersion
from .state_events import StatePublicationEvent
from .tools import ToolResult, ToolResultData


class SessionRecord(Contract):
    session_id: Identifier
    customer_id: Identifier


class ChatRecord(Contract):
    message_id: Identifier
    session_id: Identifier
    request_id: Identifier
    role: Literal["user", "assistant"]
    origin: Literal["user", "intelligence", "runtime"]
    content: Text


class ToolCallStatus(StrEnum):
    PROPOSED = "PROPOSED"
    REJECTED = "REJECTED"
    SKIPPED = "SKIPPED"
    PROCESSED = "PROCESSED"


class ToolHistoryRecord(Contract):
    session_id: Identifier
    request_id: Identifier
    call_id: Identifier
    task_id: Identifier | None = None
    proposed_call: LLMToolCall
    validated_arguments: dict[str, JsonValue] | None = None
    call_status: ToolCallStatus
    result: ToolResult[ToolResultData] | None = None
    error: StructuredError | None = None
    recorded_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_correlations(self):
        if self.proposed_call.call_id != self.call_id:
            raise ValueError("The proposed call must match the record's call ID.")
        if self.result is not None and (self.result.call_id, self.result.tool, self.result.task_id) != (
            self.call_id, self.proposed_call.name, self.task_id,
        ):
            raise ValueError("The result must match the recorded call, tool and task.")
        return self


class TraceRecord(Contract):
    """Privileged development data. Raw bytes contain provider bodies only."""

    session_id: Identifier
    request_id: Identifier
    raw_request_body: bytes | None = None
    raw_response_body: bytes | None = None
    intelligence_output: LLMResponse | None = None
    tool_records: list[ToolHistoryRecord] = Field(default_factory=list)
    state_before: SessionState | None = None
    committed_state: SessionState | None = None
    response: AgentResponse | None = None
    error: StructuredError | None = None
    stages: dict[str, JsonValue] = Field(default_factory=dict)


class SessionStore(Protocol):
    def create(self, context: RequestContext) -> SessionRecord: ...

    def get(self, context: RequestContext) -> SessionRecord | None: ...


class TaskStateStore(Protocol):
    def load(self, context: RequestContext) -> SessionState | None: ...

    def compare_and_set(
        self, context: RequestContext, *, expected_version: SessionVersion, next_state: SessionState,
    ) -> bool:
        """Publish only on a matching version. A conflict must leave the snapshot intact."""
        ...


class ChatHistoryStore(Protocol):
    def list(self, context: RequestContext) -> tuple[ChatRecord, ...]: ...

    def append(self, context: RequestContext, record: ChatRecord) -> None: ...


class ToolHistoryStore(Protocol):
    def list(self, context: RequestContext) -> tuple[ToolHistoryRecord, ...]: ...

    def append(self, context: RequestContext, record: ToolHistoryRecord) -> None: ...


class TraceStore(Protocol):
    def get(self, context: RequestContext) -> TraceRecord | None: ...

    def record(self, context: RequestContext, trace: TraceRecord) -> None: ...


class StateEventStore(Protocol):
    def state_events(self, context: RequestContext, *, after_version: int = 0,
                     limit: int = 100) -> tuple[StatePublicationEvent, ...]:
        """Read detached, owner-scoped events in ascending publication order.

        Writes belong to the same atomic publication as the current snapshot.
        """
        ...


class ConversationFactStore(Protocol):
    def conversation_facts(self, context: RequestContext, *, before_version: int | None = None,
                           limit: int = 32) -> tuple[ConversationFactGroup, ...]:
        """Read owner-scoped, detached groups, newest first.

        Facts are observed at committed publications, not appended by Intelligence.
        The cursor excludes the supplied publication version and newer groups.
        """
        ...

    def conversation_fact_window(self, context: RequestContext, *, limit: int = 32) -> ConversationFactWindow:
        """Return recent groups and earliest observation in one owner-scoped read."""
        ...
