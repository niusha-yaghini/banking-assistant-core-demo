import pytest
from fastapi.testclient import TestClient

from app.amount_policy import interpret_amount
from app.contracts import MoneyTransferSlots
from app.task_policy import clarification_reply
from conftest import semantic_wire, completion, envelope


AMBIGUOUS = {
    "raw_text": "20 تومن", "number_text": "20", "digit": 20,
    "unit_text": "تومن", "unit": "toman", "scale": None, "normalized_amount": None,
    "amount_rial": None, "status": "AMBIGUOUS_SCALE",
}


@pytest.mark.parametrize(("number", "expected"), [("20", "۲۰"), ("٣٥", "۳۵"), ("7", "۷")])
def test_short_scale_question_uses_dynamic_persian_digits(number, expected):
    slots = MoneyTransferSlots(amount=interpret_amount(f"{number} تومن"), transfer_method=None,
                              source_reference=None, recipient_name=None, destination_reference=None)
    assert clarification_reply("amount.scale", slots) == f"{expected} هزار تومان یا {expected} میلیون تومان؟"


@pytest.mark.parametrize(("method", "expected"), [
    (None, "به چه کسی؟"), ("account", "به حساب چه کسی؟"), ("card", "به کارت چه کسی؟"),
])
def test_destination_question_matches_method(method, expected):
    slots = MoneyTransferSlots(amount=None, transfer_method=method, source_reference=None,
                              recipient_name=None, destination_reference=None)
    assert clarification_reply("destination_reference", slots) == expected


def evidence(slot, text, *, start=0):
    return {
        "slot": slot, "source": "CURRENT_MESSAGE", "text": text,
        "start": start, "end": start + len(text),
    }


def transfer(amount, slot, *, entities, task_id=None, version=0):
    return envelope(
        version, operation="UPDATE_TASK" if task_id else "CREATE_TASK", tool="money_transfer",
        slots={"amount": amount, "transfer_method": None, "source_reference": None,
               "recipient_name": None, "destination_reference": None},
        decision={"type": "ASK_CLARIFICATION", "slot": slot}, entities=entities,
        **({"task_id": task_id} if task_id else {}),
    )


@pytest.mark.parametrize(("text", "status", "digit", "unit", "scale", "rial"), [
    ("20 تومن", "AMBIGUOUS_SCALE", 20, "toman", None, None),
    ("20 هزار تومان", "RESOLVED", 20, "toman", 1000, 200000),
    ("۲۰ میلیون تومن", "RESOLVED", 20, "toman", 1000000, 200000000),
    ("۲۰ تومان", "RESOLVED", 20, "toman", 1, 200),
    ("۲۰", "MISSING_UNIT", 20, None, None, None),
    ("تومن", "MISSING_NUMBER", None, "toman", None, None),
    ("پنجاه هزار تومان", "MENTIONED", None, "toman", None, None),
    ("−۲۰ تومان", "INVALID", -20, "toman", None, None),
    ("۰ تومان", "INVALID", 0, "toman", None, None),
])
def test_literal_amount_policy(text, status, digit, unit, scale, rial):
    amount = interpret_amount(text)
    assert amount.raw_text == text
    assert (amount.status, amount.digit, amount.unit, amount.scale, amount.amount_rial) == (
        status, digit, unit, scale, rial,
    )


@pytest.mark.parametrize(("first", "target", "answer", "expected_rial"), [
    ("۲۰", "amount.unit", "تومان", 200),
    ("ریال", "amount.number", "۲۰", 20),
])
def test_partial_amount_keeps_known_component(first, target, answer, expected_rial):
    from app.contracts import PlannerOutput, State
    from app.task_policy import CLARIFICATIONS, apply_proposal

    catalog = {"money_transfer"}
    partial = interpret_amount(first)
    proposed = transfer(partial.model_dump(), target, entities=[evidence("amount", first)])
    state, question, selected = apply_proposal(State(), PlannerOutput.model_validate(proposed), "REQ_1", first, catalog)
    initial, = state.tasks
    assert question == CLARIFICATIONS[target] and selected is None
    amount = interpret_amount(first, previous=partial, qualifier=answer)
    assert amount.amount_rial == expected_rial
    proposed = transfer(amount.model_dump(), "destination_reference", task_id=initial.task_id, version=1,
                        entities=[evidence(target, answer)])
    updated, question, selected = apply_proposal(state, PlannerOutput.model_validate(proposed), "REQ_2", answer, catalog)
    assert updated.tasks[0].task_id == initial.task_id
    assert question == CLARIFICATIONS["destination_reference"] and selected is None


@pytest.mark.parametrize(("answer", "resolved"), [
    ("هزار", {**AMBIGUOUS, "scale": 1000, "normalized_amount": 20000,
              "amount_rial": 200000, "status": "RESOLVED"}),
    ("میلیون", {**AMBIGUOUS, "scale": 1000000, "normalized_amount": 20000000,
                "amount_rial": 200000000, "status": "RESOLVED"}),
    ("۲۰ هزار", {**AMBIGUOUS, "scale": 1000, "normalized_amount": 20000,
                "amount_rial": 200000, "status": "RESOLVED"}),
    ("۳۵۰۰ ریال", {
        "raw_text": "۳۵۰۰ ریال", "number_text": "۳۵۰۰", "digit": 3500, "unit_text": "ریال",
        "unit": "rial", "scale": 1, "normalized_amount": 3500, "amount_rial": 3500, "status": "RESOLVED",
    }),
])
def test_scale_clarification_keeps_the_same_task(provider_app, answer, resolved):
    proposal = transfer(AMBIGUOUS, "amount.scale", entities=[evidence("amount", "20 تومن")])
    with TestClient(provider_app(lambda _: completion(None, None, output=proposal))) as client:
        created = client.post("/api/sessions").json()
        url = f"/api/sessions/{created['session_id']}/messages"
        reply = client.post(url, json={"message": "20 تومن منتقل کن"})
        assert reply.status_code == 200
        payload = reply.json()
        initial, = payload["planner_input"]["state"]["tasks"]
        assert initial["ambiguous_slots"] == ["amount.scale"]
        assert initial["slots"]["amount"] == AMBIGUOUS
        question = payload["messages"][-1]["content"]
        assert question == "۲۰ هزار تومان یا ۲۰ میلیون تومان؟"
        prior = {"slot": "amount", "source": "PRIOR_STATE", "text": "20 تومن", "start": None, "end": None}
        for version, unit_reply in enumerate(("تومن", "تومان"), start=1):
            proposal = transfer(AMBIGUOUS, "amount.scale", task_id=initial["task_id"], version=version,
                                entities=[prior, evidence("amount.unit", unit_reply)])
            reply = client.post(url, json={"message": unit_reply})
            assert reply.status_code == 200
            payload = reply.json()
            task, = payload["planner_input"]["state"]["tasks"]
            assert task["task_id"] == initial["task_id"] and task["slots"]["amount"] == AMBIGUOUS
            assert payload["messages"][-1]["content"] == question
        slot = "amount.scale" if resolved["raw_text"] == AMBIGUOUS["raw_text"] else "amount"
        proposal = transfer(resolved, "destination_reference", task_id=initial["task_id"], version=3,
                            entities=[prior, evidence(slot, answer)])
        reply = client.post(url, json={"message": answer})
        assert reply.status_code == 200
        payload = reply.json()
        task, = payload["planner_input"]["state"]["tasks"]
        assert task["task_id"] == initial["task_id"] and task["request_id"] == initial["request_id"]
        assert task["slots"]["amount"] == resolved
        assert task["state_version"] == 4 and task["ambiguous_slots"] == []
        assert task["awaiting_clarification_slot"] == "destination_reference"
        assert task["missing_slots"] == ["destination_reference", "transfer_method"]
        assert all(not row["tool_calls"] for row in payload["full_tools_history"])


@pytest.mark.parametrize("fault", ["evidence", "normalization", "target", "capability", "question"])
def test_invalid_amount_proposal_rolls_back(provider_app, fault):
    proposal = semantic_wire(transfer(AMBIGUOUS, "amount.scale", entities=[evidence("amount", "20 تومن")]))
    if fault == "evidence":
        proposal["slots"]["amount"] = "25 تومن"
    elif fault == "normalization":
        proposal["slots"]["amount"] = {"digit": 20000000}
    elif fault == "target":
        proposal["target"] = "amount.unit"
    elif fault == "question":
        proposal["question"] = "Bearer mock-test-value"
    else:
        proposal["tool"] = "balance"
    with TestClient(provider_app(lambda _: completion(None, None, output=proposal))) as client:
        initial = client.post("/api/sessions").json()
        url = f"/api/sessions/{initial['session_id']}"
        response = client.post(f"{url}/messages", json={"message": "20 تومن منتقل کن"})
        assert response.status_code == 502 and response.json()["turn_committed"] is False
        assert client.get(url).json() == initial
