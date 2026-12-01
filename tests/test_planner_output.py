import pytest
from pydantic import ValidationError

from app.contracts import PlannerOutput, ToolCallRecord
from app.tools_catalog import TOOLS_CATALOG
from conftest import BALANCE, INSTALLMENT, TRANSFER, envelope


@pytest.mark.parametrize("definition, slots", tuple(zip(
    TOOLS_CATALOG, [BALANCE, INSTALLMENT, TRANSFER], strict=True,
)))
def test_catalog_schema_matches_proposal_and_history(definition, slots):
    schema = definition.parameters
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert schema["required"] == list(slots)
    assert set(schema["properties"]) == set(slots)

    def proposal(values):
        return PlannerOutput.model_validate(envelope(
            operation="CREATE_TASK", tool=definition.name, slots=values,
            decision={"type": "TOOL_REQUEST", "tool": definition.name},
        ))

    def call(values):
        return ToolCallRecord.model_validate({
            "tool": definition.name, "arguments": values, "call_id": "CALL_001",
            "step": 1, "status": "selected", "result": None,
        })

    nullable = dict.fromkeys(slots)
    for values in (nullable, slots):
        assert proposal(values).state_update.slots.model_dump() == call(values).arguments.model_dump() == values
    first = next(iter(slots))
    for invalid in ({}, {**nullable, "unexpected": None}, {**nullable, first: 50}):
        with pytest.raises(ValidationError):
            proposal(invalid)
        with pytest.raises(ValidationError):
            call(invalid)


def test_social_response_is_a_bounded_identifier():
    assert PlannerOutput.model_validate(envelope()).model_dump() == envelope()


@pytest.mark.parametrize("payload", [
    {"type": "FINAL_ANSWER", "message": "سلام"},
    envelope(decision={"type": "SOCIAL_RESPONSE", "response_id": "balance"}),
    envelope(decision={"type": "UNSUPPORTED_REQUEST", "message": "سلام"}),
    envelope(decision={"type": "ASK_CLARIFICATION", "slot": "unknown"}),
    envelope(version="0"),
    envelope(version=True),
    envelope(operation="CANCEL_TASK"),
    envelope(operation="UPDATE_TASK", tool="balance", slots=BALANCE),
    envelope(operation="CREATE_TASK", tool="balance", slots=INSTALLMENT),
])
def test_rejects_invalid_or_mixed_decisions(payload):
    with pytest.raises(ValidationError):
        PlannerOutput.model_validate(payload)
