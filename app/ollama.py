"""Local-only Ollama transport for the canonical Planner contracts."""

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter

import httpx

from .contracts import PlannerInput, PlannerOutput
from .openrouter_smoke import (
    OpenRouterConfig, SmokeError, _unique_keys, load_config as load_openrouter_config,
    native_tools, parse_decision, planner_messages, read_environment, redact_diagnostic,
)
from .profiling import elapsed_ms, measure


LOCAL_TOOL_INSTRUCTIONS = (
    "\nUse the native function-call channel for banking requests. Never print a function call "
    "or JSON in assistant content. Copy the relevant words verbatim from the user. "
    "برای ابزارها، عبارت فارسیِ حساب، نام وام، گیرنده و مبلغ را عیناً کپی کن. "
    "مثلاً «حساب پس‌انداز» را به انگلیسی ترجمه نکن. فقط وقتی مقداری ذکر نشده، null بده."
)


@dataclass(frozen=True)
class OllamaConfig:
    base_url: str = "http://127.0.0.1:11434"
    model: str = "qwen3:1.7b"
    temperature: float = 0
    timeout: float = 30
    max_tokens: int = 1024
    data_collection: str = "deny"
    synthetic_development_mode: bool = False
    reasoning_enabled: bool = False
    num_ctx: int = 4096
    keep_alive: str = "30m"
    api_key: str = field(default="", init=False, repr=False)

    def __post_init__(self):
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
    if reasoning not in ("true", "false") or synthetic not in ("true", "false"):
        raise SmokeError("Development and reasoning flags must be true or false.")
    try:
        return OllamaConfig(
            base_url=get("LLM_BASE_URL", OllamaConfig.base_url).rstrip("/"),
            model=get("LLM_MODEL", OllamaConfig.model),
            temperature=float(get("LLM_TEMPERATURE", "0")),
            timeout=float(get("LLM_TIMEOUT_SECONDS", "30")),
            max_tokens=int(get("LLM_MAX_TOKENS", "1024")),
            data_collection=get("LLM_DATA_COLLECTION", "deny"),
            synthetic_development_mode=synthetic == "true",
            reasoning_enabled=reasoning == "true",
            num_ctx=int(get("OLLAMA_NUM_CTX", "4096")),
            keep_alive=get("OLLAMA_KEEP_ALIVE", "30m"),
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

    def plan(self, context: PlannerInput, report: dict) -> PlannerOutput:
        config = self.config
        timings = report.setdefault("timings_ms", {})
        report.update(
            schema_validation="not run", http_client_reused=True,
            external_http_request_count=0, reasoning_requested="enabled" if config.reasoning_enabled else "disabled",
            reasoning_configuration_sent=False,
            native_response={"provider": "ollama"},
        )
        external = {
            stage: {"count": 0, "duration_ms": None}
            for stage in ("local_model_catalog_request", "completion_request")
        }
        report["external_http"] = external
        stage = "local_model_catalog_request"
        try:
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

            with measure(timings, "input_adapter"):
                messages = planner_messages(context)
                messages[0]["content"] += LOCAL_TOOL_INSTRUCTIONS
                request = {
                    "model": config.model, "messages": messages,
                    "tools": native_tools(context), "stream": False, "think": config.reasoning_enabled,
                    "keep_alive": config.keep_alive,
                    "options": {"temperature": config.temperature, "num_ctx": config.num_ctx,
                                "num_predict": config.max_tokens},
                }
            stage = "completion_request"
            started = perf_counter()
            try:
                with measure(timings, stage):
                    external[stage]["count"] = 1
                    report["external_http_request_count"] += 1
                    report["reasoning_configuration_sent"] = True
                    response = self.http.post("/api/chat", json=request)
                    response.raise_for_status()
                with measure(timings, "completion_json_decode"):
                    payload = response.json(object_pairs_hook=_unique_keys)
            finally:
                report["latency_ms"] = elapsed_ms(started)
        except httpx.TimeoutException:
            raise SmokeError("The local Ollama request timed out.") from None
        except httpx.RequestError:
            raise SmokeError("Could not connect to the local Ollama service.") from None
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            report["provider_error"] = {"http_status": status}
            raise SmokeError(f"Ollama returned HTTP {status}.") from None
        except (ValueError, RecursionError):
            if stage == "completion_request":
                report.update(schema_validation="failed", validation_failure={
                    "stage": "completion_json_decode", "category": "other_schema_validation_error",
                })
            raise SmokeError("Ollama returned malformed JSON.") from None
        finally:
            for name, attempt in external.items():
                if attempt["count"]:
                    attempt["duration_ms"] = timings.get(name)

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
        if isinstance(message, dict):
            # Reuse the strict native-tool parser without forwarding Ollama thinking or other fields.
            message = {key: message[key] for key in ("role", "content", "tool_calls") if key in message}
            calls = message.get("tool_calls")
            content = message.get("content")
            if isinstance(content, str) and (
                re.search(r"</?(?:think|tool_call)\b", content, re.IGNORECASE)
                or not calls and re.search(r'(?:^|\n)\s*(?:```(?:json)?\s*)?\{\s*"', content)
                and re.search(r'"(?:name|tool|arguments|tool_calls)"\s*:', content)
            ):
                report.update(schema_validation="failed", validation_failure=failure)
                raise SmokeError("Ollama returned internal markup or a tool call as assistant text.")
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
                context, timings=timings, failure=failure,
            )
            values = output.model_dump()
            if redact_diagnostic(values, "") != values:
                raise SmokeError("The model response contained credential-like text.")
        except SmokeError:
            report.update(schema_validation="failed", validation_failure=redact_diagnostic(failure, ""))
            raise
        report["schema_validation"] = "passed"
        return output
