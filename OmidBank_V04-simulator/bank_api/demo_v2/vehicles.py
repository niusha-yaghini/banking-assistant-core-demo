"""Additional synthetic histories, independent of balances, grants and user edits."""
from datetime import datetime, timedelta

from ..contracts import OPERATIONS, validate
from ..sim_v22.state import plate_string
from ..sim_v22.vehicles import empty_detail, plate_key

REVISION = "vehicleHistoryV1"


def install(state, users, marker, now: datetime):
    if marker.get(REVISION) or not users:
        return False
    ext = state["v22"]
    for owner, user, *_ in users:
        plates = ext["plates"][owner]
        number = user["id"]
        scenarios = (
            ("خودروی خانواده", 46, "س", 728 + number, 44, False, 385_000),
            ("خودروی محل کار", 73, "ن", 215 + number, 68, True, 0),
        )
        for index, (name, left, letter, mid, right, paid, toll) in enumerate(scenarios):
            ident = f"SIM-HISTORY-{number}-{index}"
            data = dict(name=name, left=left, alphabet=letter, mid=mid, right=right,
                        ownerNationalCode=owner, ownerPhoneNumber=user["mobileNumber"])
            if ident in plates or any(plate_key(row) == plate_key(data) for row in plates.values()):
                continue
            detail = empty_detail(data)
            queried = now - timedelta(days=2 if paid else 1, hours=number)
            history = (
                ("تهران", "بزرگراه شهید همت، مسیر غرب", "تجاوز از سرعت مجاز", "دوربین", 1_500_000),
                ("کرج", "بلوار جمهوری، تقاطع بهشتی", "توقف ممنوع", "الصاقی", 650_000),
            )
            for offset, (city, location, violation, method, amount) in enumerate(history):
                stamp = queried - timedelta(days=5 + offset * 8, hours=3 + number)
                code = f"{number}{index}{offset}"
                detail["items"].append(dict(
                    amount=amount, billID="SIM-BILL-" + code, paymentID="SIM-PAY-" + code,
                    city=city, location=location, dateTime=stamp.isoformat(), type=violation,
                    typeCode=str(2100 + offset), delivery=method, hasImage=offset == 0,
                    officerIdentificationCode="" if not offset else "SIM-M-" + code,
                    serialNumber="SIM-SERIAL-" + code, uniqueID="SIM-TRAFFIC-" + code, isPaid=paid,
                ))
            detail.update(isPaid=paid, lastDateInquiry=int(queried.timestamp()),
                          totalAmount=sum(row["amount"] for row in detail["items"]),
                          billID=ident + "-B", paymentID=ident + "-P")
            validate(OPERATIONS["get_car_plate_detail"]["data_schema"], detail)
            plates[ident] = {"id": ident, **data, "detail": detail}
            ext["toll_fixtures"][owner].setdefault(plate_string(data), {
                "TotalBill": toll, "LockedByPolice": False, "Date": int(now.timestamp()),
            })
    marker[REVISION] = True
    return True
