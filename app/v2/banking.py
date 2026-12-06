"""Trusted internal banking arguments and observed outcomes."""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Annotated, Literal, Protocol

from pydantic import ConfigDict, Field, model_validator

from .contracts import BalanceScope, Contract, DestinationType, Identifier, RequestContext, SourceType, StructuredError, TransferMethod
from .conditions import BalancePredicate
from .banking_details import ResourceDetails

if TYPE_CHECKING:
    from .banking_models import Account, Card, Installment, Loan, Recipient, RegisteredDestination
    from .transaction_history import LedgerEvent


def transfer_source_type(method: TransferMethod) -> SourceType:
    return {"CARD_TO_CARD": "card", "PAYA": "account", "SATNA": "account", "INTERNAL_TRANSFER": "account"}[method]


def transfer_destination_compatible(method: TransferMethod, kind: DestinationType | None, *, internal: bool) -> bool:
    if method == "INTERNAL_TRANSFER" and not internal:
        return False
    if kind == "iban":
        return method in {"PAYA", "SATNA"}
    return kind is None or kind == ("card" if method == "CARD_TO_CARD" else "account")


class TransferExecutionArguments(Contract):
    model_config = ConfigDict(frozen=True)

    tool: Literal["money_transfer"] = "money_transfer"
    source_account_id: Identifier
    source_card_id: Identifier | None = None
    destination_id: Identifier
    destination_reference_id: Identifier | None = None
    destination_binding: Identifier | None = None
    amount_rial: int = Field(gt=0)
    method: TransferMethod

    @model_validator(mode="after")
    def check_destination_binding(self):
        if (self.destination_reference_id is None) != (self.destination_binding is None):
            raise ValueError("Registered destination identity and binding must be supplied together.")
        return self


class InstallmentExecutionArguments(Contract):
    model_config = ConfigDict(frozen=True)

    tool: Literal["installment_payment"] = "installment_payment"
    source_account_id: Identifier
    source_card_id: Identifier | None = None
    loan_id: Identifier
    installment_id: Identifier
    amount_rial: int = Field(gt=0)


ExecutionArguments = Annotated[
    TransferExecutionArguments | InstallmentExecutionArguments, Field(discriminator="tool"),
]


class PreparedOperation(Contract):
    """Immutable material terms shown in a future confirmation summary."""

    model_config = ConfigDict(frozen=True)

    operation_id: Identifier
    arguments: ExecutionArguments
    fee_rial: int = Field(ge=0)
    condition: BalancePredicate | None = None

    @model_validator(mode="after")
    def check_condition_scope(self):
        if self.condition is not None and not isinstance(self.arguments, TransferExecutionArguments):
            raise ValueError("A balance condition can only bind a transfer.")
        return self


class ExecutionStatus(StrEnum):
    PENDING = "PENDING"
    UNKNOWN = "UNKNOWN"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class ExecutionOutcome(Contract):
    operation_id: Identifier
    status: ExecutionStatus
    idempotency_key: Identifier
    transaction_id: Identifier | None = None
    reconciliation_id: Identifier | None = None
    error: StructuredError | None = None

    @model_validator(mode="after")
    def check_outcome(self):
        if self.status == ExecutionStatus.SUCCEEDED and (self.transaction_id is None or self.error is not None):
            raise ValueError("Verified success requires a transaction reference and no error.")
        if self.status in (ExecutionStatus.PENDING, ExecutionStatus.UNKNOWN) and self.reconciliation_id is None:
            raise ValueError("Unresolved financial outcomes require a reconciliation reference.")
        return self


class AuthorizedExecution(Contract):
    """Internal grant supplied only by trusted code after independent approval."""

    model_config = ConfigDict(frozen=True)

    customer_id: Identifier
    session_id: Identifier
    approval_reference: Identifier
    idempotency_key: Identifier
    operation: PreparedOperation


class ExecutionQuote(Contract):
    amount_rial: int = Field(gt=0)
    fee_rial: int = Field(ge=0)

    @property
    def debit_rial(self) -> int:
        return self.amount_rial + self.fee_rial


class BankingError(Exception):
    def __init__(self, error: StructuredError) -> None:
        super().__init__(error.message)
        self.error = error


class BankingService(Protocol):
    def get_customer_accounts(self, context: RequestContext) -> tuple[Account, ...]: ...
    def get_customer_cards(self, context: RequestContext) -> tuple[Card, ...]: ...

    def get_customer_transactions(self, context: RequestContext) -> tuple[LedgerEvent, ...]: ...
    def get_balance_resources(
        self, context: RequestContext, scope: BalanceScope,
    ) -> tuple[tuple[Account, ...], tuple[Card, ...], int]: ...
    def get_account_balance(self, context: RequestContext, account_id: Identifier) -> int: ...
    def get_card_balance(self, context: RequestContext, card_id: Identifier) -> int: ...
    def get_resource_details(self, context: RequestContext, source_id: Identifier, source_type: SourceType) -> ResourceDetails: ...
    def get_customer_recipients(self, context: RequestContext) -> tuple[Recipient, ...]: ...

    def register_destination(self, context: RequestContext, *, recipient_id: str | None, name: str,
                             kind: DestinationType, identifier: str) -> RegisteredDestination: ...
    def get_customer_loans(self, context: RequestContext) -> tuple[Loan, ...]: ...
    def get_customer_loan_records(self, context: RequestContext) -> tuple[tuple[Loan, ...], tuple[Installment, ...]]: ...
    def get_loan_installments(self, context: RequestContext, loan_id: Identifier) -> tuple[Installment, ...]: ...
    def get_transaction_status(
        self, context: RequestContext, *, transaction_id: Identifier | None = None,
        idempotency_key: Identifier | None = None, reconciliation_id: Identifier | None = None,
    ) -> ExecutionOutcome: ...
    def validate_transfer_amount(self, context: RequestContext, method: TransferMethod, amount_rial: int) -> None: ...
    def validate_transfer(self, context: RequestContext, arguments: TransferExecutionArguments) -> ExecutionQuote: ...
    def calculate_transfer_fee(self, context: RequestContext, arguments: TransferExecutionArguments) -> int: ...
    def validate_installment_payment(
        self, context: RequestContext, arguments: InstallmentExecutionArguments,
    ) -> ExecutionQuote: ...
    def execute_transfer(self, context: RequestContext, authorization: AuthorizedExecution) -> ExecutionOutcome: ...
    def pay_installment(self, context: RequestContext, authorization: AuthorizedExecution) -> ExecutionOutcome: ...
