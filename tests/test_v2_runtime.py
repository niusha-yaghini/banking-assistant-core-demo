"""Offline development fixtures for the isolated V2 runtime."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock

import pytest

from app.v2.banking import ExecutionStatus
from app.v2.banking_fixtures import (
    MAIN_ACCOUNT, PRIMARY_CUSTOMER, SALARY_ACCOUNT, SECOND_ACCOUNT, SECOND_CUSTOMER, Scenario, TimeoutPhase,
)
from app.v2.banking_simulator import BankingSimulator
from app.v2.contracts import AgentRequest, RequestContext
from app.v2.intelligence import LLMResponse, LLMToolCall, ModelCapabilities, UNSUPPORTED_REQUEST_ANSWER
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


def setup(*, scenario=Scenario.NORMAL, approve=False, stores=None, timeout_phase=TimeoutPhase.AFTER_COMMIT):
    bank = BankingSimulator.from_scenario(scenario, timeout_phase=timeout_phase)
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


def prepare(runtime, provider, arguments=TRANSFER):
    response = send(runtime, provider, scope(1), call("money_transfer", arguments))
    reference, = response.confirmations
    return reference, response.assistant_message_id


def test_answer_only_context_replay_and_invalid_scope():
    runtime, provider, _, _ = setup()
    response = send(runtime, provider, scope(1), answer="سلام", text="درود")
    assert response.message == "متأسفانه نتوانستم درخواست شما را پردازش کنم."
    assert provider.requests[0].messages[-1].content == "درود"
    assert runtime.process(AgentRequest(context=scope(1), message="بازپخش"), scope(1)) == response
    foreign = scope(2, customer=SECOND_CUSTOMER)
    assert runtime.process(AgentRequest(context=foreign, message="سلام"), foreign).error
    assert len(provider.requests) == 1
    chat, tools = runtime.stores.history(scope(0))
    assert [item.content for item in chat] == ["درود", response.message] and not tools


def test_provider_exception_and_invalid_correlation_do_not_retry_or_commit():
    runtime, provider, _, _ = setup()
    provider.replies["request-1"] = RuntimeError("raw exception")
    provider.replies["request-2"] = LLMResponse(request_id="different", answer="سلام")
    for number, expected in [(1, "PROVIDER_FAILURE"), (2, "INVALID_INTELLIGENCE_OUTPUT")]:
        context = scope(number)
        result = runtime.process(AgentRequest(context=context, message="سلام"), context)
        assert result.error.code == expected
        trace = runtime.stores.traces.get(context)
        assert trace.committed_state is None
        assert trace.stages["response_policy"]["rendered_outcomes"] == [expected]
        assert trace.stages["response_policy"]["native_tool_call_count"] is None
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


def test_unsupported_marker_accompanying_native_call_has_no_effect():
    runtime, provider, _, _ = setup()
    response = send(runtime, provider, scope(1), call("balance", {"source_reference": MAIN_ACCOUNT}),
                    answer=UNSUPPORTED_REQUEST_ANSWER)
    trace = runtime.stores.trace(scope(1))
    assert response.message == "موجودی حساب اصلی: 250,000,000 ریال."
    assert trace.intelligence_output.answer == UNSUPPORTED_REQUEST_ANSWER
    assert trace.stages["response_policy"] == {
        "applied_policy": "backend_tool_response",
        "native_tool_call_count": 1,
        "rendered_outcomes": ["verified_balance"],
        "model_text_disposition": "suppressed",
        "suppression_reason": "native_calls_take_precedence",
    }
    assert len(provider.requests) == 1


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
        trace = runtime.stores.trace(context)
        recovery = trace.stages["confirmation_diagnostics"]["call-1"]["automatic_reconciliation"]
        assert recovery["status"] == "verified_terminal_outcome"
        assert "شماره پیگیری" in result.message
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
    assert runtime.stores.trace(context).stages["final_agent_state_publication"] == "rejected"
    assert runtime.reconcile(scope(3), ref.task_id).status == ExecutionStatus.SUCCEEDED
    audit = runtime.stores.trace(scope(3)).stages["reconciliation"]
    assert audit["confirmation_request_id"] == context.request_id
    assert audit["banking_outcome_status"] == "SUCCEEDED" and audit["state_publication"] == "published"
    assert len(provider.requests) == 2


def test_reconciliation_recovers_verified_failure_without_postings():
    runtime, provider, bank, approved = setup(
        approve=True, stores=RejectFinalPublication(),
        scenario=Scenario.TRANSACTION_TIMEOUT, timeout_phase=TimeoutPhase.BEFORE_COMMIT,
    )
    ref, message = prepare(runtime, provider)
    context = scope(2, reply=message, confirmation=ref.confirmation_id)
    approved.add((context.request_id, ref.confirmation_id))
    before = bank._store.snapshot()
    send(runtime, provider, context, call("confirm_task", {"task_id": ref.task_id}))
    assert runtime.reconcile(scope(3), ref.task_id).status == ExecutionStatus.FAILED
    assert runtime.stores.trace(scope(3)).stages["reconciliation"]["banking_outcome_status"] == "FAILED"
    assert runtime.stores.load(context).tasks[0].status == TaskStatus.FAILED
    after = bank._store.snapshot()
    assert after.accounts == before.accounts and after.transactions == before.transactions
    assert len(provider.requests) == 2


@pytest.mark.parametrize(("scenario", "phase", "observed", "posted"), [
    (Scenario.NORMAL, TimeoutPhase.AFTER_COMMIT, "SUCCEEDED", True),
    (Scenario.TRANSACTION_TIMEOUT, TimeoutPhase.BEFORE_COMMIT, "FAILED", False),
    (Scenario.TRANSACTION_TIMEOUT, TimeoutPhase.AFTER_COMMIT, "UNKNOWN", True),
])
def test_fee_bearing_paya_diagnostics(scenario, phase, observed, posted):
    runtime, provider, bank, approved = setup(approve=True, scenario=scenario, timeout_phase=phase)
    ref, message = prepare(runtime, provider, {
        "amount": "۵۰۰ هزار تومان", "recipient": "علی", "source": "حساب حقوق", "transfer_method": "PAYA",
    })
    context = scope(2, reply=message, confirmation=ref.confirmation_id)
    approved.add((context.request_id, ref.confirmation_id))
    before = bank._store.snapshot()
    result = send(runtime, provider, context, call("confirm_task", {"task_id": ref.task_id}))
    after = bank._store.snapshot()
    trace = runtime.stores.trace(context)
    audit = trace.stages["confirmation_diagnostics"]["call-1"]
    assert audit["last_completed_stage"] == "agent_state_transition_validation"
    assert audit["banking_outcome_status"] == observed and audit["task_id"] == ref.task_id
    assert trace.stages["final_agent_state_publication"] == "published"
    if posted:
        receipt, = (receipt for key, receipt in after.transactions.items() if key not in before.transactions)
        assert [(item.kind, item.reference, item.delta_rial) for item in receipt.postings] == [
            ("ACCOUNT", SALARY_ACCOUNT, -5_020_000), ("ACCOUNT", SECOND_ACCOUNT, 5_000_000),
            ("FEE_CLEARING", "SYN-FEE-CLEARING", 20_000),
        ]
        assert after.accounts[SALARY_ACCOUNT].balance_rial == before.accounts[SALARY_ACCOUNT].balance_rial - 5_020_000
        assert after.accounts[SECOND_ACCOUNT].balance_rial == before.accounts[SECOND_ACCOUNT].balance_rial + 5_000_000
    else:
        assert after.transactions == before.transactions and after.accounts == before.accounts
    if observed == "UNKNOWN":
        assert audit["automatic_reconciliation"]["banking_outcome_status"] == "SUCCEEDED"
        assert "شماره پیگیری" in result.message
    assert runtime.process(AgentRequest(context=context, message="بازپخش"), context) == result
    assert bank._store.snapshot() == after and len(provider.requests) == 2


@pytest.mark.parametrize(("failure", "stage"), [
    ("invoke", "banking_service_invocation"),
    ("outcome", "financial_outcome_validation"),
    ("transition", "agent_state_transition_validation"),
])
def test_confirmation_exception_stage(monkeypatch, failure, stage):
    runtime, provider, bank, approved = setup(approve=True)
    ref, message = prepare(runtime, provider)
    context = scope(2, reply=message, confirmation=ref.confirmation_id)
    approved.add((context.request_id, ref.confirmation_id))
    execute = bank.execute_transfer
    invocations = []

    def injected(*args):
        invocations.append(1)
        if failure == "invoke":
            raise RuntimeError("private exception")
        outcome = execute(*args)
        return {"status": "invalid"} if failure == "outcome" else outcome

    monkeypatch.setattr(bank, "execute_transfer", injected)
    if failure == "transition":
        def reject_transition(*args, **kwargs):
            raise RuntimeError("private exception")
        monkeypatch.setattr("app.v2.runtime.apply_transition", reject_transition)
    before = bank._store.snapshot()
    reply = send(runtime, provider, context, call("confirm_task", {"task_id": ref.task_id}))
    original = runtime.stores.trace(context)
    audit = original.stages["confirmation_diagnostics"]["call-1"]
    assert audit["failure"] == {"stage": stage, "category": "exception"}
    assert audit["last_completed_stage"] != stage
    assert "private exception" not in original.model_dump_json()
    if failure == "outcome":
        assert audit["automatic_reconciliation"]["status"] == "verified_terminal_outcome"
        assert runtime.stores.load(context).tasks[0].status == TaskStatus.COMPLETED
    else:
        assert reply.error.code == "RECONCILIATION_REQUIRED"
        assert runtime.stores.load(context).tasks[0].status == TaskStatus.RECONCILIATION_REQUIRED
    assert len(bank._store.snapshot().transactions) - len(before.transactions) == (0 if failure == "invoke" else 1)
    assert len(invocations) == 1 and len(provider.requests) == 2


@pytest.mark.parametrize(("case", "stage", "category"), [
    ("missing", "reconciliation_lookup", "operation_unavailable"),
    ("invalid", "reconciliation_result_validation", "invalid_result"),
    ("mismatched", "reconciliation_result_validation", "correlation_mismatch"),
    ("publication", "reconciliation_state_publication", "publication_rejected"),
])
def test_reconciliation_failure_stages(monkeypatch, case, stage, category):
    runtime, provider, bank, approved = setup(approve=True, scenario=Scenario.TRANSACTION_TIMEOUT)
    monkeypatch.setattr(runtime, "_recover_confirmation_outcome", lambda *args, **kwargs: None)
    ref, message = prepare(runtime, provider)
    context = scope(2, reply=message, confirmation=ref.confirmation_id)
    approved.add((context.request_id, ref.confirmation_id))
    send(runtime, provider, context, call("confirm_task", {"task_id": ref.task_id}))
    original = runtime.stores.trace(context)
    after = bank._store.snapshot()
    lookup = bank.get_transaction_status

    def observed_lookup(owner, **reference):
        if case == "missing":
            return lookup(owner, idempotency_key="missing-test-operation")
        outcome = lookup(owner, **reference)
        if case == "invalid":
            return outcome.model_copy(update={"transaction_id": None})
        if case == "mismatched":
            return outcome.model_copy(update={"operation_id": "different-operation"})
        return outcome

    monkeypatch.setattr(bank, "get_transaction_status", observed_lookup)
    if case == "publication":
        monkeypatch.setattr(runtime.stores, "publish", lambda *args, **kwargs: False)
    assert runtime.reconcile(scope(3), ref.task_id) is None
    trace = runtime.stores.trace(scope(3))
    audit = trace.stages["reconciliation"]
    assert audit["failure"] == {"stage": stage, "category": category}
    assert audit["confirmation_request_id"] == context.request_id
    assert trace.committed_state is None and trace.intelligence_output is None
    assert runtime.stores.trace(context) == original
    assert bank._store.snapshot() == after and len(provider.requests) == 2


def test_reconciliation_preserves_matching_unresolved_outcome(monkeypatch):
    runtime, provider, bank, approved = setup(approve=True, scenario=Scenario.TRANSACTION_TIMEOUT)
    monkeypatch.setattr(runtime, "_recover_confirmation_outcome", lambda *args, **kwargs: None)
    ref, message = prepare(runtime, provider)
    context = scope(2, reply=message, confirmation=ref.confirmation_id)
    approved.add((context.request_id, ref.confirmation_id))
    send(runtime, provider, context, call("confirm_task", {"task_id": ref.task_id}))
    state = runtime.stores.load(context)
    unresolved = state.tasks[0].execution
    after = bank._store.snapshot()
    monkeypatch.setattr(bank, "get_transaction_status", lambda *args, **kwargs: unresolved)
    assert runtime.reconcile(scope(3), ref.task_id) == unresolved
    assert runtime.stores.load(context) == state
    stages = runtime.stores.trace(scope(3)).stages
    assert stages["reconciliation"]["banking_outcome_status"] == "UNKNOWN"
    assert stages["reconciliation"]["state_publication"] == "unchanged"
    assert bank._store.snapshot() == after and len(provider.requests) == 2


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
