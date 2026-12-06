"""Synthetic banking entities and balanced transaction postings."""

from datetime import date
from hashlib import sha256
from typing import Annotated, Literal

from pydantic import AwareDatetime, ConfigDict, Field, model_validator

from .banking import ExecutionOutcome, ExecutionStatus, InstallmentExecutionArguments, PreparedOperation
from .contracts import Contract, DestinationType, Identifier, Text, TransferMethod


class BankingRecord(Contract):
    model_config = ConfigDict(frozen=True)


class Customer(BankingRecord):
    customer_id: Identifier
    name: Text
    status: Literal["ACTIVE", "RESTRICTED"] = "ACTIVE"


class Account(BankingRecord):
    account_id: Identifier
    customer_id: Identifier
    alias: Text
    reference_aliases: tuple[Text, ...] = ()
    balance_reference_aliases: tuple[Text, ...] = ()
    balance_rial: int = Field(ge=0)
    # Synthetic display-only identifiers; never used as transfer credentials.
    account_number: Text | None = Field(default=None, repr=False)
    iban: Text | None = Field(default=None, repr=False)
    status: Literal["ACTIVE", "RESTRICTED"] = "ACTIVE"

    @property
    def available_balance_rial(self) -> int:
        return self.balance_rial if self.status == "ACTIVE" else 0


class Card(BankingRecord):
    card_id: Identifier
    account_id: Identifier
    masked_reference: Text
    alias: Text
    reference_aliases: tuple[Text, ...] = ()
    card_number: Text | None = Field(default=None, repr=False)
    cvv2: Text | None = Field(default=None, repr=False)
    expiry_date: Text | None = Field(default=None, repr=False)
    status: Literal["ACTIVE", "BLOCKED"] = "ACTIVE"


class InternalDestination(BankingRecord):
    kind: Literal["INTERNAL"] = "INTERNAL"
    account_id: Identifier


class ExternalDestination(BankingRecord):
    kind: Literal["EXTERNAL"] = "EXTERNAL"
    reference: Identifier


class RegisteredDestination(BankingRecord):
    reference_id: Identifier
    destination_type: DestinationType | None
    settlement: Annotated[InternalDestination | ExternalDestination, Field(discriminator="kind")]
    card_id: Identifier | None = None
    active: bool = True
    masked_reference: Text | None = None

    @model_validator(mode="after")
    def check_card(self):
        if self.destination_type is None and isinstance(self.settlement, InternalDestination):
            raise ValueError("An internal destination requires an account or card type.")
        if (self.card_id is not None) != (self.destination_type == "card" and isinstance(self.settlement, InternalDestination)):
            raise ValueError("An internal card destination requires its linked card.")
        return self

    def binding(self) -> str:
        return sha256(self.model_dump_json(exclude={"active"}).encode("utf-8")).hexdigest()


class Recipient(BankingRecord):
    recipient_id: Identifier
    customer_id: Identifier
    name: Text
    destination: Annotated[InternalDestination | ExternalDestination, Field(discriminator="kind")]
    active: bool = True
    registered_destinations: tuple[RegisteredDestination, ...] = ()

    def destinations(self) -> tuple[RegisteredDestination, ...]:
        if self.registered_destinations:
            return self.registered_destinations
        # Older synthetic records have a single settlement route and no registered card.
        return (RegisteredDestination(
            reference_id=self.recipient_id + "-DEFAULT",
            destination_type="account" if isinstance(self.destination, InternalDestination) else None,
            settlement=self.destination,
        ),)


class Loan(BankingRecord):
    loan_id: Identifier
    customer_id: Identifier
    alias: Text
    reference_aliases: tuple[Text, ...] = ()
    remaining_debt_rial: int = Field(ge=0)
    status: Literal["ACTIVE", "RESTRICTED", "CLOSED"] = "ACTIVE"


class Installment(BankingRecord):
    installment_id: Identifier
    loan_id: Identifier
    amount_rial: int = Field(gt=0)
    due_date: date
    reference_aliases: tuple[Text, ...] = ()
    status: Literal["UNPAID", "PAID"] = "UNPAID"
    payment_transaction_id: Identifier | None = None

    @model_validator(mode="after")
    def check_payment(self):
        if (self.status == "PAID") != (self.payment_transaction_id is not None):
            raise ValueError("A paid installment requires a transaction reference.")
        return self


class Posting(BankingRecord):
    kind: Literal["ACCOUNT", "EXTERNAL_SETTLEMENT", "FEE_CLEARING", "LOAN_CLEARING"]
    reference: Identifier
    delta_rial: int


class HistoricalTransaction(BankingRecord):
    """A posted statement entry supplied by the synthetic banking seed."""

    transaction_id: Identifier
    customer_id: Identifier
    committed_at: AwareDatetime
    description: Text
    card_ids: tuple[Identifier, ...] = ()
    postings: tuple[Posting, ...] = Field(min_length=2)
    status: Literal[ExecutionStatus.SUCCEEDED] = ExecutionStatus.SUCCEEDED

    @model_validator(mode="after")
    def check_postings(self):
        if sum(item.delta_rial for item in self.postings) or any(not item.delta_rial for item in self.postings):
            raise ValueError("Historical postings must balance and be nonzero.")
        return self


class Transaction(BankingRecord):
    transaction_id: Identifier
    customer_id: Identifier
    operation: PreparedOperation
    idempotency_key: Identifier
    committed_at: AwareDatetime
    postings: tuple[Posting, ...] = Field(min_length=2)
    status: Literal[ExecutionStatus.SUCCEEDED] = ExecutionStatus.SUCCEEDED
    reconciliation_id: Identifier | None = None

    @model_validator(mode="after")
    def check_postings(self):
        debit = self.operation.arguments.amount_rial + self.operation.fee_rial
        source = self.operation.arguments.source_account_id
        if sum(posting.delta_rial for posting in self.postings) or any(
            posting.delta_rial == 0 for posting in self.postings
        ):
            raise ValueError("Transaction postings must balance and be nonzero.")
        if [posting for posting in self.postings if posting.delta_rial < 0] != [
            Posting(kind="ACCOUNT", reference=source, delta_rial=-debit),
        ]:
            raise ValueError("The debit must match the prepared source and total.")
        fee = self.operation.fee_rial
        fee_postings = [posting for posting in self.postings if posting.kind == "FEE_CLEARING"]
        if [posting.delta_rial for posting in fee_postings] != ([fee] if fee else []):
            raise ValueError("Ledger fees must match the prepared fee.")
        credits = [posting for posting in self.postings if posting.delta_rial > 0 and posting.kind != "FEE_CLEARING"]
        args = self.operation.arguments
        if len(credits) != 1 or credits[0].delta_rial != args.amount_rial:
            raise ValueError("A transaction requires one settlement credit matching its principal.")
        if isinstance(args, InstallmentExecutionArguments):
            if (credits[0].kind, credits[0].reference) != ("LOAN_CLEARING", args.loan_id):
                raise ValueError("An installment must credit its loan clearing account.")
        elif credits[0].kind not in ("ACCOUNT", "EXTERNAL_SETTLEMENT"):
            raise ValueError("A transfer must credit an account or external settlement.")
        return self

    def outcome(self) -> ExecutionOutcome:
        return ExecutionOutcome(
            operation_id=self.operation.operation_id, status=self.status,
            idempotency_key=self.idempotency_key, transaction_id=self.transaction_id,
            reconciliation_id=self.reconciliation_id,
        )


class TransferPolicy(BankingRecord):
    limit_rial: int = Field(gt=0)
    fee_rial: int = Field(ge=0)


class SimulatorPolicy(BankingRecord):
    # Temporarily relax destination formats in the synthetic simulator only.
    strict_destination_validation: bool = False
    # Account numbering rule for this simulator bank only.
    destination_account_pattern: Text = r"90[0-9]{8}"
    card_to_card: TransferPolicy = TransferPolicy(limit_rial=100_000_000, fee_rial=10_000)
    paya: TransferPolicy = TransferPolicy(limit_rial=500_000_000, fee_rial=20_000)
    satna: TransferPolicy = TransferPolicy(limit_rial=1_000_000_000, fee_rial=50_000)
    internal_transfer: TransferPolicy = TransferPolicy(limit_rial=1_000_000_000, fee_rial=0)

    def for_method(self, method: TransferMethod) -> TransferPolicy:
        return {
            "CARD_TO_CARD": self.card_to_card, "PAYA": self.paya, "SATNA": self.satna,
            "INTERNAL_TRANSFER": self.internal_transfer,
        }[method]
