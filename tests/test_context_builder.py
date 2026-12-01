from copy import deepcopy

from app.context_builder import ContextBuilder
from app.contracts import MessageSubmission, PlannerInput, UserRequest
from app.tools_catalog import TOOLS_CATALOG


def test_exactly_six_fields_are_present_at_initialization(legacy_store):
    context = ContextBuilder().build(legacy_store.create())
    assert isinstance(context, PlannerInput)
    assert context.model_dump() == {
        "user_request": None,
        "chat_history": [],
        "state": {"version": 0, "tasks": []},
        "tools_catalog": [tool.model_dump() for tool in TOOLS_CATALOG],
        "tools_history": [],
        "experiment": None,
    }


def test_context_excludes_current_turn_and_does_not_mutate_state(legacy_store):
    builder = ContextBuilder()
    store = legacy_store
    initial = store.create()
    session_id = initial.session_id
    catalog = builder.build(initial).tools_catalog
    examples = ["سلام", "موجودی کارت اصلی", "سلام", "پرداخت قسط ازدواج"]

    for index, message in enumerate(examples):
        session = store.submit(session_id, MessageSubmission(message=message))
        before = deepcopy(session)
        context = builder.build(session)
        assert session == before
        assert context.user_request.message == message
        end = index * 2
        assert context.chat_history == session.messages[max(0, end - 3):end]
        assert context.tools_catalog == catalog
        assert context.tools_history == [session.tools_history[index]]
        assert context.experiment is None

    context.state.tasks[0].request_id = "changed"
    context.state.tasks.clear()
    context.tools_history[0].request_id = "changed"
    context.chat_history[0].content = "changed"
    context.user_request.message = "changed"
    context.tools_catalog[0].description = "changed"
    context.tools_catalog[0].parameters["properties"].clear()
    assert session == before
    assert builder.build(session).tools_catalog == catalog


def test_staged_request_exposes_prior_state_and_empty_calls(legacy_store):
    store = legacy_store
    session_id = store.create().session_id
    previous = store.submit(session_id, MessageSubmission(message="موجودی کارت اصلی"))
    request = UserRequest(request_id="REQ_STAGED", message="پرداخت قسط ازدواج")
    staged = previous.stage_request(request)
    # The request record can be found even when it is not last in storage.
    staged.tools_history.reverse()
    context = ContextBuilder().build(staged)
    assert context.user_request == request
    assert context.state == previous.state
    assert context.chat_history == previous.messages
    assert [record.request_id for record in context.tools_history] == [request.request_id]
    assert context.tools_history[0].tool_calls == []
    assert all(tool.parameters["type"] == "object" for tool in context.tools_catalog)
    assert all(task.request_id != request.request_id for task in context.state.tasks)
    assert store.get(session_id) is previous

    processed = store.submit(session_id, MessageSubmission(message=request.message))
    updated = ContextBuilder().build(processed)
    assert len(updated.state.tasks) == 2
    assert updated.tools_history[0].tool_calls[0].arguments.model_dump() == (
        updated.state.tasks[-1].slots.model_dump()
    )
