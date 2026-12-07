"""Versioned internal records for M01; not authorization or execution grants.

These contracts establish identities, scope, lifecycle vocabulary and typed
payloads. Repositories, transitions, tool schemas, financial validation and
response components are implemented in their respective later milestones.
Do not treat successful model validation as proof of ownership or freshness.
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field, JsonValue, field_validator, model_validator


def _nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("Text must not be blank")
    return value  # Preserve original user text and whitespace.


Identifier = Annotated[str, Field(strict=True, min_length=1, max_length=128,
                                  pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")]
Text = Annotated[str, Field(strict=True, min_length=1), AfterValidator(_nonblank)]
NonNegativeInt = Annotated[int, Field(strict=True, ge=0)]
PositiveInt = Annotated[int, Field(strict=True, ge=1)]
JsonObject = dict[str, JsonValue]
Environment = Literal["MOCK", "SANDBOX", "PRODUCTION"]


class Contract(BaseModel):
    """Strict field sets; top-level immutable records, not deep-frozen storage."""

    model_config = ConfigDict(extra="forbid", frozen=True, validate_default=True,
                              allow_inf_nan=False)


class VersionedContract(Contract):
    schema_version: Literal[1] = 1

    @field_validator("schema_version", mode="before")
    @classmethod
    def exact_schema_version(cls, value):
        if type(value) is not int or value != 1:
            raise ValueError("Unsupported schema version")
        return value


class ConversationScope(Contract):
    customer_id: Identifier
    conversation_id: Identifier


class ScopedContract(VersionedContract):
    customer_id: Identifier
    conversation_id: Identifier

    @property
    def scope(self) -> ConversationScope:
        return ConversationScope(customer_id=self.customer_id, conversation_id=self.conversation_id)


class ExecutionOwner(StrEnum):
    AGENT = "AGENT"
    WORKFLOW = "WORKFLOW"
    BACKEND = "BACKEND"


class ConversationStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"
    DELETED = "DELETED"


class Conversation(ScopedContract):
    assistant_version: Literal["v3"] = "v3"
    title: Annotated[Text, Field(max_length=160)]
    status: ConversationStatus = ConversationStatus.ACTIVE
    created_at: AwareDatetime
    updated_at: AwareDatetime
    last_message_at: AwareDatetime | None = None
    message_count: NonNegativeInt = 0
    state_version: NonNegativeInt = 0


class Message(ScopedContract):
    message_id: Identifier
    role: Literal["user", "assistant"]
    content: Text
    created_at: AwareDatetime
    run_id: Identifier | None = None
    response_id: Identifier | None = None


class RunStatus(StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    WAITING_FOR_INPUT = "WAITING_FOR_INPUT"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ExecutionBudget(Contract):
    max_iterations: PositiveInt = 8
    max_tool_calls: PositiveInt = 20


class Run(ScopedContract):
    run_id: Identifier
    message_id: Identifier
    original_request: Text
    status: RunStatus = RunStatus.QUEUED
    version: NonNegativeInt = 0
    execution_owner: ExecutionOwner = ExecutionOwner.AGENT
    budget: ExecutionBudget = Field(default_factory=ExecutionBudget)
    checkpoint_ref: Identifier | None = None
    termination_reason: Identifier | None = None
    created_at: AwareDatetime


class ConversationState(ScopedContract):
    """Compact reference-based state, deliberately without embedded history."""

    version: NonNegativeInt = 0
    active_run_ref: Identifier | None = None
    open_task_refs: tuple[Identifier, ...] = ()
    pending_interaction_refs: tuple[Identifier, ...] = ()
    execution_owner: ExecutionOwner | None = None
    last_event_sequence: NonNegativeInt = 0


class TaskStatus(StrEnum):
    OPEN = "OPEN"
    WAITING_FOR_INPUT = "WAITING_FOR_INPUT"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


class Task(ScopedContract):
    task_id: Identifier
    goal: Text
    status: TaskStatus = TaskStatus.OPEN
    version: NonNegativeInt = 0
    operation_refs: tuple[Identifier, ...] = ()
    created_at: AwareDatetime


class OperationStatus(StrEnum):
    DRAFT = "DRAFT"
    VALIDATING = "VALIDATING"
    WAITING_INPUT = "WAITING_INPUT"
    PREPARED = "PREPARED"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    EXECUTING = "EXECUTING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    UNKNOWN = "UNKNOWN"
    EXPIRED = "EXPIRED"


class Operation(ScopedContract):
    operation_id: Identifier
    task_id: Identifier
    kind: Identifier
    status: OperationStatus = OperationStatus.DRAFT
    revision: NonNegativeInt = 0
    canonical_parameters: JsonObject = Field(default_factory=dict)
    derived_parameters: JsonObject = Field(default_factory=dict)
    created_at: AwareDatetime


class ErrorCategory(StrEnum):
    PROVIDER_ERROR = "PROVIDER_ERROR"
    GENERATION_ERROR = "GENERATION_ERROR"
    CONTEXT_ERROR = "CONTEXT_ERROR"
    TOOL_SCHEMA_ERROR = "TOOL_SCHEMA_ERROR"
    REFERENCE_ERROR = "REFERENCE_ERROR"
    DATA_ACCESS_ERROR = "DATA_ACCESS_ERROR"
    BUSINESS_ERROR = "BUSINESS_ERROR"
    SECURITY_ERROR = "SECURITY_ERROR"
    STATE_CONFLICT = "STATE_CONFLICT"
    WORKFLOW_ERROR = "WORKFLOW_ERROR"
    RESPONSE_ERROR = "RESPONSE_ERROR"
    RENDER_ERROR = "RENDER_ERROR"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    INFRASTRUCTURE_ERROR = "INFRASTRUCTURE_ERROR"


class ExecutionError(Contract):
    category: ErrorCategory
    code: Identifier
    retryable: bool = Field(default=False, strict=True)
    recoverable: bool = Field(default=False, strict=True)
    safe_to_continue: bool = Field(default=False, strict=True)


class ToolEffect(StrEnum):
    """Registry-owned effect classification; never inferred from proposed args."""

    READ_ONLY = "READ_ONLY"
    COMPUTATION = "COMPUTATION"
    CONVERSATION_WRITE = "CONVERSATION_WRITE"
    PREPARE_OPERATION = "PREPARE_OPERATION"
    FINANCIAL_EXECUTION = "FINANCIAL_EXECUTION"
    ADMINISTRATIVE = "ADMINISTRATIVE"


class ToolCallStatus(StrEnum):
    PROPOSED = "PROPOSED"
    VALIDATED = "VALIDATED"
    RUNNING = "RUNNING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    REJECTED = "REJECTED"
    REUSED = "REUSED"


class ToolCall(ScopedContract):
    call_id: Identifier
    run_id: Identifier
    node_id: Identifier | None = None
    inference_id: Identifier | None = None
    tool_name: Identifier
    tool_version: PositiveInt
    status: ToolCallStatus = ToolCallStatus.PROPOSED
    proposed_arguments: JsonObject = Field(default_factory=dict)
    validated_arguments: JsonObject | None = None
    resolved_arguments: JsonObject | None = None
    observation_refs: tuple[Identifier, ...] = ()
    error: ExecutionError | None = None
    created_at: AwareDatetime


class ValueReference(Contract):
    """A data reference only; M04 resolves paths and enforces types and scope."""

    observation_id: Identifier
    path: tuple[Identifier | NonNegativeInt, ...] = ()


class Observation(ScopedContract):
    observation_id: Identifier
    run_id: Identifier
    producer_node_id: Identifier
    source: Identifier
    tool_name: Identifier
    tool_version: PositiveInt
    parent_observations: tuple[Identifier, ...] = ()
    data: JsonValue
    created_at: AwareDatetime
    valid_until: AwareDatetime | None = None

    @model_validator(mode="after")
    def valid_freshness_window(self):
        if self.valid_until is not None and self.valid_until < self.created_at:
            raise ValueError("Observation expiry precedes creation")
        if self.observation_id in self.parent_observations:
            raise ValueError("Observation cannot reference itself")
        return self


class InteractionType(StrEnum):
    SINGLE_SELECT = "SINGLE_SELECT"
    MULTI_SELECT = "MULTI_SELECT"
    FORM = "FORM"
    ACTION = "ACTION"
    CONFIRMATION = "CONFIRMATION"


class InteractionStatus(StrEnum):
    PENDING = "PENDING"
    RESOLVED = "RESOLVED"
    SUPERSEDED = "SUPERSEDED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"
    INVALIDATED = "INVALIDATED"


class Interaction(ScopedContract):
    """Persisted record shape; M10 issues and validates actual interactions."""

    interaction_id: Identifier
    run_id: Identifier
    type: InteractionType
    status: InteractionStatus = InteractionStatus.PENDING
    revision: NonNegativeInt = 0
    options_ref: Identifier | None = None
    task_ref: Identifier | None = None
    operation_ref: Identifier | None = None
    expected_operation_revision: NonNegativeInt | None = None
    execution_owner: ExecutionOwner
    continuation_handler: Identifier | None = None
    created_at: AwareDatetime
    expires_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def validate_binding(self):
        if (self.operation_ref is None) != (self.expected_operation_revision is None):
            raise ValueError("Operation and expected revision must be bound together")
        if self.expires_at is not None and self.expires_at <= self.created_at:
            raise ValueError("Interaction expiry must follow creation")
        return self


class ResponseOrigin(StrEnum):
    AGENT = "AGENT"
    WORKFLOW = "WORKFLOW"
    HYBRID = "HYBRID"
    BACKEND = "BACKEND"


class TextBlock(Contract):
    type: Literal["text"] = "text"
    content: Text


class Response(ScopedContract):
    """Minimal ordered response envelope; additional block types land in M09."""

    response_id: Identifier
    run_id: Identifier
    origin: ResponseOrigin
    blocks: Annotated[tuple[TextBlock, ...], Field(min_length=1)]
    interaction_refs: tuple[Identifier, ...] = ()
    created_at: AwareDatetime


class ExecutionEvent(ScopedContract):
    """Scoped event record; M02 persists sequence and enforces atomic updates."""

    event_id: Identifier
    sequence: PositiveInt
    type: Identifier
    run_id: Identifier | None = None
    trace_id: Identifier | None = None
    node_id: Identifier | None = None
    payload: JsonObject = Field(default_factory=dict)
    timestamp: AwareDatetime
