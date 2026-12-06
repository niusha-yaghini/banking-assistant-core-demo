"""Read-only resource detail contracts. Only synthetic identifiers may be exposed by Playground."""

from typing import Literal

from pydantic import Field

from .contracts import Contract, SourceType, Text

DetailsQuery = Literal["DETAILS", "CARD_NUMBER", "CVV2", "EXPIRY_DATE", "ACCOUNT_NUMBER", "IBAN"]
DETAIL_FIELDS = {
    "CARD_NUMBER": "card_number", "CVV2": "cvv2", "EXPIRY_DATE": "expiry_date",
    "ACCOUNT_NUMBER": "account_number", "IBAN": "iban",
}
DETAIL_LABELS = {
    "DETAILS": "جزئیات کامل", "CARD_NUMBER": "شماره کارت", "CVV2": "CVV2",
    "EXPIRY_DATE": "تاریخ انقضا", "ACCOUNT_NUMBER": "شماره حساب", "IBAN": "شماره شبا",
}
CARD_QUERIES = frozenset({"CARD_NUMBER", "CVV2", "EXPIRY_DATE"})


def default_details_scope(query):
    if query in CARD_QUERIES:
        return "card"
    if query in {"ACCOUNT_NUMBER", "IBAN"}:
        return "account"
    return None


class BankingDetailsFields(Contract):
    query_type: DetailsQuery | None = Field(
        default=None, description="DETAILS for complete resource details; otherwise only the requested field. "
        "Use balance for standalone balance inquiries.",
    )
    source_type: SourceType | None = Field(
        default=None, description="Type of the referenced owned resource, not the type of the requested field. "
        "A card reference may identify its linked account number or IBAN.",
    )
    source_reference: Text | None = Field(
        default=None, description="Specific owned card or account label, alias or exact resource ID. "
        "Omit when the identity is unspecified; do not guess.",
    )


class ResourceDetails(Contract):
    source_label: Text
    source_type: SourceType
    card_number: Text | None = Field(default=None, repr=False)
    cvv2: Text | None = Field(default=None, repr=False)
    expiry_date: Text | None = Field(default=None, repr=False)
    account_number: Text | None = Field(default=None, repr=False)
    iban: Text | None = Field(default=None, repr=False)
    balance_rial: int | None = None


class BankingDetailsResultData(ResourceDetails):
    kind: Literal["banking_details"] = "banking_details"
    query_type: DetailsQuery
