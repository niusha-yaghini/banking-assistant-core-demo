from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from pydantic import ValidationError

from app.v2.banking import (
    AuthorizedExecution, BankingError, BankingService, ExecutionStatus, InstallmentExecutionArguments,
    PreparedOperation, TransferExecutionArguments,
)
from app.v2.banking_fixtures import (
    ALI, HOUSING_INSTALLMENT, HOUSING_LOAN, MAIN_ACCOUNT, MAIN_CARD, MARRIAGE_INSTALLMENT, MARRIAGE_LOAN,
    MARYAM, PAID_INSTALLMENT, PRIMARY_CUSTOMER, SALARY_ACCOUNT, SALARY_CARD, SAVINGS_ACCOUNT, SAVINGS_CARD, SECOND_ACCOUNT,
    SECOND_CUSTOMER, Scenario, TimeoutPhase, make_bank_seed,
)
from app.v2.banking_models import SimulatorPolicy, TransferPolicy
from app.v2.banking_simulator import BankingSimulator
from app.v2.banking_store import BankingDataStore
from app.v2.contracts import RequestContext


def context(customer=PRIMARY_CUSTOMER, session="SYN-SESSION-1"):
    return RequestContext(request_id="SYN-REQ-1", session_id=session, customer_id=customer)


def grant(args, *, operation="SYN-OP-1", key="SYN-KEY-1", fee=0, scope=None):
    scope = scope or context()
    return AuthorizedExecution(
        customer_id=scope.customer_id, session_id=scope.session_id,
        approval_reference="SYN-APPROVAL-1", idempotency_key=key,
        operation=PreparedOperation(operation_id=operation, fee_rial=fee, arguments=args),
    )


def transfer(amount=20_000_000, *, destination=ALI, method="INTERNAL_TRANSFER", account=MAIN_ACCOUNT, card=None):
    return TransferExecutionArguments(
        source_account_id=account, source_card_id=card, destination_id=destination, amount_rial=amount, method=method,
    )


def installment(installment_id=MARRIAGE_INSTALLMENT):
    return InstallmentExecutionArguments(
        source_account_id=MAIN_ACCOUNT, loan_id=MARRIAGE_LOAN, installment_id=installment_id, amount_rial=30_000_000,
    )


@pytest.fixture
def local_bank():
    store = BankingDataStore(make_bank_seed())
    return BankingSimulator(store), store


def test_fixture_relationships_and_detached_snapshots(local_bank):
    bank, store = local_bank
    accounts = bank.get_customer_accounts(context())
    assert {item.account_id: item.balance_rial for item in accounts} == {
        MAIN_ACCOUNT: 250_000_000, SALARY_ACCOUNT: 120_000_000, SAVINGS_ACCOUNT: 800_000_000,
    }
    assert sum(item.balance_rial for item in accounts) == 1_170_000_000
    cards = bank.get_customer_cards(context())
    assert {card.card_id: (card.alias, card.account_id, card.masked_reference) for card in cards} == {
        MAIN_CARD: ("کارت اصلی", MAIN_ACCOUNT, "SYN-****-01"),
        SALARY_CARD: ("کارت حقوق", SALARY_ACCOUNT, "SYN-****-02"),
        SAVINGS_CARD: ("کارت پس انداز", SAVINGS_ACCOUNT, "SYN-****-03"),
    }
    balances = {account.account_id: account.balance_rial for account in accounts}
    assert all(bank.get_card_balance(context(), card.card_id) == balances[card.account_id] for card in cards)
    assert all("کارت دوم" not in card.reference_aliases for card in cards)
    seed = store.snapshot()
    assert len({card.masked_reference for card in seed.cards.values()}) == len(seed.cards)
    assert all(card.account_id in seed.accounts for card in seed.cards.values())
    for item in (*seed.transactions.values(), *seed.idempotency.values()):
        source_card_id = item.operation.arguments.source_card_id
        assert source_card_id is None or source_card_id in seed.cards
    for loan in seed.loans.values():
        assert loan.remaining_debt_rial == sum(item.amount_rial for item in seed.installments.values()
                                              if item.loan_id == loan.loan_id and item.status == "UNPAID")
    paid = seed.installments[PAID_INSTALLMENT]
    assert store.snapshot().transactions[paid.payment_transaction_id].operation.arguments.installment_id == PAID_INSTALLMENT
    assert seed.installments[HOUSING_INSTALLMENT].amount_rial == 70_000_000
    seed.accounts.clear()
    assert bank.get_account_balance(context(), MAIN_ACCOUNT) == 250_000_000


def test_reads_are_customer_scoped_and_hide_foreign_resources(local_bank):
    bank, store = local_bank
    other = context(SECOND_CUSTOMER, "SYN-SESSION-2")
    assert [item.account_id for item in bank.get_customer_accounts(other)] == [SECOND_ACCOUNT]
    assert all(item.customer_id == SECOND_CUSTOMER for item in bank.get_customer_recipients(other))
    assert all(item.customer_id == SECOND_CUSTOMER for item in bank.get_customer_loans(other))
    receipt = next(iter(store.snapshot().transactions.values()))
    reads = (
        lambda: bank.get_account_balance(other, MAIN_ACCOUNT),
        lambda: bank.get_account_balance(other, "SYN-MISSING"),
        lambda: bank.get_card_balance(other, MAIN_CARD),
        lambda: bank.get_loan_installments(other, HOUSING_LOAN),
        lambda: bank.get_transaction_status(other, transaction_id=receipt.transaction_id),
        lambda: bank.get_transaction_status(other, idempotency_key=receipt.idempotency_key),
    )
    for read in reads:
        with pytest.raises(BankingError) as error:
            read()
        assert error.value.error.code == "RESOURCE_UNAVAILABLE"
    with pytest.raises(BankingError) as error:
        bank.get_customer_accounts(context("SYN-NOT-A-CUSTOMER"))
    assert error.value.error.code == "UNKNOWN_CUSTOMER"


def test_internal_transfer_moves_both_account_balances_and_replays(local_bank):
    bank, store = local_bank
    args = transfer()
    assert bank.validate_transfer(context(), args).debit_rial == 20_000_000
    auth = grant(args)
    outcome = bank.execute_transfer(context(), auth)
    assert outcome.status == ExecutionStatus.SUCCEEDED
    assert bank.get_card_balance(context(), MAIN_CARD) == 230_000_000
    assert bank.get_card_balance(context(), SAVINGS_CARD) == 800_000_000
    assert bank.get_account_balance(context(SECOND_CUSTOMER), SECOND_ACCOUNT) == 100_000_000
    receipt = store.snapshot().transactions[outcome.transaction_id]
    assert [(p.kind, p.delta_rial) for p in receipt.postings] == [
        ("ACCOUNT", -20_000_000), ("ACCOUNT", 20_000_000),
    ]
    before = store.snapshot()
    other_session = context(session="SYN-SESSION-SECOND")
    assert bank.execute_transfer(other_session, grant(args, scope=other_session)) == outcome
    with pytest.raises(BankingError) as changed:
        bank.execute_transfer(context(), grant(transfer(10_000_000)))
    assert changed.value.error.code == "IDEMPOTENCY_CONFLICT"
    with pytest.raises(BankingError) as new_key:
        bank.execute_transfer(context(), grant(args, key="SYN-KEY-NEW"))
    assert new_key.value.error.code == "IDEMPOTENCY_CONFLICT"
    assert store.snapshot() == before


@pytest.mark.parametrize("method", ["PAYA", "SATNA", "CARD_TO_CARD"])
def test_external_credit_and_fee_are_balanced_ledger_postings(method):
    store = BankingDataStore(make_bank_seed())
    rule = TransferPolicy(limit_rial=50_000_000, fee_rial=1234)
    bank = BankingSimulator(store, policy=SimulatorPolicy(card_to_card=rule, paya=rule, satna=rule))
    args = transfer(destination=MARYAM, method=method, card=MAIN_CARD if method == "CARD_TO_CARD" else None)
    assert bank.calculate_transfer_fee(context(), args) == 1234
    outcome = bank.execute_transfer(context(), grant(args, fee=1234))
    assert outcome.status == ExecutionStatus.SUCCEEDED
    postings = store.snapshot().transactions[outcome.transaction_id].postings
    assert [(p.kind, p.delta_rial) for p in postings] == [
        ("ACCOUNT", -20_001_234), ("EXTERNAL_SETTLEMENT", 20_000_000), ("FEE_CLEARING", 1234),
    ]
    assert sum(p.delta_rial for p in postings) == 0
    assert bank.get_account_balance(context(), MAIN_ACCOUNT) == 229_998_766


def test_limits_funds_scope_and_prepared_terms_prevent_writes(local_bank):
    bank, store = local_bank
    original = store.snapshot()
    failures = (
        (transfer(destination=MARYAM), 0, "UNSUPPORTED_METHOD"),
        (transfer(120_000_000, destination=MARYAM, method="CARD_TO_CARD", card=MAIN_CARD), 10_000, "TRANSFER_LIMIT"),
        (transfer(250_000_000, destination=MARYAM, method="PAYA"), 20_000, "INSUFFICIENT_FUNDS"),
        (transfer(destination=MARYAM, method="PAYA"), 0, "PREPARED_TERMS_CHANGED"),
    )
    for index, (args, fee, code) in enumerate(failures):
        result = bank.execute_transfer(context(), grant(args, operation=f"SYN-OP-{index}", key=f"SYN-KEY-{index}", fee=fee))
        assert result.status == ExecutionStatus.FAILED and result.error.code == code
    with pytest.raises(BankingError) as bare:
        bank.execute_transfer(context(), grant(transfer()).operation)
    assert bare.value.error.code == "AUTHORIZATION_MISMATCH"
    with pytest.raises(BankingError) as mismatched:
        bank.execute_transfer(context(session="SYN-ANOTHER-SESSION"), grant(transfer()))
    assert mismatched.value.error.code == "AUTHORIZATION_MISMATCH"
    assert store.snapshot().accounts == original.accounts
    assert store.snapshot().transactions == original.transactions
    for invalid in (0, -1, 1.5, "۲۰ تومان"):
        with pytest.raises(ValidationError):
            transfer(invalid)


def test_restricted_card_limits_and_explicit_scenarios():
    restricted = BankingSimulator.from_scenario(Scenario.RESTRICTED_ACCESS)
    with pytest.raises(BankingError) as blocked:
        restricted.get_card_balance(context(), MAIN_CARD)
    assert blocked.value.error.code == "CARD_BLOCKED"
    assert restricted.execute_transfer(
        context(), grant(transfer(card=MAIN_CARD, method="CARD_TO_CARD"), fee=10_000),
    ).error.code == "CARD_BLOCKED"
    assert restricted.execute_transfer(
        context(), grant(transfer(account=SAVINGS_ACCOUNT), operation="SYN-OP-2", key="SYN-KEY-2"),
    ).error.code == "ACCOUNT_RESTRICTED"
    low = BankingSimulator.from_scenario(Scenario.LOW_BALANCE)
    assert low.execute_transfer(context(), grant(transfer())).error.code == "INSUFFICIENT_FUNDS"
    ambiguous = BankingSimulator.from_scenario(Scenario.AMBIGUOUS_DATA)
    assert sum(item.name == "علی" for item in ambiguous.get_customer_recipients(context())) == 2
    unavailable = BankingSimulator.from_scenario(Scenario.API_FAILURE)
    with pytest.raises(BankingError) as failure:
        unavailable.execute_transfer(context(), grant(transfer()))
    assert failure.value.error.code == "SERVICE_UNAVAILABLE"


@pytest.mark.parametrize(("method", "card"), [
    ("CARD_TO_CARD", None), ("PAYA", MAIN_CARD), ("SATNA", MAIN_CARD), ("INTERNAL_TRANSFER", MAIN_CARD),
])
def test_transfer_funding_rule_applies_to_direct_quotes_and_execution(local_bank, method, card):
    bank, store = local_bank
    before = store.snapshot()
    args = transfer(method=method, card=card)
    for operation in (bank.validate_transfer, bank.calculate_transfer_fee):
        with pytest.raises(BankingError) as rejected:
            operation(context(), args)
        assert rejected.value.error.code == "INCOMPATIBLE_FUNDING_SOURCE"
    outcome = bank.execute_transfer(context(), grant(args))
    assert outcome.status == ExecutionStatus.FAILED and outcome.error.code == "INCOMPATIBLE_FUNDING_SOURCE"
    assert store.snapshot().accounts == before.accounts
    assert store.snapshot().transactions == before.transactions


def test_registered_destination_is_bound_to_the_beneficiary_and_to_the_settlement(local_bank):
    bank, store = local_bank
    before = store.snapshot()
    _, target = before.recipients[ALI].registered_destinations
    args = transfer(method="CARD_TO_CARD", card=MAIN_CARD).model_copy(update={
        "destination_reference_id": target.reference_id, "destination_binding": target.binding(),
    })
    assert bank.validate_transfer(context(), args).amount_rial == args.amount_rial
    for changed, expected in (
        (args.model_copy(update={"destination_id": "SYN-RECIPIENT-OTHER"}), "RESOURCE_UNAVAILABLE"),
        (args.model_copy(update={"destination_id": MARYAM}), "PREPARED_TERMS_CHANGED"),
        (args.model_copy(update={"destination_binding": "changed-target"}), "PREPARED_TERMS_CHANGED"),
    ):
        with pytest.raises(BankingError) as rejected:
            bank.validate_transfer(context(), changed)
        assert rejected.value.error.code == expected
    auth = grant(args, fee=10_000)
    outcome = bank.execute_transfer(context(), auth)
    receipt = store.snapshot().transactions[outcome.transaction_id]
    assert receipt.operation.arguments == args
    assert any(item.reference == SECOND_ACCOUNT and item.delta_rial == args.amount_rial for item in receipt.postings)
    assert bank.execute_transfer(context(), auth) == outcome
    assert len(store.snapshot().transactions) == len(before.transactions) + 1


def test_custom_limit_is_identical_for_amount_check_quote_and_final_execution():
    limit = 7_654_321
    policy = SimulatorPolicy(card_to_card=TransferPolicy(limit_rial=limit, fee_rial=123))
    bank = BankingSimulator.from_scenario(policy=policy)
    args = transfer(limit, method="CARD_TO_CARD", card=MAIN_CARD)
    bank.validate_transfer_amount(context(), args.method, limit - 1)
    bank.validate_transfer_amount(context(), args.method, limit)
    assert bank.validate_transfer(context(), args).amount_rial == limit
    over = args.model_copy(update={"amount_rial": limit + 1})
    with pytest.raises(BankingError) as early:
        bank.validate_transfer_amount(context(), over.method, over.amount_rial)
    with pytest.raises(BankingError) as quote:
        bank.validate_transfer(context(), over)
    final = bank.execute_transfer(context(), grant(over, fee=123))
    assert final.status == ExecutionStatus.FAILED
    for error in (early.value.error, quote.value.error, final.error):
        assert error.code == "TRANSFER_LIMIT" and error.transfer_limit_rial == limit


def test_installment_payment_updates_debt_and_links_to_transaction(local_bank):
    bank, store = local_bank
    assert bank.validate_installment_payment(context(), installment()).fee_rial == 0
    result = bank.pay_installment(context(), grant(installment()))
    assert result.status == ExecutionStatus.SUCCEEDED
    snapshot = store.snapshot()
    assert snapshot.accounts[MAIN_ACCOUNT].balance_rial == 220_000_000
    assert snapshot.loans[MARRIAGE_LOAN].remaining_debt_rial == 1_170_000_000
    paid = snapshot.installments[MARRIAGE_INSTALLMENT]
    assert paid.status == "PAID" and paid.payment_transaction_id == result.transaction_id
    assert sum(p.delta_rial for p in snapshot.transactions[result.transaction_id].postings) == 0
    for index, args in enumerate((installment(), installment(PAID_INSTALLMENT)), start=2):
        repeat = bank.pay_installment(context(), grant(args, operation=f"SYN-OP-{index}", key=f"SYN-KEY-{index}"))
        assert repeat.error.code == "INSTALLMENT_ALREADY_PAID"
    assert store.snapshot().accounts == snapshot.accounts


@pytest.mark.parametrize("payment", [False, True])
def test_concurrent_debits_or_duplicate_installments_only_commit_once(payment):
    seed = make_bank_seed()
    seed.accounts[MAIN_ACCOUNT] = seed.accounts[MAIN_ACCOUNT].model_copy(update={"balance_rial": 100_000_000})
    store = BankingDataStore(seed)
    bank: BankingService = BankingSimulator(store)
    barrier = Barrier(2, timeout=5)
    args = installment() if payment else transfer(70_000_000)
    execute = bank.pay_installment if payment else bank.execute_transfer

    def write(number):
        scope = context(session=f"SYN-CONCURRENT-{number}")
        authorization = grant(args, operation=f"SYN-OP-{number}", key=f"SYN-KEY-{number}", scope=scope)
        barrier.wait()
        return execute(scope, authorization)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, (1, 2)))
    assert {result.status for result in results} == {ExecutionStatus.FAILED, ExecutionStatus.SUCCEEDED}
    failed = next(item for item in results if item.status == ExecutionStatus.FAILED)
    assert failed.error.code == ("INSTALLMENT_ALREADY_PAID" if payment else "INSUFFICIENT_FUNDS")
    assert bank.get_account_balance(context(), MAIN_ACCOUNT) == (70_000_000 if payment else 30_000_000)
    assert len(store.snapshot().transactions) == len(seed.transactions) + 1


def test_interrupted_draft_rolls_back_all_changes(local_bank, monkeypatch):
    bank, store = local_bank
    initial = store.snapshot()
    apply = bank._apply_postings

    def interrupt(draft, receipt):
        apply(draft, receipt)
        raise RuntimeError("synthetic private failure")

    monkeypatch.setattr(bank, "_apply_postings", interrupt)
    with pytest.raises(BankingError) as error:
        bank.pay_installment(context(), grant(installment()))
    assert error.value.error.code == "ATOMIC_WRITE_FAILED"
    assert "private" not in str(error.value)
    assert store.snapshot() == initial


@pytest.mark.parametrize("phase", [TimeoutPhase.BEFORE_COMMIT, TimeoutPhase.AFTER_COMMIT])
def test_timeout_reconciliation_and_deterministic_reset(phase):
    store = BankingDataStore(make_bank_seed(Scenario.TRANSACTION_TIMEOUT))
    bank = BankingSimulator(store, scenario=Scenario.TRANSACTION_TIMEOUT, timeout_phase=phase)
    auth = grant(transfer())
    seed = store.snapshot()
    first = bank.execute_transfer(context(), auth)
    known = bank.get_transaction_status(context(), idempotency_key=auth.idempotency_key)
    if phase == TimeoutPhase.BEFORE_COMMIT:
        assert first.status == known.status == ExecutionStatus.FAILED
        assert first.error.code == "TIMEOUT_BEFORE_COMMIT"
        assert store.snapshot().accounts == seed.accounts and store.snapshot().transactions == seed.transactions
    else:
        assert first.status == ExecutionStatus.UNKNOWN and first.transaction_id is None
        assert known.status == ExecutionStatus.SUCCEEDED
        assert bank.get_transaction_status(context(), reconciliation_id=first.reconciliation_id) == known
        assert bank.get_transaction_status(context(), transaction_id=known.transaction_id) == known
        assert store.snapshot().accounts[MAIN_ACCOUNT].balance_rial == 230_000_000
    assert bank.execute_transfer(context(), auth) == known
    store.reset()
    assert store.snapshot() == seed
    with pytest.raises(BankingError):
        bank.get_transaction_status(context(), idempotency_key=auth.idempotency_key)
    assert bank.execute_transfer(context(), auth) == first
