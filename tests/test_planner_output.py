import pytest
from pydantic import TypeAdapter, ValidationError

from app.contracts import PlannerOutput, ToolCallRecord
from app.tools_catalog import TOOLS_CATALOG


ADAPTER = TypeAdapter(PlannerOutput)


def test_catalog_contains_exactly_the_three_primary_tools():
    assert [tool.name for tool in TOOLS_CATALOG] == [
        "balance", "installment_payment", "money_transfer",
    ]


@pytest.mark.parametrize("definition, fields", tuple(zip(
    TOOLS_CATALOG, [("source",), ("destination",), ("amount", "destination")], strict=True
)))
def test_catalog_schema_matches_decision_and_history_validation(definition, fields):
    schema = definition.parameters
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert schema["required"] == list(fields)
    assert set(schema["properties"]) == set(fields)
    for prop in schema["properties"].values():
        assert prop["type"] == ["string", "null"]
        assert prop["description"]

    def decision(arguments):
        return ADAPTER.validate_python({
            "type": "TOOL_REQUEST", "tool": definition.name, "arguments": arguments,
        })

    def call(arguments):
        return ToolCallRecord.model_validate({
            "tool": definition.name, "arguments": arguments, "call_id": "CALL_001",
            "step": 1, "status": "selected", "result": None,
        })

    nullable = dict.fromkeys(fields)
    for arguments in (nullable, dict.fromkeys(fields, "۵۰ هزار تومان")):
        assert decision(arguments).arguments.model_dump() == call(arguments).arguments.model_dump() == arguments
    for invalid in (
        {field: None for field in fields[1:]},
        {**nullable, "unexpected": None},
        {**nullable, fields[0]: 50},
    ):
        with pytest.raises(ValidationError):
            decision(invalid)
        with pytest.raises(ValidationError):
            call(invalid)


def test_final_answer_preserves_original_message():
    payload = {"type": "FINAL_ANSWER", "message": "سلام، چطور می‌توانم کمکتان کنم؟"}
    assert ADAPTER.validate_python(payload).model_dump() == payload


@pytest.mark.parametrize("payload", [
    {"type": "FINAL_ANSWER", "message": " \t"},
    {"type": "FINAL_ANSWER", "message": 123},
    {"type": "FINAL_ANSWER", "message": "سلام", "tool": "balance"},
    {"type": "TOOL_REQUEST", "tool": "balance", "arguments": {"source": None}, "message": "سلام"},
    {"type": "TOOL_REQUEST", "tool": "unknown", "arguments": {}},
    {"type": "TOOL_REQUEST", "tool": "balance", "arguments": {"destination": None}},
    {"type": "TOOL_REQUEST", "tool": "balance", "arguments": [{"source": None}]},
    {"type": "ANSWER", "message": "سلام"},
])
def test_rejects_invalid_or_mixed_decisions(payload):
    with pytest.raises(ValidationError):
        ADAPTER.validate_python(payload)
