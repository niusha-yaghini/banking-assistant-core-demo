import pytest
from fastapi.testclient import TestClient

from app.contracts import PlannerInput, SessionResponse
from app.task_policy import CLARIFICATIONS, SOCIAL_REPLIES
from conftest import BALANCE, BALANCE_EMPTY, INSTALLMENT, TRANSFER, TRANSFER_MESSAGE


@pytest.fixture
def client(provider_app):
    with TestClient(provider_app()) as client:
        yield client


def test_serves_playground_and_assets(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Niusha Planner Playground" in response.text
    assert response.headers["cache-control"] == "no-cache"
    assert '/static/app.js?v=' in response.text
    assert client.get("/static/app.js").headers["cache-control"] == "no-cache"
    for asset in ["app.js", "styles.css", "fonts/Shabnam.woff2", "fonts/OFL.txt"]:
        assert client.get(f"/static/{asset}").status_code == 200


def test_session_lifecycle_and_response_contracts(client):
    created = client.post("/api/sessions")
    assert created.status_code == 201
    initial = SessionResponse.model_validate(created.json())
    other = SessionResponse.model_validate(client.post("/api/sessions").json())
    url = f"/api/sessions/{initial.session_id}"
    assert initial.messages == []
    assert initial.planner_input.user_request is None

    request_ids = set()
    expected_messages = []
    past_tasks = []
    past_selections = []
    call_ids = set()
    examples = [
        ("موجودی کارت اصلی", "balance", BALANCE),
        ("پرداخت قسط ازدواج", "installment_payment", INSTALLMENT),
        (TRANSFER_MESSAGE, "money_transfer", TRANSFER),
        ("سلام", None, None),
        ("کارت", "balance", BALANCE_EMPTY),
    ]
    for index, (message, tool, task_fields) in enumerate(examples, start=1):
        response = client.post(f"{url}/messages", json={"message": message})
        assert response.status_code == 200
        updated = SessionResponse.model_validate(response.json())
        context = updated.planner_input
        assert updated.session_id == initial.session_id
        assert [(item.role, item.content) for item in context.chat_history] == expected_messages[-3:]
        collecting = task_fields == BALANCE_EMPTY
        reply = CLARIFICATIONS["source_type"] if collecting else tool or SOCIAL_REPLIES["greeting"]
        expected_messages.extend([("user", message), ("assistant", reply)])
        assert [(item.role, item.content) for item in updated.messages] == expected_messages
        assert context.user_request.message == message
        request_ids.add(context.user_request.request_id)
        pre_tasks = list(past_tasks)
        if tool is not None:
            task = context.state.tasks[-1]
            assert task.task_id.startswith("TASK_")
            assert task.request_id == context.user_request.request_id
            assert task.tool == tool
            assert task.status == ("COLLECTING_SLOTS" if collecting else "SELECTED")
            assert task.slots.model_dump() == task_fields
            assert task.state_version == len(past_tasks) + 1
            past_tasks.append(task)
        assert context.state.tasks == past_tasks
        assert context.state.version == len(past_tasks)
        assert context.tools_catalog == initial.planner_input.tools_catalog
        selection = context.tools_history[-1]
        assert selection.request_id == context.user_request.request_id
        assert selection.text == message
        if tool is None or collecting:
            assert selection.tool_calls == []
        else:
            call, = selection.tool_calls
            assert call.call_id.startswith("CALL_")
            call_ids.add(call.call_id)
            assert call.model_dump() == {
                "call_id": call.call_id, "step": 1, "tool": tool,
                "arguments": task_fields, "status": "selected", "result": None,
            }
        past_selections.append(selection)
        assert context.tools_history == [selection]
        assert updated.full_tools_history == past_selections
        before = updated.inference.pre_inference
        assert before.state.tasks == pre_tasks
        assert before.user_request == context.user_request
        assert before.chat_history == context.chat_history
        assert before.tools_history[0].tool_calls == []
        assert len(before.model_dump()) == 6
        if index == 4:
            assert len(context.state.tasks) == 3
            assert len(updated.full_tools_history) == 4
            assert sum(len(record.tool_calls) for record in updated.full_tools_history) == 3
            assert len(updated.messages) == 8
        fetched = client.get(f"{url}/context")
        assert fetched.status_code == 200
        assert PlannerInput.model_validate(fetched.json()) == context
        assert client.get(f"{url}/context").json() == fetched.json() == response.json()["planner_input"]
        submitted = response.json()
        timings = submitted["inference"]["diagnostics"]["timings_ms"]
        for field in (
            "session_staging", "session_validation", "session_commit",
            "post_processing_context", "response_model_serialization", "total_backend",
        ):
            assert timings.pop(field) >= 0
        assert client.get(url).json() == submitted

    assert len(request_ids) == len(examples)
    assert len(call_ids) == 3
    assert len({task.task_id for task in past_tasks}) == 4
    other_url = f"/api/sessions/{other.session_id}"
    other_update = client.post(f"{other_url}/messages", json={"message": "سلام"})
    assert other_update.status_code == 200
    reset = client.post(f"{url}/reset")
    assert reset.status_code == 200
    assert SessionResponse.model_validate(reset.json()) == initial
    assert client.get(url).json() == reset.json()
    assert client.get(f"{other_url}/context").json() == other_update.json()["planner_input"]


@pytest.mark.parametrize("body", [{}, {"message": ""}, {"message": " \t"}, {"message": 42}])
def test_invalid_message_returns_422_without_changing_context(client, body):
    initial = client.post("/api/sessions").json()
    url = f"/api/sessions/{initial['session_id']}"
    assert client.post(f"{url}/messages", json=body).status_code == 422
    assert client.get(f"{url}/context").json() == initial["planner_input"]


@pytest.mark.parametrize("method, endpoint, kwargs", [
    ("GET", "context", {}),
    ("POST", "messages", {"json": {"message": "سلام"}}),
    ("POST", "reset", {}),
])
def test_unknown_session_returns_404(client, method, endpoint, kwargs):
    response = client.request(method, f"/api/sessions/missing/{endpoint}", **kwargs)
    assert response.status_code == 404
    assert response.json() == {"detail": "Session not found"}
