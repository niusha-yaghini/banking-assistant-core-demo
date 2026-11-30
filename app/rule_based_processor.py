"""Temporary development rules for selecting a tool and populating a task."""

from .contracts import (
    BalanceSlots,
    BalanceTask,
    EmptySlots,
    FailedTask,
    InstallmentPaymentSlots,
    InstallmentPaymentTask,
    MoneyTransferSlots,
    MoneyTransferTask,
    Task,
    UserRequest,
)


FAILED_REPLY = "عملکرد ناموفق"


def process_request(request: UserRequest, task_id: str) -> Task:
    words = request.message.split()
    third_word = words[2] if len(words) >= 3 else None
    task_ids = {"task_id": task_id, "request_id": request.request_id}

    if "کارت" in request.message:
        return BalanceTask(
            **task_ids, tool="balance", status="selected", slots=BalanceSlots(source=third_word)
        )
    if "قسط" in request.message:
        return InstallmentPaymentTask(
            **task_ids, tool="installment_payment", status="selected",
            slots=InstallmentPaymentSlots(destination=third_word),
        )
    if "منتقل" in request.message:
        return MoneyTransferTask(
            **task_ids, tool="money_transfer", status="selected",
            slots=MoneyTransferSlots(amount=words[0], destination=third_word),
        )
    return FailedTask(**task_ids, tool=None, status="failed", slots=EmptySlots())
