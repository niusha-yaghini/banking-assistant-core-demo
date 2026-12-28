"""Check both existing demo users against a running standalone simulator.

Default: read-only bank operations plus login. --transactions also transfers
100000 IRR from demo1 to demo2 and pays 100000 IRR of demo1's L1004 loan.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import secrets
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from client.bank_client import BankClient, DEFAULT_URL, DEFAULT_KEY


def statement_args(account, description=""):
    return {"depositNumber": account, "payId": "", "description": description,
            "pageSize": 50, "pageNumber": 0, "fromDate": 0, "toDate": 0,
            "actionType": None, "preDefinedDateSearch": None}


def run(base_url=DEFAULT_URL, api_key=DEFAULT_KEY, *, transactions=False):
    result = {"base_url": base_url, "mode": "simulator", "transactions_requested": transactions}
    with BankClient(base_url, api_key) as first, BankClient(base_url, api_key) as second:
        clients = [first, second]
        for index, bank in enumerate(clients, 1):
            bank.login_demo(f"demo{index}")
        with ThreadPoolExecutor(max_workers=2) as pool:
            accounts = list(pool.map(lambda bank: bank.call("get_customer_deposits")["data"]["items"], clients))
        assert len(accounts[0]) == len(accounts[1]) == 2
        assert not {x["depositNumber"] for x in accounts[0]} & {x["depositNumber"] for x in accounts[1]}
        result["users"] = []
        for index, bank in enumerate(clients, 1):
            profile = bank.call("get_customer_info", {"nationalCode": bank.national_code})["data"]
            cards = bank.call("get_my_cards", {"nationalCode": bank.national_code})["data"]["items"]
            loans = bank.call("get_loan_list", {"pageNumber": 0, "pageSize": 50, "loanStateTypes": 1})["data"]
            statements = bank.call("get_categorized_transaction_report", statement_args(accounts[index-1][0]["depositNumber"]))
            assert profile["nationalCode"] == bank.national_code and len(cards) == 2
            assert statements["isSuccess"]
            rows = []
            for loan in loans["loanListBeans"]:
                number = loan["loanNumber"]
                data = bank.call("get_installments", {"loanNumber": number,
                    "pageNumber": 0, "pageSize": 50, "installmentType": 1})["data"]
                assert data["totalPaidAmount"] + data["totalUnpaidAmount"] == data["amount"]
                rows.append({"loan": number, "paid": data["countOfPaid"],
                    "unpaid": data["countOfUnpaid"], "matured_unpaid": data["countOfMaturedUnpaid"],
                    "matured_amount_irr": data["totalMaturedUnpaidAmount"]})
            result["users"].append({"username": f"demo{index}", "accounts": len(accounts[index-1]),
                                    "cards": len(cards), "loans": rows})
        status, _ = first.request("get_my_cards", {"nationalCode": second.national_code})
        assert status == 401
        # A local schedule is deliberately separate from the documented API.
        schedule = first.extension("/__simulator/v1/installments/schedule",
            {"loan_number": "L1004", "request_nonce": secrets.token_hex(24)})
        assert schedule["availability"] == "AVAILABLE" and len(schedule["items"]) == 24
        result["cross_owner_request_rejected"] = True
        result["declared_schedule_items"] = 24
        if transactions:
            source, dest = accounts[0][0]["depositNumber"], accounts[1][0]["depositNumber"]
            description = "standalone-smoke-" + secrets.token_hex(8)
            inquiry = first.call("transfer_to_other_step1", {
                "destinationDescription": description, "destinationDepositNumber": dest,
                "sourceDescription": description, "sourceDepositNumber": source, "amount": 100000})["data"]
            tracker = first.call("transfer_to_other_step2", {
                "transactionTransferId": inquiry["transactionTransferId"]})["data"]["tracker"]
            final = {"tracker": tracker, "otp": "123456", "reasonCode": "1"}
            receipt = first.call("transfer_to_other_step3", final)["data"]
            assert receipt == first.call("transfer_to_other_step3", final)["data"]
            source_after = first.call("get_customer_deposits")["data"]["items"][0]["balance"]
            dest_after = second.call("get_customer_deposits")["data"]["items"][0]["balance"]
            debit = accounts[0][0]["balance"] - source_after
            assert debit == 101700 and dest_after - accounts[1][0]["balance"] == 100000
            statement = first.call("get_categorized_transaction_report", statement_args(source, description))["data"]["items"]
            assert sum(int(row["bed"]) - int(row["bes"]) for row in statement) == debit
            before_loan = first.call("get_installments", {"loanNumber": "L1004", "pageNumber": 0,
                "pageSize": 50, "installmentType": 1})["data"]
            first.call("pay_installment", {"additionalDescription": description + "-loan",
                "loanNumber": "L1004", "depositNumber": source, "amount": 100000,
                "isOtherInstallment": False, "saveLoanNumber": False})
            after_loan = first.call("get_installments", {"loanNumber": "L1004", "pageNumber": 0,
                "pageSize": 50, "installmentType": 1})["data"]
            assert before_loan["totalUnpaidAmount"] - after_loan["totalUnpaidAmount"] == 100000
            result["financial_checks"] = {"transfer_irr": 100000, "fee_irr": 1700,
                "statement_debit_irr": debit, "retry_added_debits": 0, "installment_payment_irr": 100000}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=DEFAULT_URL)
    parser.add_argument("--api-key", default=DEFAULT_KEY)
    parser.add_argument("--transactions", action="store_true", help="Mutates demo1/demo2 test balances and L1004")
    args = parser.parse_args()
    print(json.dumps(run(args.base_url, args.api_key, transactions=args.transactions), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
