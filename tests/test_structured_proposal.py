import pytest
from pydantic import ValidationError

from app.structured_proposal import STRUCTURED_FORMAT, SemanticSlots, validate_semantic_proposal


@pytest.mark.parametrize(("kinds", "required", "optional"), [
    ({"START"}, {"kind", "tool"}, {"slots"}),
    ({"CONTINUE", "CORRECT"}, {"kind"}, {"tool", "task_id", "slots"}),
    ({"CANCEL"}, {"kind"}, {"tool", "task_id"}),
    ({"RESPOND"}, {"kind", "response"}, set()),
])
def test_semantic_wire_matches_validated_shapes(kinds, required, optional):
    alternatives = STRUCTURED_FORMAT["anyOf"]
    assert len(alternatives) == 4

    def kind_values(branch):
        kind = branch["properties"]["kind"]
        return set(kind.get("enum", [kind.get("const")]))

    branch, = (branch for branch in alternatives if kind_values(branch) == kinds)
    assert branch["type"] == "object" and branch["additionalProperties"] is False
    assert set(branch["required"]) == required
    assert set(branch["properties"]) == required | optional
    values = {"kind": min(kinds), "tool": "money_transfer", "task_id": "TASK_example",
              "response": "greeting", "slots": {"amount": "20 هزار تومن"}}
    minimal = {key: values[key] for key in required}
    maximal = {key: values[key] for key in required | optional}
    assert validate_semantic_proposal(minimal) == minimal
    assert validate_semantic_proposal(maximal) == maximal
    for key in {"action", "target", "question", "response", "slots", "task_id"} - required - optional:
        with pytest.raises(ValidationError):
            validate_semantic_proposal({**minimal, key: values.get(key, "text")})
    if "slots" in optional:
        slots = branch["properties"]["slots"]
        assert slots["additionalProperties"] is False and not slots.get("required")
        assert slots["properties"].keys() == SemanticSlots.__annotations__.keys()
        with pytest.raises(ValidationError):
            validate_semantic_proposal({**minimal, "slots": {"amount": None}})
