from app.contracts import RequestToolHistory, ToolCallRecord
from app.model_context import project_model_data
from conftest import BALANCE
from scripts.smoke_test_openrouter import synthetic_context


def test_projection_preserves_supplied_results_and_experiment_without_mutation():
    context = synthetic_context("سلام")
    context.experiment = {"case": "synthetic"}
    context.tools_history = [RequestToolHistory(
        request_id=context.user_request.request_id, text=context.user_request.message,
        tool_calls=[ToolCallRecord.model_validate({
            "call_id": "CALL_example", "step": 1, "tool": "balance", "arguments": BALANCE,
            "status": "success", "result": {"synthetic": True},
        })],
    )]
    original = context.model_dump(mode="json")
    full = project_model_data(original, "full")
    compact = project_model_data(original, "compact")
    p2 = project_model_data(original, "compact", semantic_catalog=True)
    assert full["experiment"] == compact["experiment"] == {"case": "synthetic"}
    assert compact["tool_results"] == [{"tool": "balance", "result": {"synthetic": True}}]
    assert p2["experiment"] == compact["experiment"]
    assert p2["tool_results"] == compact["tool_results"]
    assert p2["tools_catalog"] == [
        {"name": "balance", "slots": ["source_type", "source_reference"]},
        {"name": "installment_payment", "slots": ["loan_reference", "installment_reference", "source_reference"]},
        {"name": "money_transfer", "slots": [
            "amount", "transfer_method", "transfer_method_evidence", "source_reference",
            "recipient_name", "destination_reference",
        ]},
    ]
    assert "text" not in full["tools_history"][0]
    assert original == context.model_dump(mode="json")
