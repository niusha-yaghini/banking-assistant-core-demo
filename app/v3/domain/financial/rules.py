"""Single entry point for validating and applying synthetic plans."""
from ..security.context import AccessDenied
from . import batch, single
from .contracts import BatchPlan
from .policy import (
    CONFIRM_PERMISSION, MAX_AMOUNT_RIAL, PENDING, PERMISSION, TERMINAL,
    Rejected, authorize, canonical, digest, directory, find,
)


def quote(plan, snapshot, metadata, customer_id, *, check_eligibility=True):
    if isinstance(plan, BatchPlan):
        if metadata.get("remote"):
            raise Rejected("SEPARATE_CONFIRMATIONS_REQUIRED")
        return batch.quote_batch(plan, snapshot, metadata, customer_id)
    return single.quote(plan, snapshot, metadata, customer_id, check_eligibility=check_eligibility)


def apply(plan, approved_quote, snapshot, metadata, customer_id, operation_id, today):
    if metadata.get("remote"):
        raise AccessDenied("REMOTE_EFFECT_REQUIRED")
    execute = batch.apply_batch if isinstance(plan, BatchPlan) else single.apply
    return execute(plan, approved_quote, snapshot, metadata, customer_id, operation_id, today)
