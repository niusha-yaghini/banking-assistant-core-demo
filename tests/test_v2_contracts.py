from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from app.v2.banking import ExecutionOutcome, ExecutionStatus, PreparedOperation, TransferExecutionArguments
from app.v2.context import AgentContext
from app.v2.contracts import AgentRequest, AgentResponse, RequestContext, ResponseOption
from app.v2.intelligence import LLMMessage, LLMRequest, LLMResponse, LLMToolCall
from app.v2.state import ConfirmationState, SessionState, TaskFocus, TaskState, TaskStatus, TransferTaskData
from app.v2.storage import ToolCallStatus, ToolHistoryRecord
from app.v2.tools import ToolResult, ToolResultStatus, TransferResultData


def test_agent_and_logical_context_are_separate_from_provider_messages():
    scope = RequestContext(request_id="REQ_1", session_id="SESSION_1", customer_id="CUSTOMER_1")
    agent = AgentRequest(context=scope, message="  موجودی کارت اصلی  ")
    logical = AgentContext(user_request=agent.message, experiment={"case": "internal-only"})
    request = LLMRequest(request_id=scope.request_id, model="synthetic-model",
                         messages=[LLMMessage(role="user", content=logical.user_request)])
    assert set(logical.model_dump()) == {
        "user_request", "chat_history", "state", "tools_catalog", "tools_history", "experiment",
    }
    assert logical.experiment == {"case": "internal-only"}
    assert set(logical.model_facing()) == {"user_request", "chat_history", "state", "tools_catalog", "tools_history"}
    assert request.messages[0].content == "  موجودی کارت اصلی  "
    assert scope.customer_id not in request.model_dump_json()
    with pytest.raises(ValidationError):
        AgentRequest(context=scope, message="سلام", customer_id="UNTRUSTED")
    response = AgentResponse(
        request_id=scope.request_id, message="از کدام حساب؟", input_type="choice_or_text",
        options=[ResponseOption(label="حساب اصلی", value="account-main")],
    )
    assert response.options[0].label == "حساب اصلی"


def test_intelligence_supports_answer_only_tool_only_and_mixed():
    calls = [
        LLMToolCall(call_id="CALL_1", name="balance", arguments={}),
        LLMToolCall(call_id="CALL_2", name="money_transfer", arguments={"amount": "۲۰ تومن"}),
    ]
    assert LLMResponse(answer="سلام").tool_calls == []
    assert LLMResponse(tool_calls=calls).answer is None
    mixed = LLMResponse(answer="لطفاً صبر کنید", tool_calls=calls)
    assert [call.call_id for call in mixed.tool_calls] == ["CALL_1", "CALL_2"]
    assert mixed.answer == "لطفاً صبر کنید"
    assert set(mixed.model_dump()) == {"request_id", "answer", "tool_calls", "metadata"}
    with pytest.raises(ValidationError):
        LLMResponse()
    with pytest.raises(ValidationError):
        LLMResponse(answer=" ")
    with pytest.raises(ValidationError):
        LLMToolCall(call_id="CALL_3", name="balance", arguments=[], extra=True)


def transfer_task(**changes):
    fields = {
        "task_id": "TASK_1", "origin_request_id": "REQ_1", "session_id": "SESSION_1",
        "customer_id": "CUSTOMER_1", "tool": "money_transfer", "revision": 2,
        "status": TaskStatus.AWAITING_CONFIRMATION,
        "data": TransferTaskData(amount="۲۰ هزار تومان", amount_rial=200000, transfer_method="PAYA"),
    }
    return TaskState(**(fields | changes))


def test_confirmation_snapshot_binds_to_task_revision_and_owner():
    shown = datetime(2026, 12, 2, tzinfo=UTC)
    binding = ConfirmationState(
        confirmation_id="APPROVAL_1", customer_id="CUSTOMER_1", session_id="SESSION_1",
        task_id="TASK_1", task_revision=2, assistant_message_id="MSG_1",
        prepared_operation=PreparedOperation(
            operation_id="OP_1", fee_rial=0,
            arguments=TransferExecutionArguments(
                source_account_id="ACCOUNT_1", destination_id="DEST_1", amount_rial=200000, method="PAYA",
            ),
        ),
        presented_at=shown, expires_at=shown + timedelta(minutes=1),
    )
    task = transfer_task(confirmation=binding)
    session = SessionState(
        session_id=task.session_id, customer_id=task.customer_id, version=7, tasks=[task],
        focus=TaskFocus(task_id=task.task_id, task_revision=task.revision,
                        awaiting_field="confirmation", assistant_message_id="MSG_1"),
    )
    assert session.version != task.revision
    assert task.confirmation.prepared_operation.arguments.amount_rial == 200000
    with pytest.raises(ValidationError):
        transfer_task(revision=3, confirmation=binding)
    with pytest.raises(ValidationError):
        transfer_task(customer_id="OTHER", confirmation=binding)
    with pytest.raises(ValidationError):
        binding.prepared_operation.fee_rial = 10


def test_tool_outcome_call_status_and_task_lifecycle_are_separate():
    outcome = ExecutionOutcome(
        operation_id="OP_1", status=ExecutionStatus.UNKNOWN,
        idempotency_key="IDEMPOTENCY_1", reconciliation_id="RECONCILIATION_1",
    )
    data = TransferResultData(execution=outcome)
    result = ToolResult[TransferResultData](
        call_id="CALL_1", tool="money_transfer", task_id="TASK_1",
        status=ToolResultStatus.RECONCILIATION_REQUIRED, data=data,
    )
    history = ToolHistoryRecord(
        session_id="SESSION_1", request_id="REQ_1", call_id="CALL_1", task_id="TASK_1",
        call_status=ToolCallStatus.PROCESSED,
        proposed_call=LLMToolCall(call_id="CALL_1", name="money_transfer", arguments={}),
        result=result.model_dump(),
    )
    task = transfer_task(status=TaskStatus.RECONCILIATION_REQUIRED, execution=outcome)
    assert history.call_status == ToolCallStatus.PROCESSED
    assert history.result.data.execution.status == ExecutionStatus.UNKNOWN
    assert task.status == TaskStatus.RECONCILIATION_REQUIRED
    with pytest.raises(ValidationError):
        transfer_task(status=TaskStatus.FAILED, execution=outcome)
    with pytest.raises(ValidationError):
        ToolResult[TransferResultData](call_id="CALL_1", tool="money_transfer",
                                       status=ToolResultStatus.COMPLETED, data=data)
