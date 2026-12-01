import pytest
from pydantic import ValidationError

from app.contracts import SparseSlots
from app.structured_proposal import STRUCTURED_FORMAT, validate_structured_proposal


@pytest.mark.parametrize(("action", "identity", "required", "optional"), [
    ("CALL_TOOL", "tool", {"action", "tool"}, {"slots"}),
    ("CALL_TOOL", "task_id", {"action", "task_id"}, {"slots", "tool"}),
    ("ASK_USER", "tool", {"action", "tool", "target"}, {"slots"}),
    ("ASK_USER", "task_id", {"action", "task_id", "target"}, {"slots", "tool"}),
    ("RESPOND", "response", {"action", "response"}, set()),
    ("CANCEL_TASK", "task_id", {"action", "task_id"}, set()),
])
def test_wire_and_validation_share_required_optional_and_excluded_fields(action, identity, required, optional):
    alternatives = STRUCTURED_FORMAT["anyOf"]
    assert len(alternatives) == 6
    branch, = (branch for branch in alternatives
               if branch["properties"]["action"]["const"] == action and identity in branch["required"])
    assert branch["type"] == "object" and branch["additionalProperties"] is False
    assert set(branch["required"]) == required
    assert set(branch["properties"]) == required | optional
    values = {
        "action": action, "tool": "money_transfer", "task_id": "TASK_example", "target": "destination_reference",
        "response": "greeting", "slots": {"amount": "20 هزار تومن"},
    }
    minimal = {key: values[key] for key in required}
    maximal = {key: values[key] for key in required | optional}
    assert validate_structured_proposal(minimal) == minimal
    assert validate_structured_proposal(maximal) == maximal
    # Removing task_id from the minimal existing-task form also leaves no tool.
    for key in required:
        with pytest.raises(ValidationError):
            validate_structured_proposal({name: value for name, value in minimal.items() if name != key})
    for key in {"response", "target", "slots", "question", "tool"} - required - optional:
        with pytest.raises(ValidationError):
            validate_structured_proposal({**minimal, key: values.get(key, "text")})
    if "slots" in optional:
        slots = branch["properties"]["slots"]
        assert slots["additionalProperties"] is False and not slots.get("required")
        assert slots["properties"].keys() == SparseSlots.model_fields.keys()
        with pytest.raises(ValidationError):
            validate_structured_proposal({**minimal, "slots": {"amount": None}})
        with pytest.raises(ValidationError):
            validate_structured_proposal({**minimal, "slots": None})
