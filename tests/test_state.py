import pytest

from app.contracts import MessageSubmission, State
from app.state import SessionStore


def test_initial_sessions_are_isolated():
    store = SessionStore()
    first = store.create()
    second = store.create()
    assert first.session_id != second.session_id
    assert first.state == State()
    assert first.latest_request is None
    assert first.messages == []

    store.submit(first.session_id, MessageSubmission(message="سلام"))
    assert store.get(second.session_id).messages == []


def test_submission_preserves_messages_and_appends_each_request():
    store = SessionStore()
    initial = store.create()
    session_id = initial.session_id
    first = store.submit(session_id, MessageSubmission(message="سلام"))
    second = store.submit(session_id, MessageSubmission(message="سلام"))

    assert first.latest_request.request_id != second.latest_request.request_id
    assert [message.content for message in second.messages] == [
        "سلام", "عملکرد ناموفق", "سلام", "عملکرد ناموفق",
    ]
    assert len(first.state.tasks) == len(first.tools_history) == 1
    assert len(second.state.tasks) == len(second.tools_history) == 2
    assert initial.messages == []


def test_reset_clears_selected_session():
    store = SessionStore()
    first = store.create()
    second = store.create()
    first_id = first.session_id
    second_id = second.session_id
    submission = MessageSubmission(message="سلام")
    store.submit(first_id, submission)
    store.submit(second_id, submission)

    reset = store.reset(first_id)
    assert reset.session_id == first_id
    assert reset.state == State()
    assert reset.messages == reset.tools_history == []
    assert reset.latest_request is reset.experiment is None
    assert len(store.get(second_id).state.tasks) == 1


def test_processing_failure_preserves_previous_session(monkeypatch):
    store = SessionStore()
    session_id = store.create().session_id
    submission = MessageSubmission(message="کارت")
    before = store.submit(session_id, submission)

    def fail(*args, **kwargs):
        raise RuntimeError("Processing failed")

    monkeypatch.setattr("app.state.process_request", fail)
    with pytest.raises(RuntimeError, match="Processing failed"):
        store.submit(session_id, submission)
    assert store.get(session_id) is before
