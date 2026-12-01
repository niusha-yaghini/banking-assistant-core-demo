import pytest
from pydantic import TypeAdapter, ValidationError

from app.contracts import ChatMessage, MessageSubmission, State, Task, ToolCallRecord, UserRequest
from conftest import BALANCE_EMPTY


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
    ("balance", {"slots": {"destination": "علی"}}),
    ("balance", {"slots": {"source": None, "amount": None}}),
    ("balance", {"slots": None}),
    ("installment_payment", {"slots": {"source": "اصلی"}}),
    ("money_transfer", {"slots": {"source": "اصلی"}}),
    ("money_transfer", {"slots": {"amount": 50000, "destination": None}}),
    ("balance", {"status": "failed"}),
    ("balance", {"source": "اصلی"}),
    (None, {"status": "selected", "slots": {}}),
    (None, {"slots": {"source": None}}),
])
def test_task_discriminator_rejects_invalid_fields(tool, fields):
    with pytest.raises(ValidationError):
        TypeAdapter(Task).validate_python({
            "task_id": "TASK_001", "request_id": "REQ_001",
            "tool": tool, "status": "COLLECTING_SLOTS",
            "slots": BALANCE_EMPTY, "state_version": 1,
            "required_slots": ["source_type", "source_reference"],
            "missing_slots": ["source_type", "source_reference"],
            "awaiting_clarification_slot": "source_type",
        } | fields)


@pytest.mark.parametrize("fields", [
    {"tool": "unknown"},
    {"tool": None},
    {"status": "complete"},
    {"step": 0},
    {"step": "1"},
    {"arguments": {"destination": "علی"}},
    {"arguments": {"source": "اصلی", "amount": None}},
    {"arguments": {}},
    {"tool": "money_transfer", "arguments": {"amount": 50000, "destination": "علی"}},
    {"result": []},
])
def test_tool_call_rejects_invalid_fields(fields):
    record = {
        "call_id": "CALL_001", "step": 1, "tool": "balance",
        "arguments": BALANCE_EMPTY, "status": "selected", "result": None,
    }
    with pytest.raises(ValidationError):
        ToolCallRecord.model_validate({**record, **fields})


def test_state_rejects_runtime_metadata():
    with pytest.raises(ValidationError):
        State.model_validate({"tasks": [], "session_id": "SESSION_001"})
