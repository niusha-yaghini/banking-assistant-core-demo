import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier

import httpx
import pytest
from fastapi.testclient import TestClient

from app.contracts import ChatMessage, RequestToolHistory
from app.main import create_app
from app.openrouter_smoke import (
    DEFAULT_MODEL, OpenRouterConfig, OpenRouterRuntime, SmokeError, build_request,
    load_config, parse_decision, run_smoke, select_endpoint,
)
from scripts.smoke_test_openrouter import CASES, compare_output, main, synthetic_context
from conftest import semantic_wire, envelope, wire_slots


TEST_KEY = "mock-test-credential"


def catalog(**endpoint_changes):
    endpoint = {
        "model_id": DEFAULT_MODEL, "tag": "test-provider",
        "pricing": {"prompt": "0", "completion": "0", "request": "0"},
        "supported_parameters": ["tools", "tool_choice", "parallel_tool_calls", "temperature", "max_tokens"],
        "supports_tool_choice": {"auto": True},
    }
    return {"data": {"id": DEFAULT_MODEL, "endpoints": [{**endpoint, **endpoint_changes}]}}


def native_call(tool="balance", arguments='{"source_type": null, "source_reference": null}'):
    return {
        "id": "call_mock", "type": "function",
        "function": {"name": tool, "arguments": arguments},
    }


def completion(*, content=None, calls=None, finish="tool_calls"):
    message = {"role": "assistant", "content": content, "tool_calls": calls}
    return {"choices": [{"message": message, "finish_reason": finish}]}


@pytest.mark.parametrize("value, expected", [(None, 300), ("0", 0), ("5.5", 5.5), ("-1", None), ("nan", None), ("bad", None)])
def test_metadata_ttl_environment(tmp_path, monkeypatch, value, expected):
    monkeypatch.delenv("LLM_PROVIDER_METADATA_TTL_SECONDS", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", TEST_KEY)
    path = tmp_path / ".env"
    if value is not None:
        path.write_text(f"LLM_PROVIDER_METADATA_TTL_SECONDS={value}\n")
    if expected is None:
        with pytest.raises(SmokeError, match="LLM_PROVIDER_METADATA_TTL_SECONDS"):
            load_config(path)
    else:
        assert load_config(path).provider_metadata_ttl_seconds == expected


@pytest.mark.parametrize("ttl", [0, 10])
def test_cache_expiry_and_failed_refresh(context, monkeypatch, ttl):
    clock = [100]
    monkeypatch.setattr("app.openrouter_smoke.monotonic", lambda: clock[0])
    config = OpenRouterConfig(api_key=TEST_KEY, provider_metadata_ttl_seconds=ttl)
    calls = []
    fail_refresh = False

    def handle(request):
        calls.append(request.method)
        if request.method == "GET":
            return httpx.Response(503) if fail_refresh else httpx.Response(200, json=catalog())
        return httpx.Response(200, json=completion(calls=[native_call()]))

    runtime = OpenRouterRuntime(config, httpx.MockTransport(handle))
    try:
        first, second = {}, {}
        run_smoke(context, config, first, runtime=runtime)
        clock[0] += 1
        run_smoke(context, config, second, runtime=runtime)
        assert first["provider_metadata_cache"]["status"] == ("miss" if ttl else "disabled")
        assert second["provider_metadata_cache"]["status"] == ("hit" if ttl else "disabled")
        assert second["external_http_request_count"] == (1 if ttl else 2)
        assert "http_client_setup" not in second["timings_ms"]
        if ttl:
            assert second["provider_metadata_cache"]["age_seconds"] == 1
            assert second["timings_ms"]["endpoint_catalog_request"] is None
        clock[0] += ttl
        refreshed = {}
        run_smoke(context, config, refreshed, runtime=runtime)
        assert refreshed["provider_metadata_cache"]["status"] == ("expired" if ttl else "disabled")
        assert refreshed["external_http_request_count"] == 2
        clock[0] += ttl
        fail_refresh = True
        failed = {}
        with pytest.raises(SmokeError):
            run_smoke(context, config, failed, runtime=runtime)
        assert failed["provider_metadata_cache"]["status"] == ("expired" if ttl else "disabled")
        assert calls[-1] == "GET" and failed["external_http_request_count"] == 1
        fail_refresh = False
        recovered = {}
        run_smoke(context, config, recovered, runtime=runtime)
        assert recovered["provider_metadata_cache"]["status"] == ("miss" if ttl else "disabled")
    finally:
        runtime.close()
    assert runtime.http.is_closed


@pytest.mark.parametrize("status", [402, 404, 429])
def test_route_error_invalidation_does_not_retry(context, config, status):
    calls = []
    fail = False

    def handle(request):
        calls.append(request.method)
        if request.method == "GET":
            return httpx.Response(200, json=catalog())
        return httpx.Response(status) if fail else httpx.Response(200, json=completion(calls=[native_call()]))

    runtime = OpenRouterRuntime(config, httpx.MockTransport(handle))
    try:
        run_smoke(context, config, {}, runtime=runtime)
        fail = True
        with pytest.raises(SmokeError):
            run_smoke(context, config, {}, runtime=runtime)
        assert calls == ["GET", "POST", "POST"]
        fail = False
        run_smoke(context, config, {}, runtime=runtime)
        assert calls[3:] == (["POST"] if status == 429 else ["GET", "POST"])
    finally:
        runtime.close()


@pytest.mark.parametrize("changes", [
    {"api_key": "different-test-credential"}, {"data_collection": "allow"},
    {"model": "other/model:free"}, {"reasoning_enabled": True}, {"max_tokens": 2048},
])
def test_runtime_rejects_other_configurations(context, config, changes):
    runtime = OpenRouterRuntime(config, httpx.MockTransport(lambda request: pytest.fail("Unexpected network call")))
    try:
        with pytest.raises(SmokeError, match="configuration does not match"):
            run_smoke(context, replace(config, **changes), {}, runtime=runtime)
    finally:
        runtime.close()


def test_app_shares_one_client_and_cold_refresh_across_sessions(monkeypatch, config):
    completions = Barrier(2, timeout=5)
    methods = []
    close_count = 0

    class TrackedTransport(httpx.MockTransport):
        def close(self):
            nonlocal close_count
            close_count += 1
            super().close()

    def handle(request):
        methods.append(request.method)
        if request.method == "GET":
            return httpx.Response(200, json=catalog())
        completions.wait()
        return httpx.Response(200, json=completion(calls=[native_call()]))

    monkeypatch.setattr("app.main.load_config", lambda: config)
    with TestClient(create_app(transport=TrackedTransport(handle))) as client, ThreadPoolExecutor() as executor:
        urls = [f"/api/sessions/{client.post('/api/sessions').json()['session_id']}/messages" for _ in range(2)]
        pending = [executor.submit(client.post, url, json={"message": "Synthetic balance"}) for url in urls]
        results = [future.result(timeout=10) for future in pending]
        assert all(result.status_code == 200 for result in results)
        reports = [result.json()["inference"]["diagnostics"] for result in results]
        assert sorted(report["provider_metadata_cache"]["status"] for report in reports) == ["hit", "miss"]
        assert sorted(report["external_http_request_count"] for report in reports) == [1, 2]
        assert all(report["http_client_reused"] for report in reports)
        assert methods == ["GET", "POST", "POST"]
        assert close_count == 0
    assert close_count == 1


@pytest.fixture
def config():
    return OpenRouterConfig(api_key=TEST_KEY)


@pytest.fixture
def context():
    return synthetic_context(CASES["balance"][0])


@pytest.mark.parametrize("policy", [None, "deny", "allow", "invalid", ""])
def test_environment_loading_preserves_process_overrides(tmp_path, monkeypatch, policy):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("LLM_DATA_COLLECTION", raising=False)
    for name in ("LLM_BASE_URL", "LLM_MODEL", "LLM_TEMPERATURE", "LLM_MAX_TOKENS"):
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / ".env"
    settings = f"OPENROUTER_API_KEY={TEST_KEY}\nLLM_TIMEOUT_SECONDS=5\n"
    if policy is not None:
        settings += f"LLM_DATA_COLLECTION={policy}\n"
    path.write_text(settings, encoding="utf-8")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "12")
    if policy in ("invalid", ""):
        with pytest.raises(SmokeError, match="LLM_DATA_COLLECTION must be deny or allow"):
            load_config(path)
        return
    config = load_config(path)
    assert config.data_collection == (policy or "deny")
    assert config.timeout == 12
    assert config.model == DEFAULT_MODEL
    assert config.api_key == TEST_KEY
    assert TEST_KEY not in repr(config)


def test_missing_key_is_reported(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(SmokeError, match="OPENROUTER_API_KEY"):
        load_config(tmp_path / ".env")


@pytest.mark.parametrize("value, expected", [(None, None), ("true", True), ("false", False), ("invalid", None)])
def test_reasoning_environment(tmp_path, monkeypatch, value, expected):
    monkeypatch.delenv("LLM_REASONING_ENABLED", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", TEST_KEY)
    path = tmp_path / ".env"
    if value is not None:
        path.write_text(f"LLM_REASONING_ENABLED={value}\n", encoding="utf-8")
    if value == "invalid":
        with pytest.raises(SmokeError, match="LLM_REASONING_ENABLED"):
            load_config(path)
    else:
        assert load_config(path).reasoning_enabled is expected


@pytest.mark.parametrize("mode", [None, False, True])
def test_reasoning_flags_reach_openrouter_and_preserve_reported_usage(context, mode):
    config = OpenRouterConfig(api_key=TEST_KEY, reasoning_enabled=mode)
    diagnostics = {}

    def handle(request):
        if request.method == "GET":
            data = catalog()
            data["data"]["endpoints"][0]["supported_parameters"].append("reasoning")
            return httpx.Response(200, json=data)
        body = json.loads(request.content)
        if mode is None:
            assert "reasoning" not in body
        else:
            assert body["reasoning"] == {"enabled": mode}
        payload = completion(calls=[native_call()])
        payload["usage"] = {"completion_tokens": config.max_tokens, "completion_tokens_details": {"reasoning_tokens": 2}}
        payload["choices"][0]["message"]["reasoning"] = "hidden reasoning"
        return httpx.Response(200, json=payload)

    run_smoke(context, config, diagnostics, transport=httpx.MockTransport(handle))
    assert diagnostics["reasoning_configuration_sent"] is (mode is not None)
    assert diagnostics["completion_token_budget_reached"] is True
    assert diagnostics["schema_validation"] == "passed"
    assert diagnostics["native_response"]["usage"]["reasoning_tokens"] == 2
    assert diagnostics["reasoning_warning"] == ("reasoning_tokens_reported_when_disabled" if mode is False else None)
    assert "hidden reasoning" not in repr(diagnostics)


def test_explicit_reasoning_on_unsupported_route_stops_before_post(context):
    diagnostics = {}
    config = OpenRouterConfig(api_key=TEST_KEY, reasoning_enabled=False)

    def handle(request):
        assert request.method == "GET"
        return httpx.Response(200, json=catalog())

    with pytest.raises(SmokeError, match="Missing advertised parameters: reasoning"):
        run_smoke(context, config, diagnostics, transport=httpx.MockTransport(handle))
    assert diagnostics["reasoning_configuration_sent"] is False


@pytest.mark.parametrize("payload, category", [
    (completion(calls=[native_call(arguments="{")]), "malformed_arguments_json"),
    (completion(calls=[native_call(arguments="{}")]), "missing_required_argument"),
    (completion(calls=[native_call(arguments='{"source_type":null,"source_reference":null,"extra":"PRIVATE_VALUE"}')]), "unexpected_argument"),
    (completion(calls=[native_call(arguments='{"source_type":null,"source_reference":{"value":"PRIVATE_VALUE"}}')]), "invalid_argument_type"),
    (completion(calls=[native_call(tool="not_a_tool")]), "unknown_tool"),
    (completion(calls=[native_call(), native_call()]), "multiple_tool_calls"),
    (completion(content="", finish="stop"), "empty_response"),
    (completion(content="", finish="length"), "truncated_response"),
])
def test_decision_failure_reports_structure_without_raw_values(context, config, payload, category):
    diagnostics = {}

    def handle(request):
        if request.method == "GET":
            return httpx.Response(200, json=catalog())
        return httpx.Response(200, json={**payload, "usage": {"completion_tokens": config.max_tokens}})

    with pytest.raises(SmokeError):
        run_smoke(context, config, diagnostics, transport=httpx.MockTransport(handle))
    failure = diagnostics["validation_failure"]
    assert failure["category"] == category
    assert failure["completion_token_budget_reached"] is True
    if category == "malformed_arguments_json":
        assert failure["argument_json_parsed"] is False
        assert "pydantic_locations" not in failure
    if category == "missing_required_argument":
        assert failure["argument_json_parsed"] is True
        assert failure["missing_required_arguments"] == ["source_type", "source_reference"]
        assert ["state_update", "CREATE_TASK", "slots", "source_reference"] in failure["pydantic_locations"]
        assert failure["finish_reason"] == "tool_calls"
    if category == "unexpected_argument":
        assert failure["unexpected_arguments"] == ["extra"]
    if category == "invalid_argument_type":
        assert failure["invalid_argument_types"] == [{"argument": "source_reference", "expected_type": "string_or_null"}]
    assert "PRIVATE_VALUE" not in repr(diagnostics)
    assert TEST_KEY not in repr(diagnostics)


@pytest.mark.parametrize("values, error", [
    ({"model": "google/paid"}, ":free"),
    ({"model": "openrouter/free"}, ":free"),
    ({"model": "google/model:free?x=1"}, ":free"),
    ({"base_url": "https://example.invalid"}, "official"),
    ({"temperature": float("nan")}, "TEMPERATURE"),
    ({"timeout": 0}, "TIMEOUT"),
    ({"timeout": float("inf")}, "TIMEOUT"),
    ({"max_tokens": 0}, "MAX_TOKENS"),
])
def test_invalid_configuration_is_rejected(values, error):
    with pytest.raises(SmokeError, match=error):
        OpenRouterConfig(api_key=TEST_KEY, **values)


@pytest.mark.parametrize("changes, error", [
    ({"pricing": {"prompt": "0", "completion": "0.01"}}, "zero inference"),
    ({"pricing": {"prompt": "0"}}, "zero inference"),
    ({"pricing": {"prompt": "0", "completion": "0", "request": "1"}}, "zero inference"),
    ({"supported_parameters": ["tool_choice", "temperature", "max_tokens"]}, "tools"),
    ({"supports_tool_choice": {"auto": False}}, "required tool-calling"),
    ({"max_completion_tokens": 1}, "required tool-calling"),
])
def test_catalog_preflight_fails_closed(config, changes, error):
    with pytest.raises(SmokeError, match=error):
        select_endpoint(catalog(**changes), config)


def test_native_request_keeps_context_untrusted_and_schemas_unchanged(context, config):
    context.chat_history = [ChatMessage(role="assistant", content="prior reply")]
    context.tools_history = [RequestToolHistory(
        request_id=context.user_request.request_id, text=context.user_request.message,
    )]
    context.experiment = {"key": "untrusted context"}
    before = context.model_dump()
    request = build_request(context, config, select_endpoint(catalog(), config))
    assert len(before) == 6 and context.model_dump() == before
    messages = request["messages"]
    assert messages[0]["role"] == "system"
    assert "untrusted context" not in messages[0]["content"]
    assert messages[1]["role"] == "user"
    data = json.loads(messages[1]["content"].split(": ", 1)[1])
    assert data["state"] == before["state"]
    assert data["experiment"] == before["experiment"]
    assert data["tools_history"] == [{"request_id": context.user_request.request_id, "tool_calls": []}]
    assert messages[-2] == {"role": "assistant", "content": "prior reply"}
    assert messages[-1] == {"role": "user", "content": context.user_request.message}
    assert sum(context.user_request.message in entry["content"] for entry in messages) == 1
    assert [tool["function"]["name"] for tool in request["tools"]] == [tool["name"] for tool in before["tools_catalog"]]
    assert request["tools"][2]["function"]["parameters"]["properties"]["amount"]["type"] == ["string", "null"]
    assert TEST_KEY not in json.dumps(request)


@pytest.mark.parametrize("case, tool", [
    ("balance", "balance"), ("installment", "installment_payment"), ("transfer", "money_transfer"),
])
def test_valid_native_tool_calls(case, tool):
    message, expected = CASES[case]
    reply = completion(calls=[native_call(tool, json.dumps(wire_slots(expected["slots"])))])
    assert all(compare_output(parse_decision(reply, synthetic_context(message)).model_dump(), expected))


def test_bounded_social_response_and_explicit_null(context):
    social = envelope()
    assert parse_decision(completion(content=json.dumps(semantic_wire(social)), finish="stop"), context).model_dump() == social
    assert parse_decision(completion(calls=[native_call()]), context).state_update.slots.source_reference is None


@pytest.mark.parametrize("reply, error", [
    (completion(calls=[native_call("unknown")]), "unknown tool"),
    (completion(calls=[native_call(arguments="{")]), "malformed"),
    (completion(calls=[native_call(arguments='{"source": null, "source": "x"}')]), "malformed"),
    (completion(calls=[native_call(arguments="{}")]), "schema"),
    (completion(calls=[native_call(arguments='{"source":null,"unexpected":0}')]), "schema"),
    (completion(calls=[native_call(), native_call()]), "Multiple"),
    (completion(content="hello", calls=[native_call()]), "Conflicting"),
    (completion(content=" ", finish="stop"), "envelope"),
    (completion(content="incomplete", finish="length"), "truncated"),
    ({"choices": []}, "exactly one"),
])
def test_rejects_invalid_completions(context, reply, error):
    with pytest.raises(SmokeError, match=error):
        parse_decision(reply, context)


@pytest.mark.parametrize("supports_parallel", [True, False])
@pytest.mark.parametrize("policy", ["deny", "allow"])
def test_sdk_integration_uses_verified_model_and_no_fallback(context, monkeypatch, supports_parallel, policy):
    config = OpenRouterConfig(api_key=TEST_KEY, data_collection=policy)
    monkeypatch.setenv("OPENAI_CUSTOM_HEADERS", "X-Unrelated: mock-header\nHost: example.invalid")
    requests = []
    before = context.model_dump()
    payload_catalog = catalog()
    endpoints = payload_catalog["data"]["endpoints"]
    if not supports_parallel:
        endpoints[0]["supported_parameters"].remove("parallel_tool_calls")
        endpoints.extend(catalog(tag="other-provider")["data"]["endpoints"])

    def handle(request):
        requests.append(request)
        if request.method == "GET":
            assert "Authorization" not in request.headers
            return httpx.Response(200, json=payload_catalog)
        assert request.url.path == "/api/v1/chat/completions"
        assert request.headers["Host"] == "openrouter.ai"
        assert "X-Unrelated" not in request.headers
        body = json.loads(request.content)
        assert body["model"] == DEFAULT_MODEL
        assert "models" not in body and "route" not in body
        assert body["tool_choice"] == "auto"
        assert body["stream"] is False
        if supports_parallel:
            assert body["parallel_tool_calls"] is False
        else:
            assert "parallel_tool_calls" not in body
        assert body["provider"] == {
            "only": ["test-provider"], "require_parameters": True, "allow_fallbacks": False,
            "data_collection": policy, "max_price": {"prompt": 0, "completion": 0, "request": 0},
        }
        payload = completion(calls=[native_call()])
        payload["choices"][0]["message"]["reasoning"] = "hidden reasoning"
        payload.update(model=DEFAULT_MODEL, provider="test-provider", usage={"prompt_tokens": 3, "cost": 0})
        return httpx.Response(200, json=payload)

    diagnostics = {}
    result = run_smoke(context, config, diagnostics, transport=httpx.MockTransport(handle))
    assert result.decision.type == "ASK_CLARIFICATION"
    assert context.model_dump() == before
    assert [request.method for request in requests] == ["GET", "POST"]
    assert diagnostics["schema_validation"] == "passed"
    assert diagnostics["data_collection"] == policy
    assert diagnostics["parallel_tool_calls"] == ("included as false" if supports_parallel else "omitted")
    assert diagnostics["native_response"]["cost_usd"] == 0
    assert diagnostics["latency_ms"] >= 0
    assert diagnostics["native_response"]["usage"]["completion_tokens"] is None
    assert diagnostics["native_response"]["usage"]["reasoning_tokens"] is None
    assert "hidden reasoning" not in repr(diagnostics)
    assert TEST_KEY not in repr(diagnostics)


@pytest.mark.parametrize("status,error", [(401, "authentication"), (429, "rate limited"), (404, "incompatible")])
def test_sdk_errors_never_leak_provider_body_or_retry(context, config, status, error):
    methods = []

    def handle(request):
        methods.append(request.method)
        if request.method == "GET":
            return httpx.Response(200, json=catalog())
        assert json.loads(request.content)["provider"]["data_collection"] == "deny"
        return httpx.Response(status, json={"error": {"message": TEST_KEY}})

    diagnostics = {}
    with pytest.raises(SmokeError, match=error) as captured:
        run_smoke(context, config, diagnostics, transport=httpx.MockTransport(handle))
    assert methods == ["GET", "POST"]
    assert TEST_KEY not in str(captured.value)
    assert TEST_KEY not in repr(diagnostics)


@pytest.mark.parametrize("source, provider", [
    ("openrouter_free_tier_per_minute", None),
    ("upstream_provider_shared_pool", "Example Provider"),
])
def test_rate_limit_diagnostics_use_only_allowlisted_fields(context, config, source, provider):
    def handle(request):
        if request.method == "GET":
            return httpx.Response(200, json=catalog())
        return httpx.Response(429, headers={
            "Retry-After": "20", "X-RateLimit-Remaining": "0", "X-Request-ID": "req_example",
            "Authorization": TEST_KEY, "Set-Cookie": "private-cookie",
        }, json={"error": {
            "message": f"Rate limit exceeded. See https://example.invalid/path?secret={TEST_KEY}",
            "code": 429,
            "metadata": {
                "limit_source": source, "provider_name": provider,
                "headers": {"X-RateLimit-Limit": 20, "X-RateLimit-Reset": "1792448640000",
                            "x-ratelimit-remaining": "9", "Authorization": TEST_KEY},
                "raw": "private upstream body", "reasoning": "private reasoning",
            },
        }, "user_id": "private user"})

    diagnostics = {}
    with pytest.raises(SmokeError, match="rate limited"):
        run_smoke(context, config, diagnostics, transport=httpx.MockTransport(handle))
    expected = {
        "http_status": 429, "error_code": 429, "limit_source": source, "request_id": "req_example",
        "provider_message": "Rate limit exceeded. See [URL REDACTED]",
        "rate_limit_headers": {
            "Retry-After": "20", "X-RateLimit-Remaining": "0",
            "X-RateLimit-Limit": "20", "X-RateLimit-Reset": "1792448640000",
        },
    }
    if provider:
        expected["provider"] = provider
    assert diagnostics["provider_error"] == expected


@pytest.mark.parametrize("embedded", [False, True])
def test_errors_ignore_raw_or_sensitive_content(context, config, embedded):
    def handle(request):
        if request.method == "GET" and embedded:
            return httpx.Response(200, json=catalog())
        if embedded:
            return httpx.Response(200, json={"error": {
                "message": "Request body: private prompt",
                "code": "upstream_error",
                "metadata": {"provider_name": TEST_KEY},
            }})
        return httpx.Response(503, text="private non-JSON payload", headers={"Retry-After": "5"})

    diagnostics = {}
    with pytest.raises(SmokeError):
        run_smoke(context, config, diagnostics, transport=httpx.MockTransport(handle))
    expected = (
        {"http_status": 200, "error_code": "upstream_error", "provider_message": "[REDACTED]"}
        if embedded else {"http_status": 503, "rate_limit_headers": {"Retry-After": "5"}}
    )
    assert diagnostics["provider_error"] == expected


def test_another_explicit_free_model_can_be_loaded_from_dotenv(context, tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", TEST_KEY)
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_MODEL=example/other:free\n", encoding="utf-8")
    config = load_config(env_file)

    def handle(request):
        if request.method == "GET":
            assert request.url.path.endswith("/models/example/other:free/endpoints")
            payload = catalog(model_id=config.model)
            payload["data"]["id"] = config.model
            return httpx.Response(200, json=payload)
        assert json.loads(request.content)["model"] == "example/other:free"
        return httpx.Response(200, json=completion(calls=[native_call()]))

    assert run_smoke(context, config, {}, transport=httpx.MockTransport(handle)).state_update.tool == "balance"


def test_incompatible_endpoint_never_sends_inference(context, config):
    def handle(request):
        assert request.method == "GET"
        return httpx.Response(200, json=catalog(supported_parameters=["tool_choice", "temperature", "max_tokens"]))

    diagnostics = {}
    with pytest.raises(SmokeError, match="Missing advertised parameters: tools"):
        run_smoke(context, config, diagnostics, transport=httpx.MockTransport(handle))
    assert diagnostics["external_http_request_count"] == 1
    assert diagnostics["external_http"]["completion_request"] == {"count": 0, "duration_ms": None}


def test_timeout_is_sanitized_and_never_retried(context, config):
    methods = []

    def handle(request):
        methods.append(request.method)
        if request.method == "GET":
            return httpx.Response(200, json=catalog())
        raise httpx.ReadTimeout(TEST_KEY, request=request)

    with pytest.raises(SmokeError, match="inference timed out") as captured:
        run_smoke(context, config, {}, transport=httpx.MockTransport(handle))
    assert TEST_KEY not in str(captured.value)
    assert methods == ["GET", "POST"]


def test_echoed_credential_is_redacted_from_diagnostics(context, config):
    def handle(request):
        if request.method == "GET":
            return httpx.Response(200, json=catalog())
        return httpx.Response(200, json=completion(calls=[native_call(arguments=json.dumps({
            "source_type": "account", "source_reference": TEST_KEY,
        }))]))

    diagnostics = {}
    with pytest.raises(SmokeError, match="credential-like"):
        run_smoke(context, config, diagnostics, transport=httpx.MockTransport(handle))
    assert TEST_KEY not in repr(diagnostics)
    assert diagnostics["schema_validation"] == "failed"


def test_policy_selected_at_preflight_cannot_be_changed_in_request(context, config):
    endpoint = select_endpoint(catalog(), config)
    assert endpoint.data_collection == "deny"
    allow = OpenRouterConfig(api_key=TEST_KEY, data_collection="allow")
    with pytest.raises(SmokeError, match="must match the preflight policy"):
        build_request(context, allow, endpoint)


@pytest.mark.parametrize("policy", ["deny", "allow"])
def test_cli_defaults_to_one_case(monkeypatch, capsys, policy):
    config = OpenRouterConfig(api_key=TEST_KEY, data_collection=policy)
    calls = []

    def fake_smoke(context, config, diagnostics):
        warning = capsys.readouterr().err
        assert warning == (
            "Development mode: the selected provider may retain or train on request data. "
            "Synthetic, non-confidential data only.\n"
            if policy == "allow" else ""
        )
        calls.append(context.user_request.message)
        return parse_decision(completion(calls=[native_call()]), context)

    monkeypatch.setattr("sys.argv", ["smoke_test_openrouter"])
    monkeypatch.setattr("scripts.smoke_test_openrouter.load_config", lambda: config)
    monkeypatch.setattr("scripts.smoke_test_openrouter.run_smoke", fake_smoke)
    assert main() == 0
    assert calls == [CASES["balance"][0]]
    assert json.loads(capsys.readouterr().out)["case"] == "balance"


def test_allow_mode_rejects_custom_messages_before_network(monkeypatch):
    config = OpenRouterConfig(api_key=TEST_KEY, data_collection="allow")
    monkeypatch.setattr("sys.argv", ["smoke_test_openrouter", "--message", "custom input"])
    monkeypatch.setattr("scripts.smoke_test_openrouter.load_config", lambda: config)
    monkeypatch.setattr("scripts.smoke_test_openrouter.run_smoke", lambda *args: pytest.fail("Unexpected request"))
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
