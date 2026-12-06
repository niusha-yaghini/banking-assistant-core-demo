"""Common and interaction-layer contracts."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator


def nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("Expected nonblank text.")
    return value


def identifier(value: str) -> str:
    if not value or any(character.isspace() for character in value):
        raise ValueError("Expected a nonempty identifier without whitespace.")
    return value


Text = Annotated[str, AfterValidator(nonblank)]
Identifier = Annotated[str, AfterValidator(identifier)]
BankingTool = Literal["balance", "money_transfer", "installment_payment", "loan_inquiry", "transaction_inquiry", "banking_details"]
LoanQuery = Literal[
    "LIST_LOANS", "COUNT_LOANS", "LIST_OUTSTANDING_LOANS", "COUNT_OUTSTANDING_LOANS",
    "LOAN_DEBT", "TOTAL_DEBT", "LIST_INSTALLMENTS", "COUNT_INSTALLMENTS",
    "NEXT_UNPAID_INSTALLMENT", "INSTALLMENT_DETAILS",
]
InstallmentStatus = Literal["PAID", "UNPAID"]
TransferMethod = Literal["CARD_TO_CARD", "PAYA", "SATNA", "INTERNAL_TRANSFER"]
SourceType = Literal["account", "card"]
DestinationType = Literal["account", "card", "iban"]
BalanceQuery = Literal["SINGLE", "TOTAL", "LIST"]
BalanceScope = Literal["account", "card", "combined"]


class Contract(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class ErrorCategory(StrEnum):
    PROVIDER_FAILURE = "PROVIDER_FAILURE"
    INVALID_INTELLIGENCE_OUTPUT = "INVALID_INTELLIGENCE_OUTPUT"
    UNKNOWN_TOOL = "UNKNOWN_TOOL"
    UNAUTHORIZED_TOOL = "UNAUTHORIZED_TOOL"
    INVALID_ARGUMENTS = "INVALID_ARGUMENTS"
    INVALID_TASK_REFERENCE = "INVALID_TASK_REFERENCE"
    STATE_CONFLICT = "STATE_CONFLICT"
    CONFIRMATION_FAILURE = "CONFIRMATION_FAILURE"
    BUSINESS_ERROR = "BUSINESS_ERROR"
    FINANCIAL_EXECUTION_ERROR = "FINANCIAL_EXECUTION_ERROR"
    UNKNOWN_FINANCIAL_OUTCOME = "UNKNOWN_FINANCIAL_OUTCOME"


class StructuredError(Contract):
    """Stable code and safe, application-authored public text."""

    category: ErrorCategory
    code: Identifier
    message: Text
    transfer_limit_rial: Annotated[int, Field(strict=True, gt=0)] | None = None


class RequestContext(Contract):
    """Built by the backend from the authenticated session."""

    model_config = ConfigDict(frozen=True)

    request_id: Identifier
    session_id: Identifier
    customer_id: Identifier
    reply_to_message_id: Identifier | None = None
    reply_to_confirmation_id: Identifier | None = None


class AgentRequest(Contract):
    """Internal request after the interaction layer has bound trusted context."""

    context: RequestContext
    message: Text


class ResponseOption(Contract):
    label: Text
    value: Text
    task_id: Identifier | None = None


class PresentedConfirmation(Contract):
    task_id: Identifier
    confirmation_id: Identifier


class AgentResponse(Contract):
    request_id: Identifier
    assistant_message_id: Identifier | None = None
    message: Text
    input_type: Literal["text", "choice_or_text"] = "text"
    options: list[ResponseOption] = Field(default_factory=list)
    confirmations: list[PresentedConfirmation] = Field(default_factory=list)
    error: StructuredError | None = None

    @model_validator(mode="after")
    def check_options(self):
        if bool(self.options) != (self.input_type == "choice_or_text"):
            raise ValueError("Only choice-or-text responses require options.")
        return self
