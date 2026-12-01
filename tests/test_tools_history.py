import pytest
from pydantic import ValidationError

from app.contracts import MessageSubmission
from app.context_builder import ContextBuilder
from conftest import BALANCE, BALANCE_EMPTY, INSTALLMENT, TRANSFER_MESSAGE


def test_multiple_calls_share_one_request_and_steps_are_independent(legacy_store):
    store = legacy_store
    session_id = store.create().session_id
    other_id = store.create().session_id
    assert store.get_tools_history(session_id) == []
    first = store.submit(session_id, MessageSubmission(message=TRANSFER_MESSAGE))
    second = store.submit(session_id, MessageSubmission(message="پرداخت قسط ازدواج"))
    first_id = first.latest_request.request_id
    second_id = second.latest_request.request_id

    extra_call = store.append_tool_call(session_id, first_id, "balance", BALANCE)
    third_call = store.append_tool_call(
        session_id, first_id, "installment_payment", INSTALLMENT
    )
    records = store.get_tools_history(session_id)
    assert [record.request_id for record in records] == [first_id, second_id]
    first_calls = store.get_tool_calls(session_id, first_id)
    second_calls = store.get_tool_calls(session_id, second_id)
    assert first_calls == records[0].tool_calls
    assert [call.step for call in first_calls] == [1, 2, 3]
    assert first_calls[1:] == [extra_call, third_call]
    assert [call.tool for call in first_calls] == ["money_transfer", "balance", "installment_payment"]
    assert [call.step for call in second_calls] == [1]
    assert len({call.call_id for call in [*first_calls, *second_calls]}) == 4
    assert len(second.tools_history[0].tool_calls) == 1
    assert store.get(session_id).state == second.state
    assert store.get_tools_history(other_id) == []
    with pytest.raises(KeyError):
        store.append_tool_call(other_id, first_id, "balance", BALANCE_EMPTY)

    with pytest.raises(ValidationError):
        store.append_tool_call(session_id, first_id, "balance", {"destination": None})
    builder = ContextBuilder()
    snapshot = builder.build(store.get(session_id))
    assert snapshot.tools_history == [records[1]]
    snapshot.tools_history[0].tool_calls.clear()
    assert builder.build(store.get(session_id)).tools_history == [records[1]]
    current_call = store.append_tool_call(session_id, second_id, "balance", BALANCE_EMPTY)
    assert builder.build(store.get(session_id)).tools_history[0].tool_calls == [
        *second_calls, current_call,
    ]
    assert store.get_tool_calls(session_id, first_id) == first_calls
    store.reset(session_id)
    assert store.get_tools_history(session_id) == []
