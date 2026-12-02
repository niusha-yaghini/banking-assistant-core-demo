"""Local-only Ollama transport for the canonical Planner contracts."""

import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter

import httpx

from .attempt_inspection import PRIVATE_MENTION, SENSITIVE, new_attempt
from .contracts import PlannerInput, PlannerOutput
from .openrouter_smoke import (
    INTERNAL_MARKUP, PLANNER_INSTRUCTIONS, OpenRouterConfig, SmokeError, _unique_keys,
    load_config as load_openrouter_config,
    native_tools, parse_semantic, parse_decision, planner_messages, read_environment, redact_diagnostic,
)
from .profiling import elapsed_ms, measure
from .ollama_prompts import P2_1, P2_2, P2_3, P2_4, P2_5_1
from .structured_proposal import CONFIRMATION_FORMAT, STRUCTURED_FORMAT

_PROMPT_PROFILES = {"p2.1": P2_1, "p2.2": P2_2, "p2.3": P2_3, "p2.4": P2_4, "p2.5.1": P2_5_1}


_GENERATED_CONTEXT_ID = re.compile(
    r'"(?:task_id|request_id|call_id)"\s*:\s*"(?:TASK|REQ|CALL)_[0-9a-f]{32}"'
)


STRUCTURED_EXAMPLES = (
    ("20 تومن منتقل کن", {"kind": "START", "tool": "money_transfer", "slots": {"amount": "20 تومن"}}),
    ("صبح بخیر", {"kind": "RESPOND", "response": "greeting"}),
    ("یه شعر برام بگو", {"kind": "RESPOND", "response": "unsupported"}),
)
STRUCTURED_FOLLOW_UP = (
    {"tool": "money_transfer", "awaiting_clarification_slot": "amount.scale"},
    "20 هزار تومن",
    {"kind": "CONTINUE", "tool": "money_transfer", "slots": {"amount": "20 هزار تومن"}},
)
DESTINATION_FOLLOW_UP = (
    {"tool": "money_transfer", "awaiting_clarification_slot": "destination_reference"},
    "به حساب مینا بفرست",
    {"kind": "CONTINUE", "tool": "money_transfer",
     "slots": {"transfer_method": "account", "transfer_method_evidence": "به حساب", "destination_reference": "حساب مینا"}},
)


@dataclass(frozen=True)
class OllamaConfig:
    base_url: str = "http://127.0.0.1:11434"
    model: str = "qwen3:4b"
    temperature: float = 0
    timeout: float = 30
    max_tokens: int = 1024
    data_collection: str = "deny"
    synthetic_development_mode: bool = False
    reasoning_enabled: bool = False
    num_ctx: int = 4096
    keep_alive: str = "30m"
    num_gpu: int | None = None
    num_thread: int | None = None
    output_mode: str = "native"
    few_shot: bool = False
    context_mode: str = "full"
    prompt_profile: str = "legacy"
    top_p: float | None = None
    top_k: int | None = None
    min_p: float | None = None
    seed: int | None = None
    api_key: str = field(default="", init=False, repr=False)

    def __post_init__(self):
        if self.context_mode not in ("full", "compact"):
            raise SmokeError("LLM_CONTEXT_MODE must be full or compact.")
        if self.num_gpu is not None and (type(self.num_gpu) is not int or self.num_gpu < 0):
            raise SmokeError("OLLAMA_NUM_GPU must be a non-negative integer.")
        if self.num_thread is not None and (type(self.num_thread) is not int or self.num_thread < 1):
            raise SmokeError("OLLAMA_NUM_THREAD must be a positive integer.")
        if self.prompt_profile != "legacy" and self.prompt_profile not in _PROMPT_PROFILES:
            raise SmokeError("OLLAMA_PROMPT_PROFILE must be legacy, p2.1, p2.2, p2.3, p2.4, or p2.5.1.")
        if self.output_mode not in ("native", "structured", "json"):
            raise SmokeError("OLLAMA_OUTPUT_MODE must be native, structured, or json.")
        if self.prompt_profile in ("p2.3", "p2.4", "p2.5.1") and self.output_mode != "json":
            raise SmokeError(f"{self.prompt_profile.upper()} requires OLLAMA_OUTPUT_MODE=json.")
        if type(self.few_shot) is not bool or self.few_shot and self.output_mode == "native":
            raise SmokeError("OLLAMA_FEW_SHOT=true requires structured or JSON output mode.")
        if self.prompt_profile != "legacy" and (
            self.context_mode != "compact" or self.output_mode == "native" or self.reasoning_enabled
        ):
            raise SmokeError(
                f"{self.prompt_profile.upper()} requires compact context, JSON or structured output, and disabled reasoning."
            )
        for name, value in (("OLLAMA_TOP_P", self.top_p), ("OLLAMA_MIN_P", self.min_p)):
            if value is not None and not 0 <= value <= 1:
                raise SmokeError(f"{name} must be between 0 and 1.")
        for name, value in (("OLLAMA_TOP_K", self.top_k), ("OLLAMA_SEED", self.seed)):
            if value is not None and (type(value) is not int or not 0 <= value <= 2**31 - 1):
                raise SmokeError(f"{name} must be a non-negative 32-bit signed integer.")
        # Literal loopback only. No DNS, URL credentials, path, query, or fragment.
        if not re.fullmatch(r"http://(?:127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?", self.base_url):
            raise SmokeError("Ollama LLM_BASE_URL must be an HTTP loopback origin.")
        port = httpx.URL(self.base_url).port
        if port is not None and not 1 <= port <= 65535:
            raise SmokeError("Ollama LLM_BASE_URL has an invalid port.")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*:[A-Za-z0-9][A-Za-z0-9_.-]*", self.model) or re.search(
            r"(?i)(?:^|[.:-])cloud(?:$|[.:-])", self.model
        ):
            raise SmokeError("LLM_MODEL must be an explicit local Ollama model tag.")
        if self.data_collection != "deny":
            raise SmokeError("The local Ollama planner requires LLM_DATA_COLLECTION=deny.")
        if not math.isfinite(self.temperature) or not 0 <= self.temperature <= 2:
            raise SmokeError("LLM_TEMPERATURE must be between 0 and 2.")
        if not math.isfinite(self.timeout) or self.timeout <= 0:
            raise SmokeError("LLM_TIMEOUT_SECONDS must be positive and finite.")
        if not 0 < self.max_tokens < self.num_ctx:
            raise SmokeError("OLLAMA_NUM_CTX must exceed the positive LLM_MAX_TOKENS limit.")
        if not re.fullmatch(r"0|[1-9][0-9]*(?:s|m|h)", self.keep_alive):
            raise SmokeError("OLLAMA_KEEP_ALIVE must be 0 or a positive duration such as 30m.")
        if type(self.reasoning_enabled) is not bool or type(self.synthetic_development_mode) is not bool:
            raise SmokeError("Development and reasoning flags must be true or false.")


def load_planner_config(env_file: Path | None = None) -> OllamaConfig | OpenRouterConfig:
    values = read_environment(env_file)

    def get(name: str, default: str) -> str:
        return (values.get(name, default) or "").strip()

    provider = get("LLM_PROVIDER", "openrouter")
    if provider == "openrouter":
        return load_openrouter_config(values=values)
    if provider != "ollama":
        raise SmokeError("LLM_PROVIDER must be openrouter or ollama.")
    reasoning = get("LLM_REASONING_ENABLED", "false")
    synthetic = get("LLM_SYNTHETIC_DEVELOPMENT_MODE", "false")
    few_shot = get("OLLAMA_FEW_SHOT", "false")
    profile = get("OLLAMA_PROMPT_PROFILE", "legacy")
    p2 = profile in _PROMPT_PROFILES
    if any(flag not in ("true", "false") for flag in (reasoning, synthetic, few_shot)):
        raise SmokeError("Development, reasoning, and Ollama few-shot flags must be true or false.")

    def optional_int(name: str, default: str = "") -> int | None:
        value = get(name, default)
        if not value:
            return None
        try:
            return int(value)
        except ValueError:
            raise SmokeError(f"{name} must be an integer.") from None

    def optional_float(name: str, default: str = "") -> float | None:
        value = get(name, default)
        if not value:
            return None
        try:
            return float(value)
        except ValueError:
            raise SmokeError(f"{name} must be numeric.") from None

    try:
        return OllamaConfig(
            base_url=get("LLM_BASE_URL", OllamaConfig.base_url).rstrip("/"),
            model=get("LLM_MODEL", OllamaConfig.model),
            temperature=float(get("LLM_TEMPERATURE", "0.7" if p2 else "0")),
            timeout=float(get("LLM_TIMEOUT_SECONDS", "30")),
            max_tokens=int(get("LLM_MAX_TOKENS", "256" if p2 else "1024")),
            data_collection=get("LLM_DATA_COLLECTION", "deny"),
            synthetic_development_mode=synthetic == "true",
            reasoning_enabled=reasoning == "true",
            num_ctx=int(get("OLLAMA_NUM_CTX", "4096")),
            keep_alive=get("OLLAMA_KEEP_ALIVE", "30m"),
            num_gpu=optional_int("OLLAMA_NUM_GPU"),
            num_thread=optional_int("OLLAMA_NUM_THREAD"),
            output_mode=get("OLLAMA_OUTPUT_MODE", "json" if p2 else "native"),
            few_shot=few_shot == "true",
            context_mode=get("LLM_CONTEXT_MODE", "compact" if p2 else "full"),
            prompt_profile=profile,
            top_p=optional_float("OLLAMA_TOP_P", "0.8" if p2 else ""),
            top_k=optional_int("OLLAMA_TOP_K", "20" if p2 else ""),
            min_p=optional_float("OLLAMA_MIN_P", "0" if p2 else ""),
            seed=optional_int("OLLAMA_SEED", "42" if p2 else ""),
        )
    except ValueError:
        raise SmokeError("Ollama temperature, timeout, context, and token settings must be numeric.") from None


def _metrics(payload: dict) -> tuple[dict, dict]:
    def counter(name: str) -> int | None:
        value = payload.get(name)
        return value if type(value) is int and 0 <= value <= 2**63 - 1 else None

    prompt, generated = counter("prompt_eval_count"), counter("eval_count")
    cached = counter("prompt_eval_cached_count")
    load, prompt_ns, eval_ns, total = map(
        counter, ("load_duration", "prompt_eval_duration", "eval_duration", "total_duration")
    )

    def milliseconds(value):
        return None if value is None else value / 1_000_000

    def per_second(count, duration):
        return round(count * 1_000_000_000 / duration, 2) if count is not None and duration else None

    evaluated = prompt if cached is None or prompt is None else prompt - cached if cached <= prompt else None
    usage = {
        "prompt_tokens": prompt, "completion_tokens": generated,
        "total_tokens": prompt + generated if prompt is not None and generated is not None else None,
    }
    return usage, {
        "model_load_duration_ms": milliseconds(load),
        "prompt_evaluation_duration_ms": milliseconds(prompt_ns),
        "generation_duration_ms": milliseconds(eval_ns),
        "ollama_total_duration_ms": milliseconds(total),
        "prompt_tokens_per_second": per_second(evaluated, prompt_ns),
        "generation_tokens_per_second": per_second(generated, eval_ns),
        "cached_prompt_tokens": cached,
    }


class OllamaRuntime:
    def __init__(self, config: OllamaConfig, transport: httpx.BaseTransport | None = None):
        self.config = config
        self.http = httpx.Client(
            base_url=config.base_url, timeout=config.timeout, trust_env=False,
            follow_redirects=False, transport=transport,
        )

    def close(self) -> None:
        self.http.close()

    def plan(
        self, context: PlannerInput, report: dict, *, inspect_request: bool = False,
        amount_scale_binding: tuple[str, int] | None = None,
    ) -> PlannerOutput:
        return self._plan(context, report, inspect_request=inspect_request, amount_scale_binding=amount_scale_binding)

    def diagnose_balance(
        self, context: PlannerInput, report: dict, *, balance_only: bool,
        inspect: Callable[[object], None] | None = None,
    ) -> PlannerOutput:
        return self._plan(context, report, balance_only=balance_only, inspect=inspect)

    def _plan(
        self, context: PlannerInput, report: dict, *, balance_only: bool = False,
        inspect: Callable[[object], None] | None = None, inspect_request: bool = False,
        amount_scale_binding: tuple[str, int] | None = None,
    ) -> PlannerOutput:
        config = self.config
        p2 = config.prompt_profile != "legacy"
        confirmation_enabled = config.prompt_profile in ("p2.2", "p2.3", "p2.4", "p2.5.1")
        simplified_transfer = config.prompt_profile in ("p2.3", "p2.4", "p2.5.1")
        robust_interaction = config.prompt_profile in ("p2.4", "p2.5.1")
        raw_methods = config.prompt_profile == "p2.5.1"
        if raw_methods:
            report["semantic_validation"] = {
                "outcome": "rejection", "category": None, "accepted_slots": [], "rejected_slots": {},
                "state_changed": False, "confirmation_or_execution_prevented": True,
            }
        if balance_only and config.output_mode != "native":
            raise SmokeError("The balance-only native diagnostic requires OLLAMA_OUTPUT_MODE=native.")
        timings = report.setdefault("timings_ms", {})
        report.update(
            attempted_decision=new_attempt(context),
            context_mode=config.context_mode,
            schema_validation="not run", http_client_reused=True,
            external_http_request_count=0, reasoning_requested="enabled" if config.reasoning_enabled else "disabled",
            reasoning_configuration_sent=False,
            native_response={"provider": "ollama"},
            ollama_timeout_seconds=self.http.timeout.as_dict(),
            ollama_execution={
                "requested_num_gpu": config.num_gpu, "requested_num_thread": config.num_thread,
                "output_mode": config.output_mode, "few_shot": config.few_shot,
            },
            ollama_prompt_profile=config.prompt_profile,
        )
        external = {
            stage: {"count": 0, "duration_ms": None}
            for stage in ("local_model_catalog_request", "completion_request")
        }
        report["external_http"] = external
        stage = "input_adapter"
        trace = report.get("_development_trace")
        if trace is not None:
            trace.stage = stage
            if inspect_request and config.synthetic_development_mode:
                trace.block_private("not_reached")
        try:
            with measure(timings, stage):
                messages = planner_messages(
                    context, context_mode=config.context_mode, report=report, semantic_catalog=p2,
                    simplified_transfer=simplified_transfer,
                )
                few_shot = ""
                request = {
                    "model": config.model, "messages": messages,
                    "stream": False,
                    **({} if p2 else {"think": config.reasoning_enabled}),
                    "keep_alive": config.keep_alive,
                    "options": {"temperature": config.temperature, "num_ctx": config.num_ctx,
                                "num_predict": config.max_tokens},
                }
                for name in ("top_p", "top_k", "min_p", "seed", "num_gpu", "num_thread"):
                    value = getattr(config, name)
                    if value is not None:
                        request["options"][name] = value
                if config.output_mode != "native":
                    messages[0]["content"] = PLANNER_INSTRUCTIONS
                    messages[0]["content"] += " Omit unused fields and nulls."
                    if p2:
                        messages[0]["content"] = _PROMPT_PROFILES[config.prompt_profile]
                    elif config.few_shot:
                        few_shot = "\nSynthetic examples (fresh session, user message, envelope):\n" + "\n".join(
                            json.dumps(example, ensure_ascii=False, separators=(",", ":"))
                            for example in STRUCTURED_EXAMPLES
                        )
                        few_shot += "\nSynthetic follow-up (prior context, user message, envelope):\n" + (
                            json.dumps(STRUCTURED_FOLLOW_UP, ensure_ascii=False, separators=(",", ":"))
                            + "\n" + json.dumps(DESTINATION_FOLLOW_UP, ensure_ascii=False, separators=(",", ":"))
                        )
                        messages[0]["content"] += few_shot
                    if config.context_mode == "full":
                        catalog = [{"name": tool.name, "description": tool.description} for tool in context.tools_catalog]
                        messages[1]["content"] += "\nTools Catalog (JSON): " + json.dumps(
                            catalog, ensure_ascii=False, separators=(",", ":"),
                        )
                        report["model_context"]["structured_catalog"] = catalog
                    request["format"] = "json"
                    if config.output_mode == "structured":
                        request["format"] = CONFIRMATION_FORMAT if confirmation_enabled else STRUCTURED_FORMAT
                else:
                    tools = native_tools(context)
                    request["tools"] = [
                        tool for tool in tools if not balance_only or tool["function"]["name"] == "balance"
                    ]
                    report["model_context"]["native_tools"] = request["tools"]
                report["ollama_generation"] = {
                    "format": config.output_mode, "options": request["options"],
                    "examples": "embedded" if p2 else "appended" if few_shot else "none",
                }
                chat_request = self.http.build_request("POST", "/api/chat", json=request)
                report["ollama_request_size"] = {
                    "system_prompt_chars": len(messages[0]["content"]),
                    "few_shot_chars": len(few_shot),
                    "planner_input_chars": len(context.model_dump_json()),
                    "structured_schema_bytes": len(json.dumps(
                        request["format"], ensure_ascii=False, separators=(",", ":"),
                    ).encode("utf-8")) if config.output_mode == "structured" else None,
                    "request_body_bytes": len(chat_request.content),
                    "requested_num_ctx": config.num_ctx,
                    "requested_num_predict": config.max_tokens,
                }
            stage = "local_model_catalog_request"
            if trace is not None:
                trace.stage = stage
            with measure(timings, stage):
                external[stage]["count"] = 1
                report["external_http_request_count"] += 1
                inventory = self.http.get("/api/tags")
                inventory.raise_for_status()
                metadata = inventory.json(object_pairs_hook=_unique_keys)
            models = metadata.get("models") if isinstance(metadata, dict) else None
            matches = [
                model for model in models if isinstance(model, dict)
                and (model.get("model") or model.get("name")) == config.model
            ] if isinstance(models, list) else []
            if not matches or any(model.get("remote_host") or model.get("remote_model") for model in matches):
                raise SmokeError("The configured Ollama model must be installed locally and have no remote route.")

            stage = "completion_request"
            if trace is not None:
                trace.stage = stage
            started = perf_counter()
            try:
                with measure(timings, stage):
                    external[stage]["count"] = 1
                    report["external_http_request_count"] += 1
                    report["reasoning_configuration_sent"] = "think" in request
                    if trace is not None and trace.local_io_enabled:
                        trace.exact_io["actual_input"] = chat_request.content.decode("utf-8")
                    if inspect_request and config.synthetic_development_mode:
                        body = chat_request.content.decode("utf-8")
                        # Ignore generated IDs when checking for banking identifiers in the context message.
                        contextual_text = _GENERATED_CONTEXT_ID.sub("", messages[1]["content"])
                        dynamic_text = [contextual_text, *(message["content"] for message in messages[2:])]
                        if (redact_diagnostic(body, config.api_key) == body
                                and not INTERNAL_MARKUP.search(body)
                                and not any(SENSITIVE.search(text) or PRIVATE_MENTION.search(text)
                                            for text in dynamic_text)):
                            report["actual_ollama_request"] = {
                                "request_id": context.user_request.request_id,
                                "body": body,
                                "few_shot": few_shot,
                                "prompt_profile": config.prompt_profile,
                            }
                            if trace is not None:
                                trace.request_screened(body, context.user_request.message)
                        elif trace is not None:
                            trace.block_private("request_privacy_screen")
                    response = self.http.send(chat_request)
                    response.raise_for_status()
                with measure(timings, "completion_json_decode"):
                    payload = response.json(object_pairs_hook=_unique_keys)
                    if trace is not None and isinstance(payload, dict):
                        assistant = payload.get("message")
                        content = assistant.get("content") if isinstance(assistant, dict) and assistant.get("role") == "assistant" else None
                        trace.capture_response(content, context)
            finally:
                report["latency_ms"] = elapsed_ms(started)
        except httpx.TimeoutException as error:
            timeout_kind = {
                httpx.ConnectTimeout: "connect", httpx.ReadTimeout: "read",
                httpx.PoolTimeout: "pool", httpx.WriteTimeout: "write",
            }
            kind = next((name for cls, name in timeout_kind.items() if isinstance(error, cls)), "unknown")
            report["ollama_timeout"] = {"stage": stage, "kind": kind}
            operation = "inference" if stage == "completion_request" else "model inventory request"
            raise SmokeError(f"The local Ollama {operation} timed out ({kind}).") from None
        except httpx.RequestError:
            raise SmokeError("Could not connect to the local Ollama service.") from None
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            report["provider_error"] = {"http_status": status}
            raise SmokeError(f"Ollama returned HTTP {status}.") from None
        except (ValueError, RecursionError):
            if stage == "input_adapter":
                raise SmokeError("Could not serialize the local Ollama request.") from None
            if stage == "completion_request":
                report.update(schema_validation="failed", validation_failure={
                    "stage": "completion_json_decode", "category": "other_schema_validation_error",
                })
            raise SmokeError("Ollama returned malformed JSON.") from None
        finally:
            for name, attempt in external.items():
                if attempt["count"]:
                    attempt["duration_ms"] = timings.get(name)

        if inspect is not None and isinstance(payload, dict):
            inspect(payload.get("message"))
        failure = {"stage": "output_parsing", "category": "other_schema_validation_error"}
        if not isinstance(payload, dict) or payload.get("error") or payload.get("model") != config.model:
            report.update(schema_validation="failed", validation_failure=failure)
            raise SmokeError("Ollama returned an invalid completion or unexpected model.")
        usage, metrics = _metrics(payload)
        finish = payload.get("done_reason")
        report["ollama"] = metrics
        report["native_response"].update(
            model=config.model, usage=usage, choices=[{
                "finish_reason": finish if finish in ("stop", "length", "tool_calls") else None,
            }],
        )
        tokens = usage["completion_tokens"]
        report["completion_token_budget_reached"] = None if tokens is None else tokens >= config.max_tokens
        if payload.get("done") is not True:
            report.update(schema_validation="failed", validation_failure=failure)
            raise SmokeError("Ollama returned an incomplete non-streaming response.")
        message = payload.get("message")
        if message is None:
            failure["category"] = "empty_response"
            report.update(schema_validation="failed", validation_failure=failure)
            raise SmokeError("Ollama returned no assistant message.")
        if config.output_mode != "native":
            try:
                output = _parse_structured(
                    message, finish, context, timings, failure, report,
                    digit_equivalence=p2, confirmation_enabled=confirmation_enabled,
                    simplified_transfer=simplified_transfer,
                    robust_interaction=robust_interaction,
                    raw_methods=raw_methods,
                    amount_scale_binding=amount_scale_binding,
                )
            except SmokeError:
                report.update(schema_validation="failed", validation_failure=failure)
                raise
            report["schema_validation"] = "passed"
            return output
        if isinstance(message, dict):
            # Reuse the strict native-tool parser without forwarding Ollama thinking or other fields.
            message = {key: message[key] for key in ("role", "content", "tool_calls") if key in message}
            calls = message.get("tool_calls")
            if isinstance(calls, list):
                failure["native_tool_call_count"] = len(calls)
            content = message.get("content")
            category = None
            if isinstance(content, str):
                if re.search(r"</?think\b", content, re.IGNORECASE):
                    category = "internal_markup"
                elif re.search(r"</?tool_call\b", content, re.IGNORECASE) or (
                    not calls and '"kind"' not in content
                    and re.search(r'(?:^|\n)\s*(?:```(?:json)?\s*)?\{\s*"', content)
                    and re.search(r'"(?:name|tool|arguments|tool_calls)"\s*:', content)
                ):
                    category = "textual_tool_call"
            if category is not None:
                failure["category"] = category
                report.update(schema_validation="failed", validation_failure=failure)
                raise SmokeError("Ollama returned internal markup or a tool call as assistant text.")
            if (calls is not None and not isinstance(calls, list)) or (
                isinstance(calls, list) and len(calls) == 1 and (
                    not isinstance(calls[0], dict) or not isinstance(calls[0].get("function"), dict)
                    or not isinstance(calls[0]["function"].get("arguments"), dict)
                )
            ):
                failure["category"] = "malformed_native_tool_call"
                report.update(schema_validation="failed", validation_failure=failure)
                raise SmokeError("Ollama returned a malformed native tool call.")
            if isinstance(calls, list):
                message["tool_calls"] = [
                    {"type": "function", "function": {
                        "name": call["function"].get("name"),
                        "arguments": json.dumps(call["function"].get("arguments"), ensure_ascii=False),
                    }} if isinstance(call, dict) and isinstance(call.get("function"), dict) else None
                    for call in calls
                ]
                if calls and finish in (None, "stop"):
                    finish = "tool_calls"
        try:
            output = parse_decision(
                {"choices": [{"message": message, "finish_reason": finish or "stop"}]},
                context, timings=timings, failure=failure, report=report,
            )
            values = output.model_dump()
            if redact_diagnostic(values, "") != values:
                raise SmokeError("The model response contained credential-like text.")
        except SmokeError:
            report.update(schema_validation="failed", validation_failure=redact_diagnostic(failure, ""))
            raise
        report["schema_validation"] = "passed"
        return output


def _parse_structured(
    message, finish, context: PlannerInput, timings: dict, failure: dict, report: dict,
    *, digit_equivalence=False, confirmation_enabled=False, simplified_transfer=False, robust_interaction=False,
    raw_methods=False, amount_scale_binding: tuple[str, int] | None = None,
) -> PlannerOutput:
    with measure(timings, "output_parsing"):
        if finish == "length":
            failure["category"] = "truncated_response"
            raise SmokeError("Ollama returned a truncated structured response.")
        if (not isinstance(message, dict) or message.get("role") != "assistant"
                or message.get("tool_calls") not in (None, []) or finish not in (None, "stop")):
            raise SmokeError("Ollama returned an invalid structured assistant message.")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            failure["category"] = "empty_response"
            raise SmokeError("Ollama returned no structured decision.")
        try:
            decision = json.loads(content, object_pairs_hook=_unique_keys)
        except (ValueError, RecursionError):
            failure["category"] = "malformed_structured_json"
            raise SmokeError("Ollama did not return valid structured JSON.") from None
        if (trace := report.get("_development_trace")) is not None:
            trace.capture_parsed(decision)
        if not isinstance(decision, dict):
            failure["category"] = "invalid_proposal_object"
            if trace is not None:
                trace.record("structural_validation", {"result": "failed", "category": failure["category"]})
            raise SmokeError("Ollama must return one JSON proposal object.")
    failure["stage"] = "output_validation"
    with measure(timings, "output_validation"):
        return parse_semantic(
            decision, context, failure, report,
            digit_equivalence=digit_equivalence, confirmation_enabled=confirmation_enabled,
            simplified_transfer=simplified_transfer,
            robust_interaction=robust_interaction,
            raw_methods=raw_methods,
            amount_scale_binding=amount_scale_binding,
        )
