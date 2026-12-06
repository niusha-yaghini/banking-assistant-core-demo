import pytest
from pydantic import ValidationError

from app.v2.contracts import RequestContext
from app.v2.tools import initial_registry


def test_registry_defines_all_eight_tools_from_their_input_models():
    registry = initial_registry()
    assert [definition.name for definition in registry.definitions()] == [
        "balance", "money_transfer", "installment_payment", "loan_inquiry", "update_task", "confirm_task", "cancel_task",
        "conversation",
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
    inquiry = registry.get("loan_inquiry")
    assert inquiry.metadata.effect == "read" and not inquiry.metadata.may_require_confirmation
    assert set(inquiry.get_definition().parameters["properties"]) == {
        "task_id", "query_type", "loan_reference", "installment_status", "installment_reference",
    }


@pytest.mark.parametrize("arguments", [
    {}, {"type": "CHITCHAT"}, {"type": 1}, {"type": "GREETING", "task_id": "TASK"},
    {"type": "GREETING", "message": "arbitrary model text"},
])
def test_conversation_contract_rejects_unknown_types_and_extra_arguments(arguments):
    tool = initial_registry().get("conversation")
    assert tool.metadata.effect == "stateless" and not tool.metadata.may_require_confirmation
    assert tool.get_definition().parameters["required"] == ["type"]
    with pytest.raises(ValidationError):
        tool.validate_arguments(arguments)


def test_model_facing_descriptions_distinguish_capabilities_and_fields():
    registry = initial_registry()
    tools = {definition.name: definition for definition in registry.definitions()}
    for tool_name, fragments in {
        "balance": ("current balance", "unspecified source", "Transaction retrieval and history"),
        "money_transfer": ("even if all business fields are missing", "does not authorize execution"),
        "installment_payment": ("even with missing loan", "General loan and account inquiries"),
        "update_task": ("explicit correction to an established value", "original banking tool to fill missing"),
        "confirm_task": ("explicit user approval", "previously presented operation summary", "independently"),
        "cancel_task": ("explicitly requests cancellation", "Negation alone"),
    }.items():
        assert all(fragment in tools[tool_name].description for fragment in fragments)

    for tool_name, field_fragments in {
        "balance": {"source_type": "Omit if unknown", "source_reference": "non-identifying possessive"},
        "money_transfer": {"amount": "unit, scale, and ambiguity", "recipient": "Preserve exact personal names",
                           "transfer_method": "references alone do not establish", "source": "meaningful qualifiers"},
        "installment_payment": {"loan_reference": "distinctions between loans",
                                "installment_reference": "do not reinterpret dates",
                                "source_reference": "meaningful qualifiers"},
    }.items():
        properties = tools[tool_name].parameters["properties"]
        assert "Exact targeted" in properties["task_id"]["description"]
        assert tools[tool_name].parameters.get("required", []) == []
        for field, fragment in field_fragments.items():
            assert fragment in properties[field]["description"]
            assert {"type": "null"} in properties[field]["anyOf"]
            assert properties[field]["default"] is None


@pytest.mark.parametrize(("tool", "arguments"), [
    pytest.param("balance", {"source_type": "card", "source_reference": "حقوق"}, id="semantic-card-A"),
    pytest.param("balance", {"source_type": "account", "source_reference": "اصلی"}, id="semantic-account-B"),
    pytest.param("money_transfer", {"transfer_method": "CARD_TO_CARD"}, id="rail-only-C"),
    pytest.param("money_transfer", {}, id="incomplete-D"),
    pytest.param("money_transfer", {"amount": "۵۰۰ هزار تومن", "recipient": "حساب علی", "transfer_method": "PAYA"},
                 id="qualified-recipient-E"),
    pytest.param("installment_payment", {"loan_reference": "ازدواج"}, id="semantic-loan-F"),
    pytest.param("money_transfer", {"amount": "۵۰ تومن"}, id="ambiguous-amount-I"),
    pytest.param("money_transfer", {"task_id": "SYN-TASK-EXACT", "source": "SYN-CARD-SALARY"},
                 id="exact-selected-value-J"),
])
def test_manual_evaluation_proposals_fit_typed_inputs_without_rewriting(tool, arguments):
    parsed = initial_registry().get(tool).validate_arguments(arguments)
    assert parsed.model_dump(exclude_none=True) == arguments


@pytest.mark.parametrize(("name", "field"), [
    ("balance", "source_reference"), ("money_transfer", "recipient"), ("installment_payment", "loan_reference"),
])
def test_blank_optional_arguments_remain_invalid(name, field):
    with pytest.raises(ValidationError):
        initial_registry().get(name).validate_arguments({field: ""})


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


def test_compact_catalog_preserves_authoritative_schema_structure_and_validation():
    from app.v2.context import InputProfile, project_tool_catalog

    registry = initial_registry()
    original = registry.definitions()
    projected = project_tool_catalog(original, InputProfile.COMPACT)
    assert projected == project_tool_catalog(original, InputProfile.COMPACT)
    assert list(original) == project_tool_catalog(original, InputProfile.NO_HISTORY)
    assert [tool.name for tool in projected] == [tool.name for tool in original]
    for full, compact in zip(original, projected, strict=True):
        assert compact.description == full.description
        assert full.parameters == registry.get(full.name).input_model.model_json_schema()
        assert "title" in full.parameters and "title" not in compact.parameters
        assert full.parameters.get("required") == compact.parameters.get("required")
        assert full.parameters["additionalProperties"] == compact.parameters["additionalProperties"] is False
    transfer = projected[1].parameters["properties"]
    assert transfer["transfer_method"]["anyOf"] == original[1].parameters["properties"]["transfer_method"]["anyOf"]
    update = next(tool.parameters for tool in projected if tool.name == "update_task")
    changes = update["properties"]["changes"]
    previous = registry.get("update_task").get_definition().parameters["properties"]["changes"]
    original_branches = registry.get("update_task").get_definition().parameters["$defs"]
    assert changes["oneOf"] == previous["oneOf"] and changes["discriminator"] == previous["discriminator"]
    for name, branch in update["$defs"].items():
        assert branch["required"] == ["tool"] and branch["additionalProperties"] is False
        assert branch["properties"]["tool"]["const"] == original_branches[name]["properties"]["tool"]["const"]
        assert all("title" not in field and "default" not in field for field in branch["properties"].values())
    assert registry.get("balance").validate_arguments({"source_reference": None}).source_reference is None
    with pytest.raises(ValidationError):
        registry.get("update_task").validate_arguments({"task_id": "TASK", "changes": {"tool": "balance"}})


def test_schema_projection_preserves_property_names_and_non_schema_data():
    from app.v2.context import InputProfile, project_tool_catalog
    from app.v2.intelligence import ToolDefinition

    original = ToolDefinition(name="synthetic", description="Synthetic schema fixture", parameters={
        "title": "Outer", "properties": {
            "title": {"title": "Field title", "default": None, "type": "string"},
            "default": {"default": "retained", "type": "string"},
            "nested": {"items": {"anyOf": [{"title": "String", "type": "string"}, {"type": "null"}]}},
        },
        "$defs": {"title": {"title": "Nested title", "description": "Retained", "type": "object"}},
        "discriminator": {"propertyName": "title", "mapping": {"default": "#/$defs/title"}},
        "examples": [{"title": "example data", "default": None}],
    })
    actual, = project_tool_catalog((original,), InputProfile.COMPACT)
    assert set(actual.parameters["properties"]) == {"title", "default", "nested"}
    assert actual.parameters["properties"]["title"] == {"type": "string"}
    assert actual.parameters["properties"]["default"]["default"] == "retained"
    assert actual.parameters["properties"]["nested"]["items"]["anyOf"] == [{"type": "string"}, {"type": "null"}]
    assert actual.parameters["$defs"]["title"] == {"description": "Retained", "type": "object"}
    assert actual.parameters["discriminator"] == original.parameters["discriminator"]
    assert actual.parameters["examples"] == original.parameters["examples"]
    assert original.parameters["properties"]["title"]["title"] == "Field title"
