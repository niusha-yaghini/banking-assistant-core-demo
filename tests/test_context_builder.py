from copy import deepcopy

from app.context_builder import ContextBuilder
from app.contracts import MessageSubmission, PlannerInput
from app.state import SessionStore


def test_exactly_six_fields_are_present_at_initialization():
    context = ContextBuilder().build(SessionStore().create())
    assert isinstance(context, PlannerInput)
    assert context.model_dump() == {
        "user_request": None,
        "chat_history": [],
        "state": {"tasks": []},
        "tools_catalog": [
            {"name": "balance", "description": "Retrieve account balance"},
            {"name": "installment_payment", "description": "Pay a loan installment"},
            {"name": "money_transfer", "description": "Transfer money between accounts or cards"},
        ],
        "tools_history": [],
        "experiment": None,
    }


def test_context_excludes_current_turn_and_does_not_mutate_state():
    builder = ContextBuilder()
    store = SessionStore()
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
        assert len(context.tools_history) == index + 1
        assert context.experiment is None

    context.state.tasks[0].request_id = "changed"
    context.state.tasks.clear()
    context.tools_history[0].request_id = "changed"
    context.chat_history[0].content = "changed"
    context.user_request.message = "changed"
    context.tools_catalog[0].description = "changed"
    assert session == before
    assert builder.build(session).tools_catalog == catalog
