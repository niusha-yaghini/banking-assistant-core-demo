"""Optional current-turn evidence checks. Full intent and approval remain host responsibilities."""

import re

from .contracts import Contract, ErrorCategory, StructuredError
from .persian_text import literal_key
from .tools import InstallmentPaymentInput, LoanInquiryInput, MoneyTransferInput, UpdateTaskInput

_RAW_FIELDS = ("amount", "recipient", "source", "loan_reference", "installment_reference", "source_reference")


def validate_current_turn_evidence(request, tool: str, arguments: Contract, task) -> StructuredError | None:
    """Reject missing literal evidence in financial proposals and loan inquiry references."""
    if tool == "confirm_task":
        return StructuredError(category=ErrorCategory.CONFIRMATION_FAILURE, code="SEMANTIC_APPROVAL_UNAVAILABLE",
                               message="شواهد مستقل برای تأیید این عملیات در دسترس نیست.")
    if isinstance(arguments, UpdateTaskInput):
        arguments = arguments.new_changes(task)
        if arguments.tool == "balance":
            return None
    elif not isinstance(arguments, (MoneyTransferInput, InstallmentPaymentInput, LoanInquiryInput)):
        return None
    message = literal_key(request.message)
    for field in _RAW_FIELDS:
        value = getattr(arguments, field, None)
        if value is not None:
            span = re.escape(literal_key(value))
            if re.search(rf"(?<![\w\u200c]){span}(?![\w\u200c])", message) is None:
                return StructuredError(category=ErrorCategory.INVALID_ARGUMENTS, code="UNSUPPORTED_RAW_EVIDENCE",
                                       message="بخشی از اطلاعات پیشنهادی در پیام فعلی پیدا نشد.")
    return None
