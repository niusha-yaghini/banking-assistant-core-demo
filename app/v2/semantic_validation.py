"""Optional current-turn evidence checks. Full intent and approval remain host responsibilities."""

import re

from .contracts import Contract, ErrorCategory, StructuredError
from .persian_text import literal_key
from .tools import InstallmentPaymentInput, LoanInquiryInput, MoneyTransferInput

_RAW_FIELDS = ("amount", "recipient", "source", "loan_reference", "installment_reference", "source_reference")


def validate_current_turn_evidence(request, tool: str, arguments: Contract, task) -> StructuredError | None:
    """Reject missing literal evidence in financial proposals and loan inquiry references."""
    if tool == "confirm_task":
        return StructuredError(category=ErrorCategory.CONFIRMATION_FAILURE, code="SEMANTIC_APPROVAL_UNAVAILABLE",
                               message="شواهد مستقل برای تأیید این عملیات در دسترس نیست.")
    if not isinstance(arguments, (MoneyTransferInput, InstallmentPaymentInput, LoanInquiryInput)):
        return None
    message = literal_key(request.message)
    for field in _RAW_FIELDS:
        value = getattr(arguments, field, None)
        if value is not None:
            span = re.escape(literal_key(value))
            if re.search(rf"(?<![\w\u200c]){span}(?![\w\u200c])", message) is None:
                if task is not None and (task.session_id, task.customer_id, task.tool, task.task_id) == (
                    request.context.session_id, request.context.customer_id, tool, arguments.task_id
                ):
                    historical = task.historical_value(field, value)
                    if historical and historical.evidence and historical.evidence.value == value:
                        continue
                return StructuredError(category=ErrorCategory.INVALID_ARGUMENTS, code="UNSUPPORTED_RAW_EVIDENCE",
                                       message="بخشی از اطلاعات پیشنهادی در پیام فعلی پیدا نشد.")
    return None
