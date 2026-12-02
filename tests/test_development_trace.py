import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.development_trace import SECTION_BYTES, TRACE_LIMIT


@pytest.fixture
def traced(ollama_json_app):
    queued, sent = [], []

    def inference(body):
        sent.append(body)
        return queued.pop(0)

    app = ollama_json_app(inference, profile="p2.5.1", synthetic_development_mode=True)
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        session_id = client.post("/api/sessions").json()["session_id"]
        url = f"/api/sessions/{session_id}"

        def submit(message, output, *, status=200, acknowledge=True):
            queued.append(output)
            before = len(sent)
            response = client.post(f"{url}/messages", json={"message": message, "acknowledge_synthetic": acknowledge})
            assert response.status_code == status
            assert len(sent) == before + 1
            return response.json()

        def list_attempts():
            return client.get(f"{url}/traces").json()

        def trace(index=-1):
            before = len(sent)
            item = list_attempts()[index]
            response = client.get(f"{url}/traces/{item['request_id']}")
            assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
            assert len(sent) == before
            return response.json()

        yield client, url, submit, list_attempts, trace, sent


def value(trace, key):
    assert trace["sections"][key]["status"] == "available"
    return trace["sections"][key]["value"]


def test_exact_input_and_raw_output_preserve_content_and_history(traced):
    client, url, submit, list_attempts, trace, sent = traced
    raw = ' \n{ "response" : "greeting", "kind": "RESPOND" }\n '
    submit("سلام", raw)
    first = trace()
    assert first["status"] == "accepted"
    assert value(first, "raw_output") == raw
    assert json.loads(value(first, "actual_input")) == sent[0]
    assert value(first, "parsed_proposal") == {"response": "greeting", "kind": "RESPOND"}
    assert value(first, "structural_validation")["result"] == "passed"
    assert value(first, "validated_proposal") == value(first, "parsed_proposal")
    assert value(first, "planner_output")["decision"]["type"] == "SOCIAL_RESPONSE"
    assert value(first, "assistant_response")
    assert value(first, "state_before") == value(first, "state_after")

    before = client.get(url).json()
    submit("سلام", '{ "kind": "RESPOND",', status=502)
    second = trace()
    assert len(list_attempts()) == 2 and second["status"] == "rejected"
    assert value(second, "raw_output") == '{ "kind": "RESPOND",'
    assert second["sections"]["parsed_proposal"]["status"] == "unavailable"
    assert value(second, "validation")["failure"]["category"] == "malformed_structured_json"
    assert value(second, "state_before") == value(second, "state_after")
    assert client.get(url).json() == before
    assert trace(0) == first


@pytest.mark.parametrize(("raw", "expected_structural", "stage"), [
    ('{"kind":"START","tool":"money_transfer","slots":{"amount":null}}', "failed", "output_validation"),
    ('{"kind":"START","tool":"money_transfer","slots":{"amount":"30 هزار تومان"}}', "passed", "proposal_validation"),
])
def test_structural_and_semantic_rejections_are_separate(traced, raw, expected_structural, stage):
    _, _, submit, _, trace, _ = traced
    submit("20 هزار تومان بفرست", raw, status=502)
    item = trace()
    assert value(item, "raw_output") == raw
    assert value(item, "parsed_proposal") == json.loads(raw)
    assert value(item, "structural_validation")["result"] == expected_structural
    assert value(item, "validation")["failure"]["stage"] == stage
    assert item["sections"]["validated_proposal"]["status"] == "unavailable"
    assert value(item, "state_after") == value(item, "state_before")


def test_partial_acceptance_and_reconciliation_keep_original_content(traced):
    _, _, submit, _, trace, _ = traced
    raw = '{"kind":"START","tool":"money_transfer","slots":{"amount":"50 تومن","recipient":"علی","transfer_method":"کارت به کارت"}}'
    submit("50 تومن بزن به کارت علی", raw)
    recovered = trace()
    assert recovered["status"] == "recovered"
    assert value(recovered, "raw_output") == raw
    assert "transfer_method" in value(recovered, "parsed_proposal")["slots"]
    assert "transfer_method" not in value(recovered, "validated_proposal")["slots"]
    assert value(recovered, "validation")["semantic"]["rejected_slots"] == {
        "transfer_method": "ungrounded_transfer_method",
    }
    follow_up = ' { "kind": "CORRECT", "tool": "money_transfer", "slots": {"amount": "۵۰ میلیون تومان"} } '
    submit("۵۰ میلیون تومان", follow_up)
    reconciled = trace()
    assert reconciled["status"] == "recovered"
    assert value(reconciled, "raw_output") == follow_up
    assert value(reconciled, "parsed_proposal")["kind"] == "CORRECT"
    assert value(reconciled, "validated_proposal")["kind"] == "CONTINUE"
    assert value(reconciled, "validation")["semantic"]["reconciliation_applied"] is True
    assert value(reconciled, "state_after")["tasks"][0]["slots"]["amount"]["amount_rial"] == 500000000


def test_unacknowledged_and_private_outputs_are_withheld(traced):
    _, _, submit, _, trace, _ = traced
    submit("سلام", {"kind": "RESPOND", "response": "greeting"}, acknowledge=False)
    item = trace()
    assert item["preview"] is None
    assert item["sections"]["actual_input"]["reason"] == "synthetic_capture_not_available"
    assert item["sections"]["raw_output"]["reason"] == "synthetic_capture_not_available"
    raw = '{"kind":"START","tool":"balance","slots":{"source_reference":"987654321012"}}'
    submit("موجودی حساب اصلیم", raw, status=502)
    item = trace()
    assert item["sections"]["raw_output"]["reason"] == "privacy_screen"
    assert item["sections"]["parsed_proposal"]["reason"] == "privacy_screen"
    assert "987654321012" not in json.dumps(item)


def test_retention_session_scope_and_reset(traced):
    client, url, submit, list_attempts, trace, sent = traced
    submit("سلام", {"kind": "RESPOND", "response": "greeting"}, acknowledge=False)
    removed = trace()["request_id"]
    for _ in range(TRACE_LIMIT):
        submit("سلام", {"kind": "RESPOND", "response": "greeting"}, acknowledge=False)
    assert [item["number"] for item in list_attempts()] == list(range(2, TRACE_LIMIT + 2))
    assert client.get(f"{url}/traces/{removed}").status_code == 404
    retained = trace()["request_id"]
    other = client.post("/api/sessions").json()["session_id"]
    assert client.get(f"/api/sessions/{other}/traces/{retained}").status_code == 404
    assert client.post(f"{url}/reset").status_code == 200
    assert list_attempts() == []
    assert client.get(f"{url}/traces/{retained}").status_code == 404
    assert len(sent) == TRACE_LIMIT + 1


@pytest.mark.parametrize(("raw", "category"), [
    ('{ "kind": "RESPOND",', "malformed_structured_json"),
    ('{"kind":"START","tool":"money_transfer","slots":{"amount":"30 هزار تومان"}}', "ungrounded_slot"),
])
def test_latest_io_pairs_failed_input_and_output_without_inference(traced, raw, category):
    client, url, submit, _, _, sent = traced
    first = submit("سلام", {"kind": "RESPOND", "response": "greeting"})
    first_id = first["planner_input"]["user_request"]["request_id"]
    failed = submit("20 هزار تومان بفرست", raw, status=502)
    capture = failed["diagnostics"]["actual_ollama_request"]
    response = client.get(f"{url}/llm-io")
    assert response.headers["cache-control"] == "no-store"
    attempt = response.json()
    assert attempt["request_id"] == capture["request_id"] != first_id
    assert attempt["failure"]["category"] == category
    assert attempt["actual_input"]["value"] == capture["body"]
    assert json.loads(attempt["actual_input"]["value"]) == sent[-1]
    assert attempt["raw_output"]["value"] == raw
    assert len(sent) == 2


def test_latest_io_preserves_complete_strings_above_historical_limit(traced):
    client, url, submit, _, trace, sent = traced
    raw = " " * SECTION_BYTES + '{ "response": "greeting", "kind": "RESPOND" }\n'
    message = "سلام" + " " * SECTION_BYTES
    accepted = submit(message, raw)
    latest = client.get(f"{url}/llm-io").json()
    assert latest["request_id"] == accepted["planner_input"]["user_request"]["request_id"]
    assert latest["raw_output"]["value"] == raw
    assert json.loads(latest["actual_input"]["value"])["messages"][-1]["content"] == message
    assert trace()["sections"]["raw_output"]["reason"] == "size_limit"
    assert len(sent) == 1


def test_latest_io_keeps_unacknowledged_raw_output_and_explains_provider_failures(traced):
    client, url, submit, _, trace, sent = traced
    raw = ' \n{ "response" : "greeting", "kind":"RESPOND" }\n'
    submit("سلام", raw, acknowledge=False)
    latest = client.get(f"{url}/llm-io").json()
    assert json.loads(latest["actual_input"]["value"]) == sent[0]
    assert latest["raw_output"]["value"] == raw
    assert trace()["sections"]["raw_output"]["reason"] == "synthetic_capture_not_available"
    rejected_raw = '{"kind":"START","tool":"balance","slots":{"source_reference":"987654321012"}}'
    submit("موجودی حساب اصلیم", rejected_raw, status=502)
    latest = client.get(f"{url}/llm-io").json()
    assert latest["raw_output"]["value"] == rejected_raw
    assert trace()["sections"]["raw_output"]["reason"] == "privacy_screen"
    submit("سلام", httpx.Response(503, json={"error": "upstream unavailable"}), status=502)
    latest = client.get(f"{url}/llm-io").json()
    assert latest["actual_input"]["status"] == "available"
    assert latest["raw_output"]["status"] == "unavailable"
    assert latest["failure"]["stage"] == "completion_request"
    assert latest["failure"]["http_status"] == 503
    assert len(sent) == 3


def test_local_io_needs_no_synthetic_mode_or_content_screen(ollama_json_app):
    raw = '  malformed: {"unknown": "\\u06cc"}\r\n'
    app = ollama_json_app(lambda _: raw, profile="p2.5.1")
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        url = "/api/sessions/" + client.post("/api/sessions").json()["session_id"]
        assert client.post(f"{url}/messages", json={"message": "رمز چیست"}).status_code == 502
        latest = client.get(f"{url}/llm-io").json()
        assert json.loads(latest["actual_input"]["value"])["messages"][-1]["content"] == "رمز چیست"
        assert latest["raw_output"]["value"] == raw
        assert latest["failure"]["category"] == "malformed_structured_json"


@pytest.mark.parametrize(("peer", "headers", "development"), [
    ("192.0.2.1", {}, True),
    ("127.0.0.1", {"Host": "playground.example"}, True),
    ("127.0.0.1", {"X-Forwarded-For": "192.0.2.1"}, True),
    ("127.0.0.1", {}, False),
])
def test_exact_capture_denied_outside_direct_loopback_development(ollama_json_app, peer, headers, development):
    app = ollama_json_app(lambda _: {"kind": "RESPOND", "response": "greeting"}, local_development=development)
    with TestClient(app, base_url="http://127.0.0.1", client=(peer, 50000)) as client:
        url = "/api/sessions/" + client.post("/api/sessions").json()["session_id"]
        assert client.post(f"{url}/messages", json={"message": "سلام"}, headers=headers).status_code == 200
        assert client.get(f"{url}/llm-io", headers=headers).status_code == 403
        if headers:
            latest = client.get(f"{url}/llm-io").json()
            assert latest["actual_input"]["status"] == latest["raw_output"]["status"] == "unavailable"


def test_openrouter_has_no_exact_local_io(provider_app):
    with TestClient(provider_app(), base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as client:
        url = "/api/sessions/" + client.post("/api/sessions").json()["session_id"]
        assert client.get(f"{url}/llm-io").status_code == 403
