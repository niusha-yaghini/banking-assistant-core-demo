import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.ollama import OllamaConfig, OllamaRuntime, load_planner_config
from app.openrouter_smoke import SmokeError
from app.task_policy import CLARIFICATIONS, SOCIAL_REPLIES
from conftest import BALANCE, BALANCE_EMPTY, INSTALLMENT, TRANSFER, TRANSFER_MESSAGE, envelope
from scripts.smoke_test_ollama import BALANCE_REPRO, _diagnose_balance, _inspect_message


MODEL = "qwen3:4b"


def native_call(name="balance", **arguments):
    return {"function": {"name": name, "arguments": arguments}}


def native_response(*calls, content="", **overrides):
    return {
        "model": MODEL, "done": True, "done_reason": "stop",
        "message": {"role": "assistant", "content": content, "tool_calls": list(calls),
                    "thinking": "private model trace"},
        "load_duration": 3_000_000, "prompt_eval_duration": 100_000_000,
        "eval_duration": 200_000_000, "total_duration": 303_000_000,
        "prompt_eval_count": 40, "prompt_eval_cached_count": 10, "eval_count": 20,
        **overrides,
    }


@pytest.fixture
def local_app(monkeypatch):
    monkeypatch.setattr("app.main.load_config", OllamaConfig)

    def build(chat, *, model=None):
        def handle(request):
            assert request.url.host == "127.0.0.1"
            assert "authorization" not in request.headers
            if request.url.path == "/api/tags":
                assert request.method == "GET"
                return httpx.Response(200, json={"models": [model or {"name": MODEL}]})
            assert request.method == "POST" and request.url.path == "/api/chat"
            return chat(json.loads(request.content))

        return create_app(transport=httpx.MockTransport(handle))

    return build


def session(client):
    initial = client.post("/api/sessions").json()
    return f"/api/sessions/{initial['session_id']}", initial


@pytest.mark.parametrize(("message", "call", "content", "expected", "reply"), [
    ("موجودی کارت اصلی", native_call(**BALANCE), "", envelope(
        operation="CREATE_TASK", tool="balance", slots=BALANCE,
        decision={"type": "TOOL_REQUEST", "tool": "balance"},
    ), "balance"),
    ("موجودی چقدره؟", native_call(**BALANCE_EMPTY), "", envelope(
        operation="CREATE_TASK", tool="balance", slots=BALANCE_EMPTY,
        decision={"type": "ASK_CLARIFICATION", "slot": "source_type"},
    ), CLARIFICATIONS["source_type"]),
    ("پرداخت قسط ازدواج", native_call("installment_payment", **INSTALLMENT), "", envelope(
        operation="CREATE_TASK", tool="installment_payment", slots=INSTALLMENT,
        decision={"type": "TOOL_REQUEST", "tool": "installment_payment"},
    ), "installment_payment"),
    (TRANSFER_MESSAGE, native_call("money_transfer", **TRANSFER), "", envelope(
        operation="CREATE_TASK", tool="money_transfer", slots=TRANSFER,
        decision={"type": "TOOL_REQUEST", "tool": "money_transfer"},
    ), "money_transfer"),
    ("سلام", None, json.dumps(envelope()), envelope(), SOCIAL_REPLIES["greeting"]),
])
def test_local_chat_contract_and_diagnostics(local_app, message, call, content, expected, reply):
    requests = []

    def chat(body):
        requests.append(body)
        return httpx.Response(200, json=native_response(*([call] if call else []), content=content))

    with TestClient(local_app(chat)) as client:
        url, initial = session(client)
        result = client.post(f"{url}/messages", json={"message": message}).json()
        assert result["inference"]["output"] == expected
        assert len(requests) == 1
        request = requests[0]
        assert request["model"] == MODEL
        assert request["think"] is request["stream"] is False
        assert request["keep_alive"] == "30m"
        assert request["options"] == {"temperature": 0, "num_ctx": 4096, "num_predict": 1024}
        before = result["inference"]["pre_inference"]
        assert len(before) == 6 and before["state"] == initial["planner_input"]["state"]
        assert request["messages"][-1] == {"role": "user", "content": message}
        assert request["tools"] == [{"type": "function", "function": item} for item in before["tools_catalog"]]
        assert result["messages"][-1]["content"] == reply
        diagnostics = result["inference"]["diagnostics"]
        assert diagnostics["model"] == MODEL and diagnostics["provider"] == "ollama"
        assert diagnostics["schema_validation"] == "passed"
        assert diagnostics["external_http_request_count"] == 2
        assert diagnostics["prompt_tokens"] == 40 and diagnostics["completion_tokens"] == 20
        assert diagnostics["timings_ms"]["total_backend"] >= 0
        assert diagnostics["ollama"] == {
            "model_load_duration_ms": 3, "prompt_evaluation_duration_ms": 100,
            "generation_duration_ms": 200, "ollama_total_duration_ms": 303,
            "prompt_tokens_per_second": 300, "generation_tokens_per_second": 100,
            "cached_prompt_tokens": 10,
        }
        assert "private model trace" not in json.dumps(result)
        assert client.post(f"{url}/reset").json() == initial


@pytest.mark.parametrize("fault", [
    "malformed", "multiple", "unknown", "missing", "timeout", "connection", "redirect",
    "incomplete", "text_tool", "thinking_markup", "malformed_native", "empty",
])
def test_local_failure_does_not_commit_or_retry(local_app, fault):
    calls = 0

    def fail(body):
        nonlocal calls
        calls += 1
        if fault == "malformed":
            return httpx.Response(200, text="invalid body")
        if fault == "timeout":
            raise httpx.ReadTimeout("private upstream details")
        if fault == "connection":
            raise httpx.ConnectError("private upstream details")
        if fault == "redirect":
            return httpx.Response(307, headers={"Location": "https://example.invalid/api/chat"})
        payload = {
            "multiple": native_response(native_call(source=None), native_call(source=None)),
            "unknown": native_response(native_call("not_a_tool")),
            "missing": native_response(native_call()),
            "incomplete": native_response(done=False),
            "text_tool": native_response(content='{"name":"balance","arguments":{"source":null}}'),
            "thinking_markup": native_response(content="<think>private trace</think>"),
            "malformed_native": native_response({"function": {"name": "balance", "arguments": "private string"}}),
            "empty": native_response(),
        }[fault]
        return httpx.Response(200, json=payload)

    with TestClient(local_app(fail)) as client:
        url, initial = session(client)
        result = client.post(f"{url}/messages", json={"message": "پیام ساختگی"})
        assert result.status_code == 502 and calls == 1
        assert result.json()["turn_committed"] is False
        assert "private" not in result.text
        expected = {
            "malformed": "other_schema_validation_error", "multiple": "multiple_tool_calls",
            "unknown": "unknown_tool", "missing": "missing_required_argument",
            "text_tool": "textual_tool_call", "thinking_markup": "internal_markup",
            "malformed_native": "malformed_native_tool_call", "empty": "empty_response",
        }
        diagnostics = result.json()["diagnostics"]
        assert "native_inspection" not in diagnostics
        if fault in expected:
            assert diagnostics["validation_failure"]["category"] == expected[fault]
        assert client.get(url).json() == initial


@pytest.mark.parametrize("inspect_native", [False, True])
def test_standalone_balance_diagnostic_changes_only_wire_tools(capsys, inspect_native):
    requests = []

    def handle(request):
        if request.method == "GET":
            return httpx.Response(200, json={"models": [{"name": MODEL}]})
        body = json.loads(request.content)
        requests.append(body)
        payload = (
            native_response(content='{"name":"balance","arguments":{"source":"حساب اصلیم"}}')
            if len(requests) == 1 else native_response(native_call(source_type="account", source_reference="حساب اصلیم"))
        )
        return httpx.Response(200, json=payload)

    runtime = OllamaRuntime(OllamaConfig(), httpx.MockTransport(handle))
    try:
        assert _diagnose_balance(runtime, inspect_native) == 1
    finally:
        runtime.close()
    first, second = requests
    assert first["tools"][:1] == second["tools"]
    assert len(first["tools"]) == 3
    assert {k: v for k, v in first.items() if k != "tools"} == {
        k: v for k, v in second.items() if k != "tools"
    }
    assert first["messages"][-1]["content"] == BALANCE_REPRO
    assert '"tool_calls": []' in first["messages"][1]["content"]
    captured = capsys.readouterr().out
    assert "private model trace" not in captured
    reports = [json.loads(line) for line in captured.splitlines()]
    assert reports[0]["diagnostics"]["validation_failure"]["category"] == "textual_tool_call"
    assert reports[1]["exact_decision_match"] is True
    assert all(("native_inspection" in report) == inspect_native for report in reports)


def test_native_inspection_redacts_thought_markup_and_credentials():
    message = {
        "content": "<think>hidden reasoning</think>",
        "tool_calls": [native_call(source_type="account", source_reference="Bearer private-token")],
        "thinking": "also hidden",
    }
    displayed = json.dumps(_inspect_message(message))
    assert "hidden" not in displayed and "private-token" not in displayed


def test_local_remote_alias_rejected_before_chat(local_app):
    def unexpected(body):
        pytest.fail("Prompt sent to remote alias")

    with TestClient(local_app(unexpected, model={"name": MODEL, "remote_host": "https://ollama.com"})) as client:
        url, initial = session(client)
        result = client.post(f"{url}/messages", json={"message": "پیام ساختگی"})
        assert result.status_code == 502
        assert result.json()["diagnostics"]["external_http_request_count"] == 1
        assert client.get(url).json() == initial


@pytest.mark.parametrize("overrides", [
    {"base_url": "https://ollama.com"}, {"base_url": "http://127.0.0.1.evil.test"},
    {"base_url": "http://127.0.0.1:11434/api"}, {"base_url": "http://127.0.0.1@evil.test"},
    {"model": "qwen3:cloud"}, {"model": "qwen3:1.7b-cloud"}, {"data_collection": "allow"},
])
def test_ollama_rejects_cloud_configuration(overrides):
    with pytest.raises(SmokeError):
        OllamaConfig(**overrides)


def test_env_explicitly_selects_ollama_without_credentials(monkeypatch):
    monkeypatch.setattr("app.ollama.read_environment", lambda path: {"LLM_PROVIDER": "ollama"})
    assert load_planner_config() == OllamaConfig()
    monkeypatch.setattr("app.ollama.read_environment", lambda path: {"LLM_PROVIDER": "unexpected"})
    with pytest.raises(SmokeError, match="LLM_PROVIDER"):
        load_planner_config()


@pytest.mark.parametrize("settings", [
    {"num_gpu": -1}, {"num_gpu": True}, {"num_thread": 0},
    {"output_mode": "automatic"}, {"few_shot": True},
])
def test_invalid_execution_settings(settings):
    with pytest.raises(SmokeError):
        OllamaConfig(**settings)


def test_environment_preserves_explicit_zero(monkeypatch):
    monkeypatch.setattr("app.ollama.read_environment", lambda path: {
        "LLM_PROVIDER": "ollama", "OLLAMA_NUM_GPU": "0", "OLLAMA_NUM_THREAD": "8",
        "OLLAMA_OUTPUT_MODE": "structured", "OLLAMA_FEW_SHOT": "true",
    })
    config = load_planner_config()
    assert (config.num_gpu, config.num_thread, config.output_mode, config.few_shot) == (
        0, 8, "structured", True,
    )


@pytest.mark.parametrize(("message", "decision", "reply"), [
    ("موجودی کارتم چقدره", envelope(
        operation="CREATE_TASK", tool="balance",
        slots={"source_type": "card", "source_reference": "کارتم"},
        decision={"type": "TOOL_REQUEST", "tool": "balance"},
    ), "balance"),
    ("سلام", envelope(), SOCIAL_REPLIES["greeting"]),
])
def test_structured_adapter_commits_canonical_decisions(local_app, monkeypatch, message, decision, reply):
    monkeypatch.setattr("app.main.load_config", lambda: OllamaConfig(
        num_gpu=0, num_thread=8, output_mode="structured", few_shot=True,
    ))

    def infer(body):
        assert "tools" not in body and body["think"] is False
        assert body["options"]["num_gpu"] == 0 and body["options"]["num_thread"] == 8
        assert "Synthetic examples" in body["messages"][0]["content"]
        assert "Synthetic examples" not in body["messages"][1]["content"]
        catalog = json.loads(body["messages"][1]["content"].split("Tools Catalog (JSON): ")[1])
        assert [item["name"] for item in catalog] == ["balance", "installment_payment", "money_transfer"]
        format_schema = body["format"]
        assert "$ref" not in json.dumps(format_schema) and "discriminator" not in json.dumps(format_schema)
        assert set(format_schema["required"]) == {"state_update", "decision"}
        updates = format_schema["properties"]["state_update"]["anyOf"]
        tools = [branch["properties"]["tool"]["const"] for branch in updates if "tool" in branch["properties"]]
        assert tools == [tool["name"] for tool in catalog] * 2
        assert all(branch["additionalProperties"] is False for branch in updates)
        decisions = format_schema["properties"]["decision"]["anyOf"]
        assert {branch["properties"]["type"]["const"] for branch in decisions} == {
            "TOOL_REQUEST", "ASK_CLARIFICATION", "SOCIAL_RESPONSE", "UNSUPPORTED_REQUEST", "CANCEL_TASK",
        }
        return httpx.Response(200, json=native_response(content=json.dumps(decision, ensure_ascii=False)))

    with TestClient(local_app(infer)) as client:
        url, _ = session(client)
        result = client.post(f"{url}/messages", json={"message": message})
        assert result.status_code == 200
        payload = result.json()
        assert payload["inference"]["output"] == decision
        assert payload["messages"][-1]["content"] == reply
        assert len(payload["inference"]["pre_inference"]) == 6
        assert payload["inference"]["diagnostics"]["ollama_execution"] == {
            "requested_num_gpu": 0, "requested_num_thread": 8, "output_mode": "structured", "few_shot": True,
        }
        assert "private model trace" not in result.text


@pytest.mark.parametrize(("content", "finish"), [
    ("{", "stop"),
    ('{"type":"FINAL_ANSWER","message":"سلام"}', "stop"),
    (json.dumps(envelope(operation="CREATE_TASK", tool="unknown", slots={}, decision={
        "type": "TOOL_REQUEST", "tool": "balance",
    })), "stop"),
    (json.dumps(envelope(operation="CREATE_TASK", tool="balance", slots={
        **BALANCE_EMPTY, "source_reference": 12,
    })), "stop"),
    (json.dumps(envelope(operation="CREATE_TASK", tool="balance", slots={
        **BALANCE_EMPTY, "extra": "hidden-value",
    })), "stop"),
    (json.dumps(envelope(operation="CREATE_TASK", tool="balance", slots={})), "stop"),
    ('{"state_update":{"operation":"NO_CHANGE","expected_version":0},"decision":{},"decision":{}}', "stop"),
    (json.dumps(envelope()), "length"),
])
def test_invalid_structured_decisions_remain_atomic(local_app, monkeypatch, content, finish):
    monkeypatch.setattr("app.main.load_config", lambda: OllamaConfig(output_mode="structured"))
    with TestClient(local_app(lambda body: httpx.Response(200, json=native_response(
        content=content, done_reason=finish,
    )))) as client:
        url, initial = session(client)
        result = client.post(f"{url}/messages", json={"message": "پیام ساختگی"})
        assert result.status_code == 502
        assert result.json()["diagnostics"]["schema_validation"] == "failed"
        assert "hidden-value" not in result.text
        assert client.get(url).json() == initial
