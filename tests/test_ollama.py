import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.ollama import OllamaConfig, load_planner_config
from app.openrouter_smoke import SmokeError


MODEL = "qwen3:1.7b"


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


@pytest.mark.parametrize(("call", "content", "expected"), [
    (native_call(source="حساب اصلی"), "", {"type": "TOOL_REQUEST", "tool": "balance", "arguments": {"source": "حساب اصلی"}}),
    (native_call(source=None), "", {"type": "TOOL_REQUEST", "tool": "balance", "arguments": {"source": None}}),
    (native_call("installment_payment", destination="وام ازدواج"), "", {
        "type": "TOOL_REQUEST", "tool": "installment_payment", "arguments": {"destination": "وام ازدواج"},
    }),
    (native_call("money_transfer", amount=None, destination="علی"), "", {
        "type": "TOOL_REQUEST", "tool": "money_transfer", "arguments": {"amount": None, "destination": "علی"},
    }),
    (None, "سلام، چطور کمکتان کنم؟", {"type": "FINAL_ANSWER", "message": "سلام، چطور کمکتان کنم؟"}),
])
def test_local_chat_contract_and_diagnostics(local_app, call, content, expected):
    requests = []

    def chat(body):
        requests.append(body)
        return httpx.Response(200, json=native_response(*([call] if call else []), content=content))

    with TestClient(local_app(chat)) as client:
        url, initial = session(client)
        result = client.post(f"{url}/messages", json={"message": "پیام ساختگی"}).json()
        assert result["inference"]["output"] == expected
        assert len(requests) == 1
        request = requests[0]
        assert request["model"] == MODEL
        assert request["think"] is request["stream"] is False
        assert request["keep_alive"] == "30m"
        assert request["options"] == {"temperature": 0, "num_ctx": 4096, "num_predict": 1024}
        before = result["inference"]["pre_inference"]
        assert len(before) == 6 and before["state"] == initial["planner_input"]["state"]
        assert request["messages"][-1] == {"role": "user", "content": "پیام ساختگی"}
        assert request["tools"] == [{"type": "function", "function": item} for item in before["tools_catalog"]]
        assert result["messages"][-1]["content"] == expected.get("tool", content)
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
    "incomplete", "text_tool", "thinking_markup",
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
        }[fault]
        return httpx.Response(200, json=payload)

    with TestClient(local_app(fail)) as client:
        url, initial = session(client)
        result = client.post(f"{url}/messages", json={"message": "پیام ساختگی"})
        assert result.status_code == 502 and calls == 1
        assert result.json()["turn_committed"] is False
        assert "private" not in result.text
        assert client.get(url).json() == initial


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
