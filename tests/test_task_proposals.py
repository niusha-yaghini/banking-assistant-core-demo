import pytest
from fastapi.testclient import TestClient

from conftest import BALANCE, BALANCE_EMPTY, completion, envelope


def create_proposal(tool, slots, decision):
    return envelope(operation="CREATE_TASK", tool=tool, slots=slots, decision=decision)


@pytest.mark.parametrize("follow_up", ["select", "cancel"])
def test_explicit_follow_up_preserves_task_identity(provider_app, follow_up):
    proposed = create_proposal("balance", BALANCE_EMPTY, {"type": "ASK_CLARIFICATION", "slot": "source_type"})
    with TestClient(provider_app(lambda _: completion(None, None, output=proposed))) as client:
        created = client.post("/api/sessions").json()
        url = f"/api/sessions/{created['session_id']}/messages"
        first = client.post(url, json={"message": "موجودی چقدره؟"}).json()
        task, = first["planner_input"]["state"]["tasks"]
        assert task["status"] == "COLLECTING_SLOTS"
        assert task["state_version"] == 1
        assert first["full_tools_history"][0]["tool_calls"] == []
        if follow_up == "select":
            proposed = envelope(
                1, operation="UPDATE_TASK", task_id=task["task_id"], tool="balance", slots=BALANCE,
                decision={"type": "TOOL_REQUEST", "tool": "balance"},
            )
            message = "کارت اصلی"
        else:
            proposed = envelope(1, operation="CANCEL_TASK", task_id=task["task_id"], decision={"type": "CANCEL_TASK"})
            message = "لغوش کن"
        response = client.post(url, json={"message": message})
        assert response.status_code == 200
        payload = response.json()
        pre = payload["inference"]["pre_inference"]["state"]
        state = payload["planner_input"]["state"]
        updated, = state["tasks"]
        assert pre == first["planner_input"]["state"]
        assert state["version"] == updated["state_version"] == 2
        assert updated["task_id"] == task["task_id"] and updated["request_id"] == task["request_id"]
        assert updated["awaiting_clarification_slot"] is None
        first_record, follow_up_record = payload["full_tools_history"]
        assert first_record["tool_calls"] == []
        if follow_up == "select":
            assert updated["status"] == "SELECTED" and updated["missing_slots"] == []
            call, = follow_up_record["tool_calls"]
            assert call["arguments"] == BALANCE and call["result"] is None
        else:
            assert updated["status"] == "CANCELLED"
            assert follow_up_record["tool_calls"] == []


@pytest.mark.parametrize(("message", "proposed"), [
    ("موجودی", {"action": "RESPOND", "response": "greeting", "expected_version": 1}),
    ("موجودی", create_proposal("balance", BALANCE_EMPTY, {"type": "TOOL_REQUEST", "tool": "balance"})),
    ("موجودی", create_proposal("balance", BALANCE_EMPTY, {"type": "ASK_CLARIFICATION", "slot": "amount"})),
    ("موجودی", create_proposal("balance", BALANCE, {"type": "TOOL_REQUEST", "tool": "balance"})),
    ("لغو کن", envelope(operation="CANCEL_TASK", task_id="TASK_other", decision={"type": "CANCEL_TASK"})),
    ("۵۰۰۰۰ تومان منتقل علی", {"action": "CALL_TOOL", "tool": "money_transfer",
                               "slots": {"amount": {"amount_rial": 1}}}),
    ("۵۰۰۰۰ تومان منتقل علی", {"action": "CALL_TOOL", "tool": "money_transfer",
                               "slots": {"amount": "۵۰۰۰۰ تومان", "transfer_method": "card"}}),
])
def test_invalid_semantic_proposal_leaves_session_unchanged(provider_app, message, proposed):
    with TestClient(provider_app(lambda _: completion(None, None, output=proposed))) as client:
        before = client.post("/api/sessions").json()
        url = f"/api/sessions/{before['session_id']}"
        rejected = client.post(f"{url}/messages", json={"message": message})
        assert rejected.status_code == 502 and rejected.json()["turn_committed"] is False
        assert client.get(url).json() == before


def test_unsupported_request_does_not_create_a_task(provider_app):
    proposal = envelope(decision={"type": "UNSUPPORTED_REQUEST"})
    with TestClient(provider_app(lambda _: completion(None, None, output=proposal))) as client:
        before = client.post("/api/sessions").json()
        response = client.post(f"/api/sessions/{before['session_id']}/messages", json={"message": "هوا چطوره؟"})
        assert response.status_code == 200
        after = response.json()
        assert after["planner_input"]["state"] == before["planner_input"]["state"]
        assert after["full_tools_history"][0]["tool_calls"] == []
