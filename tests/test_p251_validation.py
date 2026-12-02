from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from app.ollama_prompts import P2_5_1


def proposal(kind, tool="money_transfer", **slots):
    return {"kind": kind, "tool": tool, **({"slots": slots} if slots else {})}


@pytest.fixture
def dialogue(ollama_json_app):
    proposals, requests = [], []

    def infer(body):
        requests.append(body)
        return proposals.pop(0)

    with TestClient(ollama_json_app(
        infer, profile="p2.5.1", model="qwen2.5:14b-instruct", temperature=0.7, top_p=0.8,
        top_k=20, min_p=0, seed=42, num_gpu=0, num_thread=8, max_tokens=256,
        timeout=180, synthetic_development_mode=True,
    )) as client:
        url = "/api/sessions/" + client.post("/api/sessions").json()["session_id"]

        def send(message, output, status=200, *, acknowledge=False):
            proposals.append(output)
            count = len(requests)
            result = client.post(url + "/messages", json={"message": message, "acknowledge_synthetic": acknowledge})
            assert result.status_code == status
            assert len(requests) == count + 1
            return result.json()

        yield send, lambda: client.get(url).json(), requests


def report(response):
    return response.get("inference", response)["diagnostics"]["semantic_validation"]


def start(send, *, recipient=False):
    if recipient:
        return send("20 هزار تومان به علی بفرست", proposal("START", amount="20 هزار تومان", recipient="علی"))
    return send("20 هزار تومان منتقل کن", proposal("START", amount="20 هزار تومان"))


def calls(response):
    return [call for turn in response["full_tools_history"] for call in turn["tool_calls"]]


def test_exact_prompt_and_model_request(dialogue):
    send, _, requests = dialogue
    response = send("20 تومن انتقال بده", proposal("START", amount="20 تومن"))
    assert len(P2_5_1) == 4465
    assert sha256(P2_5_1.encode("utf-8")).hexdigest() == "bbf7264911877b621964d570eedea98bd47a78aefd66267e52751fe9454e469c"
    body, = requests
    assert body["model"] == "qwen2.5:14b-instruct" and body["format"] == "json"
    assert "think" not in body and "tools" not in body
    assert body["messages"][0] == {"role": "system", "content": P2_5_1}
    assert [item["role"] for item in body["messages"]] == ["system", "user", "user"]
    assert body["messages"][1]["content"].startswith("Context data (JSON): ")
    assert body["messages"][-1]["content"] == "20 تومن انتقال بده"
    assert body["options"] == dict(temperature=0.7, top_p=0.8, top_k=20, min_p=0, seed=42,
                                   num_gpu=0, num_thread=8, num_ctx=4096, num_predict=256)
    assert len(response["planner_input"]) == 6
    assert response["inference"]["diagnostics"]["ollama_prompt_profile"] == "p2.5.1"
    assert response["inference"]["diagnostics"]["ollama_timeout_seconds"]["read"] == 180


@pytest.mark.parametrize(("label", "method"), [
    ("کارت به کارت", "CARD_TO_CARD"), ("پایا", "PAYA"),
    ("ساتنا", "SATNA"), ("انتقال داخلی", "INTERNAL_TRANSFER"),
])
def test_explicit_raw_method_normalizes(dialogue, label, method):
    send, _, _ = dialogue
    start(send, recipient=True)
    pending = send(label, proposal("CONTINUE", transfer_method=label))
    inspection = pending["inference"]
    assert inspection["semantic_proposal"]["slots"]["transfer_method"] == label
    assert inspection["committed_task"]["slots"]["transfer_method"] == method
    assert inspection["output"]["entities"][0]["text"] == label
    assert inspection["committed_task"]["status"] == "AWAITING_CONFIRMATION"
    assert not calls(pending)


@pytest.mark.parametrize("message", ["به کارت علی", "به حساب علی", "به علی"])
def test_partial_recipient_and_privacy(dialogue, message):
    send, _, _ = dialogue
    start(send)
    response = send(message, proposal("CONTINUE", recipient="علی", transfer_method="کارت به کارت"), acknowledge=True)
    validation = report(response)
    assert validation == {
        "outcome": "partial_acceptance", "category": None, "accepted_slots": ["recipient"],
        "rejected_slots": {"transfer_method": "ungrounded_transfer_method"}, "state_changed": True,
        "confirmation_or_execution_prevented": True,
    }
    inspection = response["inference"]
    assert inspection["diagnostics"]["raw_semantic_proposal"]["slots"]["transfer_method"] == "کارت به کارت"
    assert inspection["semantic_proposal"]["slots"] == {"recipient": "علی"}
    slots = inspection["committed_task"]["slots"]
    assert slots["recipient"] == "علی" and slots["transfer_method"] is None and slots["amount"]["amount_rial"] == 200000
    assert response["assistant_reply"]["options"][0]["label"] == "کارت به کارت"
    assert not calls(response)


def test_ambiguous_amount_recovers_and_method_only_preserves_state(dialogue):
    send, _, _ = dialogue
    response = send("20 تومن انتقال بده", proposal("START", amount="20 تومن", transfer_method="انتقال داخلی"))
    assert report(response)["outcome"] == "partial_acceptance"
    assert "raw_semantic_proposal" not in response["inference"]["diagnostics"]
    assert response["inference"]["output"]["decision"]["slot"] == "amount.scale"
    send("20 هزار تومن", proposal("CONTINUE", amount="۲۰ هزار تومان"))
    prior = send("به علی", proposal("CONTINUE", recipient="علی"))
    clarified = send("منتقل کن", proposal("CONTINUE", transfer_method="منتقل کن"))
    assert report(clarified)["outcome"] == "clarification_without_update"
    assert not report(clarified)["state_changed"] and clarified["assistant_reply"]["options"]
    assert clarified["planner_input"]["state"] == prior["planner_input"]["state"]


@pytest.mark.parametrize(("message", "output"), [
    ("با پایا نفرست", proposal("CONTINUE", transfer_method="پایا")),
    ("اگه با پایا بفرستی", proposal("CONTINUE", transfer_method="پایا")),
    ("«پایا»", proposal("CONTINUE", transfer_method="پایا")),
    ("با پایا عکس بفرست", proposal("CONTINUE", transfer_method="پایا")),
    ("پایا یا ساتنا", proposal("CONTINUE", transfer_method="پایا")),
    ("به کارت علی", proposal("CONTINUE", recipient="رضا", transfer_method="کارت به کارت")),
    ("به کارت علی", proposal("CONTINUE", recipient="رضا", amount="30 هزار تومان", transfer_method="کارت به کارت")),
    ("به کارت علی", proposal("CONTINUE", recipient="علی", extra="کارت به کارت")),
    ("به کارت علی", proposal("CONTINUE", recipient="علی", transfer_method=7)),
    ("به علی بفرست", proposal("START", recipient="علی", transfer_method="پایا")),
    ("با پایا به علی بفرست", proposal("CONTINUE", recipient="علی با پایا", transfer_method="پایا")),
    ("به علی", proposal("CORRECT", recipient="علی", transfer_method="پایا")),
    ("تایید میکنم", proposal("CONFIRM", transfer_method="پایا")),
    ("لغو کن", proposal("CANCEL", transfer_method="پایا")),
    ("به علی", {**proposal("CONTINUE", recipient="علی", transfer_method="پایا"), "task_id": "absent"}),
])
def test_nonrecoverable_proposals_reject_atomically(dialogue, message, output):
    send, snapshot, _ = dialogue
    start(send)
    before = snapshot()
    rejected = send(message, output, 502)
    assert report(rejected)["outcome"] == "rejection"
    assert not report(rejected)["state_changed"]
    assert snapshot() == before


def test_no_recovery_over_resolved_recipient_or_pending_revision(dialogue):
    send, snapshot, _ = dialogue
    start(send, recipient=True)
    before = snapshot()
    send("به کارت رضا", proposal("CONTINUE", recipient="رضا", transfer_method="کارت به کارت"), 502)
    assert snapshot() == before
    send("پایا", proposal("CONTINUE", transfer_method="پایا"))
    pending = snapshot()
    send("به کارت علی", proposal("CONTINUE", recipient="علی", transfer_method="کارت به کارت"), 502)
    assert snapshot() == pending
    updated = send("نه با ساتنا بفرست", proposal("CORRECT", transfer_method="ساتنا"))
    assert updated["inference"]["committed_task"]["state_version"] > pending["inference"]["committed_task"]["state_version"]
    refused = send("آره ولی انجام نده", proposal("CONFIRM"))
    assert not calls(refused)
    confirmed = send("انتقال را تایید میکنم", proposal("CONFIRM"))
    call, = calls(confirmed)
    assert call["result"]["transfer_method"] == "SATNA"
    repeated = send("انتقال را تایید میکنم", proposal("CONFIRM"))
    assert len(calls(repeated)) == 1
    no_task = send("به کارت علی", proposal("CONTINUE", recipient="علی", transfer_method="کارت به کارت"))
    assert report(no_task)["outcome"] == "clarification_without_update"
    assert no_task["planner_input"]["state"] == repeated["planner_input"]["state"]


def test_colloquial_approval_cancellation_and_other_tools(dialogue):
    send, _, _ = dialogue
    start(send, recipient=True)
    send("پایا", proposal("CONTINUE", transfer_method="پایا"))
    assert len(calls(send("آره اوکیه", proposal("CONFIRM")))) == 1
    start(send, recipient=True)
    send("پایا", proposal("CONTINUE", transfer_method="پایا"))
    cancelled = send("ولش کن", proposal("CANCEL"))
    assert cancelled["inference"]["committed_task"]["status"] == "CANCELLED"
    assert len(calls(send("آره", proposal("CONFIRM")))) == 1
    balance = send("موجودی کارت اصلیم", proposal("START", "balance", source_type="card", source_reference="کارت اصلیم"))
    assert balance["inference"]["committed_task"]["status"] == "SELECTED"
    installment = send("قسط وام مسکنم رو بده", proposal("START", "installment_payment", loan_reference="وام مسکنم"))
    assert installment["inference"]["committed_task"]["status"] == "AWAITING_CONFIRMATION"


def test_ambiguous_task_reference_blocks_all_slots(dialogue):
    send, snapshot, _ = dialogue
    start(send)
    send("قسط وام رو بده", proposal("START", "installment_payment"))
    before = snapshot()
    result = send("به کارت علی", {
        "kind": "CONTINUE", "slots": {"recipient": "نام ساختگیِ پیشنهاد", "transfer_method": "کارت به کارت"},
    })
    assert result["inference"]["output"]["decision"]["type"] == "ASK_TASK_REFERENCE"
    assert report(result)["outcome"] == "clarification_without_update"
    assert "نام ساختگیِ پیشنهاد" not in str(result)
    assert result["planner_input"]["state"] == before["planner_input"]["state"]
