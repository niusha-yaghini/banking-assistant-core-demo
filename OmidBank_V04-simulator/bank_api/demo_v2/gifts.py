"""Gift orders use the same pricing, immutable previews and payment rules as checkout."""
from datetime import timedelta
import json

from ..sim_v21 import gift
from ..store import digest
from .ledger import local_time


def orders(journal, owner, user, daily, other):
    state = journal.state
    history = state["v21"]["gift_orders"]
    if any(order["owner"] == owner for order in history.values()):
        return
    for age, recipient, value, design, package, issued in (
            (42, owner, 5_000_000, 3, 2, True),
            (8, other, 20_000_000, 2, 3, True),
            (2, other, 10_000_000, 4, 2, False)):
        target = state["users"][recipient]
        info = target["customerInfo"]
        when = local_time(journal.now.date()-timedelta(days=age), 13, 26)
        rid, number = journal.allocate(), journal.allocate()
        preview = gift.preview(
            dict(sourceDepositNumber=daily["depositNumber"], amount=value, designId=design,
                 packagingId=package, textId=design),
            dict(nationalCode=recipient, donated=owner != recipient, fullName=info["customerFullName"],
                 phoneNumber=target["mobileNumber"], city=info["cityName"], province=target["_fixture"]["province"],
                 address=info["address"], postalCode=info["postCode"], houseNumber="۱۶", floor="۲"))
        row = dict(owner=owner, requestId=rid, id=number, tracker=f"SIM-V2-GIFT-{rid}", **preview,
                   business_signature=digest(json.dumps(preview, sort_keys=True, separators=(",", ":"))),
                   step=2 if issued else 1, result=None, verify_signature=None, created=int(when.timestamp()), pan=None)
        if issued:
            row["pan"] = str(9_000_000_000_000_000 + number)
            row["transactionId"] = journal.post(when, owner, daily, preview["card"]["totalPayment"],
                "gift_card", "خرید کارت هدیه با احتساب هزینه صدور و ارسال", counterparty="امیدبانک")
            row["result"] = dict(pan=row["pan"], maxDeliveryDate=row["created"] + 7*86400,
                                 fullAddress=gift.address(preview["receiver"]), currentStatus=2)
            row["verify_signature"] = "seeded-no-replay"
        history[str(rid)] = row
