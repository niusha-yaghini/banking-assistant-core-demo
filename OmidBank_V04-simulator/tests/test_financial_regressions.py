"""Financial regressions through the real persistent simulator dispatcher.

Run with ``python -m unittest discover -s tests -p test_financial_regressions.py -v``.
Each test creates an isolated SQLite database from the packaged two-user seed.
No network, host database, API keys, or running service is used.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bank_api.config import Settings
from bank_api.contracts import OPERATIONS, validate
from bank_api.demo_loans import STATE_KEY as LOAN_STATE
from bank_api.errors import BankError
from bank_api import installment_schedule as schedule
from bank_api.simulator import Simulator
from bank_api.store import StateStore


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "fixtures" / "customers.json"
AS_OF = int(datetime(2026, 12, 6, 9, tzinfo=timezone.utc).timestamp())


class FinancialRegressionTests(unittest.TestCase):
    def setUp(self):
        self.clock = patch("bank_api.simulator.now", return_value=AS_OF)
        self.now = self.clock.start()
        self.addCleanup(self.clock.stop)
        self.directory = tempfile.TemporaryDirectory(prefix="bank-financial-test-")
        self.addCleanup(self.directory.cleanup)
        self.settings = Settings(
            mode="simulator", api_key="local-financial-regression-key-only",
            fixture_file=str(FIXTURE),
            database=str(Path(self.directory.name) / "bank.sqlite3"),
            transfer_profile="sepah-demo-v2",
        )
        self.store = StateStore(self.settings.database, FIXTURE)
        self.sim = Simulator(self.settings, self.store)
        self.fixture = json.loads(FIXTURE.read_text(encoding="utf8"))
        self.bearers = {}
        for user in self.fixture["users"]:
            identity = user["nationalCode"]
            prelogin = self.sim.invoke("get_token", {
                "nationalCode": identity, "mobileNumber": user["mobileNumber"],
            })["data"]["accessToken"]
            self.bearers[identity] = self.sim.invoke("login_um", {
                "userName": user["userName"], "password": user["password"],
            }, prelogin)["data"]["accessToken"]
        self.owner, self.other = [u["nationalCode"] for u in self.fixture["users"]]
        state = self.store.snapshot()
        self.source = state["users"][self.owner]["deposits"][0]["depositNumber"]
        self.destination = state["users"][self.other]["deposits"][0]["depositNumber"]

    def call(self, operation, payload, owner=None, **options):
        # Match the HTTP layer's input check. invoke checks the public response
        # schema before committing a financial mutation.
        validate(OPERATIONS[operation]["request_schema"], payload)
        result = self.sim.invoke(operation, payload, self.bearers[owner or self.owner], **options)
        validate(OPERATIONS[operation]["response_schema"], result)
        self.assertTrue(result["isSuccess"])
        return result["data"]

    def account(self, number):
        state = self.store.snapshot()
        return next(d for user in state["users"].values() for d in user["deposits"]
                    if d["depositNumber"] == number)

    def installments(self, number="L1004", kind=1, page=0, size=100):
        return self.call("get_installments", dict(
            loanNumber=number, installmentType=kind, pageNumber=page, pageSize=size))

    def pay(self, value, number="TEST-LOAN", **changes):
        payload = dict(additionalDescription="financial regression", amount=value,
                       loanNumber=number, depositNumber=self.source,
                       isOtherInstallment=False, saveLoanNumber=False)
        payload.update(changes)
        return self.call("pay_installment", payload)

    def statement(self, number, owner=None):
        return self.call("get_categorized_transaction_report", dict(
            depositNumber=number, payId="", description="", pageSize=1000,
            pageNumber=0, fromDate=0, toDate=0, actionType=None,
            preDefinedDateSearch=None), owner)["items"]

    def transfer(self, value=100_000):
        first = self.call("transfer_to_other_step1", dict(
            sourceDepositNumber=self.source, destinationDepositNumber=self.destination,
            sourceDescription="financial regression", destinationDescription="", amount=value))
        second = self.call("transfer_to_other_step2", dict(
            transactionTransferId=first["transactionTransferId"]))
        payload = dict(tracker=second["tracker"], otp=self.settings.simulation_otp, reasonCode="1")
        return self.call("transfer_to_other_step3", payload), payload

    def install_test_loan(self):
        # 1 paid past, 1 partial past, 1 unpaid past, 1 unpaid today,
        # 1 partial future, 1 unpaid future. Maturity sums outstanding only.
        values = [
            ("1405-08-15", 100), ("1405-08-15", 40), ("1405-08-15", 0),
            ("1405-09-15", 0), ("1405-10-15", 40), ("1405-10-15", 0),
        ]
        rows, declared = [], []
        for position, (due, paid) in enumerate(values, 1):
            rows.append(dict(payStatus=1 if paid == 100 else 2 if paid else 0,
                             penaltyAmount=0, unpaidAmount=100 - paid,
                             payedAmount=paid, delayDay=0,
                             payDate="2026-11-06T09:00:00+03:30" if paid else None))
            declared.append(dict(installment_id=f"test-installment-{position}",
                                 sequence=position, due_date=due, calendar="JALALI",
                                 original_amount_irr=100))
        with self.store.transaction() as state:
            state["users"][self.owner]["loans"]["TEST-LOAN"] = dict(
                amount=600, depositNumber=self.source, auto=False, rows=rows)
            schedules = state[LOAN_STATE][schedule.STATE_KEY]["schedules"]
            schedules.setdefault(self.owner, {})["TEST-LOAN"] = dict(
                loan_number="TEST-LOAN", currency="IRR", allocation_policy="EXACT_TARGET",
                items=declared)

    def test_fee_statement_reconciles_source_and_recipient_and_replay(self):
        before_source = deepcopy(self.account(self.source))
        before_destination = deepcopy(self.account(self.destination))
        receipt, request = self.transfer()
        tid = str(receipt["transactionId"])
        state = self.store.snapshot()
        transaction = state["transactions"][tid]
        self.assertEqual(transaction["fee"], 1700)
        source_row = next(r for r in self.statement(self.source) if r["docNumber"] == tid)
        destination_row = next(r for r in self.statement(self.destination, self.other) if r["docNumber"] == tid)
        self.assertEqual(int(source_row["bed"]), 101_700)
        self.assertEqual(int(source_row["bes"]), 0)
        self.assertEqual(int(destination_row["bed"]), 0)
        self.assertEqual(int(destination_row["bes"]), 100_000)
        for balance in ("balance", "availableBalance"):
            self.assertEqual(before_source[balance] - self.account(self.source)[balance], 101_700)
            self.assertEqual(self.account(self.destination)[balance] - before_destination[balance], 100_000)
        self.assertEqual(int(source_row["balanceAmount"]), self.account(self.source)["balance"])
        self.assertEqual(int(destination_row["balanceAmount"]), self.account(self.destination)["balance"])
        before_replay = self.store.snapshot()
        self.assertEqual(self.call("transfer_to_other_step3", request), receipt)
        self.assertEqual(self.store.snapshot(), before_replay)

    def test_historical_statement_rows_without_debit_amount_include_existing_fee(self):
        receipt, _ = self.transfer()
        tid = str(receipt["transactionId"])
        with self.store.transaction() as state:
            for row in state["ledger"]:
                if str(row["id"]) == tid:
                    row.pop("debitAmount")
            old = next(row for row in state["ledger"] if row["account"] == self.source
                       and not row["credit"] and str(row["id"]) != tid)
            old_tid, old_amount = str(old["id"]), old["amount"]
            old.pop("debitAmount")
            old.pop("fee")
        row = next(r for r in self.statement(self.source) if r["docNumber"] == tid)
        self.assertEqual(int(row["bed"]), 101_700)
        row = next(r for r in self.statement(self.destination, self.other) if r["docNumber"] == tid)
        self.assertEqual(int(row["bes"]), 100_000)
        row = next(r for r in self.statement(self.source) if r["docNumber"] == old_tid)
        self.assertEqual(int(row["bed"]), old_amount)

    def test_fee_is_required_before_any_transfer_is_booked(self):
        with self.store.transaction() as state:
            deposit = state["users"][self.owner]["deposits"][0]
            deposit["balance"] = deposit["availableBalance"] = 100_000
        before = self.store.snapshot()
        with self.assertRaises(BankError):
            self.transfer(100_000)
        self.assertEqual(self.store.snapshot(), before)

    def test_current_fixture_maturity_uses_real_declared_schedules(self):
        # At 1405-09-15, the installment due today is already mature. The
        # previously paid first installment of L1005 contributes nothing.
        for number, count, value in (("L1003", 1, 6_000_000),
                                     ("L1004", 2, 13_500_000),
                                     ("L1005", 2, 24_000_000)):
            with self.subTest(loan=number):
                result = self.installments(number)
                self.assertEqual(result["countOfMaturedUnpaid"], count)
                self.assertEqual(result["totalMaturedUnpaidAmount"], value)
                self.assertEqual(result["totalPaidAmount"] + result["totalUnpaidAmount"], result["amount"])
                self.assertEqual(result["penalty"], 0)

    def test_tehran_midnight_changes_maturity_while_utc_date_is_unchanged(self):
        self.now.return_value = int(datetime(2026, 12, 5, 20, 29, 59, tzinfo=timezone.utc).timestamp())
        self.assertEqual(self.installments("L1003")["countOfMaturedUnpaid"], 0)
        self.now.return_value += 1  # 00:00 in Tehran, still 5 December in UTC.
        result = self.installments("L1003")
        self.assertEqual(result["countOfMaturedUnpaid"], 1)
        self.assertEqual(result["totalMaturedUnpaidAmount"], 6_000_000)

    def test_paid_partial_unpaid_past_today_future_and_pagination(self):
        self.install_test_loan()
        before = self.store.snapshot()
        all_rows = self.installments("TEST-LOAN")
        self.assertEqual((all_rows["countOfPaid"], all_rows["countOfUnpaid"]), (1, 5))
        self.assertEqual((all_rows["totalPaidAmount"], all_rows["totalUnpaidAmount"]), (180, 420))
        self.assertEqual((all_rows["countOfMaturedUnpaid"], all_rows["totalMaturedUnpaidAmount"]), (3, 260))
        for kind, count in ((1, 6), (2, 1), (3, 5)):
            result = self.installments("TEST-LOAN", kind=kind, page=0, size=1)
            self.assertEqual(result["totalRecord"], count)
            self.assertEqual(len(result["loanRows"]), 1)
            self.assertEqual(result["countOfMaturedUnpaid"], 3)
            self.assertEqual(result["totalMaturedUnpaidAmount"], 260)
            self.assertEqual(result["totalUnpaidAmount"], 420)
        self.assertEqual(self.installments("TEST-LOAN", page=999)["loanRows"], [])
        self.assertEqual(self.store.snapshot(), before, "read-only summaries must not mutate stored rows")

    def test_unknown_or_invalid_schedule_does_not_invent_zero_matured_debt(self):
        # The packaged L1001 fixture has no declared schedule.
        result = self.installments("L1001")
        self.assertIsNone(result["countOfMaturedUnpaid"])
        self.assertIsNone(result["totalMaturedUnpaidAmount"])
        self.assertGreater(result["totalUnpaidAmount"], 0)
        with self.store.transaction() as state:
            saved = state[LOAN_STATE][schedule.STATE_KEY]["schedules"][self.owner]["L1004"]
            saved["items"][0]["due_date"] = "1405-12-30"  # invalid non-leap day
        result = self.installments()
        self.assertIsNone(result["countOfMaturedUnpaid"])
        self.assertIsNone(result["totalMaturedUnpaidAmount"])

    def test_schedule_row_mismatch_is_unknown_not_a_fabricated_date(self):
        with self.store.transaction() as state:
            saved = state[LOAN_STATE][schedule.STATE_KEY]["schedules"][self.owner]["L1004"]
            saved["items"][0]["original_amount_irr"] += 1
        result = self.installments()
        self.assertIsNone(result["countOfMaturedUnpaid"])
        self.assertIsNone(result["totalMaturedUnpaidAmount"])

    def test_payments_update_maturity_rows_totals_loan_filters_and_debits(self):
        self.install_test_loan()
        before = deepcopy(self.account(self.source))
        receipts = []
        for amount_value, count, matured, paid, unpaid in (
            (30, 3, 230, 210, 390),  # partially pay the oldest outstanding row
            (30, 2, 200, 240, 360),  # complete that row
            (200, 0, 0, 440, 160),   # settle the remaining past/today rows
            (160, 0, 0, 600, 0),    # settle future rows too
        ):
            receipts.append(str(self.pay(amount_value)["transactionId"]))
            result = self.installments("TEST-LOAN")
            self.assertEqual((result["countOfMaturedUnpaid"], result["totalMaturedUnpaidAmount"]), (count, matured))
            self.assertEqual((result["totalPaidAmount"], result["totalUnpaidAmount"]), (paid, unpaid))
            self.assertEqual(result["state"], 1 if unpaid else 2)
            self.assertEqual(result["countOfPaid"] + result["countOfUnpaid"], 6)
            for row in result["loanRows"]:
                expected = 1 if row["unpaidAmount"] == 0 else 2 if row["payedAmount"] else 0
                self.assertEqual(row["payStatus"], expected)
                self.assertEqual(row["unpaidAmount"] + row["payedAmount"], 100)
                self.assertEqual(row["penaltyAmount"], 0)
        self.assertEqual(before["balance"] - self.account(self.source)["balance"], 420)
        self.assertEqual(before["availableBalance"] - self.account(self.source)["availableBalance"], 420)
        postings = [r for r in self.statement(self.source) if r["docNumber"] in receipts]
        self.assertEqual(len(postings), 4)
        self.assertEqual(sum(int(r["bed"]) for r in postings), 420)
        self.assertEqual(sum(int(r["bes"]) for r in postings), 0)
        for kind, present in ((1, True), (2, True), (3, False)):
            loans = self.call("get_loan_list", dict(pageNumber=0, pageSize=100, loanStateTypes=kind))
            found = [row for row in loans["loanListBeans"] if row["loanNumber"] == "TEST-LOAN"]
            self.assertEqual(bool(found), present)
            if found:
                self.assertEqual(found[0]["loanRemainder"], 0)
                self.assertEqual(found[0]["states"], 2)

    def test_overpayment_and_insufficient_funds_are_atomic(self):
        self.install_test_loan()
        before = self.store.snapshot()
        with self.assertRaises(BankError):
            self.pay(421)
        self.assertEqual(self.store.snapshot(), before)
        with self.store.transaction() as state:
            deposit = state["users"][self.owner]["deposits"][0]
            deposit["balance"] = deposit["availableBalance"] = 29
        before = self.store.snapshot()
        with self.assertRaises(BankError):
            self.pay(30)
        self.assertEqual(self.store.snapshot(), before)

    def test_other_borrower_requires_matching_flag_and_owned_funding_account(self):
        before = self.store.snapshot()
        with self.assertRaises(BankError):
            self.pay(100, "L2004")
        self.assertEqual(self.store.snapshot(), before)
        with self.assertRaises(BankError):
            self.pay(100, "L2004", isOtherInstallment=True, depositNumber=self.destination)
        self.assertEqual(self.store.snapshot(), before)
        outstanding = sum(r["unpaidAmount"] for r in before["users"][self.other]["loans"]["L2004"]["rows"])
        self.pay(100, "L2004", isOtherInstallment=True, saveLoanNumber=True)
        self.pay(100, "L2004", isOtherInstallment=True, saveLoanNumber=True)
        result = self.installments("L2004")
        self.assertEqual(result["totalUnpaidAmount"], outstanding - 200)
        self.assertEqual(result["totalMaturedUnpaidAmount"], 13_500_000 - 200)
        state = self.store.snapshot()
        saved = list(state["users"][self.owner]["saved_loans"].values())
        self.assertEqual(sum(r["loanNumber"] == "L2004" for r in saved), 1)
        self.assertEqual(self.account(self.destination)["balance"], before["users"][self.other]["deposits"][0]["balance"])

    def test_exact_future_row_payment_and_replay_preserve_matured_totals(self):
        self.install_test_loan()
        projected = schedule.project(self.store.snapshot(), self.owner, "TEST-LOAN")
        target = projected["items"][5]
        guard = dict(schema_version=schedule.GUARD_VERSION, mode="EXACT_TARGET",
                     loan_number="TEST-LOAN", installment_id=target["installment_id"],
                     schedule_revision=projected["schedule_revision"], target_revision=target["target_revision"],
                     expected_outstanding_irr=100, amount_irr=100, currency="IRR")
        tracking = dict(operation_ref="test_exact_future", phase_ref="FINAL:0", payload_digest="a" * 64)
        request = dict(additionalDescription="exact future test", amount=100,
                       loanNumber="TEST-LOAN", depositNumber=self.source,
                       isOtherInstallment=False, saveLoanNumber=False)
        before = self.account(self.source)["balance"]
        result = self.call("pay_installment", request, tracking=tracking, installment_guard=guard)
        after = self.store.snapshot()
        self.assertEqual(self.call("pay_installment", request, tracking=tracking, installment_guard=guard), result)
        self.assertEqual(self.store.snapshot(), after)
        values = self.installments("TEST-LOAN")
        self.assertEqual(values["countOfMaturedUnpaid"], 3)
        self.assertEqual(values["totalMaturedUnpaidAmount"], 260)
        self.assertEqual(values["loanRows"][5]["payStatus"], 1)
        self.assertEqual(values["totalUnpaidAmount"], 320)
        self.assertEqual(before - self.account(self.source)["balance"], 100)

    def test_fully_paid_loan_with_known_schedule_has_zero_matured_debt(self):
        self.install_test_loan()
        self.pay(420)
        result = self.installments("TEST-LOAN")
        self.assertEqual(result["state"], 2)
        self.assertEqual(result["countOfPaid"], 6)
        self.assertEqual(result["countOfUnpaid"], 0)
        self.assertEqual(result["countOfMaturedUnpaid"], 0)
        self.assertEqual(result["totalMaturedUnpaidAmount"], 0)
        self.assertEqual(result["totalUnpaidAmount"], 0)

    def test_settled_loan_needs_no_schedule_to_prove_zero_matured_debt(self):
        outstanding = self.installments("L1001")["totalUnpaidAmount"]
        self.pay(outstanding, "L1001")
        result = self.installments("L1001")
        self.assertEqual(result["state"], 2)
        self.assertEqual(result["totalUnpaidAmount"], 0)
        self.assertEqual(result["countOfMaturedUnpaid"], 0)
        self.assertEqual(result["totalMaturedUnpaidAmount"], 0)

    def test_reading_unknown_loan_does_not_expose_another_borrower(self):
        before = self.store.snapshot()
        with self.assertRaises(BankError):
            self.installments("L2004")
        self.assertEqual(self.store.snapshot(), before)


class CalendarBoundaryTests(unittest.TestCase):
    def test_jalali_month_year_and_leap_boundaries(self):
        # Fixed civil-date pairs verify boundaries independently of the
        # runtime clock. A due date becomes mature on that exact local day.
        cases = (
            ("1405-01-01", date(2026, 3, 21)),
            ("1405-07-01", date(2026, 9, 23)),
            ("1405-10-15", date(2027, 1, 5)),
            ("1404-12-29", date(2026, 3, 20)),
            ("1403-12-30", date(2025, 3, 20)),
        )
        for jalali, gregorian in cases:
            with self.subTest(due=jalali):
                row = dict(payStatus=0, penaltyAmount=0, unpaidAmount=100,
                           payedAmount=0, delayDay=0, payDate=None)
                declaration = dict(loan_number="CALENDAR", currency="IRR", allocation_policy="EXACT_TARGET",
                                   items=[dict(installment_id="calendar-case", sequence=1,
                                               due_date=jalali, calendar="JALALI", original_amount_irr=100)])
                state = {
                    "users": {"owner": {"deposits": [{"depositNumber": "account"}],
                                          "loans": {"CALENDAR": dict(amount=100, depositNumber="account", auto=False, rows=[row])}}},
                    LOAN_STATE: {schedule.STATE_KEY: dict(schema_version=schedule.VERSION,
                        schedules={"owner": {"CALENDAR": declaration}})},
                }
                self.assertEqual(schedule.maturity_totals(state, "owner", "CALENDAR", gregorian - timedelta(days=1)), (0, 0))
                self.assertEqual(schedule.maturity_totals(state, "owner", "CALENDAR", gregorian), (1, 100))
                self.assertEqual(schedule.maturity_totals(state, "owner", "CALENDAR", gregorian + timedelta(days=1)), (1, 100))


if __name__ == "__main__":
    unittest.main()
