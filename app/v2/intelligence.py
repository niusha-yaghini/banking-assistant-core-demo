"""Provider-neutral native tool calling and provider interface."""

from typing import Callable, Literal, Protocol

from pydantic import Field, JsonValue, model_validator

from .contracts import Contract, Identifier, StructuredError, Text


UNSUPPORTED_REQUEST_ANSWER = "در حال حاضر این درخواست پشتیبانی نمی‌شود."


class ProviderError(Exception):
    def __init__(self, error: StructuredError, diagnostics: dict[str, str | int | bool | None] | None = None):
        super().__init__(error.message)
        self.error = error
        self.diagnostics = diagnostics


TransportCapture = Callable[[Literal["request", "response"], bytes | None], None]


class ToolDefinition(Contract):
    name: Identifier
    description: Text
    parameters: dict[str, JsonValue]


class LLMToolCall(Contract):
    call_id: Identifier
    name: Identifier
    arguments: dict[str, JsonValue]
    provider_index: int | None = Field(default=None, ge=0)


class LLMMessage(Contract):
    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""
    tool_calls: list[LLMToolCall] = Field(default_factory=list)
    tool_call_id: Identifier | None = None

    @model_validator(mode="after")
    def check_correlations(self):
        if self.tool_calls and self.role != "assistant":
            raise ValueError("Only assistant messages can carry calls.")
        if (self.tool_call_id is not None) != (self.role == "tool"):
            raise ValueError("Tool result messages require their corresponding call ID.")
        return self


class GenerationConfig(Contract):
    temperature: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    max_output_tokens: int | None = Field(default=None, gt=0)
    seed: int | None = None


class ModelCapabilities(Contract):
    native_tool_calling: bool
    multiple_tool_calls: bool
    structured_output: bool
    context_tokens: int | None = Field(default=None, gt=0)


class InferenceMetadata(Contract):
    provider: Identifier | None = None
    model: Identifier | None = None
    provider_request_id: Identifier | None = None
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    latency_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    finish_reason: Text | None = None
    total_duration_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    load_duration_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    prompt_eval_duration_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    generation_duration_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class LLMRequest(Contract):
    request_id: Identifier
    model: Identifier
    messages: list[LLMMessage] = Field(min_length=1)
    tools: list[ToolDefinition] = Field(default_factory=list)
    generation_config: GenerationConfig = Field(default_factory=GenerationConfig)


class LLMResponse(Contract):
    request_id: Identifier | None = None
    answer: str | None = None
    tool_calls: list[LLMToolCall] = Field(default_factory=list)
    metadata: InferenceMetadata | None = None

    @model_validator(mode="after")
    def check_content(self):
        if not self.tool_calls and not (self.answer and self.answer.strip()):
            raise ValueError("An intelligence response requires an answer or at least one tool call.")
        return self


class LLMProvider(Protocol):
    def capabilities(self) -> ModelCapabilities: ...

    def generate(self, request: LLMRequest) -> LLMResponse: ...
