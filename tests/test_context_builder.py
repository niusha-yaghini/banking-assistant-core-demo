from copy import deepcopy

from app.context_builder import ContextBuilder
from app.contracts import MessageSubmission, PlannerInput
from app.state import SessionStore


def test_all_seven_fields_are_present_at_initialization():
    context = ContextBuilder().build(SessionStore().create())
    assert isinstance(context, PlannerInput)
    assert context.model_dump() == {
        "user_request": None,
        "chat_history": [],
        "working_state": {
            "session_id": context.working_state.session_id,
            "state_version": 0,
            "active_task_id": None,
            "tasks": {},
            "expected_input": None,
        },
        "tools_catalog": [
            {"name": "balance", "description": "Retrieve account balance"},
            {"name": "installment_payment", "description": "Pay a loan installment"},
            {"name": "money_transfer", "description": "Transfer money between accounts or cards"},
        ],
        "tools_history": [],
        "pending_tool_requests": [],
        "experiment": None,
    }


def test_context_excludes_only_the_latest_message_and_does_not_mutate_state():
    builder = ContextBuilder()
    store = SessionStore()
    initial = store.create()
    session_id = initial.working_state.session_id
    catalog = builder.build(initial).tools_catalog
    examples = ["سلام", "موجودی حسابم چقدره؟", "سلام"]

    for index, message in enumerate(examples):
        session = store.submit(session_id, MessageSubmission(message=message))
        before = deepcopy(session)
        context = builder.build(session)
        assert session == before
        assert context.user_request.message == message
        assert [(item.role, item.content) for item in context.chat_history] == [
            ("user", content) for content in examples[:index]
        ]
        assert context.tools_catalog == catalog
        assert context.tools_history == context.pending_tool_requests == []
        assert context.experiment is None

    context.working_state.tasks["sample"] = {}
    context.chat_history[0].content = "changed"
    context.user_request.message = "changed"
    context.tools_catalog[0].name = "changed"
    assert session == before
    assert builder.build(session).tools_catalog == catalog
