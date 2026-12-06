"""Normalize an extracted monetary phrase without interpreting dialogue."""

from dataclasses import dataclass

from app.amount_policy import interpret_amount

from .contracts import ResponseOption


@dataclass(frozen=True)
class AmountEvidence:
    raw: str
    status: str
    digit: int | None
    unit: str | None
    scale: int | None
    amount_rial: int | None


def normalize_amount(raw: str) -> AmountEvidence:
    amount = interpret_amount(raw)
    if amount.status == "MISSING_UNIT":
        if amount.scale is None:
            return AmountEvidence(raw, "AMBIGUOUS_SCALE", amount.digit, "toman", None, None)
        amount = interpret_amount(raw, previous=amount, qualifier="تومان")
    return AmountEvidence(raw, amount.status, amount.digit, amount.unit, amount.scale, amount.amount_rial)


def scale_options(amount: AmountEvidence) -> list[ResponseOption]:
    if amount.status != "AMBIGUOUS_SCALE" or amount.digit is None or amount.digit <= 0:
        return []
    number = str(amount.digit).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
    return [ResponseOption(label=f"{number} {scale} تومان", value=f"{number} {scale} تومان")
            for scale in ("هزار", "میلیون")]


def resolves_pending_amount(previous: str, current: str) -> bool:
    old, new = normalize_amount(previous), normalize_amount(current)
    if new.status != "RESOLVED":
        return False
    if old.status == "AMBIGUOUS_SCALE":
        return old.digit == new.digit and old.unit == new.unit and new.scale in (1000, 1000000)
    return old.status == "MISSING_NUMBER" and old.unit == new.unit
