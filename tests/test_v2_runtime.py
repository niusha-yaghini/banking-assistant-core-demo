"""Offline development fixtures for the isolated V2 runtime."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock

import pytest

from app.v2.banking import ExecutionStatus
from app.v2.banking_fixtures import MAIN_ACCOUNT, PRIMARY_CUSTOMER, SECOND_CUSTOMER, Scenario
from app.v2.banking_simulator import BankingSimulator
from app.v2.contracts import AgentRequest, RequestContext
from app.v2.intelligence import LLMResponse, LLMToolCall, ModelCapabilities
from app.v2.memory_stores import MemoryStores
from app.v2.runtime import build_runtime
from app.v2.state import TaskStatus
from app.v2.storage import ToolCallStatus


TRANSFER = {"amount": "۲۰ هزار تومان", "recipient": "علی", "source": "حساب اصلی",
            "transfer_method": "INTERNAL_TRANSFER"}


class Script:
    def __init__(self):
        self.replies = {}
        self.requests = []
        self.lock = Lock()

    def capabilities(self):
        return ModelCapabilities(native_tool_calling=True, multiple_tool_calls=True, structured_output=False)

    def generate(self, request):
        with self.lock:
            self.requests.append(request)
        reply = self.replies[request.request_id]
        if isinstance(reply, Exception):
            raise reply
        return reply(request) if callable(reply) else reply


def call(name, arguments=None, call_id="call-1"):
    return LLMToolCall(call_id=call_id, name=name, arguments=arguments or {})


def scope(number, *, session="session-1", customer=PRIMARY_CUSTOMER, reply=None, confirmation=None):
    return RequestContext(request_id=f"request-{number}", session_id=session, customer_id=customer,
                          reply_to_message_id=reply, reply_to_confirmation_id=confirmation)


def setup(*, scenario=Scenario.NORMAL, approve=False, stores=None):
    bank = BankingSimulator.from_scenario(scenario)
    provider = Script()
    approved = set()

    def test_only_verifier(request, presentation):
        return (request.context.request_id, presentation.confirmation_id) in approved

    runtime = build_runtime(provider, bank, model="synthetic-model", stores=stores,
                            verify_approval=test_only_verifier if approve else None,
                            validate_semantics=(lambda *_: None) if approve else None)
    runtime.stores.create(scope(0))
    return runtime, provider, bank, approved


def send(runtime, provider, context, *calls, answer=None, text="پیام آزمایشی"):
    provider.replies[context.request_id] = LLMResponse(answer=answer, tool_calls=list(calls))
    return runtime.process(AgentRequest(context=context, message=text), context)


def prepare(runtime, provider):
    response = send(runtime, provider, scope(1), call("money_transfer", TRANSFER))
    reference, = response.confirmations
    return reference, response.assistant_message_id


def test_answer_only_context_replay_and_invalid_scope():
    runtime, provider, _, _ = setup()
    response = send(runtime, provider, scope(1), answer="سلام", text="درود")
    assert response.message == "سلام"
    assert provider.requests[0].messages[-1].content == "درود"
    assert runtime.process(AgentRequest(context=scope(1), message="بازپخش"), scope(1)) == response
    foreign = scope(2, customer=SECOND_CUSTOMER)
    assert runtime.process(AgentRequest(context=foreign, message="سلام"), foreign).error
    assert len(provider.requests) == 1
    chat, tools = runtime.stores.history(scope(0))
    assert [item.content for item in chat] == ["درود", "سلام"] and not tools


def test_provider_exception_and_invalid_correlation_do_not_retry_or_commit():
    runtime, provider, _, _ = setup()
    provider.replies["request-1"] = RuntimeError("raw exception")
    provider.replies["request-2"] = LLMResponse(request_id="different", answer="سلام")
    for number, expected in [(1, "PROVIDER_FAILURE"), (2, "INVALID_INTELLIGENCE_OUTPUT")]:
        context = scope(number)
        result = runtime.process(AgentRequest(context=context, message="سلام"), context)
        assert result.error.code == expected
        assert runtime.stores.traces.get(context).committed_state is None
    assert len(provider.requests) == 2
    assert runtime.stores.history(scope(0)) == ((), ())


def test_incomplete_same_tool_tasks_ambiguous_binding_and_explicit_continuation():
    runtime, provider, _, _ = setup()
    first = send(runtime, provider, scope(1), call("balance"), call("balance", call_id="call-2"))
    tasks = runtime.stores.load(scope(0)).tasks
    assert len(tasks) == 2 and all(task.status == TaskStatus.COLLECTING_INFORMATION for task in tasks)
    assert {option.task_id for option in first.options} == {task.task_id for task in tasks}
    assert runtime.stores.load(scope(0)).focus.task_id == tasks[-1].task_id
    ambiguous = send(runtime, provider, scope(2), call("balance", {"source_reference": MAIN_ACCOUNT}))
    assert ambiguous.error.code == "TASK_REFERENCE_REQUIRED"
    reply = send(runtime, provider, scope(3), call("balance", {
        "task_id": tasks[0].task_id, "source_reference": MAIN_ACCOUNT,
    }), answer="انتقال قطعی انجام شد")
    assert "موجودی" in reply.message and "انتقال قطعی" not in reply.message
    updated = {task.task_id: task for task in runtime.stores.load(scope(0)).tasks}
    assert updated[tasks[0].task_id].revision == 2
    assert updated[tasks[1].task_id] == tasks[1]
    records = runtime.stores.tool_history.list(scope(0))
    assert records[-1].request_id == "request-3" and records[-1].result.task_id == tasks[0].task_id
    assert len(provider.requests) == 3


def test_independent_read_survives_rejections_and_model_financial_claim_is_suppressed():
    runtime, provider, _, _ = setup()
    response = send(runtime, provider, scope(1),
                    call("balance", {"source_reference": MAIN_ACCOUNT}),
                    call("missing_tool", call_id="call-2"),
                    call("money_transfer", {"amount": 21}, "call-3"),
                    call("cancel_task", {"task_id": "other"}, "call-4"),
                    answer="رسید جعلی")
    assert "موجودی" in response.message and "رسید جعلی" not in response.message
    history = runtime.stores.tool_history.list(scope(0))
    assert [item.call_status for item in history] == [ToolCallStatus.PROCESSED] + [ToolCallStatus.REJECTED] * 3
    assert [item.error.code for item in history[1:]] == ["UNKNOWN_TOOL", "INVALID_ARGUMENTS", "TASK_UNAVAILABLE"]
    assert send(runtime, provider, scope(2), answer="انتقال انجام شد").message != "انتقال انجام شد"


@pytest.mark.parametrize("other", ["update_task", "cancel_task", "confirm_task"])
def test_conflicting_batch_cannot_write(other):
    runtime, provider, bank, approved = setup(approve=True)
    ref, message_id = prepare(runtime, provider)
    args = {"task_id": ref.task_id}
    if other == "update_task":
        args["changes"] = {"tool": "money_transfer", "amount": "۳۰ هزار تومان"}
    context = scope(2, reply=message_id, confirmation=ref.confirmation_id)
    approved.add((context.request_id, ref.confirmation_id))
    balance = bank.get_account_balance(context, MAIN_ACCOUNT)
    result = send(runtime, provider, context, call(other, args),
                  call("confirm_task", {"task_id": ref.task_id}, "call-2"))
    assert result.error.code == "BATCH_CONFLICT"
    assert bank.get_account_balance(context, MAIN_ACCOUNT) == balance


def test_duplicate_ids_and_cross_session_task_references():
    runtime, provider, _, _ = setup()
    ref, _ = prepare(runtime, provider)
    context = scope(2, session="session-2")
    runtime.stores.create(context)
    response = send(runtime, provider, context, call("cancel_task", {"task_id": ref.task_id}),
                    call("balance", {"source_reference": MAIN_ACCOUNT}))
    assert response.error.code == "BATCH_CONFLICT"
    response = send(runtime, provider, scope(3, session="session-2"), call("cancel_task", {"task_id": ref.task_id}))
    assert response.error.code == "TASK_UNAVAILABLE"
    detached = runtime.stores.load(scope(0))
    detached.tasks.clear()
    assert len(runtime.stores.load(scope(0)).tasks) == 1


def test_no_approval_and_stale_presentation_fail_closed():
    runtime, provider, bank, approved = setup(approve=True)
    ref, message_id = prepare(runtime, provider)
    balance = bank.get_account_balance(scope(0), MAIN_ACCOUNT)
    denied = send(runtime, provider, scope(2, reply=message_id), call("confirm_task", {"task_id": ref.task_id}))
    assert denied.error.code == "CONFIRMATION_REQUIRED"
    revised = send(runtime, provider, scope(3), call("update_task", {
        "task_id": ref.task_id, "changes": {"tool": "money_transfer", "amount": "۳۰ هزار تومان"},
    }))
    assert revised.confirmations[0].confirmation_id != ref.confirmation_id
    approved.add(("request-4", ref.confirmation_id))
    denied = send(runtime, provider, scope(4, reply=message_id), call("confirm_task", {"task_id": ref.task_id}))
    assert denied.error.code == "CONFIRMATION_REQUIRED"
    assert bank.get_account_balance(scope(0), MAIN_ACCOUNT) == balance


def test_multiple_summaries_require_selection_and_semantic_clearance():
    runtime, provider, bank, approved = setup(approve=True)
    initial = send(runtime, provider, scope(1), call("money_transfer", TRANSFER),
                   call("money_transfer", TRANSFER | {"amount": "۳۰ هزار تومان"}, "call-2"))
    first, second = initial.confirmations
    approved.add(("request-2", first.confirmation_id))
    before = bank.get_account_balance(scope(0), MAIN_ACCOUNT)
    denied = send(runtime, provider, scope(2, reply=initial.assistant_message_id),
                  call("confirm_task", {"task_id": first.task_id}))
    assert denied.error.code == "CONFIRMATION_REQUIRED"
    context = scope(3, reply=initial.assistant_message_id, confirmation=second.confirmation_id)
    approved.add((context.request_id, second.confirmation_id))
    validator = runtime.validate_semantics
    runtime.validate_semantics = None
    denied = send(runtime, provider, context, call("confirm_task", {"task_id": second.task_id}))
    assert denied.error.code == "CONFIRMATION_REQUIRED"
    assert bank.get_account_balance(scope(0), MAIN_ACCOUNT) == before
    runtime.validate_semantics = validator
    context = scope(4, reply=initial.assistant_message_id, confirmation=second.confirmation_id)
    approved.add((context.request_id, second.confirmation_id))
    send(runtime, provider, context, call("confirm_task", {"task_id": second.task_id}))
    assert bank.get_account_balance(scope(0), MAIN_ACCOUNT) == before - 300_000
    assert len(provider.requests) == 4


@pytest.mark.parametrize("scenario", [Scenario.NORMAL, Scenario.TRANSACTION_TIMEOUT])
def test_authorized_execution_replay_and_reconciliation(scenario):
    runtime, provider, bank, approved = setup(approve=True, scenario=scenario)
    ref, message_id = prepare(runtime, provider)
    context = scope(2, reply=message_id, confirmation=ref.confirmation_id)
    approved.add((context.request_id, ref.confirmation_id))
    before = bank.get_account_balance(context, MAIN_ACCOUNT)
    result = send(runtime, provider, context, call("confirm_task", {"task_id": ref.task_id}))
    after = bank.get_account_balance(context, MAIN_ACCOUNT)
    assert after == before - 200_000
    assert runtime.process(AgentRequest(context=context, message="بازپخش"), context) == result
    if scenario == Scenario.TRANSACTION_TIMEOUT:
        assert runtime.stores.load(context).tasks[0].status == TaskStatus.RECONCILIATION_REQUIRED
        assert runtime.reconcile(scope(3), ref.task_id).status == ExecutionStatus.SUCCEEDED
    assert runtime.stores.load(context).tasks[0].status == TaskStatus.COMPLETED
    assert len(provider.requests) == 2 and bank.get_account_balance(context, MAIN_ACCOUNT) == after


class RejectFinalPublication(MemoryStores):
    def publish(self, context, expected_version, state, **records):
        if context.request_id == "request-2" and records.get("response") is not None:
            return False
        return super().publish(context, expected_version, state, **records)


def test_bank_success_survives_state_publication_failure():
    runtime, provider, _, approved = setup(approve=True, stores=RejectFinalPublication())
    ref, message_id = prepare(runtime, provider)
    context = scope(2, reply=message_id)
    approved.add((context.request_id, ref.confirmation_id))
    reply = send(runtime, provider, context, call("confirm_task", {"task_id": ref.task_id}))
    assert reply.error.code == "BANK_SUCCEEDED_STATE_UNCOMMITTED"
    assert runtime.stores.load(context).tasks[0].status == TaskStatus.EXECUTING
    assert runtime.stores.trace(context).stages["financial_outcome"]["status"] == "SUCCEEDED"
    assert runtime.reconcile(scope(3), ref.task_id).status == ExecutionStatus.SUCCEEDED
    assert len(provider.requests) == 2


def test_stale_version_rejected_and_sessions_coordinate_independently():
    runtime, provider, _, _ = setup()
    stale = runtime.stores.load(scope(0))
    started, release = Event(), Event()

    def hold(request):
        started.set()
        assert release.wait(5)
        return LLMResponse(answer="سلام")

    provider.replies["request-1"] = hold
    runtime.stores.create(scope(3, session="independent"))

    def process(number):
        context = scope(number)
        return runtime.process(AgentRequest(context=context, message="سلام"), context)

    with ThreadPoolExecutor(max_workers=3) as pool:
        first = pool.submit(process, 1)
        try:
            assert started.wait(5)
            duplicate = pool.submit(process, 1)
            independent = pool.submit(send, runtime, provider, scope(3, session="independent"), answer="سلام")
            assert independent.result(timeout=5).message == "سلام"
        finally:
            release.set()
        assert first.result(timeout=5) == duplicate.result(timeout=5)
    assert [request.request_id for request in provider.requests] == ["request-1", "request-3"]
    assert not runtime.stores.compare_and_set(scope(0), expected_version=stale.version,
                                              next_state=stale.model_copy(update={"version": 1}))
