import pytest

from app.contracts import UserRequest
from app.rule_based_processor import process_request


@pytest.mark.parametrize("message,tool,fields", [
    ("موجودی کارت اصلی", "balance", {"source": "اصلی"}),
    ("پرداخت قسط ازدواج", "installment_payment", {"destination": "ازدواج"}),
    ("۵۰۰۰۰ منتقل علی", "money_transfer", {"amount": "۵۰۰۰۰", "destination": "علی"}),
    ("منتقل قسط کارت", "balance", {"source": "کارت"}),
    ("منتقل و قسطی", "installment_payment", {"destination": "قسطی"}),
    ("سلام", None, {}),
    ("کارت", "balance", {"source": None}),
    ("قسط", "installment_payment", {"destination": None}),
    ("منتقل", "money_transfer", {"amount": "منتقل", "destination": None}),
    ("  ۰۵٬۰۰۰\tمنتقل\nعلی  ", "money_transfer", {"amount": "۰۵٬۰۰۰", "destination": "علی"}),
])
def test_process_request(message, tool, fields):
    request = UserRequest(request_id="REQ_001", message=message)
    decision = process_request(request)
    if tool is None:
        assert decision.model_dump() == {"type": "FINAL_ANSWER", "message": "عملکرد ناموفق"}
    else:
        assert decision.model_dump() == {"type": "TOOL_REQUEST", "tool": tool, "arguments": fields}
    assert request.message == message
