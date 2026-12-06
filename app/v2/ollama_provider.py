"""Native Ollama chat transport for approved V2 development origins."""

import json
import re
from contextlib import closing
from math import isfinite
from threading import Lock
from time import perf_counter

import httpx
from pydantic import ConfigDict, Field, ValidationError, ValidationInfo, field_validator, model_validator

from .contracts import Contract, ErrorCategory, Identifier, StructuredError
from .intelligence import (
    InferenceMetadata, LLMRequest, LLMResponse, LLMToolCall, ModelCapabilities, ProviderError, TransportCapture,
)


_CAPTURE_LIMIT = 128 * 1024
_RESPONSE_LIMIT = 2 * 1024 * 1024
_GENERATED_PREFIX = "ollama-generated:"
DEFAULT_MODEL = "qwen3:4b-instruct-2507-q4_K_M"
DEFAULT_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_MAX_OUTPUT_TOKENS = 512
DEFAULT_NUM_CTX = 4096
TRUSTED_REMOTE_ORIGIN = "http://192.168.250.223:11434"


class OllamaConfig(Contract):
    model_config = ConfigDict(frozen=True)

    model: Identifier = DEFAULT_MODEL
    base_url: str = DEFAULT_BASE_URL
    timeout_seconds: float = Field(default=180, gt=0, allow_inf_nan=False)
    temperature: float = Field(default=0.7, ge=0, le=2, allow_inf_nan=False)
    top_p: float = Field(default=0.8, ge=0, le=1)
    top_k: int = Field(default=20, ge=0, le=2**31 - 1)
    min_p: float = Field(default=0.0, ge=0, le=1)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)
    max_output_tokens: int = Field(default=DEFAULT_MAX_OUTPUT_TOKENS, gt=0, le=2**31 - 1)
    num_thread: int = Field(default=8, gt=0)
    num_gpu: int = Field(default=0, ge=0)
    num_ctx: int = Field(default=DEFAULT_NUM_CTX, gt=0, validate_default=True)
    keep_alive: str = Field(default="30m", pattern=r"^(?:0|-1|[0-9]+(?:ms|s|m|h))$")
    think: bool | Identifier | None = None
    capture_synthetic_transport: bool = False

    @field_validator("max_output_tokens", mode="before")
    @classmethod
    def parse_output_budget(cls, value: object) -> object:
        if isinstance(value, str):
            digits = value.strip()
            if re.fullmatch(r"[0-9]+", digits):
                significant = digits.lstrip("0") or "0"
                if len(significant) <= 10:
                    return int(significant)
        return value

    @field_validator("num_ctx", mode="before")
    @classmethod
    def parse_context_window(cls, value: object) -> object:
        if isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()):
            return int(value.strip().lstrip("0") or "0")
        return value

    @field_validator("num_ctx")
    @classmethod
    def check_context_window(cls, value: int, info: ValidationInfo) -> int:
        budget = info.data.get("max_output_tokens")
        if budget is not None and budget >= value:
            raise ValueError("The V2 context window must exceed the maximum output token budget.")
        return value

    @field_validator("base_url")
    @classmethod
    def check_origin(cls, value: str) -> str:
        if value == TRUSTED_REMOTE_ORIGIN:
            return value
        origin = re.fullmatch(r"http://(?:127\.0\.0\.1|\[::1\])(?::([0-9]{1,5}))?", value)
        if origin is None or (origin[1] is not None and not 1 <= int(origin[1]) <= 65535):
            raise ValueError("Ollama requires a literal loopback or approved internal HTTP origin.")
        return value

    @property
    def is_trusted_remote(self) -> bool:
        return self.base_url == TRUSTED_REMOTE_ORIGIN

    @model_validator(mode="after")
    def check_model_tag(self):
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*:[A-Za-z0-9][A-Za-z0-9_.-]*", self.model)
                or re.search(r"(?i)(?:^|[.:-])cloud(?:$|[.:-])", self.model)):
            raise ValueError("Ollama requires an explicit installed model tag.")
        return self


class OllamaAdvertisement(Contract):
    model_config = ConfigDict(frozen=True)

    native_tools: bool | None = None
    thinking: bool | None = None
    thinking_values: tuple[bool | Identifier, ...] = ()


def _failure(code: str, message: str, *, invalid_output: bool = False) -> ProviderError:
    category = ErrorCategory.INVALID_INTELLIGENCE_OUTPUT if invalid_output else ErrorCategory.PROVIDER_FAILURE
    return ProviderError(StructuredError(category=category, code=code, message=message))


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")
        result[key] = value
    return result


def _invalid_constant(_value):
    raise ValueError("Invalid JSON constant.")


def _finite_float(value):
    number = float(value)
    if not isfinite(number):
        raise ValueError("Invalid JSON number.")
    return number


def _schema_branches(schema, root, refs=()):
    if not isinstance(schema, dict):
        return ({},)
    reference = schema.get("$ref")
    if reference is not None:
        if not reference.startswith("#/") or reference in refs:
            raise ValueError("Unsupported local schema reference.")
        target = root
        for token in reference[2:].split("/"):
            key = token.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or key not in target:
                raise ValueError("Unresolved local schema reference.")
            target = target[key]
        return _schema_branches(target, root, (*refs, reference))
    for keyword in ("anyOf", "oneOf"):
        if keyword in schema:
            return tuple(branch for item in schema[keyword] for branch in _schema_branches(item, root, refs))
    return (schema,)


def _normalize_arguments(value, schemas, root):
    branches = [branch for schema in schemas for branch in _schema_branches(schema, root)]
    types = [
        set(branch["type"]) if isinstance(branch.get("type"), list) else {branch.get("type")}
        for branch in branches
    ]
    expected = set().union(*types)
    containers = expected & {"object", "array"}
    if isinstance(value, str) and containers and expected <= {"object", "array", "null"}:
        value = json.loads(value, object_pairs_hook=_unique_object, parse_constant=_invalid_constant,
                           parse_float=_finite_float)
        if not (("object" in containers and isinstance(value, dict))
                or ("array" in containers and isinstance(value, list))):
            raise ValueError("Encoded argument does not match the declared container type.")
    if isinstance(value, dict):
        applicable = [branch for branch, kinds in zip(branches, types) if kinds & {"object", None}]
        return {
            key: _normalize_arguments(item, [
                branch.get("properties", {}).get(key, branch.get("additionalProperties", {}))
                for branch in applicable
            ], root) if applicable else item
            for key, item in value.items()
        }
    if isinstance(value, list):
        applicable = [branch for branch, kinds in zip(branches, types) if kinds & {"array", None}]
        return [
            _normalize_arguments(item, [
                branch["prefixItems"][index] if index < len(branch.get("prefixItems", ())) else branch.get("items", {})
                for branch in applicable
            ], root) if applicable else item
            for index, item in enumerate(value)
        ]
    return value


class OllamaProvider:
    def __init__(self, config: OllamaConfig, *, transport: httpx.BaseTransport | None = None):
        self.config = OllamaConfig.model_validate(config.model_dump())
        self._client = httpx.Client(
            base_url=self.config.base_url, timeout=self.config.timeout_seconds,
            transport=transport, trust_env=False, follow_redirects=False,
            headers={"Content-Type": "application/json", "Accept-Encoding": "identity"},
        )
        self._metadata_lock = Lock()
        self._advertisement: OllamaAdvertisement | None = None

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_error):
        self.close()

    def discover_capabilities(self, *, refresh: bool = False) -> OllamaAdvertisement:
        """Explicit /api/show metadata discovery. A missing list leaves capabilities unknown."""
        with self._metadata_lock:
            if self._advertisement is not None and not refresh:
                return self._advertisement
            self._advertisement = None
            payload, _ = self._post("/api/show", {"model": self.config.model})
            if payload.get("remote_host") or payload.get("remote_model"):
                raise _failure("OLLAMA_REMOTE_MODEL", "مدل واگذارشده به سرویس ابری مجاز نیست.")
            capabilities = payload.get("capabilities")
            thinking = payload.get("thinking")
            values = thinking.get("values", []) if isinstance(thinking, dict) else []
            if not isinstance(values, list) or any(
                type(value) is not bool and (not isinstance(value, str) or not value or any(c.isspace() for c in value))
                for value in values
            ):
                raise _failure("INVALID_OLLAMA_METADATA", "فراداده قابلیت‌های مدل معتبر نیست.")
            if capabilities is None:
                self._advertisement = OllamaAdvertisement()
            elif isinstance(capabilities, list) and all(isinstance(item, str) for item in capabilities):
                self._advertisement = OllamaAdvertisement(
                    native_tools="tools" in capabilities, thinking="thinking" in capabilities,
                    thinking_values=tuple(values),
                )
            else:
                raise _failure("INVALID_OLLAMA_METADATA", "فراداده قابلیت‌های مدل معتبر نیست.")
            return self._advertisement

    def capabilities(self) -> ModelCapabilities:
        with self._metadata_lock:
            advertised = self._advertisement
        return ModelCapabilities(
            native_tool_calling=advertised is not None and advertised.native_tools is True,
            # Inventory does not establish model multi-call generation. The adapter still accepts native call lists.
            multiple_tool_calls=False, structured_output=False, context_tokens=self.config.num_ctx,
        )

    def generate(self, request: LLMRequest) -> LLMResponse:
        return self.generate_with_capture(request, None)

    def generate_with_capture(self, request: LLMRequest, capture: TransportCapture | None) -> LLMResponse:
        with self._metadata_lock:
            advertised = self._advertisement
        if request.model != self.config.model:
            raise _failure("OLLAMA_CONFIGURATION_MISMATCH", "مدل درخواست با تنظیمات ارائه‌دهنده یکسان نیست.")
        if advertised is None or (request.tools and advertised.native_tools is None):
            raise _failure("OLLAMA_CAPABILITY_UNKNOWN", "قابلیت ابزار مدل Ollama هنوز مشخص نشده است.")
        if request.tools and advertised.native_tools is False:
            raise _failure("OLLAMA_NATIVE_TOOLS_UNSUPPORTED", "مدل Ollama از ابزارهای بومی پشتیبانی نمی‌کند.")
        if self.config.think is not None and (advertised.thinking is not True or
                                             self.config.think not in advertised.thinking_values):
            raise _failure("OLLAMA_THINKING_UNSUPPORTED", "تنظیم تفکر برای این مدل تأیید نشده است.")
        body = self._body(request)
        result, elapsed = self._post("/api/chat", body, capture=capture if self.config.capture_synthetic_transport else None)
        schemas = {definition.name: definition.parameters for definition in request.tools}
        return self._adapt(request.request_id, result, elapsed, body["options"]["num_predict"], schemas)

    def _body(self, request: LLMRequest) -> dict:
        config = self.config
        generation = request.generation_config
        temperature = config.temperature if generation.temperature is None else generation.temperature
        seed = config.seed if generation.seed is None else generation.seed
        budget = config.max_output_tokens if generation.max_output_tokens is None else generation.max_output_tokens
        if not (0 <= temperature <= 2 and 0 <= seed <= 2**31 - 1 and 0 < budget <= 2**31 - 1
                and budget < config.num_ctx):
            raise _failure("INVALID_OLLAMA_GENERATION_CONFIG", "تنظیمات تولید مدل Ollama معتبر نیست.")
        if any(message.role == "tool" or message.tool_calls for message in request.messages):
            raise _failure("OLLAMA_HISTORY_ASSOCIATION_UNSUPPORTED", "تاریخچه بومی ابزار برای این مسیر تعریف نشده است.")
        body = {
            "model": config.model,
            "messages": [{"role": item.role, "content": item.content} for item in request.messages],
            "tools": [{"type": "function", "function": definition.model_dump(mode="json")}
                      for definition in request.tools],
            "stream": False,
            "options": {"temperature": temperature, "top_p": config.top_p, "top_k": config.top_k,
                        "min_p": config.min_p, "seed": seed, "num_predict": budget, "num_ctx": config.num_ctx},
            "keep_alive": config.keep_alive,
        }
        if not config.is_trusted_remote:
            body["options"].update(num_thread=config.num_thread, num_gpu=config.num_gpu)
        if config.think is not None:
            body["think"] = config.think
        return body

    def _post(self, path, payload, *, capture=None):
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        request = self._client.build_request("POST", path, content=body)
        started = perf_counter()
        if capture is not None:
            sent = request.content
            capture("request", sent if len(sent) <= _CAPTURE_LIMIT else None)
        try:
            with closing(self._client.send(request, stream=True)) as response:
                content = bytearray()
                # MockTransport may supply an already buffered response.
                chunks = (response.content,) if response.is_stream_consumed else response.iter_raw()
                for chunk in chunks:
                    if len(content) + len(chunk) > _RESPONSE_LIMIT:
                        if capture is not None:
                            capture("response", None)
                        raise _failure("OLLAMA_RESPONSE_TOO_LARGE", "پاسخ مدل Ollama بیش از حد بزرگ است.")
                    content.extend(chunk)
                raw = bytes(content)
                if capture is not None:
                    capture("response", raw if len(raw) <= _CAPTURE_LIMIT else None)
                if response.status_code == 404:
                    raise _failure("OLLAMA_MODEL_UNAVAILABLE", "مدل یا مسیر Ollama در دسترس نیست.")
                if not response.is_success:
                    raise _failure("OLLAMA_HTTP_ERROR", "درخواست Ollama با خطای HTTP روبه‌رو شد.")
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise _failure("OLLAMA_UNSUPPORTED_ENCODING", "قالب انتقال پاسخ مدل پشتیبانی نمی‌شود.")
        except httpx.TimeoutException as exc:
            raise _failure("OLLAMA_TIMEOUT", "مهلت درخواست Ollama به پایان رسید.") from exc
        except httpx.ConnectError as exc:
            raise _failure("OLLAMA_CONNECTION_FAILED", "اتصال به Ollama برقرار نشد.") from exc
        except httpx.HTTPError as exc:
            raise _failure("OLLAMA_TRANSPORT_ERROR", "انتقال پاسخ Ollama با خطا روبه‌رو شد.") from exc
        try:
            result = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
            if not isinstance(result, dict) or "error" in result:
                raise ValueError("Expected a response object.")
        except (ValueError, RecursionError) as exc:
            raise _failure("INVALID_OLLAMA_RESPONSE", "ساختار پاسخ Ollama معتبر نیست.", invalid_output=True) from exc
        if path == "/api/chat" and (result.get("remote_host") or result.get("remote_model")):
            if capture is not None:
                capture("response", None)
            raise _failure("OLLAMA_REMOTE_MODEL", "پاسخ از مسیر مدل واگذارشده به سرویس ابری دریافت شد.")
        return result, (perf_counter() - started) * 1000

    @staticmethod
    def _adapt(request_id, payload, elapsed, budget, schemas=None):
        reason = payload.get("done_reason")
        counts = (payload.get("prompt_eval_count"), payload.get("eval_count"))
        if (payload.get("done") is not True or reason not in (None, "stop", "tool_calls")
                or (reason is None and type(counts[1]) is int and counts[1] >= budget)):
            message = payload.get("message")
            done = payload.get("done")
            failure = _failure("OLLAMA_INCOMPLETE_GENERATION",
                               "پاسخ مدل کامل نشد. لطفاً درخواست خود را دوباره ارسال کنید.", invalid_output=True)
            failure.diagnostics = {
                "done": done if type(done) is bool else None,
                "done_reason": reason if reason in (None, "stop", "tool_calls", "length", "load", "unload") else "other",
                "output_token_budget": budget,
                "generated_tokens": counts[1] if type(counts[1]) is int and counts[1] >= 0 else None,
                **{f"has_{key}": bool(message.get(key)) if isinstance(message, dict) else None
                   for key in ("thinking", "content", "tool_calls")},
            }
            raise failure
        message = payload.get("message")
        if (not isinstance(message, dict) or message.get("role") != "assistant"
                or not isinstance(message.get("content", ""), str)):
            raise _failure("INVALID_OLLAMA_MESSAGE", "پیام دستیار معتبر نیست.", invalid_output=True)
        raw_calls = message.get("tool_calls", [])
        calls = []
        seen = set()
        try:
            if not isinstance(raw_calls, list):
                raise ValueError("Expected a native call list.")
            for index, entry in enumerate(raw_calls, 1):
                if not isinstance(entry, dict) or entry.get("type", "function") != "function":
                    raise ValueError("Expected a native function call.")
                function = entry.get("function")
                if not isinstance(function, dict):
                    raise ValueError("Expected a native function.")
                name = function.get("name")
                arguments = function.get("arguments")
                schema = (schemas or {}).get(name) if isinstance(name, str) else None
                if schema is not None:
                    arguments = _normalize_arguments(arguments, (schema,), schema)
                if not isinstance(arguments, dict):
                    raise ValueError("Expected an argument object.")
                provider_id = entry.get("id")
                if "id" in entry and (not isinstance(provider_id, str) or provider_id.startswith(_GENERATED_PREFIX)):
                    raise ValueError("Invalid provider call ID.")
                call_id = provider_id if "id" in entry else f"{_GENERATED_PREFIX}{request_id}:{index}"
                call = LLMToolCall(call_id=call_id, name=name, arguments=arguments,
                                   provider_index=function.get("index"))
                if call_id in seen:
                    raise ValueError("Duplicate call ID.")
                seen.add(call_id)
                calls.append(call)
            if reason == "tool_calls" and not calls:
                raise ValueError("Missing declared tool calls.")
        except (ValueError, RecursionError) as exc:
            raise _failure("MALFORMED_OLLAMA_TOOL_CALL", "ساختار فراخوانی ابزار Ollama معتبر نیست.",
                           invalid_output=True) from exc
        try:
            durations = {}
            for source, target in (("total_duration", "total_duration_ms"), ("load_duration", "load_duration_ms"),
                                   ("prompt_eval_duration", "prompt_eval_duration_ms"),
                                   ("eval_duration", "generation_duration_ms")):
                value = payload.get(source)
                if value is not None:
                    if type(value) is not int or value < 0:
                        raise ValueError("Invalid duration.")
                    durations[target] = value / 1_000_000
            return LLMResponse(
                request_id=request_id, answer=message.get("content") or None, tool_calls=calls,
                metadata=InferenceMetadata(provider="ollama", model=payload.get("model"), finish_reason=reason,
                                           prompt_tokens=counts[0], completion_tokens=counts[1],
                                           latency_ms=elapsed, **durations),
            )
        except (ValidationError, ValueError, OverflowError) as exc:
            raise _failure("INVALID_OLLAMA_RESPONSE", "پاسخ مدل قابل استفاده نیست.", invalid_output=True) from exc
