from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter

from app.compact_planner import matches_offered_scale
from app.contracts import Task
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


@pytest.mark.parametrize(("message", "amount", "recipient", "next_slot"), [
    ("50 تومن به کارت علی بزن", "50 تومن", "علی", "amount.scale"),
    ("50 تومن بزن به کارت علی", "50 تومن", "علی", "amount.scale"),
    ("25 تومن بفرست برای مریم", "25 تومن", "مریم", "amount.scale"),
    ("25 تومن برای مریم بفرست", "25 تومن", "مریم", "amount.scale"),
    ("۳۵ هزار تومان منتقل کن به حساب رضا", "۳۵ هزار تومان", "رضا", "transfer_method"),
    ("۷ هزار تومان بفرست واسه سارا احمدی", "۷ هزار تومان", "سارا احمدی", "transfer_method"),
])
def test_fresh_start_method_recovery_accepts_both_word_orders(dialogue, message, amount, recipient, next_slot):
    send, _, _ = dialogue
    response = send(message, proposal("START", amount=amount, recipient=recipient, transfer_method="کارت به کارت"))
    validation = report(response)
    assert validation["outcome"] == "partial_acceptance" and validation["state_changed"]
    assert set(validation["accepted_slots"]) == {"amount", "recipient"}
    assert validation["rejected_slots"] == {"transfer_method": "ungrounded_transfer_method"}
    assert validation["confirmation_or_execution_prevented"]
    task = response["inference"]["committed_task"]
    assert task["slots"]["amount"]["raw_text"] == amount
    assert task["slots"]["recipient"] == recipient and task["slots"]["transfer_method"] is None
    assert task["status"] == "COLLECTING_SLOTS"
    assert response["inference"]["output"]["decision"] == {"type": "ASK_CLARIFICATION", "slot": next_slot}
    assert not calls(response)


@pytest.mark.parametrize(("message", "amount", "recipient", "method", "category"), [
    ("نه 50 تومن بزن به کارت علی", "50 تومن", "علی", "کارت به کارت", "ungrounded_transfer_method"),
    ("اگر شد 50 تومن بفرست برای علی", "50 تومن", "علی", "پایا", "ungrounded_transfer_method"),
    ("50 تومن «بزن به کارت علی»", "50 تومن", "علی", "پایا", "ungrounded_transfer_method"),
    ("درباره 50 تومن بفرست برای علی توضیح بده", "50 تومن", "علی", "پایا", "ungrounded_transfer_method"),
    ("50 تومن پیشبزن به کارت علی", "50 تومن", "علی", "پایا", "ungrounded_transfer_method"),
    ("50 تومن به کارت علی پیشبزن", "50 تومن", "علی", "پایا", "ungrounded_transfer_method"),
    ("50 تومن بزن برایعلی", "50 تومن", "علی", "پایا", "ungrounded_transfer_method"),
    ("50 تومن بزن برای علی فردا", "50 تومن", "علی", "پایا", "ungrounded_transfer_method"),
    ("50 تومن با پایا یا ساتنا بزن به علی", "50 تومن", "علی", "پایا", "conflicting_transfer_method"),
    ("50 تومن بزن به داخلی", "50 تومن", "داخلی", "انتقال داخلی", "ungrounded_transfer_method"),
    ("50 تومن بزن به علی", "60 تومن", "علی", "پایا", "ungrounded_slot"),
    ("50 تومن به علی بزن", "50 تومن", "رضا", "پایا", "ungrounded_slot"),
])
def test_fresh_start_method_recovery_keeps_rejection_boundaries(dialogue, message, amount, recipient, method, category):
    send, snapshot, _ = dialogue
    before = snapshot()
    rejected = send(message, proposal("START", amount=amount, recipient=recipient, transfer_method=method), 502)
    assert report(rejected)["outcome"] == "rejection"
    assert report(rejected)["category"] == category
    assert snapshot() == before


def test_fresh_start_recovery_can_be_followed_by_bound_scale_reconciliation(dialogue):
    send, _, _ = dialogue
    started = send("50 تومن بزن به کارت علی", proposal(
        "START", amount="50 تومن", recipient="علی", transfer_method="کارت به کارت",
    ))
    clarified = send("۵۰ میلیون تومان", proposal("CORRECT", amount="۵۰ میلیون تومان"))
    assert report(started)["outcome"] == "partial_acceptance"
    assert report(clarified)["reconciliation_applied"]
    assert clarified["inference"]["output"]["decision"]["slot"] == "transfer_method"
    assert not calls(clarified)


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


@pytest.mark.parametrize(("digit", "reply", "model_amount", "rial", "complete"), [
    (50, "۵۰ میلیون تومان", "۵۰ میلیون تومان", 500000000, True),
    (50, "۵۰ هزار تومان", "۵۰ هزار تومان", 500000, True),
    (72, "٧٢  هزار تومن", "۷۲ هزار تومان", 720000, True),
    (18, "18 میلیون تومن", "۱۸ میلیون تومان", 180000000, False),
])
def test_reconciles_scale_choice_without_execution(dialogue, digit, reply, model_amount, rial, complete):
    send, _, _ = dialogue
    extra = {"recipient": "مریم", "transfer_method": "پایا"} if complete else {}
    suffix = " با پایا برای مریم بفرست" if complete else " منتقل کن"
    before = send(f"{digit} تومن" + suffix, proposal("START", amount=f"{digit} تومن", **extra))
    response = send(reply, proposal("CORRECT", amount=model_amount), acknowledge=True)
    inspection = response["inference"]
    confirmation = inspection["committed_task"]
    assert inspection["diagnostics"]["attempted_decision"]["kind"] == "CORRECT"
    assert inspection["diagnostics"]["raw_semantic_proposal"]["kind"] == "CORRECT"
    assert inspection["semantic_proposal"] == proposal("CONTINUE", amount=model_amount)
    assert report(response)["original_kind"] == "CORRECT"
    assert report(response)["validated_kind"] == "CONTINUE"
    assert report(response)["reconciliation_applied"] and report(response)["execution_prevented"]
    assert report(response)["reconciliation_reason"] == "amount_scale_clarification_reconciliation"
    assert report(response)["accepted_slots"] == ["amount"] and report(response)["state_changed"]
    before_task = before["inference"]["committed_task"]
    assert confirmation["task_id"] == before_task["task_id"]
    assert confirmation["state_version"] > before_task["state_version"]
    assert confirmation["slots"]["amount"]["amount_rial"] == rial
    assert confirmation["slots"]["amount"]["raw_text"] == reply
    for slot in ("recipient", "source", "transfer_method"):
        assert confirmation["slots"][slot] == before_task["slots"][slot]
    assert not calls(response)
    if complete:
        assert confirmation["status"] == "AWAITING_CONFIRMATION"
        assert inspection["output"]["decision"]["type"] == "ASK_CONFIRMATION"
        approved = send("آره اوکیه", proposal("CONFIRM"))
        assert calls(approved)[0]["result"]["amount_rial"] == rial
        assert len(calls(send("آره اوکیه", proposal("CONFIRM")))) == 1
    else:
        assert confirmation["status"] == "COLLECTING_SLOTS"
        assert inspection["output"]["decision"]["slot"] == "recipient"


@pytest.mark.parametrize(("message", "candidate"), [
    ("۵۰ میلیون تومان", proposal("CORRECT", amount="۶۰ میلیون تومان")),
    ("۶۰ میلیون تومان", proposal("CORRECT", amount="۶۰ میلیون تومان")),
    ("۵۰ میلیون ریال", proposal("CORRECT", amount="۵۰ میلیون ریال")),
    ("۵۰ تومان", proposal("CORRECT", amount="۵۰ تومان")),
    ("۵۰ هزار تومان یا ۵۰ میلیون تومان", proposal("CORRECT", amount="۵۰ میلیون تومان")),
    ("نه ۵۰ میلیون تومان", proposal("CORRECT", amount="۵۰ میلیون تومان")),
    ("۵۰ میلیون تومان ولی لغو کن", proposal("CORRECT", amount="۵۰ میلیون تومان")),
    ("۵۰ میلیون تومانش کن", proposal("CORRECT", amount="۵۰ میلیون تومان")),
    ("۵۰ میلیون تومان به علی", proposal("CORRECT", amount="۵۰ میلیون تومان", recipient="علی")),
    ("۵۰ میلیون تومان", proposal("CORRECT", amount=50000000)),
    ("۵۰ میلیون تومان", {**proposal("CORRECT", amount="۵۰ میلیون تومان"), "task_id": "unknown"}),
    ("۵۰ میلیون تومان", proposal("START", amount="۵۰ میلیون تومان")),
])
def test_ineligible_scale_candidate_preserves_state(dialogue, message, candidate):
    send, snapshot, _ = dialogue
    send("50 تومن منتقل کن", proposal("START", amount="50 تومن"))
    before = snapshot()
    rejected = send(message, candidate, 502)
    assert not report(rejected).get("reconciliation_applied")
    assert not report(rejected)["state_changed"]
    assert snapshot() == before


def test_scale_binding_requires_latest_prompt_and_current_revision(dialogue):
    send, snapshot, _ = dialogue
    response = send("50 تومن منتقل کن", proposal("START", amount="50 تومن"))
    task = TypeAdapter(Task).validate_python(response["inference"]["committed_task"])
    reply = response["messages"][-1]["content"]
    selected = "۵۰ میلیون تومان"
    for binding in (None, ("other", task.state_version), (task.task_id, task.state_version + 1)):
        assert not matches_offered_scale(task, binding, reply, selected, selected)
    binding = (task.task_id, task.state_version)
    assert matches_offered_scale(task, binding, reply, selected, selected)
    for change in ({"status": "CANCELLED"}, {"awaiting_clarification_slot": "recipient"}):
        assert not matches_offered_scale(task.model_copy(update=change), binding, reply, selected, selected)
    send("ممنون", {"kind": "RESPOND", "response": "thanks"})
    before = snapshot()
    send(selected, proposal("CORRECT", amount=selected), 502)
    assert snapshot() == before
    continued = send(selected, proposal("CONTINUE", amount=selected))
    assert not report(continued).get("reconciliation_applied")
    corrected = send("نه مبلغش رو 60 هزار تومان کن", proposal("CORRECT", amount="60 هزار تومان"))
    assert corrected["inference"]["semantic_proposal"]["kind"] == "CORRECT"
    assert not report(corrected).get("reconciliation_applied")


def test_ambiguous_task_binding_cannot_reconcile_scale(dialogue):
    send, snapshot, _ = dialogue
    send("قسط وام رو بده", proposal("START", "installment_payment"))
    send("50 تومن منتقل کن", proposal("START", amount="50 تومن"))
    before = snapshot()
    result = send("۵۰ میلیون تومان", {"kind": "CORRECT", "slots": {"amount": "۵۰ میلیون تومان"}})
    assert result["inference"]["output"]["decision"]["type"] == "ASK_TASK_REFERENCE"
    assert not report(result).get("reconciliation_applied")
    assert result["planner_input"]["state"] == before["planner_input"]["state"]
