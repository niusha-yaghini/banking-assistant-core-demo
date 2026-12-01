from concurrent.futures import ThreadPoolExecutor
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.openrouter_smoke import SmokeError
from conftest import BALANCE_EMPTY, completion, envelope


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
        return completion("balance", BALANCE_EMPTY)

    monkeypatch.setattr("app.rule_based_processor.process_request", no_rules)
    with TestClient(provider_app(infer)) as client:
        url, initial = create_session(client)
        result = client.post(f"{url}/messages", json={"message": "میشه بگی چقدر پول دارم؟"})
    assert result.status_code == 200
    assert len(calls) == 1
    payload = result.json()
    assert payload["inference"]["pre_inference"]["state"] == initial["planner_input"]["state"]
    assert payload["inference"]["output"] == envelope(
        operation="CREATE_TASK", tool="balance", slots=BALANCE_EMPTY,
        decision={"type": "ASK_CLARIFICATION", "slot": "source_type"},
    )
    task, = payload["planner_input"]["state"]["tasks"]
    assert task["slots"] == BALANCE_EMPTY
    assert task["status"] == "COLLECTING_SLOTS"
    assert task["missing_slots"] == ["source_type", "source_reference"]
    assert task["awaiting_clarification_slot"] == "source_type"
    assert payload["planner_input"]["tools_history"][0]["tool_calls"] == []


@pytest.mark.parametrize("source, status", [
    (None, 200), ("None", 502), ("null", 502), ("حساب اصلی", 502),
])
def test_argument_evidence_and_reasoning_diagnostics(provider_app, source, status):
    slots = {**BALANCE_EMPTY, "source_reference": source}

    def infer(body):
        payload = completion("balance", slots).json()
        payload["usage"]["completion_tokens_details"] = {"reasoning_tokens": 2}
        payload["choices"][0]["message"]["reasoning"] = "hidden model trace"
        return httpx.Response(200, json=payload)

    with TestClient(provider_app(infer)) as client:
        url, initial = create_session(client)
        response = client.post(f"{url}/messages", json={"message": "چقدر پول دارم؟"})
        assert response.status_code == status
        if status == 502:
            assert response.json()["turn_committed"] is False
            assert client.get(url).json() == initial
            return
    payload = response.json()
    inspection = payload["inference"]
    assert inspection["output"]["state_update"]["slots"] == slots
    assert payload["planner_input"]["state"]["tasks"][0]["slots"] == slots
    assert payload["full_tools_history"][0]["tool_calls"] == []
    diagnostics = inspection["diagnostics"]
    assert diagnostics["reasoning_tokens"] == 2
    assert "hidden model trace" not in response.text
    assert "mock-test-credential" not in response.text
    timings = diagnostics["timings_ms"]
    assert {
        "context_building", "metadata_cache_lock_wait", "endpoint_catalog_request", "provider_validation",
        "input_adapter", "completion_request", "completion_json_decode",
        "output_parsing", "output_validation", "session_staging", "session_validation",
        "session_commit", "post_processing_context", "response_model_serialization", "total_backend",
    } == timings.keys()
    assert all(0 <= value <= timings["total_backend"] for value in timings.values())
    assert diagnostics["latency_ms"] >= timings["completion_request"]
    assert diagnostics["external_http_request_count"] == 2
    assert diagnostics["external_http"] == {
        "model_catalog_request": {"count": 0, "duration_ms": None},
        "endpoint_catalog_request": {"count": 1, "duration_ms": timings["endpoint_catalog_request"]},
        "completion_request": {"count": 1, "duration_ms": timings["completion_request"]},
    }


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
            return completion("balance", BALANCE_EMPTY)
        if failure == "timeout":
            raise httpx.ReadTimeout("private transport error")
        if failure in {"rate", "routing"}:
            return httpx.Response(429 if failure == "rate" else 404, json={"error": {
                "code": 429 if failure == "rate" else 404,
                "metadata": {"raw": "private provider payload", "limit_source": "test_limit"},
            }})
        response = completion("balance", BALANCE_EMPTY).json()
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
        if failure == "multiple":
            details = failed.json()["diagnostics"]["validation_failure"]
            assert details["category"] == "multiple_tool_calls"
            assert details["native_tool_call_count"] == 2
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
