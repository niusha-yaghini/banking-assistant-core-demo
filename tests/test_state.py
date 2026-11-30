from app.contracts import MessageSubmission, WorkingState
from app.state import SessionStore


def test_initial_sessions_are_isolated():
    store = SessionStore()
    first = store.create()
    second = store.create()
    assert first.working_state.session_id != second.working_state.session_id
    assert first.working_state == WorkingState(session_id=first.working_state.session_id)
    assert first.latest_request is None
    assert first.messages == []

    store.submit(first.working_state.session_id, MessageSubmission(message="سلام"))
    assert store.get(second.working_state.session_id).messages == []


def test_submission_preserves_messages_and_versions_each_request():
    store = SessionStore()
    initial = store.create()
    session_id = initial.working_state.session_id
    first = store.submit(session_id, MessageSubmission(message="سلام"))
    second = store.submit(session_id, MessageSubmission(message="سلام"))

    assert first.latest_request.request_id != second.latest_request.request_id
    assert [message.content for message in second.messages] == ["سلام", "سلام"]
    assert first.working_state.state_version == 1
    assert second.working_state == WorkingState(session_id=session_id, state_version=2)
    assert initial.messages == []


def test_reset_clears_selected_session():
    store = SessionStore()
    first = store.create()
    second = store.create()
    first_id = first.working_state.session_id
    second_id = second.working_state.session_id
    submission = MessageSubmission(message="سلام")
    store.submit(first_id, submission)
    store.submit(second_id, submission)

    reset = store.reset(first_id)
    assert reset.working_state == WorkingState(session_id=first_id)
    assert reset.messages == reset.tools_history == reset.pending_tool_requests == []
    assert reset.latest_request is reset.experiment is None
    assert store.get(second_id).working_state.state_version == 1
