"""Synthetic destination registration values and identifier format checks."""

from contextvars import ContextVar
from dataclasses import dataclass, field
import re

from .contracts import RequestContext, SourceType
from .persian_text import fold_digits


DESTINATION_LABELS = {"card": "کارت", "account": "حساب", "iban": "شبا"}
DESTINATION_NUMBER_LABELS = {kind: f"شماره {label}" for kind, label in DESTINATION_LABELS.items()}
REGISTER_DESTINATION = "REGISTER_DESTINATION"
DECLINE_DESTINATION = "DECLINE_DESTINATION"
DESTINATION_INPUT = "DESTINATION_INPUT"
CHANGE_DESTINATION_TYPE = "CHANGE_DESTINATION_TYPE"
DESTINATION_LENGTH_HINTS = {
    "card": "۱۶ رقم", "account": "۱۰ رقم در بانک آزمایشی", "iban": "۲۴ رقم پس از IR",
}
DESTINATION_CHOICES = {kind: f"REGISTER_{kind.upper()}" for kind in DESTINATION_LABELS}
REGISTRATION_CHOICES = {REGISTER_DESTINATION, DECLINE_DESTINATION, DESTINATION_INPUT, CHANGE_DESTINATION_TYPE, *DESTINATION_CHOICES.values()}
IDENTIFIER_REASONS = {"DESTINATION_IDENTIFIER_REQUIRED", "INVALID_DESTINATION_DETAILS", "DUPLICATE_DESTINATION"}


def offers_registration_consent(task, value):
    return value in {REGISTER_DESTINATION, DECLINE_DESTINATION} and task is not None and any(
        pending.field == "recipient" and pending.reason == "DESTINATION_REGISTRATION_CONSENT"
        and any(option.value == value for option in pending.options)
        for pending in task.pending_inputs
    )


@dataclass(frozen=True)
class DestinationSubmission:
    scope: RequestContext
    task_id: str
    revision: int
    value: str
    identifier: str | None = field(default=None, repr=False)


destination_submission: ContextVar[DestinationSubmission | None] = ContextVar("destination_submission", default=None)


def compact_identifier(value: str) -> str:
    return re.sub(r"[ \t-]", "", fold_digits(value.strip())).upper()


def is_identifier_entry(value: str) -> bool:
    return re.fullmatch(r"(?:IR)?[0-9]+", compact_identifier(value)) is not None


def masked_destination_identifier(value: str) -> str:
    compact = compact_identifier(value)
    digits = compact.removeprefix("IR")
    suffix = " " + digits[-4:] if len(digits) > 4 else ""
    return ("IR " if compact.startswith("IR") else "") + "••••" + suffix


def validate_destination_identifier(kind: str, value: str, account_pattern: str, *, strict: bool = True) -> str | None:
    compact = compact_identifier(value)
    if not strict:
        # Sandbox only: keep the identifier numeric and canonical, but skip length,
        # account prefix and checksum rules. Never bypass registration ownership.
        if kind == "iban":
            digits = compact.removeprefix("IR")
            return "IR" + digits if re.fullmatch(r"[0-9]+", digits) else None
        if kind in {"card", "account"}:
            return compact if re.fullmatch(r"[0-9]+", compact) else None
        return None
    if kind == "account":
        return compact if re.fullmatch(r"[0-9]+", compact) and re.fullmatch(account_pattern, compact) else None
    if kind == "iban":
        if (re.fullmatch(r"IR[0-9]{24}", compact) and 2 <= int(compact[2:4]) <= 98
                and int(compact[4:] + "1827" + compact[2:4]) % 97 == 1):
            return compact
    if kind == "card" and re.fullmatch(r"[0-9]{16}", compact) and int(compact):
        digits = [int(digit) * (2 if index % 2 == 0 else 1) for index, digit in enumerate(compact)]
        if sum(digit - 9 if digit > 9 else digit for digit in digits) % 10 == 0:
            return compact
    return None


_SYNTHETIC_TOKEN = re.compile(r"SYN-DEST-(CARD|ACCOUNT)-[A-Z0-9]{1,8}")
_SYNTHETIC_SPAN = re.compile(rf"(?<![\w-]){_SYNTHETIC_TOKEN.pattern}(?![\w-])")
_POTENTIAL_PRIVATE_NUMBER = re.compile(r"\d(?:[\s.\-/٬،\u200c–—]*\d){3,}")
_POTENTIAL_LABELED_NUMBER = re.compile(r"\d(?:[\s.\-/٬،\u200c–—]*\d){7,}")
_DESTINATION_LABEL = re.compile(
    r"(?<!\w)(?:[کك]ارت|حساب|شبا|iban|card|account)(?:\s+(?:مقصد|بانکی|number))?\s*[:：#-]?\s*(?:IR\s*)?$",
    re.I,
)


def synthetic_destination_type(value: str) -> SourceType | None:
    token = _SYNTHETIC_TOKEN.fullmatch(value)
    if token is None:
        return None
    return "card" if token[1] == "CARD" else "account"


def synthetic_destination_span(message: str, value: str) -> tuple[int, int] | None:
    matches = [match.span() for match in _SYNTHETIC_SPAN.finditer(message) if match.group() == value]
    return matches[0] if len(matches) == 1 else None


def contains_private_destination_number(text: str, *, require_label: bool = False) -> bool:
    remaining = _SYNTHETIC_SPAN.sub(" ", text)
    pattern = _POTENTIAL_LABELED_NUMBER if require_label else _POTENTIAL_PRIVATE_NUMBER
    return any(
        not require_label or _DESTINATION_LABEL.search(remaining[max(0, match.start() - 40):match.start()])
        for match in pattern.finditer(remaining)
    )
