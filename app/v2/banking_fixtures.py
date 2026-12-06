"""Deterministic, exclusively synthetic banking fixtures."""

from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum

from .banking import InstallmentExecutionArguments, PreparedOperation
from .banking_models import (
    Account, Card, Customer, ExternalDestination, HistoricalTransaction, Installment, InternalDestination,
    Loan, Posting, Recipient, RegisteredDestination, Transaction,
)
from .banking_store import BankingState, IdempotencyRecord
from .transaction_dates import TEHRAN, persian_month_start, persian_parts, shift_persian_month, tehran_today


class Scenario(StrEnum):
    NORMAL = "NORMAL"
    LOW_BALANCE = "LOW_BALANCE"
    AMBIGUOUS_DATA = "AMBIGUOUS_DATA"
    RESTRICTED_ACCESS = "RESTRICTED_ACCESS"
    API_FAILURE = "API_FAILURE"
    TRANSACTION_TIMEOUT = "TRANSACTION_TIMEOUT"


class TimeoutPhase(StrEnum):
    BEFORE_COMMIT = "BEFORE_COMMIT"
    AFTER_COMMIT = "AFTER_COMMIT"


PRIMARY_CUSTOMER = "SYN-CUSTOMER-1"
SECOND_CUSTOMER = "SYN-CUSTOMER-2"
MAIN_ACCOUNT = "SYN-ACCOUNT-MAIN"
SALARY_ACCOUNT = "SYN-ACCOUNT-SALARY"
SAVINGS_ACCOUNT = "SYN-ACCOUNT-SAVINGS"
SECOND_ACCOUNT = "SYN-ACCOUNT-OTHER"
MAIN_CARD = "SYN-CARD-MAIN"
SALARY_CARD = "SYN-CARD-SALARY"
SAVINGS_CARD = "SYN-CARD-SAVINGS"
SECOND_CARD = "SYN-CARD-OTHER"
ALI = "SYN-RECIPIENT-ALI"
ALI_ALT = "SYN-RECIPIENT-ALI-ALT"
MARYAM = "SYN-RECIPIENT-MARYAM"
REZA = "SYN-RECIPIENT-REZA"
MARRIAGE_LOAN = "SYN-LOAN-MARRIAGE"
HOUSING_LOAN = "SYN-LOAN-HOUSING"
PAID_INSTALLMENT = "SYN-INSTALLMENT-PAID"
MARRIAGE_INSTALLMENT = "SYN-INSTALLMENT-MARRIAGE"
HOUSING_INSTALLMENT = "SYN-INSTALLMENT-HOUSING"
SEED_TIME = datetime(2026, 1, 1, tzinfo=UTC)


def _registered_recipient(identifier, name, settlement, *, card_id=None):
    return Recipient(
        recipient_id=identifier, customer_id=PRIMARY_CUSTOMER, name=name, destination=settlement,
        registered_destinations=(
            RegisteredDestination(reference_id=identifier + "-ACCOUNT", destination_type="account", settlement=settlement),
            RegisteredDestination(reference_id=identifier + "-CARD", destination_type="card", settlement=settlement,
                                  card_id=card_id),
        ),
    )


def _transaction_seed(as_of):
    """Balanced postings with varied credit/debit amounts and zero net seeded movement per account."""
    end = tehran_today(as_of)
    year, month, day = persian_parts(end)
    earlier = shift_persian_month(year, month, -6)
    start = min(persian_month_start(*earlier) + timedelta(days=day - 1),
                persian_month_start(*shift_persian_month(*earlier, 1)) - timedelta(days=1))
    span = (end - start).days
    funding = ((MAIN_ACCOUNT, MAIN_CARD), (SALARY_ACCOUNT, SALARY_CARD), (SAVINGS_ACCOUNT, SAVINGS_CARD))
    credit_labels = ("واریز حقوق", "بازگشت وجه", "واریز وجه")
    debit_labels = ("خرید با کارت", "پرداخت قبض", "برداشت وجه")
    # Carry part of each external credit into a later debit on the same account.
    # This avoids identical income/spending reports for each calendar period,
    # while preserving the original net movement over the complete seed.
    last_external_pair = {
        index: max(pair for pair in range(90) if pair % len(funding) == index and pair % 10 != 0)
        for index in range(len(funding))
    }
    carried = [0] * len(funding)
    for pair in range(90):
        on_date = start + timedelta(days=span * pair // 90)
        account_id, card_id = funding[pair % len(funding)]
        amount = 100_000 + (pair * 83_791) % 4_900_000
        internal = pair % 10 == 0
        other_account = SALARY_ACCOUNT if account_id == SAVINGS_ACCOUNT else SAVINGS_ACCOUNT
        debit_amount = amount
        if not internal:
            index = pair % len(funding)
            reserve = 0 if pair == last_external_pair[index] else amount // 3
            debit_amount = amount + carried[index] - reserve
            carried[index] = reserve
        for leg, delta in enumerate((amount, -debit_amount)):
            posting = Posting(kind="ACCOUNT", reference=account_id, delta_rial=delta)
            offset = Posting(kind="ACCOUNT" if internal else "EXTERNAL_SETTLEMENT",
                             reference=other_account if internal else "SYN-STATEMENT-CLEARING",
                             delta_rial=-posting.delta_rial)
            description = ("انتقال بین حساب‌ها" if internal else
                           (credit_labels if delta > 0 else debit_labels)[(pair // len(funding)) % 3])
            yield HistoricalTransaction(
                transaction_id=f"SYN-STATEMENT-{pair * 2 + leg + 1:03}", customer_id=PRIMARY_CUSTOMER,
                committed_at=datetime.combine(on_date, time(9 + 6 * leg, pair % 60), tzinfo=TEHRAN),
                description=description, card_ids=(card_id,) if not internal and (leg or pair % 3 == 1) else (),
                postings=(posting, offset),
            )


def make_bank_seed(scenario: Scenario = Scenario.NORMAL, *, as_of: datetime | None = None) -> BankingState:
    if not isinstance(scenario, Scenario):
        raise ValueError("Select a defined simulator scenario.")
    restricted = scenario == Scenario.RESTRICTED_ACCESS
    accounts = (
        Account(account_id=MAIN_ACCOUNT, customer_id=PRIMARY_CUSTOMER, alias="حساب اصلی",
                balance_rial=1_000_000 if scenario == Scenario.LOW_BALANCE else 250_000_000),
        Account(account_id=SALARY_ACCOUNT, customer_id=PRIMARY_CUSTOMER, alias="حساب حقوق",
                balance_reference_aliases=("حساب حقوقی",), balance_rial=120_000_000),
        Account(account_id=SAVINGS_ACCOUNT, customer_id=PRIMARY_CUSTOMER, alias="حساب پس انداز",
                reference_aliases=("پس انداز",),
                balance_rial=800_000_000, status="RESTRICTED" if restricted else "ACTIVE"),
        Account(account_id=SECOND_ACCOUNT, customer_id=SECOND_CUSTOMER, alias="حساب نمونه دوم",
                balance_rial=80_000_000),
    )
    cards = (
        Card(card_id=MAIN_CARD, account_id=MAIN_ACCOUNT, masked_reference="SYN-****-01", alias="کارت اصلی",
             status="BLOCKED" if restricted else "ACTIVE"),
        Card(card_id=SALARY_CARD, account_id=SALARY_ACCOUNT, masked_reference="SYN-****-02", alias="کارت حقوق",
             reference_aliases=("کارت حقوقی",)),
        Card(card_id=SAVINGS_CARD, account_id=SAVINGS_ACCOUNT, masked_reference="SYN-****-03", alias="کارت پس انداز"),
        Card(card_id=SECOND_CARD, account_id=SECOND_ACCOUNT, masked_reference="SYN-****-04", alias="کارت نمونه دوم"),
    )
    # Display-only demo values. Zero issuer prefix and IR00 are deliberately non-operational.
    accounts = tuple(item.model_copy(update={
        "account_number": f"{index:010d}", "iban": f"IR00{index:022d}",
    }) for index, item in enumerate(accounts, 1))
    cards = tuple(item.model_copy(update={
        "card_number": f"{index:016d}", "cvv2": f"{100 + index:03d}",
        "expiry_date": f"1408/{index:02d}",
    }) for index, item in enumerate(cards, 1))
    recipients = [
        _registered_recipient(ALI, "علی رضایی", InternalDestination(account_id=SECOND_ACCOUNT), card_id=SECOND_CARD),
        _registered_recipient(ALI_ALT, "علی محمدی", ExternalDestination(reference="SYN-EXTERNAL-ALI-ALT")),
        _registered_recipient(MARYAM, "مریم احمدی", ExternalDestination(reference="SYN-EXTERNAL-MARYAM")),
        _registered_recipient(REZA, "رضا کریمی", ExternalDestination(reference="SYN-EXTERNAL-REZA")),
        Recipient(recipient_id="SYN-RECIPIENT-OTHER", customer_id=SECOND_CUSTOMER, name="گیرنده نمونه دوم",
                  destination=ExternalDestination(reference="SYN-EXTERNAL-OTHER")),
    ]
    loans = (
        Loan(loan_id=MARRIAGE_LOAN, customer_id=PRIMARY_CUSTOMER, alias="وام ازدواج", remaining_debt_rial=1_200_000_000),
        Loan(loan_id=HOUSING_LOAN, customer_id=PRIMARY_CUSTOMER, alias="وام مسکن", remaining_debt_rial=4_500_000_000),
        Loan(loan_id="SYN-LOAN-OTHER", customer_id=SECOND_CUSTOMER, alias="وام نمونه دوم", remaining_debt_rial=20_000_000),
    )
    receipt = Transaction(
        transaction_id="SYN-TXN-SEED", customer_id=PRIMARY_CUSTOMER, idempotency_key="SYN-KEY-SEED",
        operation=PreparedOperation(
            operation_id="SYN-OP-SEED", fee_rial=0,
            arguments=InstallmentExecutionArguments(source_account_id=MAIN_ACCOUNT, loan_id=MARRIAGE_LOAN,
                                                    installment_id=PAID_INSTALLMENT, amount_rial=30_000_000),
        ),
        committed_at=SEED_TIME,
        postings=(
            Posting(kind="ACCOUNT", reference=MAIN_ACCOUNT, delta_rial=-30_000_000),
            Posting(kind="LOAN_CLEARING", reference=MARRIAGE_LOAN, delta_rial=30_000_000),
        ),
    )
    installments = (
        Installment(installment_id=PAID_INSTALLMENT, loan_id=MARRIAGE_LOAN, amount_rial=30_000_000,
                    due_date=date(2026, 1, 1), reference_aliases=("قسط اول",), status="PAID",
                    payment_transaction_id=receipt.transaction_id),
        Installment(installment_id=MARRIAGE_INSTALLMENT, loan_id=MARRIAGE_LOAN, amount_rial=30_000_000,
                    due_date=date(2026, 2, 1), reference_aliases=("قسط دوم",)),
        Installment(installment_id="SYN-INSTALLMENT-MARRIAGE-REST", loan_id=MARRIAGE_LOAN, amount_rial=1_170_000_000,
                    due_date=date(2026, 3, 1), reference_aliases=("قسط سوم",)),
        Installment(installment_id=HOUSING_INSTALLMENT, loan_id=HOUSING_LOAN, amount_rial=70_000_000,
                    due_date=date(2026, 2, 1), reference_aliases=("قسط اول",)),
        Installment(installment_id="SYN-INSTALLMENT-HOUSING-REST", loan_id=HOUSING_LOAN, amount_rial=4_430_000_000,
                    due_date=date(2026, 3, 1), reference_aliases=("قسط دوم",)),
        Installment(installment_id="SYN-INSTALLMENT-OTHER", loan_id="SYN-LOAN-OTHER", amount_rial=20_000_000,
                    due_date=date(2026, 2, 1)),
    )
    return BankingState(
        customers={
            PRIMARY_CUSTOMER: Customer(customer_id=PRIMARY_CUSTOMER, name="مشتری نمونه یک"),
            SECOND_CUSTOMER: Customer(customer_id=SECOND_CUSTOMER, name="مشتری نمونه دو"),
        },
        accounts={item.account_id: item for item in accounts},
        cards={item.card_id: item for item in cards},
        recipients={item.recipient_id: item for item in recipients},
        loans={item.loan_id: item for item in loans},
        installments={item.installment_id: item for item in installments},
        transactions={item.transaction_id: item for item in (receipt, *_transaction_seed(as_of or datetime.now(UTC)))},
        idempotency={(receipt.customer_id, receipt.idempotency_key): IdempotencyRecord(
            operation=receipt.operation, outcome=receipt.outcome(),
        )},
    )
