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
    response: "Response | None" = None
    response_duration_ms: NonNegativeInt | None = None

    @model_validator(mode="after")
    def response_scope(self):
        if self.response is not None and (self.role != "assistant" or self.response.scope != self.scope
                or self.response.run_id != self.run_id or self.response.response_id != self.response_id):
            raise ValueError("Invalid message response scope")
        return self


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
    selection_token: Identifier | None = None
    status: RunStatus = RunStatus.QUEUED
    version: NonNegativeInt = 0
    execution_owner: ExecutionOwner = ExecutionOwner.AGENT
    budget: ExecutionBudget = Field(default_factory=ExecutionBudget)
    checkpoint_ref: Identifier | None = None
    interaction_ref: Identifier | None = None
    termination_reason: Identifier | None = None
    created_at: AwareDatetime


class TaskStatus(StrEnum):
    OPEN = "OPEN"
    WAITING_FOR_INPUT = "WAITING_FOR_INPUT"
    SUSPENDED = "SUSPENDED"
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
    INVALIDATED = "INVALIDATED"


class Operation(ScopedContract):
    operation_id: Identifier
    task_id: Identifier
    kind: Identifier
    status: OperationStatus = OperationStatus.DRAFT
    revision: NonNegativeInt = 0
    canonical_parameters: JsonObject = Field(default_factory=dict)
    derived_parameters: JsonObject = Field(default_factory=dict)
    created_at: AwareDatetime


# M07 bounded durable memory; historical identifiers are not grants or live values.
class HistoricalEntity(ScopedContract):
    entity: Identifier
    entity_id: Identifier | None = None
    alias: Annotated[str, Field(strict=True, max_length=160)] | None = None
    source_run_id: Identifier
    source_message_id: Identifier
    observation_id: Identifier
    row_index: NonNegativeInt

    @model_validator(mode="after")
    def safe_alias(self):
        from .security.synthetic_text import safe_text
        if self.alias is not None and not safe_text(self.alias):
            raise ValueError("Unsafe historical alias")
        return self


class PresentedCollection(ScopedContract):
    presentation_id: Identifier
    source_run_id: Identifier
    source_message_id: Identifier
    observation_id: Identifier
    entity: Identifier
    rows: Annotated[tuple[HistoricalEntity, ...], Field(max_length=100)]
    fields: Annotated[tuple[Identifier, ...], Field(max_length=6)]
    version: PositiveInt
    created_at: AwareDatetime

    @model_validator(mode="after")
    def provenance(self):
        if any(r.scope != self.scope or r.source_run_id != self.source_run_id
               or r.source_message_id != self.source_message_id or r.observation_id != self.observation_id
               or r.entity != self.entity for r in self.rows):
            raise ValueError("Presentation scope or provenance mismatch")
        if len({r.row_index for r in self.rows}) != len(self.rows):
            raise ValueError("Duplicate presentation row")
        return self


class TaskCheckpoint(ScopedContract):
    checkpoint_id: Identifier
    run_id: Identifier
    message_id: Identifier
    task_id: Identifier
    operation_id: Identifier
    task_version: NonNegativeInt
    operation_revision: NonNegativeInt
    execution_owner: Literal[ExecutionOwner.AGENT] = ExecutionOwner.AGENT
    created_at: AwareDatetime


class TaskRecord(Contract):
    task: Task
    operation: Operation
    dependencies: Annotated[tuple[Identifier, ...], Field(max_length=8)] = ()
    source_message_id: Identifier
    updated_at: AwareDatetime
    checkpoint: TaskCheckpoint
    execution_owner: Literal[ExecutionOwner.AGENT] = ExecutionOwner.AGENT

    @model_validator(mode="after")
    def consistent(self):
        t, o, c = self.task, self.operation, self.checkpoint
        if (t.scope != o.scope or t.scope != c.scope or t.operation_refs != (o.operation_id,)
                or o.task_id != t.task_id or o.kind != "read_only_task" or c.task_id != t.task_id
                or c.operation_id != o.operation_id or c.task_version != t.version
                or c.operation_revision != o.revision or t.task_id in self.dependencies
                or len(set(self.dependencies)) != len(self.dependencies)):
            raise ValueError("Inconsistent task record")
        if o.status not in (OperationStatus.DRAFT, OperationStatus.WAITING_INPUT,
                            OperationStatus.SUCCEEDED, OperationStatus.CANCELLED):
            raise ValueError("Invalid read-only operation lifecycle")
        from .security.synthetic_text import safe_text
        keys = {'subject','scope','period','amount','unit','filter','sort','limit','constraint','method','destination'}
        if (len(t.goal)>256 or not safe_text(t.goal) or not set(o.canonical_parameters)<=keys
                or any(not isinstance(v,str) or not 1<=len(v)<=256 or not safe_text(v)
                       for v in o.canonical_parameters.values())):
            raise ValueError("Unsafe or untyped task parameter")
        expected = {TaskStatus.OPEN:OperationStatus.DRAFT, TaskStatus.WAITING_FOR_INPUT:OperationStatus.WAITING_INPUT,
                    TaskStatus.SUSPENDED:OperationStatus.WAITING_INPUT,TaskStatus.COMPLETED:OperationStatus.SUCCEEDED,
                    TaskStatus.CANCELLED:OperationStatus.CANCELLED}
        if expected.get(t.status)!=o.status or o.derived_parameters:
            raise ValueError("M07 stores only read-only task lifecycle; no derived financial parameters")
        return self


class ConversationNote(ScopedContract):
    note_id: Identifier
    kind: Literal['PREFERENCE','CONSTRAINT','USER_NOTE']
    text: Annotated[str, Field(strict=True, min_length=1, max_length=256)]
    source_run_id: Identifier
    source_message_id: Identifier
    created_at: AwareDatetime

    @model_validator(mode="after")
    def safe_note(self):
        from .security.synthetic_text import safe_text
        if not safe_text(self.text): raise ValueError("Unsafe conversation note")
        return self


class PresentationSelection(ScopedContract):
    presentation_id: Identifier
    ordinal: Annotated[int, Field(strict=True, ge=1, le=100)]
    source_run_id: Identifier
    source_message_id: Identifier


class MemorySnapshot(VersionedContract):
    version: NonNegativeInt = 0
    facts: Annotated[tuple[HistoricalEntity, ...], Field(max_length=64)] = ()
    notes: Annotated[tuple[ConversationNote, ...], Field(max_length=24)] = ()
    presentations: Annotated[tuple[PresentedCollection, ...], Field(max_length=12)] = ()
    task_records: Annotated[tuple[TaskRecord, ...], Field(max_length=24)] = ()
    selection: PresentationSelection | None = None

    @property
    def open_refs(self):
        return tuple(r.task.task_id for r in self.task_records if r.task.status in
                     (TaskStatus.OPEN, TaskStatus.WAITING_FOR_INPUT, TaskStatus.SUSPENDED))

    @model_validator(mode="after")
    def dependency_graph(self):
        tasks = {r.task.task_id:r for r in self.task_records}
        if (len(tasks) != len(self.task_records) or len({p.presentation_id for p in self.presentations}) != len(self.presentations)
                or len({n.note_id for n in self.notes}) != len(self.notes)):
            raise ValueError("Duplicate memory record")
        if self.selection is not None and not any(p.presentation_id==self.selection.presentation_id and
                p.scope==self.selection.scope and self.selection.ordinal<=len(p.rows) for p in self.presentations):
            raise ValueError("Invalid presentation selection")
        if sum(len(p.rows) for p in self.presentations)>300:
            raise ValueError("Presentation row retention budget exceeded")
        if any(p.version > self.version for p in self.presentations):
            raise ValueError("Invalid presentation version")
        visited=set(); visiting=set()
        def visit(key):
            if key not in tasks or key in visiting:
                raise ValueError("Invalid task dependency")
            if key in visited: return
            visiting.add(key)
            for parent in tasks[key].dependencies: visit(parent)
            visiting.remove(key); visited.add(key)
        for key in tasks: visit(key)
        return self

class ConversationState(ScopedContract):
    """Compact reference-based state, deliberately without embedded history."""

    version: NonNegativeInt = 0
    active_run_ref: Identifier | None = None
    open_task_refs: tuple[Identifier, ...] = ()
    pending_interaction_refs: tuple[Identifier, ...] = ()
    execution_owner: ExecutionOwner | None = None
    last_event_sequence: NonNegativeInt = 0
    memory: MemorySnapshot = Field(default_factory=MemorySnapshot)

    @model_validator(mode="after")
    def scoped_memory(self):
        if (any(f.scope != self.scope for f in self.memory.facts)
                or any(n.scope != self.scope for n in self.memory.notes)
                or (self.memory.selection is not None and self.memory.selection.scope != self.scope)
                or any(p.scope != self.scope for p in self.memory.presentations)
                or any(r.task.scope != self.scope for r in self.memory.task_records)
                or self.open_task_refs != self.memory.open_refs):
            raise ValueError("Memory scope or task references mismatch")
        return self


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
    type: Literal["text", "heading", "summary"] = "text"
    content: Annotated[Text, Field(max_length=16000)]


class MetricBlock(Contract):
    type: Literal["metric"] = "metric"
    label: Annotated[Text, Field(max_length=256)]
    value: Annotated[Text, Field(max_length=512)]


class CollectionBlock(Contract):
    type: Literal["table", "list", "key_value", "collapsible"]
    headers: Annotated[tuple[Text, ...], Field(min_length=1, max_length=6)]
    rows: Annotated[tuple[tuple[Text, ...], ...], Field(min_length=1, max_length=100)]

    @model_validator(mode="after")
    def rectangular(self):
        if any(len(row) != len(self.headers) for row in self.rows):
            raise ValueError("Invalid collection shape")
        if self.type == "key_value" and len(self.headers) != 2:
            raise ValueError("Key-value requires two columns")
        return self


class ChartPoint(Contract):
    label: Annotated[Text, Field(max_length=512)]
    value: Annotated[Text, Field(max_length=512)]
    # Decimal string, not a JS number: preserves exact integer/decimal values.
    number: Annotated[str, Field(strict=True, pattern=r"^-?(?:0|[1-9][0-9]{0,18})(?:\.[0-9]{1,6})?$")]


class ChartBlock(Contract):
    type: Literal["chart"] = "chart"
    chart_type: Literal["bar", "line"]
    x_label: Annotated[Text, Field(max_length=256)]
    y_label: Annotated[Text, Field(max_length=256)]
    points: Annotated[tuple[ChartPoint, ...], Field(min_length=1, max_length=100)]


class ProgressBlock(Contract):
    type: Literal["progress"] = "progress"
    label: Annotated[Text, Field(max_length=256)]
    value: Annotated[Text, Field(max_length=512)]
    basis_points: Annotated[int, Field(strict=True, ge=0, le=10000)]


class DividerBlock(Contract):
    type: Literal["divider"] = "divider"


# M10: model proposals carry labels and types only; backend issues every ID.
InteractionKind = Literal["single_select", "multi_select", "action_buttons", "form",
                          "text_input", "amount_input", "date_input", "date_range_input"]
InteractionLabel = Annotated[Text, Field(max_length=160)]


class InteractionFieldSpec(Contract):
    label: InteractionLabel
    kind: Literal["text", "amount", "date", "date_range"]
    required: Annotated[bool, Field(strict=True)] = True
    unit: Literal["IRR", "TOMAN"] | None = None

    @model_validator(mode="after")
    def validate_unit(self):
        if (self.kind == "amount") != (self.unit is not None):
            raise ValueError("Amount needs an explicit unit")
        return self


class InteractionSpec(Contract):
    kind: InteractionKind
    prompt: Annotated[Text, Field(max_length=480)]
    options: Annotated[tuple[InteractionLabel, ...], Field(max_length=12)] = ()
    fields: Annotated[tuple[InteractionFieldSpec, ...], Field(max_length=6)] = ()
    continuation: Literal["collect", "agent"] = "agent"

    @model_validator(mode="after")
    def shape(self):
        from .security.synthetic_text import safe_text, _decimal_text
        import re
        # Conservative form-label DLP: never solicit credentials or identifiers.
        # This is a security constraint, not intent routing.
        sensitive = re.compile(r'\b(?:otp|pin|cvv2?|password|passwd|secret|token|iban|card number|account number)\b|رمز|کد\s*(?:ملی|ت[اأ]یید)|شماره\s*(?:کارت|حساب|شبا)', re.I)
        labels = [*self.options, *(f.label for f in self.fields)]
        if not all(safe_text(v) and v == v.strip() and not sensitive.search(_decimal_text(v)) for v in [self.prompt, *labels]):
            raise ValueError("Unsafe interaction text")
        import unicodedata
        normalized = [unicodedata.normalize('NFKC', v).casefold() for v in labels]
        if len(normalized) != len(set(normalized)):
            raise ValueError("Duplicate labels")
        if self.kind in ("single_select", "multi_select", "action_buttons"):
            if not self.options or self.fields:
                raise ValueError("Selection needs options only")
        elif self.kind == "form":
            if self.options or not self.fields:
                raise ValueError("Form needs fields only")
        elif self.options or len(self.fields) != 1 or self.fields[0].kind + "_input" != self.kind:
            raise ValueError("Input kind mismatch")
        return self


class InteractionOption(Contract):
    option_id: Identifier
    label: InteractionLabel


class InteractionField(InteractionFieldSpec):
    field_id: Identifier


class InteractionBlock(Contract):
    type: Literal["interaction"] = "interaction"
    interaction_id: Identifier
    revision: NonNegativeInt = 0
    kind: InteractionKind
    prompt: Annotated[Text, Field(max_length=480)]
    options: Annotated[tuple[InteractionOption, ...], Field(max_length=12)] = ()
    fields: Annotated[tuple[InteractionField, ...], Field(max_length=6)] = ()
    continuation: Literal["collect", "agent"]
    expires_at: AwareDatetime
    draft_values: Annotated[JsonObject, Field(max_length=6)] = Field(default_factory=dict)
    analysis_request: JsonObject | None = None

    @model_validator(mode="after")
    def validate_block(self):
        InteractionSpec(kind=self.kind, prompt=self.prompt, options=tuple(o.label for o in self.options),
                        fields=tuple(InteractionFieldSpec.model_validate(f.model_dump(exclude={'field_id'})) for f in self.fields),
                        continuation=self.continuation)
        ids = [self.interaction_id, *(o.option_id for o in self.options), *(f.field_id for f in self.fields)]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate interaction IDs")
        if self.analysis_request is not None:
            from .workflows.analytical import SpendingArguments, ALL_ACCOUNTS
            if self.analysis_request.get('kind')=='transaction_scope':
                from .workflows.transaction_scope import PendingTransaction
                PendingTransaction.model_validate(self.analysis_request)
                invalid_scope=False
            else:
                request=SpendingArguments.model_validate(self.analysis_request)
                invalid_scope=request.account_alias is not None or request.all_accounts or request.account_scope is not None
            if (self.continuation!='collect' or self.kind!='action_buttons' or self.revision!=0
                    or invalid_scope or not self.options or self.options[-1].label!=ALL_ACCOUNTS or self.draft_values):
                raise ValueError('Invalid analytical interaction')
        if self.draft_values:
            from .interactions.values import validate_field_value
            fields = {f.field_id:f for f in self.fields}
            if not set(self.draft_values) <= fields.keys() or self.revision==0:
                raise ValueError("Invalid draft binding")
            for key,value in self.draft_values.items(): validate_field_value(fields[key],value)
        return self


class FinancialBlock(Contract):
    """Historical backend-issued operation pointer; never contains a challenge."""
    type: Literal['operation_summary','receipt','execution_status'] = 'operation_summary'
    operation_id: Identifier
    revision: NonNegativeInt
    status: Literal['WAITING_INPUT','AWAITING_CONFIRMATION','SUCCEEDED','FAILED','CANCELLED','EXPIRED','INVALIDATED','PARTIAL','FAILED_BATCH','DISPATCHING','UNKNOWN']
    # Snapshot is backend-rendered, not an executable callback or live grant.
    content: Annotated[Text, Field(max_length=2000)]
    synthetic: Literal[True] = True

    @model_validator(mode='after')
    def lifecycle(self):
        if (self.type=='receipt') != (self.status in ('SUCCEEDED','PARTIAL','FAILED_BATCH')) or (self.type=='operation_summary') != (self.status in ('WAITING_INPUT','AWAITING_CONFIRMATION')):
            raise ValueError('Financial block status mismatch')
        return self


class CardDetailsBlock(Contract):
    """Display-only pointer to current scoped MOCK card details; no numbers or secrets."""
    type: Literal['card_details'] = 'card_details'
    synthetic: Literal[True] = True
    card_aliases: Annotated[tuple[Annotated[Text, Field(max_length=160)], ...], Field(min_length=1,max_length=100)]

    @model_validator(mode='after')
    def safe_aliases(self):
        from .security.synthetic_text import safe_text
        if len(set(self.card_aliases))!=len(self.card_aliases) or not all(safe_text(a) for a in self.card_aliases):
            raise ValueError('Invalid card aliases')
        return self


ResponseBlock = Annotated[CardDetailsBlock | TextBlock | MetricBlock | CollectionBlock | ChartBlock | ProgressBlock | DividerBlock | InteractionBlock | FinancialBlock,
                          Field(discriminator="type")]


class Response(ScopedContract):
    """Versioned backend-issued historical informational response snapshot."""

    response_id: Identifier
    run_id: Identifier
    origin: ResponseOrigin
    component_version: Literal[1] = 1
    binding_refs: Annotated[tuple[ValueReference, ...], Field(max_length=120)] = ()
    blocks: Annotated[tuple[ResponseBlock, ...], Field(min_length=1, max_length=256)]
    interaction_refs: tuple[Identifier, ...] = ()
    created_at: AwareDatetime

    @model_validator(mode="after")
    def informational_only(self):
        # Only backend-issued nonfinancial interaction blocks in M10.
        interactions = tuple(b for b in self.blocks if isinstance(b, InteractionBlock))
        if (len(interactions) > 1 or self.interaction_refs != tuple(b.interaction_id for b in interactions)
                or any(b.expires_at <= self.created_at for b in interactions)
                or (interactions and self.binding_refs)):
            raise ValueError("Invalid interaction binding")
        financial=tuple(b for b in self.blocks if isinstance(b,FinancialBlock))
        if (len(financial)>2 or (len(financial)==2 and (financial[0].type!='receipt' or financial[0].status!='SUCCEEDED' or financial[1].type!='operation_summary' or financial[0].operation_id==financial[1].operation_id))) or (financial and (interactions or self.binding_refs or self.origin not in (ResponseOrigin.WORKFLOW,ResponseOrigin.BACKEND))):
            raise ValueError("Invalid financial snapshot")
        from .security.synthetic_text import structural_error
        # Defense in depth for stored backend components, even when reconstructed
        # from history. Binding validation and units remain the renderer's job.
        visible=[]
        for block in self.blocks:
            if isinstance(block,InteractionBlock):
                visible.extend((block.prompt, *(o.label for o in block.options), *(f.label for f in block.fields)))
            elif isinstance(block,(TextBlock,FinancialBlock)): visible.append(block.content)
            elif isinstance(block,(MetricBlock,ProgressBlock)): visible.extend((block.label,block.value))
            elif isinstance(block,CollectionBlock):
                visible.extend(block.headers)
                visible.extend(cell for row in block.rows for cell in row)
            elif isinstance(block,ChartBlock):
                visible.extend((block.x_label,block.y_label))
                visible.extend(v for point in block.points for v in (point.label,point.value))
        joined="\n".join(visible)
        if joined.strip() and structural_error(joined):
            raise ValueError("Unsafe rendered response snapshot")
        if not joined.strip(): raise ValueError("Response needs visible content")
        return self


Message.model_rebuild()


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
