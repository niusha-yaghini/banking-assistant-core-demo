import pytest
from pydantic import ValidationError

from app.contracts import ChatMessage, MessageSubmission, UserRequest, WorkingState


@pytest.mark.parametrize("model, fields", [(MessageSubmission, {}), (UserRequest, {"request_id": "REQ_001"})])
@pytest.mark.parametrize("message", ["", " \t\n", None, 123])
def test_invalid_user_message(model, fields, message):
    with pytest.raises(ValidationError):
        model(message=message, **fields)


def test_user_request_preserves_persian_and_whitespace():
    message = "  سلام\nموجودی حسابم چقدره؟  "
    request = UserRequest(request_id="REQ_001", message=message)
    assert request.model_dump() == {"request_id": "REQ_001", "message": message, "locale": "fa-IR"}


def test_chat_roles_and_state_version_are_validated():
    assert ChatMessage(role="assistant", content="Example").role == "assistant"
    with pytest.raises(ValidationError):
        ChatMessage(role="tool", content="Example")
    with pytest.raises(ValidationError):
        WorkingState(session_id="SESSION_001", state_version=-1)
