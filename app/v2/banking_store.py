"""Developer-owned in-memory banking storage, independent of Agent State."""

from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock

from pydantic import Field, model_validator

from .banking import BankingError, ExecutionOutcome, InstallmentExecutionArguments, PreparedOperation
from .banking_models import (
    Account, Card, Customer, HistoricalTransaction, Installment, InternalDestination, Loan, Recipient, Transaction,
)
from .contracts import Contract, ErrorCategory, Identifier, StructuredError


class IdempotencyRecord(Contract):
    operation: PreparedOperation
    outcome: ExecutionOutcome


class BankingState(Contract):
    customers: dict[Identifier, Customer]
    accounts: dict[Identifier, Account]
    cards: dict[Identifier, Card]
    recipients: dict[Identifier, Recipient]
    loans: dict[Identifier, Loan]
    installments: dict[Identifier, Installment]
    transactions: dict[Identifier, Transaction | HistoricalTransaction] = Field(default_factory=dict)
    idempotency: dict[tuple[str, str], IdempotencyRecord] = Field(default_factory=dict)
    next_transaction_number: int = Field(default=1, gt=0)

    @model_validator(mode="after")
    def check_entities(self):
        for collection, field in (
            (self.customers, "customer_id"), (self.accounts, "account_id"), (self.cards, "card_id"),
            (self.recipients, "recipient_id"), (self.loans, "loan_id"), (self.installments, "installment_id"),
            (self.transactions, "transaction_id"),
        ):
            if any(key != getattr(item, field) for key, item in collection.items()):
                raise ValueError("Banking entity keys must match their IDs.")
        if any(item.customer_id not in self.customers for collection in (
            self.accounts, self.recipients, self.loans, self.transactions,
        ) for item in collection.values()):
            raise ValueError("Banking entities must belong to known customers.")
        if any(card.account_id not in self.accounts for card in self.cards.values()):
            raise ValueError("Cards must reference existing accounts.")
        destinations = [destination for item in self.recipients.values() for destination in item.destinations()]
        ids = [destination.reference_id for destination in destinations]
        if len(set(ids)) != len(ids) or set(ids) & self.recipients.keys():
            raise ValueError("Registered destinations require distinct reference IDs.")
        for destination in destinations:
            if isinstance(destination.settlement, InternalDestination):
                account_id = destination.settlement.account_id
                if account_id not in self.accounts:
                    raise ValueError("Internal recipients must reference existing accounts.")
                if destination.card_id is not None and (
                    destination.card_id not in self.cards or self.cards[destination.card_id].account_id != account_id
                ):
                    raise ValueError("A destination card must link to the settlement account.")
        outstanding = dict.fromkeys(self.loans, 0)
        for item in self.installments.values():
            if item.loan_id not in self.loans:
                raise ValueError("Installments must reference existing loans.")
            if item.status == "UNPAID":
                outstanding[item.loan_id] += item.amount_rial
                continue
            receipt = self.transactions.get(item.payment_transaction_id)
            if not isinstance(receipt, Transaction) or receipt.customer_id != self.loans[item.loan_id].customer_id:
                raise ValueError("Paid installments must match their ledger transaction.")
            arguments = receipt.operation.arguments
            if not isinstance(arguments, InstallmentExecutionArguments) or (
                arguments.loan_id, arguments.installment_id, arguments.amount_rial
            ) != (item.loan_id, item.installment_id, item.amount_rial):
                raise ValueError("Paid installments must match their ledger transaction.")
        if any(loan.remaining_debt_rial != outstanding[key] for key, loan in self.loans.items()):
            raise ValueError("Loan debt must equal the unpaid principal installments.")
        for transaction in self.transactions.values():
            if isinstance(transaction, HistoricalTransaction):
                account_ids = {posting.reference for posting in transaction.postings if posting.kind == "ACCOUNT"}
                if (not account_ids <= self.accounts.keys()
                        or not any(self.accounts[key].customer_id == transaction.customer_id for key in account_ids)
                        or any(card_id not in self.cards or self.cards[card_id].account_id not in account_ids
                               for card_id in transaction.card_ids)):
                    raise ValueError("Historical postings must reference scoped banking resources.")
                continue
            source = self.accounts.get(transaction.operation.arguments.source_account_id)
            if source is None or source.customer_id != transaction.customer_id:
                raise ValueError("Ledger debits must belong to their transaction customer.")
        for (owner, key), record in self.idempotency.items():
            if (owner not in self.customers or record.outcome.idempotency_key != key
                    or record.operation.operation_id != record.outcome.operation_id):
                raise ValueError("Idempotency records must match their scope and operation.")
            if record.outcome.transaction_id is not None:
                receipt = self.transactions.get(record.outcome.transaction_id)
                if not isinstance(receipt, Transaction) or receipt.customer_id != owner or receipt.operation != record.operation:
                    raise ValueError("Idempotency receipts must match the recorded transaction.")
        return self


class BankingDataStore:
    def __init__(self, seed: BankingState) -> None:
        self._seed = BankingState.model_validate(seed.model_dump())
        self._state = self._seed.model_copy(deep=True)
        self._lock = Lock()

    def snapshot(self) -> BankingState:
        """Detached developer snapshot. Customer reads go through BankingService."""
        with self._lock:
            return self._state.model_copy(deep=True)

    @contextmanager
    def transaction(self) -> Iterator[BankingState]:
        """Publish a complete draft only if the operation leaves the boundary normally."""
        with self._lock:
            try:
                draft = self._state.model_copy(deep=True)
                yield draft
                next_state = BankingState.model_validate(draft.model_dump())
            except BankingError:
                raise
            except Exception:
                raise BankingError(StructuredError(
                    category=ErrorCategory.FINANCIAL_EXECUTION_ERROR,
                    code="ATOMIC_WRITE_FAILED", message="The synthetic write failed before publication.",
                )) from None
            self._state = next_state

    def reset(self) -> None:
        """Restore the original seed. Intended for developer-owned simulator instances."""
        with self._lock:
            self._state = self._seed.model_copy(deep=True)
