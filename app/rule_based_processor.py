"""Temporary development rules for producing a validated Planner decision."""

from .contracts import (
    BalanceArguments,
    FinalAnswer,
    InstallmentPaymentArguments,
    MoneyTransferArguments,
    LegacyDecision,
    ToolRequest,
    UserRequest,
)


FAILED_REPLY = "عملکرد ناموفق"


def process_request(request: UserRequest) -> LegacyDecision:
    words = request.message.split()
    third_word = words[2] if len(words) >= 3 else None

    if "کارت" in request.message:
        return ToolRequest(
            type="TOOL_REQUEST", tool="balance", arguments=BalanceArguments(source=third_word)
        )
    if "قسط" in request.message:
        return ToolRequest(
            type="TOOL_REQUEST", tool="installment_payment",
            arguments=InstallmentPaymentArguments(destination=third_word),
        )
    if "منتقل" in request.message:
        return ToolRequest(
            type="TOOL_REQUEST", tool="money_transfer",
            arguments=MoneyTransferArguments(amount=words[0], destination=third_word),
        )
    return FinalAnswer(type="FINAL_ANSWER", message=FAILED_REPLY)
