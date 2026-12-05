import pytest
from pydantic import ValidationError

from app.v2.contracts import RequestContext
from app.v2.tools import initial_registry


def test_registry_defines_all_six_tools_from_their_input_models():
    registry = initial_registry()
    assert [definition.name for definition in registry.definitions()] == [
        "balance", "money_transfer", "installment_payment", "update_task", "confirm_task", "cancel_task",
    ]
    for tool, definition in zip(registry.tools(), registry.definitions(), strict=True):
        assert definition.parameters == tool.input_model.model_json_schema()
        assert definition.parameters["additionalProperties"] is False
        assert definition.description == tool.description
        assert all(field.get("description") for field in definition.parameters["properties"].values())
    with pytest.raises(ValueError, match="already registered"):
        registry.register(registry.get("balance"))
    with pytest.raises(KeyError):
        registry.get("execute_transfer")


@pytest.mark.parametrize("name", ["balance", "money_transfer", "installment_payment"])
def test_incomplete_banking_inputs_are_valid(name):
    tool = initial_registry().get(name)
    assert tool.validate_arguments({}).task_id is None
    with pytest.raises(ValidationError):
        tool.validate_arguments({"task_id": 123})
    with pytest.raises(ValidationError):
        tool.validate_arguments({"customer_id": "CUSTOMER_1"})


@pytest.mark.parametrize("method", ["CARD_TO_CARD", "PAYA", "SATNA", "INTERNAL_TRANSFER"])
def test_transfer_input_keeps_raw_text_and_supported_enums(method):
    tool = initial_registry().get("money_transfer")
    arguments = tool.validate_arguments({"amount": " ۲۰ تومن ", "transfer_method": method})
    assert arguments.amount == " ۲۰ تومن "
    assert arguments.transfer_method == method
    for invalid in ({"amount": 20}, {"transfer_method": "recipient"}, {"source_account_id": "ACCOUNT_1"}):
        with pytest.raises(ValidationError):
            tool.validate_arguments(invalid)


@pytest.mark.parametrize("changes", [
    {"tool": "money_transfer", "status": "COMPLETED"},
    {"tool": "balance", "recipient": "علی"},
    {"tool": "money_transfer", "owner": "OTHER"},
    {"tool": "money_transfer", "revision": 3},
    {"tool": "money_transfer", "execution": {}},
    {"tool": "money_transfer", "amount": None},
    {"tool": "installment_payment"},
])
def test_update_task_rejects_uneditable_or_empty_changes(changes):
    with pytest.raises(ValidationError):
        initial_registry().get("update_task").validate_arguments({"task_id": "TASK_1", "changes": changes})


def test_task_tools_accept_only_bounded_requests_and_have_no_execution():
    registry = initial_registry()
    update = registry.get("update_task").validate_arguments({
        "task_id": "TASK_1", "changes": {"tool": "money_transfer", "recipient": "مریم"},
    })
    assert update.changes.recipient == "مریم"
    for name in ("confirm_task", "cancel_task"):
        tool = registry.get(name)
        arguments = tool.validate_arguments({"task_id": "TASK_1"})
        assert arguments.task_id == "TASK_1"
        with pytest.raises(ValidationError):
            tool.validate_arguments({"task_id": "TASK_1", "approved": True})
        context = RequestContext(request_id="REQ_1", session_id="SESSION_1", customer_id="CUSTOMER_1")
        with pytest.raises(NotImplementedError):
            tool.invoke(arguments, context, call_id="CALL_1")
