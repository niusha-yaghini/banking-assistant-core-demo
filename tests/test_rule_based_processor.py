import pytest

from app.contracts import (
    BalanceTask,
    FailedTask,
    InstallmentPaymentTask,
    MoneyTransferTask,
    UserRequest,
)
from app.rule_based_processor import process_request


@pytest.mark.parametrize("message,tool,task_type,fields", [
    ("موجودی کارت اصلی", "balance", BalanceTask, {"source": "اصلی"}),
    ("پرداخت قسط ازدواج", "installment_payment", InstallmentPaymentTask, {"destination": "ازدواج"}),
    ("۵۰۰۰۰ منتقل علی", "money_transfer", MoneyTransferTask, {"amount": "۵۰۰۰۰", "destination": "علی"}),
    ("منتقل قسط کارت", "balance", BalanceTask, {"source": "کارت"}),
    ("منتقل و قسطی", "installment_payment", InstallmentPaymentTask, {"destination": "قسطی"}),
    ("سلام", None, FailedTask, {}),
    ("کارت", "balance", BalanceTask, {"source": None}),
    ("قسط", "installment_payment", InstallmentPaymentTask, {"destination": None}),
    ("منتقل", "money_transfer", MoneyTransferTask, {"amount": "منتقل", "destination": None}),
    ("  ۰۵٬۰۰۰\tمنتقل\nعلی  ", "money_transfer", MoneyTransferTask, {"amount": "۰۵٬۰۰۰", "destination": "علی"}),
])
def test_process_request(message, tool, task_type, fields):
    request = UserRequest(request_id="REQ_001", message=message)
    task = process_request(request, "TASK_001")
    assert isinstance(task, task_type)
    assert task.model_dump() == {
        "task_id": "TASK_001", "request_id": request.request_id, "tool": tool,
        "status": "failed" if tool is None else "selected", "slots": fields,
    }
    assert request.message == message
