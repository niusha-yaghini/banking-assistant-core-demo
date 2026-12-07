"""Minimal evidence-based amount interpretation for the playground."""

import re
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, StrictStr

from .contracts import Contract


def require_nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("Message must contain non-whitespace characters")
    return value


AmountText = Annotated[StrictStr, AfterValidator(require_nonblank)]


class TransferAmount(Contract):
    raw_text: AmountText
    number_text: AmountText | None
    digit: int | None
    unit_text: AmountText | None
    unit: Literal["rial", "toman"] | None
    scale: Literal[1, 1000, 1000000] | None
    normalized_amount: int | None = Field(gt=0)
    amount_rial: int | None = Field(gt=0)
    status: Literal["MENTIONED", "MISSING_NUMBER", "MISSING_UNIT", "AMBIGUOUS_SCALE", "RESOLVED", "INVALID"]


UNITS = {"ریال": "rial", "تومان": "toman", "تومن": "toman"}
SCALES = {"هزار": 1000, "میلیون": 1000000}
LITERAL = re.compile(r"(?P<number>[+\-−]?\d{1,12})(?:\s+(?P<scale>هزار|میلیون))?(?:\s+(?P<unit>ریال|تومان|تومن))?")


def whole_amount_mention(raw: str, message: str) -> bool:
    return bool(re.search(
        r"(?<![\d+\-−])(?<!\d[.,٬٫])" + re.escape(raw.strip())
        + r"(?!\d|[.,٬٫]\d|\s+(?:هزار|میلیون|ریال|تومان|تومن)(?!\w))", message
    ))


def scale_choice(text: str, digit: int | None) -> int | None:
    if text in SCALES:
        return SCALES[text]
    choice = LITERAL.fullmatch(text)
    if choice and choice["unit"] is None and int(choice["number"].replace("−", "-")) == digit:
        return SCALES.get(choice["scale"])
    return None


def interpret_amount(
    raw: str, *, previous: TransferAmount | None = None, qualifier: str | None = None,
) -> TransferAmount:
    """Derive every amount field from verbatim evidence, never from proposed numbers."""
    text = raw.strip()
    literal = LITERAL.fullmatch(text)
    number_text = literal["number"] if literal else None
    last_word = (text.rsplit(maxsplit=1) or [""])[-1]
    unit_text = literal["unit"] if literal else last_word if last_word in UNITS else None
    unit = UNITS.get(unit_text)
    scale = SCALES.get(literal["scale"]) if literal else None

    if previous is not None and previous.raw_text == raw:
        number_text, unit_text, unit, scale = (
            previous.number_text, previous.unit_text, previous.unit, previous.scale,
        )
        qualifier = qualifier.strip() if qualifier is not None else None
        if previous.status == "AMBIGUOUS_SCALE" and qualifier:
            scale = scale_choice(qualifier, previous.digit)
        elif previous.status == "MISSING_UNIT" and qualifier in UNITS:
            unit_text, unit = qualifier, UNITS[qualifier]
        elif previous.status == "MISSING_NUMBER" and qualifier and re.fullmatch(r"[+\-−]?\d{1,12}", qualifier):
            number_text = qualifier

    digit = int(number_text.replace("−", "-")) if number_text else None
    if digit is not None and digit <= 0:
        status = "INVALID"
    elif digit is None:
        status = "MISSING_NUMBER" if text in UNITS else "MENTIONED"
    elif unit is None:
        status = "MISSING_UNIT"
    elif unit_text == "تومن" and scale is None:
        status = "AMBIGUOUS_SCALE"
    else:
        scale = scale or 1
        status = "RESOLVED"
    normalized = digit * scale if status == "RESOLVED" else None
    return TransferAmount(
        raw_text=raw, number_text=number_text, digit=digit, unit_text=unit_text, unit=unit,
        scale=scale, normalized_amount=normalized,
        amount_rial=normalized * (10 if unit == "toman" else 1) if normalized is not None else None,
        status=status,
    )
