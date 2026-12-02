"""Optional current-turn evidence checks. Full intent and approval remain host responsibilities."""

import re

from .contracts import Contract, ErrorCategory, StructuredError
from .tools import InstallmentPaymentInput, MoneyTransferInput, UpdateTaskInput

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_RAW_FIELDS = ("amount", "recipient", "source", "loan_reference", "installment_reference", "source_reference")


def _equivalent(text: str) -> str:
    return " ".join(text.translate(_DIGITS).split())


def validate_current_turn_evidence(request, tool: str, arguments: Contract, task) -> StructuredError | None:
    """Reject missing literal evidence in financial proposals. This policy cannot clear confirm."""
    if tool == "confirm_task":
        return StructuredError(category=ErrorCategory.CONFIRMATION_FAILURE, code="SEMANTIC_APPROVAL_UNAVAILABLE",
                               message="شواهد مستقل برای تأیید این عملیات در دسترس نیست.")
    if isinstance(arguments, UpdateTaskInput):
        arguments = arguments.changes
        if arguments.tool == "balance":
            return None
    elif not isinstance(arguments, (MoneyTransferInput, InstallmentPaymentInput)):
        return None
    message = _equivalent(request.message)
    for field in _RAW_FIELDS:
        value = getattr(arguments, field, None)
        if value is not None:
            span = re.escape(_equivalent(value))
            if re.search(rf"(?<![\w\u200c]){span}(?![\w\u200c])", message) is None:
                return StructuredError(category=ErrorCategory.INVALID_ARGUMENTS, code="UNSUPPORTED_RAW_EVIDENCE",
                                       message="بخشی از اطلاعات پیشنهادی در پیام فعلی پیدا نشد.")
    return None
