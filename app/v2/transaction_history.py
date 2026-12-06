"""Typed transaction query fields and customer-visible ledger rows."""

from typing import Literal
from datetime import datetime

from pydantic import AwareDatetime, Field

from .contracts import Contract, Identifier, Text
from .transaction_dates import TEHRAN, persian_parts


TransactionQuery = Literal["LATEST", "LIST", "COUNT", "TOTAL", "LIST_WITH_TOTAL"]
TransactionPeriod = Literal[
    "ALL_TIME", "TODAY", "YESTERDAY", "THIS_WEEK", "LAST_WEEK", "THIS_MONTH", "LAST_MONTH",
    "THIS_YEAR", "LAST_YEAR", "ROLLING_DAYS", "CUSTOM",
]
ALL_TRANSACTIONS = "ALL_TRANSACTIONS"
TRANSACTION_ROW_LIMIT = 200
PERIOD_LABELS = {
    "TODAY": "امروز", "YESTERDAY": "دیروز", "THIS_WEEK": "این هفته", "LAST_WEEK": "هفته گذشته",
    "THIS_MONTH": "این ماه", "LAST_MONTH": "ماه گذشته", "THIS_YEAR": "امسال", "LAST_YEAR": "سال گذشته",
    "CUSTOM": "بازه دلخواه", "ALL_TIME": "همه تاریخ‌ها",
}


def is_directional_report(query_type, direction) -> bool:
    """List and aggregate incoming/outgoing funds, not count/latest queries."""
    return direction in {"CREDIT", "DEBIT"} and query_type in {None, "LIST", "TOTAL", "LIST_WITH_TOTAL"}


class TransactionInquiryFields(Contract):
    query_type: TransactionQuery | None = Field(default=None, description="Requested result shape. Use LIST_WITH_TOTAL for income and spending reports, including questions about how much came in or went out.")
    source_type: Literal["account", "card", "all"] | None = Field(default=None, description="Requested resource scope. For transaction lists, latest transactions and directional reports, generic or unspecified references require a specific resource or explicit overall choice. Never use all just because no resource was named.")
    source_reference: Text | None = Field(default=None, description="Owned specific account or card reference, or the selected ALL_TRANSACTIONS value. Omit for unspecified or generic references to accounts or cards.")
    period: TransactionPeriod | None = Field(default=None, description="Requested calendar or rolling period. Omit unspecified ranges; ALL_TIME is explicit.")
    days: int | None = Field(default=None, ge=1, le=3660, description="Number of local days for ROLLING_DAYS, including today.")
    start_date: Text | None = Field(default=None, max_length=16, description="CUSTOM start: YYYY-MM-DD or MM-DD; for a whole month YYYY-MM or MM. Omit an unstated year. LAST_YEAR-MM[-DD] for prior year; TODAY or MONTH_START for relative bounds. Month precision starts at its first day.")
    end_date: Text | None = Field(default=None, max_length=16, description="CUSTOM inclusive end: YYYY-MM-DD or MM-DD; for a whole month YYYY-MM or MM. Omit an unstated year. LAST_YEAR-MM[-DD] for prior year; TODAY or MONTH_START for relative bounds. Month precision ends at its last day. For one day or month repeat the same value in both bounds.")
    date_calendar: Literal["PERSIAN", "GREGORIAN"] | None = Field(default=None, description="Calendar of CUSTOM dates. Persian is the default; use Gregorian only when established.")
    direction: Literal["CREDIT", "DEBIT", "ALL"] | None = Field(default=None, description="CREDIT for incoming funds, DEBIT for outgoing funds, ALL for both directions.")
    min_amount: Text | None = Field(default=None, description="Inclusive minimum absolute amount. Preserve the original monetary phrase.")
    max_amount: Text | None = Field(default=None, description="Inclusive maximum absolute amount. Preserve the original monetary phrase. Set both bounds for an exact amount.")


class LedgerMovement(Contract):
    account_id: Identifier
    card_id: Identifier | None = None
    amount_rial: int
    source_label: Text


class LedgerEvent(Contract):
    transaction_id: Identifier
    committed_at: AwareDatetime
    description: Text
    movements: tuple[LedgerMovement, ...]
    internal: bool


class TransactionRow(Contract):
    transaction_id: Identifier
    committed_at: AwareDatetime
    local_date: Text
    description: Text
    source_label: Text
    signed_amount_rial: int
    internal: bool


def transaction_row(event: LedgerEvent, movements: list[LedgerMovement]) -> TransactionRow:
    local = event.committed_at.astimezone(TEHRAN)
    year, month, day = persian_parts(local.date())
    return TransactionRow(transaction_id=event.transaction_id, committed_at=event.committed_at,
                          local_date=f"{year:04d}/{month:02d}/{day:02d} {local:%H:%M}",
                          description=event.description,
                          source_label="، ".join(dict.fromkeys(item.source_label for item in movements)),
                          signed_amount_rial=sum(item.amount_rial for item in movements), internal=event.internal)


class TransactionInquiryResultData(Contract):
    kind: Literal["transaction_inquiry"] = "transaction_inquiry"
    query_type: TransactionQuery
    count: int = Field(ge=0)
    credit_rial: int | None = Field(default=None, ge=0)
    debit_rial: int | None = Field(default=None, ge=0)
    rows: list[TransactionRow] = Field(default_factory=list, max_length=TRANSACTION_ROW_LIMIT)
    scope_label: Text | None = None
    direction: Literal["CREDIT", "DEBIT", "ALL"] = "ALL"
    period_label: Text | None = None
