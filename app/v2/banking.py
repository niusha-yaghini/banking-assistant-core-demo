"""Trusted internal banking arguments and observed outcomes."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import ConfigDict, Field, model_validator

from .contracts import Contract, Identifier, StructuredError, TransferMethod


class TransferExecutionArguments(Contract):
    model_config = ConfigDict(frozen=True)

    tool: Literal["money_transfer"] = "money_transfer"
    source_account_id: Identifier
    destination_id: Identifier
    amount_rial: int = Field(gt=0)
    method: TransferMethod


class InstallmentExecutionArguments(Contract):
    model_config = ConfigDict(frozen=True)

    tool: Literal["installment_payment"] = "installment_payment"
    source_account_id: Identifier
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
