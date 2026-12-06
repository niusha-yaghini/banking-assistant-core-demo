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
    return AmountEvidence(raw, amount.status, amount.digit, amount.unit, amount.scale, amount.amount_rial)


def scale_options(amount: AmountEvidence) -> list[ResponseOption]:
    # A positive unscaled amount without a currency may use the same
    # clarification choices as an ambiguous toman amount. Neither choice
    # is accepted until the user explicitly selects or supplies an amount.
    if amount.digit is None or amount.digit <= 0:
        return []
    if not (amount.status == "AMBIGUOUS_SCALE" or (
        amount.status == "MISSING_UNIT" and amount.scale is None
    )):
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
    if old.status == "MISSING_UNIT":
        return old.digit == new.digit and (old.scale is None or old.scale == new.scale)
    return old.status == "MISSING_NUMBER" and old.unit == new.unit
