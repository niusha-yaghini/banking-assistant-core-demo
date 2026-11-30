import pytest
from pydantic import TypeAdapter, ValidationError

from app.contracts import ChatMessage, MessageSubmission, State, Task, ToolSelection, UserRequest


@pytest.mark.parametrize("model, fields", [(MessageSubmission, {}), (UserRequest, {"request_id": "REQ_001"})])
@pytest.mark.parametrize("message", ["", " \t\n", None, 123])
def test_invalid_user_message(model, fields, message):
    with pytest.raises(ValidationError):
        model(message=message, **fields)


def test_user_request_preserves_persian_and_whitespace():
    message = "  سلام\nموجودی حسابم چقدره؟  "
    request = UserRequest(request_id="REQ_001", message=message)
    assert request.model_dump() == {"request_id": "REQ_001", "message": message, "locale": "fa-IR"}


def test_chat_roles_are_validated():
    assert ChatMessage(role="assistant", content="Example").role == "assistant"
    with pytest.raises(ValidationError):
        ChatMessage(role="tool", content="Example")


@pytest.mark.parametrize("tool,fields", [
    ("balance", {"destination": "علی"}),
    ("installment_payment", {"source": "اصلی"}),
    ("money_transfer", {"source": "اصلی"}),
    ("money_transfer", {"amount": 50000}),
    ("balance", {"status": "selected"}),
    ("balance", {"slots": {"source": "اصلی"}}),
    (None, {"status": "selected"}),
    (None, {"status": "failed", "source": None}),
])
def test_task_discriminator_rejects_invalid_fields(tool, fields):
    with pytest.raises(ValidationError):
        TypeAdapter(Task).validate_python({
            "task_id": "TASK_001", "request_id": "REQ_001",
            "tool": tool, **fields,
        })


@pytest.mark.parametrize("fields", [
    {"selected_tool": "عملکرد ناموفق"},
    {"task_id": "TASK_001"},
    {"status": "failed"},
])
def test_selection_record_rejects_invalid_fields(fields):
    record = {"request_id": "REQ_001", "text": "سلام", "selected_tool": None}
    with pytest.raises(ValidationError):
        ToolSelection.model_validate({**record, **fields})


def test_state_rejects_runtime_metadata():
    with pytest.raises(ValidationError):
        State.model_validate({"tasks": [], "session_id": "SESSION_001"})
