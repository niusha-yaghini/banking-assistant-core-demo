import pytest
from fastapi.testclient import TestClient

from app.contracts import PlannerInput, SessionResponse
from app.main import create_app


@pytest.fixture
def client():
    with TestClient(create_app()) as client:
        yield client


def test_serves_playground_and_assets(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Niusha Planner Playground" in response.text
    for asset in ["app.js", "styles.css"]:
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
    examples = ["سلام", "موجودی حسابم چقدره؟", "۵۰ هزار تومن بزن به کارت علی"]
    for index, message in enumerate(examples, start=1):
        response = client.post(f"{url}/messages", json={"message": message})
        assert response.status_code == 200
        updated = SessionResponse.model_validate(response.json())
        context = updated.planner_input
        assert updated.session_id == initial.session_id == context.working_state.session_id
        assert [item.content for item in updated.messages] == examples[:index]
        assert [item.content for item in context.chat_history] == examples[:index - 1]
        assert context.user_request.message == message
        request_ids.add(context.user_request.request_id)
        assert context.working_state.state_version == index
        assert context.working_state.active_task_id is context.working_state.expected_input is None
        assert context.working_state.tasks == {}
        assert context.tools_catalog == initial.planner_input.tools_catalog
        assert context.tools_history == context.pending_tool_requests == []
        fetched = client.get(f"{url}/context")
        assert fetched.status_code == 200
        assert PlannerInput.model_validate(fetched.json()) == context

    assert len(request_ids) == len(examples)
    other_url = f"/api/sessions/{other.session_id}"
    other_update = client.post(f"{other_url}/messages", json={"message": "سلام"})
    assert other_update.status_code == 200
    reset = client.post(f"{url}/reset")
    assert reset.status_code == 200
    assert SessionResponse.model_validate(reset.json()) == initial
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
