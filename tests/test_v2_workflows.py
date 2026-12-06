from datetime import UTC, datetime, timedelta

import pytest

from app.v2.amount_normalization import normalize_amount
from app.v2.banking import AuthorizedExecution, ExecutionStatus
from app.v2.banking_fixtures import (
    ALI, HOUSING_LOAN, MAIN_ACCOUNT, MAIN_CARD, MARRIAGE_INSTALLMENT, MARRIAGE_LOAN, PAID_INSTALLMENT,
    PRIMARY_CUSTOMER, SALARY_ACCOUNT, SALARY_CARD, SAVINGS_ACCOUNT, SECOND_CUSTOMER, Scenario, make_bank_seed,
)
from app.v2.banking_simulator import BankingSimulator
from app.v2.banking_models import SimulatorPolicy, TransferPolicy
from app.v2.banking_store import BankingDataStore
from app.v2.contracts import AgentRequest, ErrorCategory, RequestContext, StructuredError
from app.v2.playground_evidence import validate_playground_evidence
from app.v2.reference_resolution import NeedInput, Reference, require_reference
from app.v2.response_generator import render_response
from app.v2.state import ConfirmationState, TaskState, TaskStatus
from app.v2.tool_composition import (
    BalanceTool, CancelTaskTool, ConfirmTaskTool, InstallmentPaymentTool, LoanInquiryTool, MoneyTransferTool, UpdateTaskTool,
    ConversationTool, build_tool_registry,
)
from app.v2.tools import TaskReferenceInput, ToolResult, ToolResultStatus, initial_registry
from app.v2.workflows import VerifiedApproval, WorkflowResult


def request(number=1, *, session="SYN-SESSION-1", customer=PRIMARY_CUSTOMER, reply=None):
    return RequestContext(request_id=f"SYN-REQUEST-{number}", session_id=session, customer_id=customer,
                          reply_to_message_id=reply)


def invoke(registry, name, payload, *, number=1, task=None, scope=None, **trusted):
    tool = registry.get(name)
    return tool.invoke(payload, scope or request(number), call_id=f"SYN-CALL-{number}", task=task, **trusted)


def bank_and_tools(scenario=Scenario.NORMAL):
    store = BankingDataStore(make_bank_seed(scenario))
    bank = BankingSimulator(store, scenario=scenario)
    return bank, store, build_tool_registry(bank)


@pytest.mark.parametrize(("kind", "reply"), [
    ("GREETING", "سلام! ممنون، خوبم. 😊 چطور می‌تونم کمکتون کنم؟"),
    ("GRATITUDE", "خواهش می‌کنم!"),
    ("FAREWELL", "خداحافظ! روز خوبی داشته باشید."),
    ("INTRODUCTION", "من نیوشا، دستیار بانکی شما هستم."),
    ("CAPABILITIES", "در محیط آزمایشی می‌تونم در این موارد کمک کنم: استعلام موجودی حساب و کارت، "
                     "انتقال وجه، پرداخت قسط، استعلام وام و اقساط."),
])
def test_conversation_workflow_uses_only_validated_type_and_registry_metadata(kind, reply):
    class UntouchableBank:
        def __getattr__(self, name):
            pytest.fail(f"Conversation unexpectedly accessed banking: {name}")

    registry = build_tool_registry(UntouchableBank())
    assert isinstance(registry.get("conversation"), ConversationTool)
    outcome = invoke(registry, "conversation", {"type": kind})
    assert outcome.result.data.model_dump(mode="json") == {"kind": "conversation", "type": kind, "text": reply}
    assert outcome.result.status == ToolResultStatus.COMPLETED
    assert outcome.proposed_task is outcome.result.task_id is outcome.prepared_summary is None
    assert not outcome.result.required_inputs


def prepare_transfer(registry, **changes):
    fields = {"amount": "۲۰ هزار تومان", "recipient": "علی", "source": "حساب اصلی",
              "transfer_method": "INTERNAL_TRANSFER"}
    return invoke(registry, "money_transfer", fields | changes, new_task_id="SYN-TASK-1")


def test_declared_account_alias_ambiguity_clarifies_without_reading_balance():
    seed = make_bank_seed()
    seed.accounts[MAIN_ACCOUNT] = seed.accounts[MAIN_ACCOUNT].model_copy(
        update={"reference_aliases": ("پس انداز",)},
    )
    bank = BankingSimulator(BankingDataStore(seed))
    result = invoke(build_tool_registry(bank), "balance", {"source_reference": "پس انداز"},
                    new_task_id="SYN-AMBIGUOUS-ACCOUNT")
    question = result.result.required_inputs[0]
    assert question.reason == "AMBIGUOUS_REFERENCE"
    assert {option.value for option in question.options} == {MAIN_ACCOUNT, SAVINGS_ACCOUNT}
    assert result.result.data is None


def issue_test_approval(prepared, *, number=2):
    """Test-only example of the trusted presentation/approval boundary deferred to V2.4."""
    task = prepared.proposed_task
    at = datetime(2026, 1, 2, tzinfo=UTC)
    scope = request(number, reply="SYN-SUMMARY-1")
    binding = ConfirmationState(
        confirmation_id=f"SYN-APPROVAL-{number}", customer_id=task.customer_id, session_id=task.session_id,
        task_id=task.task_id, task_revision=task.revision + 1, assistant_message_id="SYN-SUMMARY-1",
        prepared_operation=task.prepared_operation, presented_at=at, expires_at=at + timedelta(minutes=5),
    )
    committed = TaskState.model_validate({**task.model_dump(), "revision": binding.task_revision, "confirmation": binding})
    approval = VerifiedApproval(binding=binding, approval_request_id=scope.request_id, approved_at=at + timedelta(seconds=1))
    grant = AuthorizedExecution(
        customer_id=scope.customer_id, session_id=scope.session_id, approval_reference=binding.confirmation_id,
        idempotency_key=f"SYN-EXECUTION-{number}", operation=binding.prepared_operation,
    )
    return committed, scope, approval, grant


# Keep the fixture helper out of pytest collection.


@pytest.mark.parametrize(("raw", "status", "rial"), [
    ("۲۰ هزار تومان", "RESOLVED", 200000), ("20 میلیون تومان", "RESOLVED", 200000000),
    ("٢٠ هزار ریال", "RESOLVED", 20000), ("20 تومن", "AMBIGUOUS_SCALE", None),
    ("20", "MISSING_UNIT", None), ("-20 تومان", "INVALID", None),
    ("بیست هزار تومان", "MENTIONED", None), ("۲۰ هزار تومان یا ۳۰ هزار تومان", "MENTIONED", None),
])
def test_amount_normalization(raw, status, rial):
    amount = normalize_amount(raw)
    assert (amount.raw, amount.status, amount.amount_rial) == (raw, status, rial)


def test_registry_reuses_definitions_and_does_not_touch_banking_state():
    _, store, registry = bank_and_tools()
    before = store.snapshot()
    assert [type(tool) for tool in registry.tools()] == [
        BalanceTool, MoneyTransferTool, InstallmentPaymentTool, LoanInquiryTool, UpdateTaskTool, ConfirmTaskTool, CancelTaskTool,
        ConversationTool,
    ]
    assert registry.definitions() == initial_registry().definitions()
    assert store.snapshot() == before


@pytest.mark.parametrize(("arguments", "field", "expected"), [
    ({"query_type": "LIST_LOANS"}, "count", 2),
    ({"query_type": "COUNT_LOANS"}, "count", 2),
    ({"query_type": "LIST_OUTSTANDING_LOANS"}, "count", 2),
    ({"query_type": "COUNT_OUTSTANDING_LOANS"}, "count", 2),
    ({"query_type": "TOTAL_DEBT"}, "debt_rial", 5_700_000_000),
    ({"query_type": "LOAN_DEBT", "loan_reference": "وام ازدواجم"}, "debt_rial", 1_200_000_000),
    ({"query_type": "LOAN_DEBT", "loan_reference": "وام مسکنم"}, "debt_rial", 4_500_000_000),
    ({"query_type": "LIST_INSTALLMENTS", "loan_reference": "وام مسکنم"}, "count", 2),
    ({"query_type": "COUNT_INSTALLMENTS", "installment_status": "PAID"}, "count", 1),
    ({"query_type": "COUNT_INSTALLMENTS", "installment_status": "UNPAID"}, "count", 4),
    ({"query_type": "COUNT_INSTALLMENTS", "loan_reference": "وام ازدواجم", "installment_status": "UNPAID"}, "count", 2),
])
def test_loan_inquiries_use_scoped_records_without_writes(arguments, field, expected):
    _, store, registry = bank_and_tools()
    before = store.snapshot()
    out = invoke(registry, "loan_inquiry", arguments, new_task_id="INQUIRY")
    assert out.result.status == ToolResultStatus.COMPLETED
    assert getattr(out.result.data, field) == expected
    assert out.result.confirmation is None and out.prepared_summary is None
    assert out.proposed_task.execution is None and store.snapshot() == before
    denied = invoke(registry, "confirm_task", {"task_id": "INQUIRY"}, task=out.proposed_task)
    assert denied.result.error.code == "CONFIRMATION_NOT_APPLICABLE"
    assert store.snapshot() == before


def test_inquiry_clarifies_ambiguous_date_and_reads_paid_details():
    _, _, registry = bank_and_tools()
    pending = invoke(registry, "loan_inquiry", {
        "query_type": "INSTALLMENT_DETAILS", "installment_reference": "2026-02-01",
    }, new_task_id="INQUIRY")
    question, = pending.result.required_inputs
    assert question.reason == "AMBIGUOUS_REFERENCE"
    assert {option.value for option in question.options} == {MARRIAGE_INSTALLMENT, HOUSING_INSTALLMENT}
    clarified = invoke(registry, "loan_inquiry", {"task_id": "INQUIRY", "installment_reference": HOUSING_INSTALLMENT},
                       task=pending.proposed_task, number=2)
    row, = clarified.result.data.installments
    assert (row.loan_label, row.amount_rial, row.due_date.isoformat()) == ("وام مسکن", 70_000_000, "2026-02-01")
    paid = invoke(registry, "loan_inquiry", {
        "query_type": "INSTALLMENT_DETAILS", "loan_reference": "وام ازدواج", "installment_reference": PAID_INSTALLMENT,
    }, new_task_id="PAID-INQUIRY")
    assert paid.result.data.installments[0].status == "PAID"
    following = invoke(registry, "loan_inquiry", {
        "query_type": "NEXT_UNPAID_INSTALLMENT", "loan_reference": "وام ازدواجم",
    }, new_task_id="NEXT-INQUIRY")
    row, = following.result.data.installments
    assert (row.status, row.amount_rial, row.due_date.isoformat()) == ("UNPAID", 30_000_000, "2026-02-01")


def test_inquiry_clarifies_unknown_and_ambiguous_loans_and_preserves_task_scope():
    seed = make_bank_seed()
    seed.loans[HOUSING_LOAN] = seed.loans[HOUSING_LOAN].model_copy(update={"reference_aliases": ("وام مشترک",)})
    seed.loans[MARRIAGE_LOAN] = seed.loans[MARRIAGE_LOAN].model_copy(update={"reference_aliases": ("وام مشترک",)})
    registry = build_tool_registry(BankingSimulator(BankingDataStore(seed)))
    for reference, reason in ((None, "MISSING_REFERENCE"), ("وام ناشناس", "NO_MATCH"),
                              ("وام مشترک", "AMBIGUOUS_REFERENCE")):
        result = invoke(registry, "loan_inquiry", {"query_type": "LOAN_DEBT", "loan_reference": reference},
                        new_task_id="INQUIRY")
        pending, = result.result.required_inputs
        assert pending.reason == reason
        assert {choice.value for choice in pending.options} == {MARRIAGE_LOAN, HOUSING_LOAN}
    foreign = invoke(registry, "loan_inquiry", {"task_id": "INQUIRY", "loan_reference": MARRIAGE_LOAN},
                     task=result.proposed_task, scope=request(customer=SECOND_CUSTOMER))
    assert foreign.result.error.code == "TASK_UNAVAILABLE"
    owner = invoke(registry, "loan_inquiry", {"query_type": "TOTAL_DEBT"}, new_task_id="SECOND-READ",
                   scope=request(customer=SECOND_CUSTOMER))
    assert owner.result.data.debt_rial == 20_000_000


def test_empty_and_fully_settled_loan_inquiries():
    seed = make_bank_seed()
    settled = seed.loans[MARRIAGE_LOAN].model_copy(update={"remaining_debt_rial": 0, "status": "CLOSED"})
    seed.loans = {}
    seed.installments = {}
    seed.transactions = {}
    seed.idempotency = {}
    for loans, expected_count in (({}, 0), ({MARRIAGE_LOAN: settled}, 1)):
        bank = BankingSimulator(BankingDataStore(seed.model_copy(update={"loans": loans})))
        registry = build_tool_registry(bank)
        for query, count in (("LIST_LOANS", expected_count), ("COUNT_OUTSTANDING_LOANS", 0),
                             ("NEXT_UNPAID_INSTALLMENT", 0)):
            result = invoke(registry, "loan_inquiry", {"query_type": query}, new_task_id="INQUIRY")
            assert result.result.data.count == count


def test_loan_inquiry_supports_amendment_and_cancellation_without_financial_state():
    _, store, registry = bank_and_tools()
    before = store.snapshot()
    pending = invoke(registry, "loan_inquiry", {
        "query_type": "LOAN_DEBT", "loan_reference": "وام ناشناس",
    }, new_task_id="INQUIRY")
    task = pending.proposed_task
    amendment = invoke(registry, "update_task", {"task_id": task.task_id, "changes": {
        "tool": "loan_inquiry", "loan_reference": "وام ازدواج",
    }}, task=task, number=2)
    assert amendment.result.data.loan_inquiry.debt_rial == 1_200_000_000
    assert amendment.proposed_task.status == TaskStatus.COMPLETED and amendment.result.confirmation is None
    cancelled = invoke(registry, "cancel_task", {"task_id": task.task_id}, task=task, number=3)
    assert cancelled.proposed_task.status == TaskStatus.CANCELLED
    assert store.snapshot() == before


@pytest.mark.parametrize("reference", ["حساب اصلی", "كارت اصلي", MAIN_CARD])
def test_balance_resolution_and_actual_read(reference):
    _, store, registry = bank_and_tools()
    before = store.snapshot()
    missing = invoke(registry, "balance", {}, new_task_id="SYN-BALANCE")
    assert missing.result.status == ToolResultStatus.NEEDS_INPUT
    result = invoke(registry, "balance", {"source_reference": reference}, number=2, task=missing.proposed_task)
    assert result.result.data.balance_rial == 250_000_000
    assert result.proposed_task.status == TaskStatus.COMPLETED
    assert result.expected_task_revision == missing.proposed_task.revision
    assert store.snapshot() == before


@pytest.mark.parametrize(("scope", "total", "resources", "unique"), [
    ("account", 1_170_000_000, 3, 3),
    ("card", 370_000_000, 3, 2),
    ("combined", 1_170_000_000, 6, 3),
])
def test_aggregate_balances_deduplicate_cards_and_preserve_accounts_without_cards(scope, total, resources, unique):
    seed = make_bank_seed()
    del seed.cards["SYN-CARD-SAVINGS"]
    seed.cards["SYN-CARD-MAIN-ALT"] = seed.cards[MAIN_CARD].model_copy(update={
        "card_id": "SYN-CARD-MAIN-ALT", "alias": "کارت دوم",
    })
    store = BankingDataStore(seed)
    registry = build_tool_registry(BankingSimulator(store))
    before = store.snapshot()
    for query in ("TOTAL", "LIST"):
        done = invoke(registry, "balance", {"query_type": query, "source_type": scope}, new_task_id="AGGREGATE")
        result = done.result.data
        assert (result.balance_rial, result.resource_count, result.unique_account_count) == (total, resources, unique)
        assert result.excluded_resource_count == 0 and done.result.confirmation is None
        assert len(result.items) == (unique if query == "LIST" else 0)
        if query == "LIST":
            assert sum(item.balance_rial for item in result.items) == total
    assert store.snapshot() == before


def test_aggregate_reports_unavailable_resources_and_rejects_conflicting_fields():
    _, _, registry = bank_and_tools(Scenario.RESTRICTED_ACCESS)
    result = invoke(registry, "balance", {"query_type": "TOTAL", "source_type": "card"}, new_task_id="AGGREGATE")
    assert result.result.data.resource_count == 1 and result.result.data.excluded_resource_count == 2
    assert "در دسترس نیست" in render_response("request", "message", [result], []).message
    foreign = invoke(registry, "balance", {"query_type": "TOTAL"}, new_task_id="SECOND",
                     scope=request(customer=SECOND_CUSTOMER))
    assert foreign.result.data.balance_rial == 80_000_000
    seed = make_bank_seed()
    seed.cards.clear()
    empty = invoke(build_tool_registry(BankingSimulator(BankingDataStore(seed))), "balance",
                   {"query_type": "LIST", "source_type": "card"}, new_task_id="EMPTY")
    assert empty.result.data.balance_rial == 0 and not empty.result.data.items
    for arguments in ({"query_type": "LIST", "source_reference": "حساب اصلی"},
                      {"query_type": "SINGLE", "source_type": "combined"}):
        rejected = invoke(registry, "balance", arguments, new_task_id="REJECTED")
        assert rejected.result.error.code == "INVALID_BALANCE_QUERY"


def test_balance_amendment_replaces_pending_resource_with_aggregate_scope():
    _, _, registry = bank_and_tools()
    pending = invoke(registry, "balance", {"source_reference": "حساب ناشناس"}, new_task_id="AMEND")
    amended = invoke(registry, "update_task", {"task_id": "AMEND", "changes": {
        "tool": "balance", "query_type": "LIST", "source_type": "combined",
    }}, task=pending.proposed_task, number=2)
    assert amended.result.data.balance.balance_rial == 1_170_000_000
    assert amended.proposed_task.data.source_reference is None and not amended.result.confirmation


@pytest.mark.parametrize(("method", "eligible", "opposite", "question"), [
    ("CARD_TO_CARD", {SALARY_CARD}, "حساب حقوق", "از کدام کارت انتقال دهم؟"),
    ("PAYA", {MAIN_ACCOUNT, SALARY_ACCOUNT}, "کارت حقوق", "از کدام حساب انتقال دهم؟"),
    ("SATNA", {MAIN_ACCOUNT, SALARY_ACCOUNT}, "کارت حقوق", "از کدام حساب انتقال دهم؟"),
    ("INTERNAL_TRANSFER", {MAIN_ACCOUNT, SALARY_ACCOUNT}, "کارت حقوق", "از کدام حساب انتقال دهم؟"),
])
def test_transfer_asks_only_for_eligible_funding_and_never_converts_reference(method, eligible, opposite, question):
    _, store, registry = bank_and_tools(Scenario.RESTRICTED_ACCESS)
    before = store.snapshot()
    collecting = prepare_transfer(registry, transfer_method=method, source=None)
    pending, = collecting.result.required_inputs
    assert {option.value for option in pending.options} == eligible
    assert render_response("request", "message", [collecting], []).message == question
    rejected = invoke(registry, "money_transfer", {"source": opposite}, task=collecting.proposed_task, number=2)
    pending, = rejected.result.required_inputs
    assert pending.reason == "INCOMPATIBLE_FUNDING_SOURCE"
    assert {option.value for option in pending.options} == eligible
    assert rejected.proposed_task.data.source is None and rejected.prepared_summary is None
    assert render_response("request", "message", [rejected], []).message == (
        "نوع مبدأ با روش انتقال سازگار نیست. " + question
    )
    assert store.snapshot() == before


def test_limit_uses_effective_policy_and_allows_explicit_amount_correction():
    store = BankingDataStore(make_bank_seed())
    policy = SimulatorPolicy(card_to_card=TransferPolicy(limit_rial=7_654_321, fee_rial=123))
    registry = build_tool_registry(BankingSimulator(store, policy=policy))
    before = store.snapshot()
    limited = prepare_transfer(registry, transfer_method="CARD_TO_CARD", source=None, amount="۷۶۵۴۳۲۲ ریال")
    pending, = limited.result.required_inputs
    task = limited.proposed_task
    assert (pending.field, pending.reason, pending.options) == ("amount", "TRANSFER_LIMIT", [])
    assert task.data.amount == "۷۶۵۴۳۲۲ ریال" and task.data.recipient == "علی" and task.data.source is None
    assert task.status == TaskStatus.COLLECTING_INFORMATION and task.prepared_operation is None
    assert limited.result.error.transfer_limit_rial == policy.card_to_card.limit_rial
    assert render_response("request", "message", [limited], []).message == (
        "سقف این روش انتقال 7,654,321 ریال است. لطفاً مبلغ یا روش انتقال را اصلاح کنید."
    )
    corrected = invoke(registry, "update_task", {"task_id": task.task_id, "changes": {
        "tool": "money_transfer", "amount": "۷۶۵۴۳۲۱ ریال",
    }}, task=task, number=2)
    assert corrected.result.required_inputs[0].field == "source"
    assert corrected.proposed_task.data.amount == "۷۶۵۴۳۲۱ ریال"
    assert corrected.prepared_summary is None and store.snapshot() == before


@pytest.mark.parametrize(("code", "message"), [
    ("INSUFFICIENT_FUNDS", "موجودی برای پرداخت مبلغ و کارمزد کافی نیست."),
    ("ACCOUNT_RESTRICTED", "حساب موردنظر برای این عملیات در دسترس نیست."),
    ("CARD_BLOCKED", "کارت موردنظر برای این عملیات در دسترس نیست."),
    ("INVALID_DESTINATION", "مقصد انتقال معتبر نیست یا در دسترس نیست."),
    ("INVALID_AMOUNT", "مبلغ انتقال معتبر نیست. مبلغ مثبت و دقیق را وارد کنید."),
    ("INSTALLMENT_ALREADY_PAID", "این قسط قبلاً پرداخت شده است."),
    ("SERVICE_UNAVAILABLE", "سرویس بانکی در حال حاضر در دسترس نیست."),
    ("UNRECOGNIZED_FAILURE", "انجام این کار با خطا روبه‌رو شد."),
])
def test_renderer_localizes_allowlisted_errors_without_using_internal_text(code, message):
    error = StructuredError(category=ErrorCategory.BUSINESS_ERROR, code=code, message="internal diagnostic")
    outcome = WorkflowResult(result=ToolResult(
        call_id="call", tool="money_transfer", status=ToolResultStatus.REJECTED, error=error,
    ))
    assert render_response("request", "message", [outcome], []).message == message


def test_transfer_ambiguous_amount_and_recipient_require_choices():
    _, store, registry = bank_and_tools(Scenario.AMBIGUOUS_DATA)
    before = store.snapshot()
    first = prepare_transfer(registry, amount="20 تومن")
    assert first.result.status == ToolResultStatus.NEEDS_CLARIFICATION
    assert [option.label for option in first.result.required_inputs[0].options] == [
        "۲۰ هزار تومان", "۲۰ میلیون تومان",
    ]
    rejected = invoke(registry, "money_transfer", {"amount": "30 هزار تومان"}, number=2, task=first.proposed_task)
    assert rejected.result.error.code == "AMENDMENT_REQUIRED" and rejected.proposed_task is None
    second = invoke(registry, "money_transfer", {"amount": "۲۰ هزار تومان", "source": None}, number=3,
                    task=first.proposed_task)
    assert second.result.required_inputs[0].reason == "AMBIGUOUS_REFERENCE"
    assert len(second.result.required_inputs[0].options) == 2
    chosen = invoke(registry, "money_transfer", {"recipient": ALI}, number=4, task=second.proposed_task)
    assert chosen.result.status == ToolResultStatus.NEEDS_CONFIRMATION
    assert chosen.proposed_task.data.source == "حساب اصلی"
    assert chosen.prepared_summary.operation.arguments.amount_rial == 200000
    assert chosen.result.confirmation.confirmation_id is None
    assert chosen.proposed_task.confirmation is None
    assert store.snapshot() == before


def test_ambiguous_loan_alias_offers_customer_scoped_choices():
    seed = make_bank_seed(Scenario.NORMAL)
    seed.loans[HOUSING_LOAN] = seed.loans[HOUSING_LOAN].model_copy(
        update={"alias": seed.loans[MARRIAGE_LOAN].alias},
    )
    store = BankingDataStore(seed)
    registry = build_tool_registry(BankingSimulator(store))
    before = store.snapshot()
    result = invoke(registry, "installment_payment", {"loan_reference": seed.loans[MARRIAGE_LOAN].alias},
                    new_task_id="SYN-LOAN-TASK")
    pending = result.result.required_inputs[0]
    assert pending.field == "loan_reference"
    assert {choice.value for choice in pending.options} == {MARRIAGE_LOAN, HOUSING_LOAN}
    assert store.snapshot() == before


def test_installment_uses_authoritative_amount_and_prepares_without_mutation():
    _, store, registry = bank_and_tools()
    before = store.snapshot()
    first = invoke(registry, "installment_payment", {"loan_reference": "وام ازدواج"}, new_task_id="SYN-INSTALLMENT-TASK")
    assert first.result.required_inputs[0].field == "installment_reference"
    assert PAID_INSTALLMENT not in {choice.value for choice in first.result.required_inputs[0].options}
    paid = invoke(registry, "installment_payment", {"installment_reference": PAID_INSTALLMENT}, number=2,
                  task=first.proposed_task)
    assert paid.result.error.code == "INSTALLMENT_ALREADY_PAID"
    prepared = invoke(registry, "installment_payment", {
        "installment_reference": MARRIAGE_INSTALLMENT, "source_reference": "حساب اصلی",
    }, number=3, task=first.proposed_task)
    assert prepared.result.status == ToolResultStatus.NEEDS_CONFIRMATION
    assert prepared.prepared_summary.operation.arguments.amount_rial == 30_000_000
    assert store.snapshot() == before
    task, scope, approval, grant = issue_test_approval(prepared, number=4)
    result = invoke(registry, "confirm_task", {"task_id": task.task_id}, number=4,
                    task=task, scope=scope, approval=approval, authorization=grant)
    assert result.result.data.execution.status == ExecutionStatus.SUCCEEDED
    assert store.snapshot().installments[MARRIAGE_INSTALLMENT].status == "PAID"
    assert store.snapshot().loans[MARRIAGE_LOAN].remaining_debt_rial == 1_170_000_000
    after_payment = store.snapshot()
    debt = invoke(registry, "loan_inquiry", {
        "query_type": "LOAN_DEBT", "loan_reference": MARRIAGE_LOAN,
    }, number=5, new_task_id="UPDATED-DEBT")
    remaining = invoke(registry, "loan_inquiry", {
        "query_type": "COUNT_INSTALLMENTS", "loan_reference": MARRIAGE_LOAN, "installment_status": "UNPAID",
    }, number=6, new_task_id="UPDATED-COUNT")
    paid = invoke(registry, "loan_inquiry", {
        "query_type": "COUNT_INSTALLMENTS", "installment_status": "PAID",
    }, number=7, new_task_id="UPDATED-PAID-COUNT")
    assert debt.result.data.debt_rial == 1_170_000_000
    assert remaining.result.data.count == 1 and paid.result.data.count == 2
    assert store.snapshot() == after_payment


def test_confirmation_requires_both_matching_trusted_inputs():
    bank, store, registry = bank_and_tools()
    prepared = prepare_transfer(registry)
    task, scope, approval, grant = issue_test_approval(prepared)
    before = store.snapshot()
    for trusted in ({}, {"approval": approval}, {"authorization": grant},
                    {"approval": approval, "authorization": grant.model_copy(update={"approval_reference": "OTHER"})}):
        result = invoke(registry, "confirm_task", {"task_id": task.task_id}, number=2, task=task, scope=scope, **trusted)
        assert result.result.error.code == "CONFIRMATION_REQUIRED"
    assert store.snapshot() == before
    authorized = {"approval": approval, "authorization": grant}
    complete = invoke(registry, "confirm_task", {"task_id": task.task_id}, number=2, task=task, scope=scope, **authorized)
    assert complete.result.tool == "confirm_task" and complete.proposed_task.status == TaskStatus.COMPLETED
    assert bank.get_account_balance(request(), MAIN_ACCOUNT) == 249_800_000
    updated = invoke(registry, "balance", {"query_type": "TOTAL", "source_type": "account"},
                     number=3, new_task_id="UPDATED-TOTAL")
    assert updated.result.data.balance_rial == 1_169_800_000
    replay = invoke(registry, "confirm_task", {"task_id": task.task_id}, number=2, task=task, scope=scope, **authorized)
    assert replay.result.data.execution == complete.result.data.execution
    assert len(store.snapshot().transactions) == len(before.transactions) + 1


def test_material_amendment_invalidates_old_approval_and_cancel_is_safe():
    _, store, registry = bank_and_tools()
    task, scope, approval, grant = issue_test_approval(prepare_transfer(registry))
    amended = invoke(registry, "update_task", {"task_id": task.task_id, "changes": {
        "tool": "money_transfer", "amount": "۳۰ هزار تومان",
    }}, number=3, task=task)
    draft = amended.proposed_task
    assert draft.confirmation is None and draft.prepared_operation != task.prepared_operation
    assert draft.data.recipient == task.data.recipient and draft.data.source == task.data.source
    assert amended.expected_task_revision == task.revision
    before = store.snapshot()
    stale = invoke(registry, "confirm_task", {"task_id": draft.task_id}, number=2,
                   task=draft, scope=scope, approval=approval, authorization=grant)
    assert stale.result.error.code == "CONFIRMATION_REQUIRED"
    cancelled = invoke(registry, "cancel_task", {"task_id": draft.task_id}, number=4, task=draft)
    assert cancelled.proposed_task.status == TaskStatus.CANCELLED and cancelled.proposed_task.prepared_operation is None
    repeated = invoke(registry, "cancel_task", {"task_id": draft.task_id}, number=5, task=cancelled.proposed_task)
    assert repeated.result.error.code == "INVALID_TASK_STATUS"
    assert store.snapshot() == before


def test_unknown_execution_and_foreign_task_are_not_changed_or_cancelled():
    _, store, registry = bank_and_tools(Scenario.TRANSACTION_TIMEOUT)
    task, scope, approval, grant = issue_test_approval(prepare_transfer(registry))
    foreign = invoke(registry, "cancel_task", {"task_id": task.task_id}, task=task,
                     scope=request(customer=SECOND_CUSTOMER))
    assert foreign.result.error.code == "TASK_UNAVAILABLE" and foreign.result.task_id is None
    unknown = invoke(registry, "confirm_task", {"task_id": task.task_id}, number=2,
                     task=task, scope=scope, approval=approval, authorization=grant)
    assert unknown.result.data.execution.status == ExecutionStatus.UNKNOWN
    assert unknown.result.status == ToolResultStatus.RECONCILIATION_REQUIRED
    assert unknown.proposed_task.status == TaskStatus.RECONCILIATION_REQUIRED
    before = store.snapshot()
    refused = invoke(registry, "cancel_task", {"task_id": task.task_id}, number=3, task=unknown.proposed_task)
    assert refused.result.error.code == "INVALID_TASK_STATUS"
    assert store.snapshot() == before


def test_prepared_operation_still_requires_field_evidence_at_confirmation():
    _, _, registry = bank_and_tools()
    task, scope, _, _ = issue_test_approval(prepare_transfer(registry))
    reply = AgentRequest(context=scope, message="تأیید")
    args = TaskReferenceInput(task_id=task.task_id)
    issue = validate_playground_evidence(reply, "confirm_task", args, task)
    assert issue.code == "UNRESOLVED_SEMANTIC_EVIDENCE"


@pytest.mark.parametrize("reference, source_type, entity, method", [
    ("کارت حقوقم", "card", "SYN-CARD-SALARY", "possessive"),
    ("کارت حقوق من", "card", "SYN-CARD-SALARY", "possessive"),
    ("کارت حقوقی", "card", "SYN-CARD-SALARY", "label_or_alias"),
    ("حساب اصلی‌ام", "account", MAIN_ACCOUNT, "possessive"),
    ("حساب پس اندازم", "account", SAVINGS_ACCOUNT, "possessive"),
    ("كارت حقوق", "card", "SYN-CARD-SALARY", "label_or_alias"),
    ("SYN-****-۰۲", "card", "SYN-CARD-SALARY", "label_or_alias"),
    ("SYN-CARD-SALARY", "card", "SYN-CARD-SALARY", "identifier"),
])
def test_controlled_source_reference_variants(reference, source_type, entity, method):
    _, store, registry = bank_and_tools()
    before = store.snapshot()
    result = invoke(registry, "balance", {"source_type": source_type, "source_reference": reference},
                    new_task_id="SYN-SOURCE")
    assert result.result.status == ToolResultStatus.COMPLETED
    resolved, = result.reference_resolutions
    assert (resolved.effective_reference, resolved.entity_id, resolved.match_method) == (reference, entity, method)
    assert result.proposed_task.data.source_reference == reference
    assert store.snapshot() == before


@pytest.mark.parametrize(("reference", "scope", "entity", "method", "steps"), [
    ("حساب حقوقی", "account", SALARY_ACCOUNT, "label_or_alias", []),
    ("حقوقی", "account", SALARY_ACCOUNT, "scoped_short", []),
    ("حقوقم", "account", SALARY_ACCOUNT, "scoped_possessive", ["scoped_short", "possessive"]),
    ("حقوقیم", "account", SALARY_ACCOUNT, "scoped_possessive", ["scoped_short", "possessive"]),
    ("حقوقیمو", "account", SALARY_ACCOUNT, "scoped_informal_possessive", ["scoped_short", "informal_possessive"]),
    ("حساب حقوقیمو", "account", SALARY_ACCOUNT, "informal_possessive", []),
    ("کارت حقوقیمو", "card", SALARY_CARD, "informal_possessive", []),
    ("اصلی", "account", MAIN_ACCOUNT, "scoped_short", []),
    ("اصلیم", "account", MAIN_ACCOUNT, "scoped_possessive", ["scoped_short", "possessive"]),
    ("اصلیمو", "account", MAIN_ACCOUNT, "scoped_informal_possessive", ["scoped_short", "informal_possessive"]),
    ("حساب اصلیامو", "account", MAIN_ACCOUNT, "informal_possessive", []),
    ("پس انداز", "account", SAVINGS_ACCOUNT, "label_or_alias", []),
    ("پس‌اندازم", "account", SAVINGS_ACCOUNT, "possessive", []),
    ("پس‌اندازمو", "account", SAVINGS_ACCOUNT, "informal_possessive", []),
    ("حساب\tحقوقی‌مو", "account", SALARY_ACCOUNT, "informal_possessive", []),
    ("حقوقي‌مو", "card", SALARY_CARD, "scoped_informal_possessive", ["scoped_short", "informal_possessive"]),
])
def test_balance_composes_authoritative_reference_forms(reference, scope, entity, method, steps):
    _, store, registry = bank_and_tools()
    before = store.snapshot()
    result = invoke(registry, "balance", {"source_type": scope, "source_reference": reference}, new_task_id="SYN-COMPOSED")
    resolved, = result.reference_resolutions
    assert result.result.status == ToolResultStatus.COMPLETED
    assert (resolved.effective_reference, resolved.entity_id, resolved.match_method) == (reference, entity, method)
    assert resolved.comparison_operations == steps
    assert store.snapshot() == before


def test_exact_id_label_and_alias_do_not_initialize_hazm_in_resolver(monkeypatch):
    def unexpected():
        pytest.fail("Exact comparisons should not request Hazm")

    monkeypatch.setattr("app.v2.reference_resolution.load_persian_text", unexpected)
    _, _, registry = bank_and_tools()
    for reference in (SALARY_ACCOUNT, "حساب حقوق", "حساب حقوقی"):
        result = invoke(registry, "balance", {"source_type": "account", "source_reference": reference},
                        new_task_id="SYN-EXACT")
        assert result.reference_resolutions[0].entity_id == SALARY_ACCOUNT
    masked = invoke(registry, "balance", {"source_type": "card", "source_reference": "SYN-****-۰۲"},
                    new_task_id="SYN-MASK")
    assert masked.reference_resolutions[0].entity_id == SALARY_CARD


def test_composed_match_does_not_override_restricted_alias_or_exact_id():
    seed = make_bank_seed(Scenario.RESTRICTED_ACCESS)
    seed.accounts[SAVINGS_ACCOUNT] = seed.accounts[SAVINGS_ACCOUNT].model_copy(
        update={"reference_aliases": ("حقوقیم", SALARY_ACCOUNT)},
    )
    registry = build_tool_registry(BankingSimulator(BankingDataStore(seed), scenario=Scenario.RESTRICTED_ACCESS))
    ambiguous = invoke(registry, "balance", {"source_type": "account", "source_reference": "حقوقیم"},
                       new_task_id="SYN-COMPOSED-COLLISION")
    assert ambiguous.reference_resolutions[0].status == "AMBIGUOUS_REFERENCE"
    assert [option.value for option in ambiguous.result.required_inputs[0].options] == [SALARY_ACCOUNT]
    exact = invoke(registry, "balance", {"source_type": "account", "source_reference": SALARY_ACCOUNT},
                   new_task_id="SYN-EXACT-WINS")
    assert exact.reference_resolutions[0].match_method == "identifier"
    assert exact.reference_resolutions[0].entity_id == SALARY_ACCOUNT


@pytest.mark.parametrize("source", ["حساب حقوقی", "حساب حقوقیمو", "حقوقیم"])
def test_balance_alias_and_composition_do_not_expand_financial_funding(source):
    _, store, registry = bank_and_tools()
    before = store.snapshot()
    transfer = prepare_transfer(registry, source=source)
    installment = invoke(registry, "installment_payment", {
        "loan_reference": "وام ازدواج",
        "installment_reference": before.installments[MARRIAGE_INSTALLMENT].due_date.isoformat(),
        "source_reference": source,
    }, new_task_id="SYN-NO-FINANCIAL-EXPANSION")
    for result in (transfer, installment):
        assert result.result.required_inputs[0].reason == "NO_MATCH"
        assert result.prepared_summary is None
    assert store.snapshot() == before


@pytest.mark.parametrize("reference, source_type", [
    ("کارت حقو", "card"),
    ("تجاری", "card"), ("حقوقمند", "account"), ("ناحقوقیمو", "account"),
    ("کارت حقوقم", "account"), ("حساب اصلی‌ام", "card"),
    ("SYN-****-02 من", "card"), ("SYN-CARD-OTHER", "card"),
])
def test_controlled_sources_leave_unsupported_references_unmatched(reference, source_type):
    _, _, registry = bank_and_tools()
    result = invoke(registry, "balance", {"source_type": source_type, "source_reference": reference},
                    new_task_id="SYN-UNMATCHED")
    assert result.result.data is None
    assert result.result.required_inputs[0].reason == "NO_MATCH"
    assert result.reference_resolutions[0].status == "NO_MATCH"


def test_generic_balance_reference_does_not_select_a_card():
    _, _, registry = bank_and_tools()
    result = invoke(registry, "balance", {"source_reference": "کارتم"}, new_task_id="SYN-GENERIC")
    assert result.result.data is None
    assert result.reference_resolutions[0].status == "GENERIC_REFERENCE"
    pending, = result.result.required_inputs
    assert pending.reason == "GENERIC_REFERENCE"
    assert {option.label for option in pending.options} == {"کارت اصلی", "کارت حقوق", "کارت پس انداز"}


def test_possessive_collision_includes_restricted_candidate_and_exact_id_still_wins():
    seed = make_bank_seed(Scenario.RESTRICTED_ACCESS)
    seed.accounts[MAIN_ACCOUNT] = seed.accounts[MAIN_ACCOUNT].model_copy(
        update={"reference_aliases": ("حساب اصلي", "حساب اصلی")},
    )
    seed.accounts[SAVINGS_ACCOUNT] = seed.accounts[SAVINGS_ACCOUNT].model_copy(
        update={"reference_aliases": ("حساب اصلیم",)},
    )
    registry = build_tool_registry(BankingSimulator(BankingDataStore(seed)))
    ambiguous = invoke(registry, "balance", {"source_reference": "حساب اصلیم"}, new_task_id="SYN-COLLISION")
    pending, = ambiguous.result.required_inputs
    assert pending.reason == "AMBIGUOUS_REFERENCE"
    assert [option.value for option in pending.options] == [MAIN_ACCOUNT]
    exact = invoke(registry, "balance", {"source_reference": MAIN_ACCOUNT}, new_task_id="SYN-EXACT")
    assert exact.result.status == ToolResultStatus.COMPLETED
    deduplicated = invoke(registry, "balance", {"source_reference": "حساب اصلی من"}, new_task_id="SYN-DEDUP")
    assert deduplicated.result.status == ToolResultStatus.COMPLETED
    blocked = invoke(registry, "balance", {"source_reference": "کارت اصلی من"}, new_task_id="SYN-BLOCKED")
    assert blocked.result.error is not None and blocked.result.data is None
    assert blocked.reference_resolutions[0].status == "INELIGIBLE_REFERENCE"


def test_financial_preparation_resolves_sources_and_loan_without_posting():
    _, store, registry = bank_and_tools()
    before = store.snapshot()
    transfer = prepare_transfer(registry, source="حساب اصلی‌ام")
    assert transfer.prepared_summary.operation.arguments.source_account_id == MAIN_ACCOUNT
    assert transfer.proposed_task.data.source == "حساب اصلی‌ام"
    recipient = prepare_transfer(registry, recipient="علیم")
    assert recipient.result.required_inputs[0].reason == "DESTINATION_DETAILS_REQUIRED"
    installment = invoke(registry, "installment_payment", {
        "loan_reference": "وام ازدواجم", "installment_reference": MARRIAGE_INSTALLMENT,
        "source_reference": "حساب اصلی من",
    }, new_task_id="SYN-LOAN")
    assert installment.prepared_summary.operation.arguments.loan_id == MARRIAGE_LOAN
    assert installment.proposed_task.data.loan_reference == "وام ازدواجم"
    assert store.snapshot() == before


def test_installment_date_accepts_digit_equivalence_and_rejects_possessive_variant():
    _, store, registry = bank_and_tools()
    due_date = store.snapshot().installments[MARRIAGE_INSTALLMENT].due_date.isoformat()
    persian_date = due_date.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
    result = invoke(registry, "installment_payment", {
        "loan_reference": "وام ازدواج", "installment_reference": persian_date, "source_reference": MAIN_ACCOUNT,
    }, new_task_id="SYN-DATE")
    assert result.prepared_summary.operation.arguments.installment_id == MARRIAGE_INSTALLMENT
    rejected = invoke(registry, "installment_payment", {
        "loan_reference": "وام ازدواج", "installment_reference": due_date + " من",
    }, new_task_id="SYN-BAD-DATE")
    assert rejected.result.required_inputs[0].reason == "NO_MATCH"


@pytest.mark.parametrize("scope,entity", [("card", "SYN-CARD-SALARY"), ("account", "SYN-ACCOUNT-SALARY")])
def test_short_salary_reference_requires_and_respects_scope(scope, entity):
    _, store, registry = bank_and_tools()
    before = store.snapshot()
    args = {"source_type": scope, "source_reference": "حقوق"}
    result = invoke(registry, "balance", args, new_task_id="SYN-SHORT")
    match, = result.reference_resolutions
    assert (match.entity_id, match.match_method, match.effective_reference) == (entity, "scoped_short", "حقوق")
    assert result.result.data.balance_rial == 120_000_000
    assert result.proposed_task.data.source_reference == "حقوق"
    unscoped = invoke(registry, "balance", {"source_reference": "حقوق"}, new_task_id="SYN-UNSCOPED")
    assert unscoped.result.required_inputs[0].reason == "NO_MATCH"
    assert store.snapshot() == before


def test_scoped_alias_and_exact_text_collision_include_restricted_candidate():
    seed = make_bank_seed(Scenario.RESTRICTED_ACCESS)
    seed.accounts[MAIN_ACCOUNT] = seed.accounts[MAIN_ACCOUNT].model_copy(update={
        "reference_aliases": ("حساب روزمره", "پس انداز"),
    })
    registry = build_tool_registry(BankingSimulator(BankingDataStore(seed)))
    result = invoke(registry, "balance", {"source_type": "account", "source_reference": "روزمره"},
                    new_task_id="SYN-ALIAS")
    assert result.reference_resolutions[0].match_method == "scoped_short"
    ambiguous = invoke(registry, "balance", {"source_type": "account", "source_reference": "پس انداز"},
                       new_task_id="SYN-COLLISION")
    pending, = ambiguous.result.required_inputs
    assert pending.reason == "AMBIGUOUS_REFERENCE"
    assert [option.value for option in pending.options] == [MAIN_ACCOUNT]
    exact = invoke(registry, "balance", {"source_type": "account", "source_reference": MAIN_ACCOUNT},
                   new_task_id="SYN-ID")
    assert exact.reference_resolutions[0].match_method == "identifier"


@pytest.mark.parametrize("recipient, status, method, pending", [
    ("علی", "RESOLVED", "label_or_alias", "transfer_method"),
    ("حساب علی", "RESOLVED", "destination_qualifier", "transfer_method"),
    ("کارت علی", "RESOLVED", "destination_qualifier", "transfer_method"),
    ("به کارت علی بزن", "RESOLVED", "destination_qualifier", "transfer_method"),
    ("به علی بزن", "RESOLVED", "label_or_alias", "transfer_method"),
    ("به حساب علی انتقال بده", "RESOLVED", "destination_qualifier", "transfer_method"),
    ("حساب مریم", "RESOLVED", "destination_qualifier", "transfer_method"),
    ("کارت مریم", "RESOLVED", "destination_qualifier", "transfer_method"),
    ("حساب رضا", "RESOLVED", "destination_qualifier", "transfer_method"),
    ("حساب ناشناس", "UNREGISTERED_RECIPIENT", None, "recipient"),
    ("SYN-RECIPIENT-OTHER", "INVALID_DESTINATION_DETAILS", None, "recipient"),
])
def test_qualified_recipient_requires_authoritative_destination_type(recipient, status, method, pending):
    _, store, registry = bank_and_tools()
    before = store.snapshot()
    result = prepare_transfer(registry, recipient=recipient, transfer_method=None)
    resolved = result.reference_resolutions[0]
    assert (resolved.status, resolved.match_method) == (status, method)
    assert result.result.required_inputs[0].field == pending
    assert result.proposed_task.data.transfer_method is None
    assert result.prepared_summary is None and store.snapshot() == before


def test_qualified_recipients_with_same_compatible_name_stay_ambiguous():
    seed = make_bank_seed(Scenario.AMBIGUOUS_DATA)
    alternative = next(key for key in seed.recipients if key.endswith("ALI-ALT"))
    seed.recipients[alternative] = seed.recipients[alternative].model_copy(
        update={"destination": seed.recipients[ALI].destination},
    )
    registry = build_tool_registry(BankingSimulator(BankingDataStore(seed)))
    result = prepare_transfer(registry, recipient="حساب علی", transfer_method=None)
    pending, = result.result.required_inputs
    assert pending.reason == "AMBIGUOUS_REFERENCE"
    assert {option.value for option in pending.options} == {ALI + "-ACCOUNT", alternative + "-DEFAULT"}


def test_multiple_registered_cards_require_a_destination_and_bind_the_chosen_one():
    seed = make_bank_seed()
    ali = seed.recipients[ALI]
    account, card = ali.registered_destinations
    alternate = card.model_copy(update={"reference_id": ALI + "-CARD-ALT"})
    seed.recipients[ALI] = ali.model_copy(update={"registered_destinations": (account, card, alternate)})
    registry = build_tool_registry(BankingSimulator(BankingDataStore(seed)))
    first = prepare_transfer(registry, recipient="کارت علی", transfer_method="CARD_TO_CARD", source=MAIN_CARD)
    pending, = first.result.required_inputs
    assert pending.reason == "AMBIGUOUS_DESTINATION"
    assert {option.value for option in pending.options} == {card.reference_id, alternate.reference_id}
    next_turn = invoke(registry, "money_transfer", {"recipient": alternate.reference_id}, task=first.proposed_task, number=2)
    prepared = next_turn.prepared_summary.operation.arguments
    assert prepared.destination_id == ALI and prepared.destination_reference_id == alternate.reference_id
    assert prepared.destination_binding == alternate.binding()
    assert next_turn.prepared_summary.destination_label == "کارت علی · گزینهٔ 2"


def test_incompatible_method_and_missing_registered_type_require_explicit_resolution():
    seed = make_bank_seed()
    account, card = seed.recipients[ALI].registered_destinations
    seed.recipients[ALI] = seed.recipients[ALI].model_copy(update={"registered_destinations": (account,)})
    registry = build_tool_registry(BankingSimulator(BankingDataStore(seed)))
    unavailable = prepare_transfer(registry, recipient="کارت علی", transfer_method=None)
    pending, = unavailable.result.required_inputs
    assert pending.reason == "INCOMPATIBLE_DESTINATION"
    assert [option.value for option in pending.options] == [account.reference_id]
    rejected = prepare_transfer(registry, recipient="حساب علی", transfer_method="CARD_TO_CARD", source=MAIN_CARD)
    assert rejected.result.required_inputs[0].reason == "DESTINATION_METHOD_CONFLICT"
    assert rejected.prepared_summary is None and rejected.proposed_task.data.recipient == "حساب علی"


def test_inactive_registered_card_is_not_accepted_or_offered():
    seed = make_bank_seed()
    _, card = seed.recipients[ALI].registered_destinations
    seed.cards[card.card_id] = seed.cards[card.card_id].model_copy(update={"status": "BLOCKED"})
    registry = build_tool_registry(BankingSimulator(BankingDataStore(seed)))
    rejected = prepare_transfer(registry, recipient="کارت علی", transfer_method=None)
    pending, = rejected.result.required_inputs
    assert pending.reason == "DESTINATION_UNAVAILABLE"
    assert [option.value for option in pending.options] == [ALI + "-ACCOUNT"]


def test_card_qualifier_requires_explicit_card_compatibility():
    candidates = [
        Reference("card-destination", "علی", "card", destination_types=("card",)),
        Reference("account-destination", "علی", "account", destination_types=("account",)),
    ]
    assert require_reference("recipient", "كارت علی", candidates, qualified_recipient=True) == "card"
    assert require_reference("recipient", "حساب علی", candidates, qualified_recipient=True) == "account"
    with pytest.raises(NeedInput) as failure:
        require_reference("recipient", "علی", candidates, qualified_recipient=True)
    assert failure.value.pending.reason == "AMBIGUOUS_REFERENCE"
@pytest.mark.parametrize("answer", [None, "", " \n "])
def test_empty_answer_only_uses_conservative_fallback(answer):
    policy = {}
    response = render_response("request", "message", [], [], answer, diagnostics=policy)
    assert response.message == "متأسفانه نتوانستم درخواست شما را پردازش کنم."
    assert policy["applied_policy"] == "unusable_answer_only"
    assert policy["model_text_disposition"] == ("absent" if answer is None else "suppressed")
