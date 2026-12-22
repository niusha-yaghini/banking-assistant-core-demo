"""Foundation schema tests; no model, database or live banking dependency."""

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.v3.application.contracts import (
    Conversation, ConversationState, ExecutionEvent, Interaction, Message,
    Observation, Operation, Response, Run, Task, ToolCall, ValueReference,
)

NOW = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
SCOPE = {"customer_id": "CUSTOMER-1", "conversation_id": "CONV-1"}
STAMPED = {**SCOPE, "created_at": NOW}


def records():
    return [
        Conversation(**STAMPED, title="مکالمه جدید", updated_at=NOW),
        Message(**STAMPED, message_id="MSG-1", role="user", content="  سلام\u200c!  "),
        Run(**STAMPED, run_id="RUN-1", message_id="MSG-1", original_request="  سلام\u200c!  "),
        ConversationState(**SCOPE),
        Task(**STAMPED, task_id="TASK-1", goal="بررسی حساب", operation_refs=("OP-1",)),
        Operation(**STAMPED, operation_id="OP-1", task_id="TASK-1", kind="transfer",
                  canonical_parameters={"amount_rial": 100000}, derived_parameters={}),
        ToolCall(**STAMPED, call_id="CALL-1", run_id="RUN-1", tool_name="query", tool_version=1),
        Observation(**STAMPED, observation_id="OBS-1", run_id="RUN-1", producer_node_id="NODE-1",
                    source="mock", tool_name="query", tool_version=1, data={"total": 100000}),
        Interaction(**STAMPED, interaction_id="INT-1", run_id="RUN-1", type="SINGLE_SELECT",
                    execution_owner="WORKFLOW", options_ref="OBS-1", operation_ref="OP-1",
                    expected_operation_revision=0, expires_at=NOW + timedelta(minutes=5)),
        Response(**STAMPED, response_id="RESP-1", run_id="RUN-1", origin="AGENT",
                 blocks=[{"type": "text", "content": "سلام"}]),
        ExecutionEvent(**SCOPE, event_id="EVT-1", sequence=1, type="RUN_CREATED", run_id="RUN-1", timestamp=NOW),
    ]


@pytest.mark.parametrize("record", records(), ids=lambda record: type(record).__name__)
def test_record_roundtrip_and_scope(record):
    restored = type(record).model_validate_json(record.model_dump_json())
    assert restored == record
    assert record.scope.model_dump() == SCOPE
    assert record.schema_version == 1


@pytest.mark.parametrize("version", [True, 1.0, "1", 2])
def test_reject_unsupported_version(version):
    with pytest.raises(ValidationError):
        ConversationState(**SCOPE, schema_version=version)


@pytest.mark.parametrize("value", [-1, True, "1", 1.5])
def test_revision_not_coerced(value):
    with pytest.raises(ValidationError):
        ConversationState(**SCOPE, version=value)


def test_compact_state_and_unknown_fields():
    state = ConversationState(**SCOPE)
    assert not {"history", "messages", "observations", "tasks"} & state.model_dump().keys()
    with pytest.raises(ValidationError):
        ConversationState(**SCOPE, messages=[])
    with pytest.raises(ValidationError):
        ConversationState(customer_id="", conversation_id="CONV-1")


def test_preserve_persian_request_exactly():
    text = "  دومی رو پرداخت کن\u200c.\n"
    run = Run(**STAMPED, run_id="RUN-1", message_id="MSG-1", original_request=text)
    assert run.original_request == text
    with pytest.raises(ValidationError):
        Run(**STAMPED, run_id="RUN-1", message_id="MSG-1", original_request=" \n ")


def test_naive_timestamp_rejected():
    with pytest.raises(ValidationError):
        Conversation(**SCOPE, title="test", created_at=NOW.replace(tzinfo=None), updated_at=NOW)


@pytest.mark.parametrize("path", [["accounts", -1], [True], ["../"], ["a/b"]])
def test_value_reference_is_not_executable_expression(path):
    with pytest.raises(ValidationError):
        ValueReference(observation_id="OBS-1", path=path)


def test_reference_keeps_numeric_index_and_string_distinct():
    assert ValueReference(observation_id="OBS-1", path=["rows", 0, "0"]).path == ("rows", 0, "0")


def test_observation_freshness_and_self_reference():
    values = dict(**STAMPED, observation_id="OBS-1", run_id="RUN-1", producer_node_id="NODE-1",
                  source="mock", tool_name="query", tool_version=1, data=[])
    with pytest.raises(ValidationError):
        Observation(**values, valid_until=NOW - timedelta(seconds=1))
    with pytest.raises(ValidationError):
        Observation(**values, parent_observations=["OBS-1"])


def test_interaction_requires_revision_binding():
    values = dict(**STAMPED, interaction_id="INT-1", run_id="RUN-1", type="FORM", execution_owner="WORKFLOW")
    with pytest.raises(ValidationError):
        Interaction(**values, operation_ref="OP-1")
    with pytest.raises(ValidationError):
        Interaction(**values, expected_operation_revision=0)
    with pytest.raises(ValidationError):
        Interaction(**values, expires_at=NOW)


def test_unknown_response_blocks_fail_closed():
    values = dict(**STAMPED, response_id="RESP-1", run_id="RUN-1", origin="AGENT")
    for blocks in ([], [{"type": "confirmation", "content": "execute"}],
                   [{"type": "text", "content": "hello", "callback": "run"}]):
        with pytest.raises(ValidationError):
            Response(**values, blocks=blocks)
