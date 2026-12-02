import json

import pytest
from fastapi.testclient import TestClient

from app.ollama_prompts import P2_3
from app.structured_proposal import validate_semantic_proposal


def transfer(kind, **slots):
    return {"kind": kind, "tool": "money_transfer", **({"slots": slots} if slots else {})}


@pytest.fixture
def dialogue(ollama_json_app):
    proposals = []
    requests = []

    def infer(body):
        requests.append(body)
        return proposals.pop(0)

    with TestClient(ollama_json_app(infer)) as client:
        url = "/api/sessions/" + client.post("/api/sessions").json()["session_id"]

        def send(message, proposal, status=200):
            proposals.append(proposal)
            result = client.post(url + "/messages", json={"message": message})
            assert result.status_code == status
            return result.json()

        yield send, lambda: client.get(url).json(), requests


@pytest.mark.parametrize("recipient", ["به علی", "به حساب علی", "به کارت علی"])
@pytest.mark.parametrize(("method", "label"), [
    ("CARD_TO_CARD", "کارت به کارت"), ("PAYA", "پایا"),
    ("SATNA", "ساتنا"), ("INTERNAL_TRANSFER", "انتقال داخلی"),
])
def test_recipient_requires_an_explicit_method(dialogue, recipient, method, label):
    send, snapshot, requests = dialogue
    send("20 هزار تومان بفرست", transfer("START", amount="۲۰ هزار تومان"))
    pending = send(recipient, transfer("CONTINUE", recipient="علی"))
    assert pending["inference"]["committed_task"]["slots"]["transfer_method"] is None
    reply = pending["assistant_reply"]
    assert reply["input_type"] == "choice_or_text"
    assert {option["value"] for option in reply["options"]} == {
        "CARD_TO_CARD", "PAYA", "SATNA", "INTERNAL_TRANSFER",
    }
    assert snapshot()["assistant_reply"] == reply
    pending = send(label, transfer("CONTINUE", transfer_method=method))
    assert pending["inference"]["committed_task"]["status"] == "AWAITING_CONFIRMATION"
    assert pending["full_tools_history"][-1]["tool_calls"] == []
    assert label in pending["assistant_reply"]["text"]
    assert requests[-1]["format"] == "json"
    assert requests[-1]["messages"][0]["content"] == P2_3
    projected = json.loads(requests[-1]["messages"][1]["content"].removeprefix("Context data (JSON): "))
    assert projected["tools_catalog"][-1]["slots"] == ["amount", "recipient", "transfer_method", "source"]
    assert "transfer_method_evidence" not in P2_3 and "destination_reference" not in P2_3
    assert "recipient_name" in pending["planner_input"]["tools_catalog"][-1]["parameters"]["properties"]


@pytest.mark.parametrize(("message", "method"), [
    ("به کارت علی", "CARD_TO_CARD"), ("پایا و ساتنا", "PAYA"),
    ("پایا", "SATNA"), ("پایا", "recipient"), ("حواله", "UNSUPPORTED"),
])
def test_invalid_method_preserves_committed_state(dialogue, message, method):
    send, snapshot, _ = dialogue
    send("20 هزار تومان به علی بفرست", transfer("START", amount="20 هزار تومان", recipient="علی"))
    before = snapshot()
    send(message, transfer("CONTINUE", transfer_method=method), status=502)
    assert snapshot() == before


def test_correction_confirmation_and_execution_use_selected_method(dialogue):
    send, _, _ = dialogue
    started = send("۵۰ هزار تومان به سارا کارت به کارت کن از حساب اصلیم", transfer(
        "START", amount="۵۰ هزار تومان", recipient="سارا", transfer_method="CARD_TO_CARD", source="حساب اصلیم",
    ))
    assert started["inference"]["committed_task"]["status"] == "AWAITING_CONFIRMATION"
    assert "حساب اصلیم" in started["assistant_reply"]["text"]
    corrected = send("نه با ساتنا بفرست", transfer("CORRECT", transfer_method="SATNA"))
    assert "ساتنا" in corrected["assistant_reply"]["text"]
    assert not corrected["full_tools_history"][-1]["tool_calls"]
    assert corrected["inference"]["committed_task"]["state_version"] > started["inference"]["committed_task"]["state_version"]
    confirmed = send("انتقال را تایید میکنم", transfer("CONFIRM"))
    call, = confirmed["full_tools_history"][-1]["tool_calls"]
    assert call["arguments"]["transfer_method"] == call["result"]["transfer_method"] == "SATNA"
    assert call["result"]["execution_mode"] == "SIMULATED"
    assert confirmed["inference"]["committed_task"]["status"] == "COMPLETED"
    repeated = send("انتقال را تایید میکنم", transfer("CONFIRM"))
    assert sum(len(item["tool_calls"]) for item in repeated["full_tools_history"]) == 1


def test_other_choices_and_read_only_balance(dialogue):
    send, _, _ = dialogue
    ambiguous = send("20 تومن منتقل کن", transfer("START", amount="20 تومن"))
    assert [item["label"] for item in ambiguous["assistant_reply"]["options"]] == [
        "۲۰ هزار تومان", "۲۰ میلیون تومان",
    ]
    send("لغوش کن", transfer("CANCEL"))
    assert not send("انجام بده", transfer("CONFIRM"))["full_tools_history"][-1]["tool_calls"]
    balance = send("موجودی کارت اصلیم", {
        "kind": "START", "tool": "balance", "slots": {"source_type": "card", "source_reference": "کارت اصلیم"},
    })
    assert balance["inference"]["committed_task"]["status"] == "SELECTED"
    assert balance["assistant_reply"] is None
    installment = send("قسط وام مسکنم رو بده", {
        "kind": "START", "tool": "installment_payment", "slots": {"loan_reference": "وام مسکنم"},
    })
    assert installment["inference"]["committed_task"]["status"] == "AWAITING_CONFIRMATION"
    assert installment["assistant_reply"]["options"][0]["label"] == "قسط را تایید میکنم"


def test_legacy_transfer_proposal_keeps_its_own_contract():
    legacy = transfer("START", transfer_method="recipient", recipient_name="علی", transfer_method_evidence="علی")
    assert validate_semantic_proposal(legacy) == legacy
