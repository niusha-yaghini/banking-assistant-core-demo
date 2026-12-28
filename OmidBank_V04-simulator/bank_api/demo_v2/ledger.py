"""One-off statement history. Only the simulator's two identified local customers are eligible."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from ..installment_schedule import _jalali_new_year

TEHRAN = ZoneInfo("Asia/Tehran")


def month_number(date):
    year = date.year - 621
    if date < _jalali_new_year(year):
        year -= 1
    days = (date - _jalali_new_year(year)).days
    return year * 12 + (days // 31 if days < 186 else 6 + (days - 186) // 30)


def local_day(month_number, day):
    """Use days common to all twelve months so February/Esfand never overflow."""
    year, month = divmod(month_number, 12)
    if not 1 <= day <= 29:
        raise ValueError("Invalid fixture day")
    return _jalali_new_year(year) + timedelta(days=month * 30 + min(6, month) + day - 1)


def local_time(day, hour, minute):
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=TEHRAN)


class Journal:
    def __init__(self, state, now):
        self.state = state
        self.now = now
        self.month = month_number(now.date())
        self.entries = []
        self.original_size = len(state["ledger"])

    def allocate(self):
        value = self.state["next_id"]
        self.state["next_id"] += 1
        return value

    def post(self, when, owner, account, amount, kind, description, *, incoming=False,
             counterparty=None, destination=None, fee=0, pay_id=""):
        """External payroll/merchant entries are one-sided. Local transfers have matching credits."""
        if when >= self.now:
            return None
        if type(amount) is not int or amount <= 0 or fee < 0 or (incoming and (destination or fee)):
            raise ValueError("Invalid posting")
        number = self.allocate()
        dest, receiver = destination or ({}, None)
        source = {} if incoming else account
        target = account if incoming else dest
        tx = dict(id=number, owner=owner, amount=amount, fee=fee, debitAmount=amount+fee,
                  source=source.get("depositNumber", ""), sourceIban=source.get("depositIban", ""),
                  destination=target.get("depositNumber", ""), destinationIban=target.get("depositIban", ""),
                  kind=kind, sourceCard="", tracker=f"SIM-V2-{number:08d}", timestamp=int(when.timestamp()),
                  created=when.astimezone(timezone.utc).isoformat(timespec="seconds"),
                  description=description, payId=pay_id, transfer_id=number)
        if counterparty:
            tx["demoParty"] = counterparty
        self.entries.append((tx, account, incoming, dest, receiver))
        return number

    def apply(self, accounts):
        from ..simulator import Simulator
        state = self.state
        # The top-up is opening capital. It is never counted as income or a customer transfer.
        adjustments = []
        for account, target in accounts:
            delta = max(0, target - account["availableBalance"])
            account["balance"] += delta
            account["availableBalance"] += delta
            adjustments.append({"account": account["depositNumber"], "added_irr": delta})
        for tx, account, credit, dest, receiver in sorted(self.entries, key=lambda x: (x[0]["timestamp"], x[0]["id"])):
            if str(tx["id"]) in state["transactions"]:
                raise ValueError("Transaction collision")
            state["transactions"][str(tx["id"])] = tx
            delta = tx["amount"] if credit else -tx["debitAmount"]
            account["balance"] += delta
            account["availableBalance"] += delta
            if account["availableBalance"] < 0:
                raise ValueError("Insufficient demo opening capital")
            if credit:
                state["ledger"].append(dict(tx, account=account["depositNumber"], credit=True, balance=account["balance"]))
            else:
                if dest:
                    dest["balance"] += tx["amount"]
                    dest["availableBalance"] += tx["amount"]
                Simulator._append_ledger(state, tx, account, dest, receiver)
        # Reconcile backdated entries with the retained journal, including same-second ties.
        # Keep the original projected balance for audit. Never edit a stored transaction or its proof.
        running = {a["depositNumber"]: a["balance"] for a, _ in accounts}
        running.update({dest["depositNumber"]: dest["balance"] for _, _, _, dest, _ in self.entries if dest})
        for index, row in sorted(enumerate(state["ledger"]), key=lambda pair: (
                pair[1]["timestamp"], pair[1]["id"]), reverse=True):
            number = row["account"]
            if number not in running:
                continue
            if index < self.original_size:
                row["beforeDemoV2Balance"] = row["balance"]
            row["balance"] = running[number]
            running[number] -= row["amount"] if row["credit"] else -(row["amount"] + row.get("fee", 0))
            if running[number] < 0:
                raise ValueError("Negative historical balance")
        return adjustments
