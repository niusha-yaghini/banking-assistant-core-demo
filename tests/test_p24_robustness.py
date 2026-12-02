import json

import pytest
from fastapi.testclient import TestClient

from app.ollama_prompts import P2_3, P2_4
from app.tools_catalog import TOOLS_CATALOG


def transfer(kind, **slots):
    proposal = {"kind": kind, "tool": "money_transfer"}
    if slots:
        proposal["slots"] = slots
    return proposal


@pytest.fixture
def dialogue(ollama_json_app):
    proposals = []
    requests = []

    def infer(body):
        requests.append(body)
        return proposals.pop(0)

    with TestClient(ollama_json_app(infer, profile="p2.4")) as client:
        session = client.post("/api/sessions").json()
        url = f"/api/sessions/{session['session_id']}"

        def send(message, proposal, status=200):
            proposals.append(proposal)
            response = client.post(url + "/messages", json={"message": message})
            assert response.status_code == status
            return response.json()

        yield send, lambda: client.get(url).json(), requests


def begin(send):
    return send("20 تومن منتقل کن", transfer("START", amount="20 تومن"))


def pending(send):
    return send("20 هزار تومن با پایا به علی بفرست", transfer(
        "START", amount="۲۰ هزار تومان", recipient="علی", transfer_method="PAYA",
    ))


def calls(response):
    return [call for turn in response["full_tools_history"] for call in turn["tool_calls"]]


@pytest.mark.parametrize(("source", "model_value", "category"), [
    ("20 هزار تومن", "20 هزار تومن", "exact"),
    ("٢٠ هزار تومن", "۲۰ هزار تومن", "digit_equivalent"),
    ("20 هزار تومن", "20 هزار تومان", "currency_alias_equivalent"),
    ("20\t هزار  تومن", "20 هزار تومن", "whitespace_equivalent"),
    ("20  هزار تومن", "۲۰ هزار تومان", "combined_equivalent"),
])
def test_amount_recovers_original_span(dialogue, source, model_value, category):
    send, _, _ = dialogue
    begin(send)
    message = f"مبلغ {source} باشه"
    response = send(message, transfer("CONTINUE", amount=model_value))
    inference = response["inference"]
    assert inference["diagnostics"]["amount_evidence_match"] == category
    assert inference["semantic_proposal"]["slots"]["amount"] == model_value
    evidence, = inference["output"]["entities"]
    assert (evidence["start"], evidence["end"]) == (len("مبلغ "), len("مبلغ ") + len(source))
    assert evidence["text"] == message[evidence["start"]:evidence["end"]] == source
    amount = inference["committed_task"]["slots"]["amount"]
    assert amount["raw_text"] == source and amount["amount_rial"] == 200000
    committed = inference["committed_task"]["amount_evidence"][-1]
    assert (committed["text"], committed["start"], committed["end"]) == (source, evidence["start"], evidence["end"])


@pytest.mark.parametrize(("message", "model_value", "category"), [
    ("۲۰ هزار تومان", "۳۰ هزار تومان", "no_match"),
    ("۲۰ هزار تومان", "۲۰ میلیون تومان", "no_match"),
    ("۲۰ هزار تومان", "۲۰ هزار ریال", "no_match"),
    ("۲۰ هزار تومان", "۲۰ هزار", "no_match"),
    ("به علی", "۲۰ هزار تومان", "no_match"),
    ("20 هزار تومن یا ٢٠ هزار تومان", "۲۰ هزار تومان", "ambiguous"),
    ("۲۰ هزار تومان یا ۲۰ هزار تومان", "۲۰ هزار تومان", "ambiguous"),
])
def test_invalid_amount_evidence_preserves_committed_state(dialogue, message, model_value, category):
    send, snapshot, _ = dialogue
    begin(send)
    before = snapshot()
    rejected = send(message, transfer("CONTINUE", amount=model_value), status=502)
    assert rejected["diagnostics"]["amount_evidence_match"] == category
    assert rejected["diagnostics"]["validation_failure"]["field_path"] == ["slots", "amount"]
    assert "amount" not in rejected["diagnostics"]["attempted_decision"]["slot_values"]
    assert snapshot() == before


@pytest.mark.parametrize("approval", [
    "بله", "آره", "اره", "آره اوکیه", "اره اوکیه",
    "باشه انجام بده", "تایید میکنم", "انتقال را تایید میکنم",
])
def test_colloquial_approval_executes_once(dialogue, approval):
    send, _, _ = dialogue
    pending(send)
    confirmed = send(approval, transfer("CONFIRM"))
    call, = calls(confirmed)
    assert call["result"]["amount_rial"] == 200000
    assert len(calls(send(approval, transfer("CONFIRM")))) == 1


@pytest.mark.parametrize("message", [
    "نه", "فکر کنم درسته", "ممنون", "فعلا انجام نده",
    "اوکی ولی مبلغش رو عوض کن", "آره ولی انجام نده", "آره؟",
])
def test_unsafe_confirmation_proposal_clarifies_without_execution(dialogue, message):
    send, _, _ = dialogue
    before = pending(send)
    result = send(message, transfer("CONFIRM"))
    assert result["inference"]["output"]["decision"]["type"] == "ASK_EXPLICIT_CONFIRMATION"
    assert result["planner_input"]["state"] == before["planner_input"]["state"]
    assert not calls(result)


def test_context_guards_unrelated_reply_and_multiple_tasks(dialogue):
    send, _, _ = dialogue
    assert not calls(send("آره", transfer("CONFIRM")))
    pending(send)
    send("ممنون", {"kind": "RESPOND", "response": "thanks"})
    assert not calls(send("آره", transfer("CONFIRM")))
    send("قسط وام مسکنم رو بده", {
        "kind": "START", "tool": "installment_payment", "slots": {"loan_reference": "وام مسکنم"},
    })
    assert not calls(send("بله", transfer("CONFIRM")))
    assert len(calls(send("انتقال را تایید میکنم", transfer("CONFIRM")))) == 1


def test_correction_requires_approval_of_new_revision(dialogue):
    send, _, _ = dialogue
    before = pending(send)
    paused = send("اوکی ولی مبلغش رو عوض کن", transfer("CORRECT"))
    assert paused["inference"]["committed_task"]["status"] == "READY"
    assert not calls(send("آره", transfer("CONFIRM")))
    corrected = send("نه 50 هزار تومان بفرست", transfer("CORRECT", amount="50 هزار تومان"))
    assert corrected["inference"]["committed_task"]["state_version"] > before["inference"]["committed_task"]["state_version"]
    call, = calls(send("آره", transfer("CONFIRM")))
    assert call["result"]["amount_rial"] == 500000


def test_p24_canonical_and_projected_catalog_match_state(dialogue):
    send, snapshot, requests = dialogue
    response = pending(send)
    inference = response["inference"]
    tools = response["planner_input"]["tools_catalog"]
    assert tools == snapshot()["planner_input"]["tools_catalog"] == inference["pre_inference"]["tools_catalog"]
    projected = json.loads(requests[-1]["messages"][1]["content"].removeprefix("Context data (JSON): "))
    slots = ["amount", "recipient", "transfer_method", "source"]
    assert list(tools[-1]["parameters"]["properties"]) == projected["tools_catalog"][-1]["slots"] == slots
    assert set(inference["committed_task"]["slots"]) == set(slots)
    assert set(TOOLS_CATALOG[-1].parameters["properties"]) >= {"recipient_name", "destination_reference"}
    assert requests[-1]["messages"][0]["content"] == P2_4
    assert len(P2_4) < len(P2_3) and requests[-1]["format"] == "json"
