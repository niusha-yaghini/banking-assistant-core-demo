import pytest
from fastapi.testclient import TestClient

from conftest import completion


def test_explicit_colloquial_scale_updates_same_task_and_preserves_evidence(provider_app):
    proposal = {
        "action": "ASK_USER", "tool": "money_transfer", "target": "amount.scale",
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
            "action": "ASK_USER", "tool": "money_transfer", "target": "destination_reference",
            "slots": {"amount": "20 هزار تومن"},
        }
        rejected = client.post(url, json={"message": "20 هزار تومن"})
        assert rejected.status_code == 502
        assert rejected.json()["diagnostics"]["validation_failure"]["category"] == "open_task_reference_required"
        assert client.get(url.removesuffix("/messages")).json()["planner_input"] == before["planner_input"]
        proposal = {
            "action": "ASK_USER", "task_id": task["task_id"], "target": "destination_reference",
            "slots": {"amount": "20 هزار تومن"}, "question": "پول را به کدام مقصد بفرستم؟",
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
        assert after["inference"]["compact_proposal"] == {key: value for key, value in proposal.items() if key != "question"}
        assert after["inference"]["output"]["entities"][0]["end"] == len("20 هزار تومن")
        assert after["inference"]["pre_inference"]["state"] == before["planner_input"]["state"]
        assert all(not record["tool_calls"] for record in after["full_tools_history"])


@pytest.mark.parametrize(("message", "proposal", "category", "path"), [
    ("20 تومن", {"action": "ASK_USER", "tool": "money_transfer", "target": "amount.scale",
                "slots": {"amount": "20 تومن"}}, "isolated_amount_without_task", ["task_id"]),
    ("20 تومن منتقل کن", {"action": "CALL_TOOL", "tool": "money_transfer", "slots": {"amount": "20 تومن"}},
     "incomplete_or_conflicting_action", ["action"]),
    ("20 تومن منتقل کن", {"action": "ASK_USER", "tool": "money_transfer", "target": "amount.scale",
                         "slots": {"amount": "20 تومن"}, "question": "Bearer mock-test-value"},
     "protected_text", ["question"]),
    ("20 تومن منتقل کن", {"action": "ASK_USER", "tool": "money_transfer", "target": "amount.scale",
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
