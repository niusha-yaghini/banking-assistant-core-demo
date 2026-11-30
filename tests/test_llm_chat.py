from concurrent.futures import ThreadPoolExecutor
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.openrouter_smoke import SmokeError
from conftest import completion


def create_session(client):
    response = client.post("/api/sessions").json()
    return f"/api/sessions/{response['session_id']}", response


def test_semantic_tool_decision_is_the_only_source_of_task_values(provider_app, monkeypatch):
    calls = []

    def no_rules(*args):
        pytest.fail("Rule-based processor ran")

    def infer(body):
        calls.append(body)
        assert body["tool_choice"] == "auto"
        assert body["messages"][-1]["content"] == "میشه بگی چقدر پول دارم؟"
        return completion("balance", {"source": None})

    monkeypatch.setattr("app.rule_based_processor.process_request", no_rules)
    with TestClient(provider_app(infer)) as client:
        url, initial = create_session(client)
        result = client.post(f"{url}/messages", json={"message": "میشه بگی چقدر پول دارم؟"})
    assert result.status_code == 200
    assert len(calls) == 1
    payload = result.json()
    assert payload["inference"]["pre_inference"]["state"] == initial["planner_input"]["state"]
    assert payload["inference"]["output"] == {
        "type": "TOOL_REQUEST", "tool": "balance", "arguments": {"source": None},
    }
    assert payload["messages"][-1]["content"] == "balance"
    assert payload["planner_input"]["state"]["tasks"][0]["slots"] == {"source": None}
    assert payload["planner_input"]["tools_history"][0]["tool_calls"][0]["result"] is None


def test_missing_config_blocks_inference(monkeypatch):
    def missing():
        raise SmokeError("Set OPENROUTER_API_KEY in the environment or local .env.")

    monkeypatch.setattr("app.main.load_config", missing)
    with TestClient(create_app()) as client:
        url, initial = create_session(client)
        result = client.post(f"{url}/messages", json={"message": "سلام"})
        assert result.status_code == 503
        assert result.json()["turn_committed"] is False
        assert client.get(url).json() == initial


@pytest.mark.parametrize("mode,acknowledged,status", [
    (False, True, 503), (True, False, 403), (True, True, 200),
])
def test_allow_requires_development_mode_and_acknowledgement(provider_app, mode, acknowledged, status):
    calls = []

    def infer(body):
        calls.append(body)
        return completion(None, None)

    with TestClient(provider_app(infer, data_collection="allow", synthetic_development_mode=mode)) as client:
        url, initial = create_session(client)
        result = client.post(f"{url}/messages", json={"message": "سلام", "acknowledge_synthetic": acknowledged})
        assert result.status_code == status
        assert len(calls) == int(status == 200)
        if status == 200:
            assert not result.json()["acknowledgement_required"]
            assert client.post(f"{url}/messages", json={"message": "سلام"}).status_code == 200
            assert client.post(f"{url}/reset").json()["acknowledgement_required"]
        else:
            assert client.get(url).json() == initial


def test_sensitive_input_is_rejected_before_provider(provider_app):
    with TestClient(provider_app(lambda body: pytest.fail("Unexpected inference"))) as client:
        url, initial = create_session(client)
        result = client.post(f"{url}/messages", json={"message": "۱۲۳۴-۵۶۷۸-۹۰۱۲-۳۴۵۶"})
        assert result.status_code == 422
        assert client.get(url).json() == initial


@pytest.mark.parametrize("failure,status", [("rate", 429), ("routing", 502), ("timeout", 502), ("multiple", 502)])
def test_provider_failure_rolls_back_and_manual_retry_commits_once(provider_app, failure, status):
    attempts = []

    def infer(body):
        attempts.append(body)
        if len(attempts) > 1:
            return completion("balance", {"source": None})
        if failure == "timeout":
            raise httpx.ReadTimeout("private transport error")
        if failure in {"rate", "routing"}:
            return httpx.Response(429 if failure == "rate" else 404, json={"error": {
                "code": 429 if failure == "rate" else 404,
                "metadata": {"raw": "private provider payload", "limit_source": "test_limit"},
            }})
        response = completion("balance", {"source": None}).json()
        calls = response["choices"][0]["message"]["tool_calls"]
        calls.append(calls[0])
        return httpx.Response(200, json=response)

    with TestClient(provider_app(infer)) as client:
        url, initial = create_session(client)
        body = {"message": "چقدر پول دارم؟"}
        failed = client.post(f"{url}/messages", json=body)
        assert failed.status_code == status
        assert failed.json()["turn_committed"] is False
        assert "private" not in failed.text
        if failure in {"rate", "routing"}:
            assert failed.json()["diagnostics"]["provider_error"]["limit_source"] == "test_limit"
        assert client.get(url).json() == initial
        assert len(attempts) == 1
        retried = client.post(f"{url}/messages", json=body).json()
        assert len(attempts) == 2
        assert len(retried["messages"]) == 2
        assert len(retried["full_tools_history"]) == 1


def test_session_conflict_and_reset_during_inference(provider_app):
    started, release = Event(), Event()

    def infer(body):
        if body["messages"][-1]["content"] == "درخواست اول":
            started.set()
            assert release.wait(5)
        return completion(None, None)

    with TestClient(provider_app(infer)) as client, ThreadPoolExecutor() as executor:
        first, initial = create_session(client)
        second, _ = create_session(client)
        pending = executor.submit(client.post, f"{first}/messages", json={"message": "درخواست اول"})
        try:
            assert started.wait(5)
            assert client.post(f"{first}/messages", json={"message": "تکراری"}).status_code == 409
            assert client.post(f"{second}/messages", json={"message": "سلام"}).status_code == 200
            assert client.post(f"{first}/reset").json() == initial
        finally:
            release.set()
        assert pending.result(timeout=5).status_code == 409
        assert client.get(first).json() == initial
