import pytest
from fastapi.testclient import TestClient

from conftest import completion


def test_explicit_colloquial_scale_updates_same_task_and_preserves_evidence(provider_app):
    proposal = {
        "kind": "START", "tool": "money_transfer",
        "slots": {"amount": "20 تومن"},
    }
    with TestClient(provider_app(lambda _: completion(None, None, output=proposal))) as client:
        created = client.post("/api/sessions").json()
        url = f"/api/sessions/{created['session_id']}/messages"
        first = client.post(url, json={"message": "20 تومن منتقل کن"})
        assert first.status_code == 200
        before = first.json()
        task, = before["planner_input"]["state"]["tasks"]
        assert task["slots"]["amount"]["status"] == "AMBIGUOUS_SCALE"
        assert task["slots"]["amount"]["digit"] == 20
        assert before["messages"][-1]["content"] == "۲۰ هزار تومان یا ۲۰ میلیون تومان؟"
        proposal = {
            "kind": "START", "tool": "money_transfer",
            "slots": {"amount": "20 هزار تومن"},
        }
        rejected = client.post(url, json={"message": "20 هزار تومن"})
        assert rejected.status_code == 502
        assert rejected.json()["diagnostics"]["validation_failure"]["category"] == "open_task_reference_required"
        assert client.get(url.removesuffix("/messages")).json()["planner_input"] == before["planner_input"]
        proposal = {
            "kind": "CONTINUE", "tool": "money_transfer", "slots": {"amount": "20 هزار تومن"},
        }
        second = client.post(url, json={"message": "20 هزار تومن"})
        assert second.status_code == 200
        after = second.json()
        updated, = after["planner_input"]["state"]["tasks"]
        assert updated["task_id"] == task["task_id"] and updated["request_id"] == task["request_id"]
        assert updated["slots"]["amount"]["normalized_amount"] == 20000
        assert updated["slots"]["amount"]["amount_rial"] == 200000
        assert [mention["text"] for mention in updated["amount_evidence"]] == ["20 تومن", "20 هزار تومن"]
        assert updated["awaiting_clarification_slot"] == "destination_reference"
        assert after["messages"][-1]["content"] == "به چه کسی؟"
        assert after["inference"]["committed_task"] == updated
        assert after["inference"]["semantic_proposal"] == proposal
        assert updated["slots"]["transfer_method"] is updated["slots"]["destination_reference"] is None
        assert after["inference"]["output"]["entities"][0]["end"] == len("20 هزار تومن")
        assert after["inference"]["pre_inference"]["state"] == before["planner_input"]["state"]
        assert all(not record["tool_calls"] for record in after["full_tools_history"])


@pytest.mark.parametrize(("message", "proposal", "category", "path"), [
    ("20 تومن", {"kind": "START", "tool": "money_transfer",
                "slots": {"amount": "20 تومن"}}, "isolated_amount_without_task", ["task_id"]),
    ("20 تومن منتقل کن", {"kind": "START", "tool": "money_transfer", "action": "CALL_TOOL"},
     "extra_forbidden", ["action"]),
    ("20 تومن منتقل کن", {"kind": "START", "tool": "money_transfer",
                         "slots": {"amount": "Bearer mock-test-value"}},
     "protected_text", []),
    ("20 تومن منتقل کن", {"kind": "START", "tool": "money_transfer",
                         "slots": {"amount": {"amount_rial": 200000}}},
     "string_type", ["slots", "amount"]),
])
def test_invalid_compact_proposals_report_safe_paths_and_do_not_commit(provider_app, message, proposal, category, path):
    with TestClient(provider_app(lambda _: completion(None, None, output=proposal))) as client:
        initial = client.post("/api/sessions").json()
        url = f"/api/sessions/{initial['session_id']}"
        result = client.post(f"{url}/messages", json={"message": message})
        assert result.status_code == 502 and result.json()["turn_committed"] is False
        failure = result.json()["diagnostics"]["validation_failure"]
        assert failure["category"] == category and failure["field_path"] == path
        assert "mock-test-value" not in result.text
        assert client.get(url).json() == initial


def test_ambiguous_continuation_and_explicit_correction(provider_app):
    proposal = {"kind": "START", "tool": "money_transfer", "slots": {"amount": "20 تومن"}}
    with TestClient(provider_app(lambda _: completion(None, None, output=proposal))) as client:
        initial = client.post("/api/sessions").json()
        url = f"/api/sessions/{initial['session_id']}/messages"
        first = client.post(url, json={"message": "20 تومن منتقل کن"}).json()
        transfer, = first["planner_input"]["state"]["tasks"]
        proposal = {"kind": "START", "tool": "balance"}
        second = client.post(url, json={"message": "موجودی را بگو"}).json()
        proposal = {"kind": "CONTINUE", "slots": {"amount": "20 هزار تومن"}}
        ambiguous = client.post(url, json={"message": "20 هزار تومن"}).json()
        assert ambiguous["inference"]["output"]["decision"]["type"] == "ASK_TASK_REFERENCE"
        assert ambiguous["inference"]["diagnostics"]["task_resolution"]["outcome"] == "ambiguous"
        assert ambiguous["planner_input"]["state"] == second["planner_input"]["state"]
        assert not ambiguous["full_tools_history"][-1]["tool_calls"]
        proposal = {"kind": "CORRECT", "task_id": transfer["task_id"], "slots": {"amount": "30 هزار تومن"}}
        corrected = client.post(url, json={"message": "اصلاحش کن 30 هزار تومن"}).json()
        revised, balance = corrected["planner_input"]["state"]["tasks"]
        assert revised["task_id"] == transfer["task_id"] and revised["slots"]["amount"]["amount_rial"] == 300000
        assert balance == second["planner_input"]["state"]["tasks"][1]
        proposal = {"kind": "CANCEL", "tool": "money_transfer"}
        cancelled = client.post(url, json={"message": "انتقال رو لغو کن"}).json()
        assert cancelled["planner_input"]["state"]["tasks"][0]["status"] == "CANCELLED"
        assert cancelled["inference"]["output"]["decision"]["type"] == "CANCEL_TASK"
