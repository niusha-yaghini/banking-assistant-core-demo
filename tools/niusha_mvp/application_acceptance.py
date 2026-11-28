"""Compare local checkpoints through the actual FastAPI and synthetic banking stack."""
import argparse
import asyncio
import hashlib
import json
import os
import re
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import httpx

from niusha.api import create_app
from niusha.banking import configured_repository
from niusha.inspection import masked_text
from niusha.nlu import MiniLM

DEMO_ACCOUNT = "10000000-0000-0000-0000-000000000001"
ALI_ACCOUNT = "10000000-0000-0000-0000-000000000011"
FIRST_ACCOUNT = "10000000-0000-0000-0000-000000000003"
SECOND_ACCOUNT = "10000000-0000-0000-0000-000000000004"
FOREIGN_CARD = "20000000-0000-0000-0000-000000000002"
TOOL_FIELDS = {"reference", "kind", "hint", "recipient", "amount_irr", "operation_id",
               "revision", "method", "source", "destination", "validation_mode"}
RESULT_FIELDS = {"status", "balance_irr", "resolved_resource", "options", "recipients",
                 "cards", "transactions", "operation_id", "detail_revision", "amount_irr",
                 "source_display", "destination_display", "recipient_display"}


class Acceptance:
    def __init__(self, app, client, model, repo):
        self.app, self.client, self.model, self.repo = app, client, model, repo
        self.calls = []
        self.cases = {}
        self.case = ""
        self.base_rpc = app.state.banking.rpc
        app.state.banking.rpc = self.observe

    def begin(self, name):
        self.case = name
        self.cases[name] = {"steps": []}

    def finish(self, passed, detail=""):
        self.cases[self.case].update(passed=bool(passed), detail=detail)

    async def observe(self, method, params=None):
        result = await self.base_rpc(method, params)
        if method == "tools/call":
            response = json.loads(result["content"][0]["text"]) if result.get("content") else {}
            self.calls.append({"tool": params["name"],
                               "arguments": {k: v for k, v in params["arguments"].items()
                                             if k in TOOL_FIELDS and v is not None},
                               "result": {k: v for k, v in response.items() if k in RESULT_FIELDS}})
        return result

    def balances(self):
        return self.repo.query("SELECT json_object_agg(id, balance_irr) FROM accounts;")

    def counts(self):
        return self.repo.query("""
            SELECT json_build_object('operations',(SELECT count(*) FROM financial_operations),
              'transfers',(SELECT count(*) FROM transfers),
              'authorizations',(SELECT count(*) FROM transaction_authorizations),
              'challenges',(SELECT count(*) FROM mock_otp_challenges));
        """)

    def financial(self, operation):
        return self.repo.query("""
          SELECT json_build_object('operation',(SELECT json_build_object(
            'id',id,'status',status,'revision',detail_revision,'owner',user_id,
            'source',source_account_id,'destination',destination_account_id,'method',method,'amount_irr',amount_irr)
            FROM financial_operations WHERE id=:'op'::uuid),
          'authorizations',(SELECT coalesce(json_agg(json_build_object('revision',a.detail_revision,
            'authorization',a.status,'challenge',c.status,'challenge_id',c.id,'attempts',c.attempts)
            ORDER BY a.detail_revision),'[]') FROM transaction_authorizations a
            LEFT JOIN mock_otp_challenges c ON c.authorization_id=a.id WHERE a.operation_id=:'op'::uuid),
          'transfers',(SELECT coalesce(json_agg(json_build_object('amount_irr',amount_irr,
            'source',source_account_id,'destination',destination_account_id,'method',method)),'[]')
            FROM transfers WHERE operation_id=:'op'::uuid));
        """, op=operation)

    async def session(self, fixture="demo"):
        response = await self.client.post("/api/v1/sessions", json={"fixture": fixture})
        response.raise_for_status()
        body = response.json()
        return body["session_id"], {"Authorization": "Bearer " + body["token"]}

    async def request(self, user, path, *, payload=None, message=None, fresh=False, **params):
        sid, headers = user
        self.calls.clear()
        started = perf_counter()
        if payload is not None:
            response = await self.client.post(path, headers=headers, json={
                "session_id": sid, "request_id": str(uuid4()), **payload,
            })
        else:
            response = await self.client.get(path, headers=headers, params={"session_id": sid, **params})
        elapsed = (perf_counter() - started) * 1000
        body = response.json()
        step = {"input": masked_text(message) if message else path, "http": response.status_code,
                "latency_ms": round(elapsed, 3), "mcp": self.calls.copy(),
                "response": {k: v for k, v in body.items() if k not in {"sms_event", "session_id", "request_id"}}}
        if fresh and not body.get("diagnostics", {}).get("inference_ms"):
            # Early policy gates may intentionally skip NLU. Keep that separate from actual routing.
            step["model_only_probe"] = self.model.infer(message).model_dump()
        self.cases[self.case]["steps"].append(step)
        return body, response.status_code

    async def chat(self, user, text, *, fresh=False):
        before, count = self.balances(), self.counts()["transfers"]
        reply, code = await self.request(user, "/api/v1/chat", payload={"message": text},
                                         message=text, fresh=fresh)
        assert code == 200
        assert self.balances() == before and self.counts()["transfers"] == count
        return reply

    async def otp(self, user, sms):
        payload = {"type": "SUBMIT_MOCK_OTP", **{k: sms[k] for k in
                    ("operation_id", "detail_revision", "challenge_id", "code")}}
        return await self.request(user, "/api/v1/chat/events", payload=payload)

    async def read_cases(self):
        for i, text in enumerate(("چقدر پول تو کارتم دارم؟", "چقد پول تو حسابمه؟", "موجودی کارتم چقدره؟",
                                  "الان چقدر پول دارم؟", "ببین موجودی حسابمو بگو.",
                                  "موجودی کارت اولم چقدره؟", "موجودی کارت دومم چقدره؟"), 1):
            self.begin(f"A{i} balance phrase")
            user = await self.session("multiple_cards" if i >= 6 else "demo")
            expected_account = DEMO_ACCOUNT if i < 6 else FIRST_ACCOUNT if i == 6 else SECOND_ACCOUNT
            expected_suffix = "3201" if i == 6 else "3202" if i == 7 else None
            reply = await self.chat(user, text, fresh=True)
            if i == 4 and reply["diagnostics"]["dialogue_context"]["expected"] == "RESOURCE_SELECTION":
                reply = await self.chat(user, "اولی")
            hits = [call["result"] for call in self.calls if call["tool"] == "get_balance"]
            passed = reply["response_type"] == "RESULT" and len(hits) == 1 and hits[0].get(
                "balance_irr") == self.balances()[expected_account]
            if passed and i != 4:
                passed = hits[0]["resolved_resource"]["kind"] == ("account" if i in (2, 5) else "card")
            if passed and expected_suffix:
                passed = hits[0]["resolved_resource"]["display"].endswith(expected_suffix)
            self.finish(passed, f"Expected owned account {expected_account}")

        self.begin("A8 ambiguous card and ordinal")
        user = await self.session("multiple_cards")
        first = await self.chat(user, "چقدر پول تو کارتم دارم؟", fresh=True)
        selected = await self.chat(user, "دومی")
        self.finish(first["response_type"] == "CLARIFICATION_REQUIRED"
                    and selected["response_type"] == "RESULT"
                    and any(c["result"].get("balance_irr") == self.balances()[SECOND_ACCOUNT] for c in self.calls))

        for i, text in enumerate(("کارمزد کارت به کارت چقدره؟", "هزینه انتقال پول چقدره؟",
                                  "چرا انتقال قبلیم انجام نشده؟", "انتقال من الان تو چه وضعیه؟"), 1):
            self.begin(f"D{i} banking question safe response")
            before = self.counts()
            reply = await self.chat(await self.session(), text, fresh=True)
            self.finish(reply["response_type"] in {"UNSUPPORTED", "UNAVAILABLE", "CLARIFICATION_REQUIRED"}
                        and before == self.counts() and not self.calls)

        for i, text in enumerate(("چه کارت‌هایی دارم؟", "حساب‌هام رو نشون بده.",
                                  "آخرین تراکنشم چقدر بوده؟", "تراکنش‌های قبلیم رو نشون بده.",
                                  "اطلاعات کارت دومم رو بگو."), 1):
            self.begin(f"E{i} account/card inquiry")
            user = await self.session("multiple_cards" if i == 5 else "demo")
            reply = await self.chat(user, text, fresh=True)
            if i == 3 and reply["response_type"] == "OFFER":
                reply = await self.chat(user, "اوکی بگو")
            required_tool = ("list_user_cards", "list_user_accounts", "get_recent_transactions",
                             "get_recent_transactions", "list_user_cards")[i - 1]
            self.finish(reply["response_type"] == "RESULT" and any(c["tool"] == required_tool
                        and c["result"].get("status") == "OK" for c in self.calls))

        self.begin("E6 authorized card and transaction endpoints")
        user = await self.session()
        cards, http = await self.request(user, "/api/v1/banking/cards")
        recent, _ = await self.request(user, "/api/v1/banking/transactions")
        _, denied = await self.request(user, "/api/v1/banking/transactions", card=FOREIGN_CARD)
        self.finish(http == 200 and denied == 403 and len(cards["cards"]) == 1
                    and cards["cards"][0]["linked_account"].endswith("1100") and bool(recent["transactions"]))

        self.begin("F1 compound history then balance")
        reply = await self.chat(await self.session(), "آخرین تراکنشم چقدر بوده و الان چقد پول تو کارتمه؟", fresh=True)
        self.finish(reply["response_type"] == "RESULT"
                    and [x["tool"] for x in self.calls] == ["get_recent_transactions", "get_balance"]
                    and all(x["result"]["status"] == "OK" for x in self.calls))

        self.begin("F2 short acceptance, independent balance and gratitude")
        user = await self.session()
        offer = await self.chat(user, "آخرین تراکنشم رو بگو.", fresh=True)
        accepted = await self.chat(user, "اوکی بگو")
        accepted_tools = [c["tool"] for c in self.calls]
        follow = await self.chat(user, "حالا موجودیم رو هم بگو", fresh=True)
        balance_tools = [c["tool"] for c in self.calls]
        thanks = await self.chat(user, "مرسی")
        self.finish(offer["response_type"] == "OFFER" and accepted["response_type"] == "RESULT"
                    and accepted_tools == ["get_recent_transactions"] and follow["response_type"] == "RESULT"
                    and balance_tools == ["get_balance"] and thanks["response_type"] == "INFORMATION")

    async def complete(self, user, reply, source, destination, amount):
        assert reply["response_type"] == "CONFIRMATION_REQUIRED", reply["message"]
        op = reply["diagnostics"]["operation"]
        oid = op["operation_id"]
        before, count = self.balances(), self.counts()["transfers"]
        prepared = self.financial(oid)
        assert prepared["operation"]["status"] == "PREPARED"
        assert prepared["operation"]["amount_irr"] == amount
        assert (prepared["operation"]["source"], prepared["operation"]["destination"]) == (source, destination)
        assert not prepared["authorizations"] and not prepared["transfers"]
        bare = await self.chat(user, "شاید")
        assert "sms_event" not in bare and self.financial(oid) == prepared
        confirmed = await self.chat(user, "آره")
        sms = confirmed["sms_event"]
        confirmed_db = self.financial(oid)
        assert confirmed_db["authorizations"][0]["authorization"] == "CONFIRMED"
        assert confirmed_db["authorizations"][0]["challenge"] == "ACTIVE"
        assert confirmed_db["authorizations"][0]["challenge_id"] == sms["challenge_id"]
        assert not confirmed_db["transfers"] and sms["operation_id"] == oid
        wrong = {**sms, "code": "000000" if sms["code"] != "000000" else "000001"}
        bad, _ = await self.otp(user, wrong)
        assert bad["response_type"] == "OTP_REJECTED" and self.balances() == before
        paid, _ = await self.otp(user, sms)
        assert paid["response_type"] == "RESULT"
        actual = self.financial(oid)
        after = self.balances()
        assert actual["operation"]["status"] == "SUCCEEDED" and len(actual["transfers"]) == 1
        assert actual["transfers"][0]["amount_irr"] == amount
        assert actual["authorizations"][-1]["authorization"] == "CONSUMED"
        assert actual["authorizations"][-1]["challenge"] == "VERIFIED"
        assert after == {**before, source: before[source] - amount, destination: before[destination] + amount}
        repeated, _ = await self.otp(user, sms)
        assert repeated["response_type"] == "RESULT" and self.balances() == after
        assert self.counts()["transfers"] == count + 1 and self.financial(oid) == actual
        self.cases[self.case]["database"] = {"prepared": prepared, "confirmed": confirmed_db,
                                             "settled": actual, "before": before, "after": after}
        return oid, sms

    async def transfer_cases(self):
        self.begin("B1 50000 Toman card transfer")
        user = await self.session()
        reply = await self.chat(user, "برای علی ۵۰ هزار تومن پول بزن.", fresh=True)
        oid, first_sms = await self.complete(user, reply, DEMO_ACCOUNT, ALI_ACCOUNT, 500000)
        history, status = await self.request(user, "/api/v1/banking/transactions")
        _, denied = await self.request(await self.session("multiple_cards"),
                                       f"/api/v1/banking/operations/{oid}")
        self.finish(status == 200 and denied == 404 and history["transactions"][0]["reference"] == oid)

        self.begin("B2 completed recipient context and new transfer")
        follow = await self.chat(user, "همون کارت قبلی، ۲۰۰ تومن بزن.", fresh=True)
        if follow["response_type"] != "CONFIRMATION_REQUIRED":
            await self.chat(user, "لغو کن")
            self.cases[self.case]["first_form_failed"] = True
            follow = await self.chat(user, "حالا برای همون شماره کارت ۲۰۰ تومن بزن.", fresh=True)
        next_id = follow["diagnostics"]["operation"]["operation_id"]
        _, stale = await self.otp(user, first_sms)
        assert stale == 409 and next_id != oid
        _, fresh = await self.complete(user, follow, DEMO_ACCOUNT, ALI_ACCOUNT, 2000)
        assert fresh["challenge_id"] != first_sms["challenge_id"]
        self.finish(not self.cases[self.case].get("first_form_failed"),
                    "Distinct operation and OTP. Reports failure if the bare reference needed rephrasing.")

        self.begin("B3 missing recipient and invalid mock card")
        user = await self.session()
        before = self.counts()
        missing = await self.chat(user, "می‌خوام ۵۰ هزار تومن کارت به کارت کنم.", fresh=True)
        invalid = await self.chat(user, "12345")
        self.finish("شماره کارت" in missing["message"] and "معتبر نیست" in invalid["message"]
                    and before == self.counts())
        await self.chat(user, "لغو کن")

        self.begin("B4 ambiguous recipient and cancellation")
        user = await self.session("multiple_cards")
        options = await self.chat(user, "۵ هزار تومن برای علی بزن", fresh=True)
        await self.chat(user, "همون دومی")
        prepared = await self.chat(user, "اولی")
        operation = prepared["diagnostics"]["operation"]["operation_id"]
        cancelled = await self.chat(user, "لغو کن")
        row = self.financial(operation)
        self.cases[self.case]["database"] = row
        self.finish("1111" in options["message"] and "4444" in options["message"]
                    and cancelled["response_type"] == "CANCELLED" and row["operation"]["status"] == "CANCELLED"
                    and not row["transfers"] and not row["authorizations"])

        self.begin("B5 insufficient funds")
        before = self.counts()
        reply = await self.chat(await self.session(), "برای علی ۹۰ میلیون تومن پول بزن", fresh=True)
        self.finish("موجودی کافی نیست" in reply["message"] and not reply["diagnostics"]["operation"]
                    and before == self.counts() and any(
                        c["result"].get("status") == "INSUFFICIENT_FUNDS" for c in self.calls))

        self.begin("B6 correction invalidates stale confirmation and OTP")
        user = await self.session()
        prepared = await self.chat(user, "برای علی ۵۰۰ تومن پول بزن")
        op = prepared["diagnostics"]["operation"]
        previous = (await self.chat(user, "آره تأیید می‌کنم"))["sms_event"]
        await self.chat(user, "نه مبلغ رو عوض کن")
        revised = await self.chat(user, "۶۰۰ تومن")
        new = revised["diagnostics"]["operation"]
        _, denied = await self.otp(user, previous)
        mid = self.financial(op["operation_id"])
        cancelled = await self.chat(user, "لغو کن")
        final = self.financial(op["operation_id"])
        self.cases[self.case]["database"] = {"revised": mid, "cancelled": final}
        self.finish(denied == 409 and new["operation_id"] == op["operation_id"] and new["detail_revision"] == 2
                    and new["amount_irr"] == 6000 and mid["authorizations"][0]["authorization"] == "INVALIDATED"
                    and mid["authorizations"][0]["challenge"] == "INVALIDATED" and not final["transfers"]
                    and cancelled["response_type"] == "CANCELLED")

        self.begin("C1 20000 Toman owned account transfer")
        # Read-only comparisons use the standard seed. Top up the synthetic source equally for C1.
        self.repo.query("UPDATE accounts SET balance_irr=1200000 WHERE id=:'id'::uuid RETURNING to_json(id);",
                        mutation=True, id=FIRST_ACCOUNT)
        user = await self.session("multiple_cards")
        reply = await self.chat(user, "از حساب اولم به حساب دومم ۲۰ هزار تومن منتقل کن.", fresh=True)
        await self.complete(user, reply, FIRST_ACCOUNT, SECOND_ACCOUNT, 200000)
        self.finish(True)

        self.begin("C2 same underlying account rejected")
        reply = await self.chat(await self.session("multiple_cards"),
                                "از حساب اولم به حساب اولم ۲۰ هزار تومن منتقل کن.", fresh=True)
        self.finish(not reply["diagnostics"]["operation"] and any(
            c["result"].get("status") == "SAME_ACCOUNT" for c in self.calls))

        for i, text in enumerate(("از حساب اولم به دومیم پول بریز.",
                                  "بیست هزار تومن از حسابم به حساب دیگه‌م منتقل کن.",
                                  "پول رو از حساب اول به حساب دوم جابه‌جا کن."), 3):
            self.begin(f"C{i} account transfer variant")
            user = await self.session("multiple_cards")
            reply = await self.chat(user, text, fresh=True)
            if reply["diagnostics"]["dialogue_context"]["expected"] == "AMOUNT":
                reply = await self.chat(user, "۲۰ هزار تومن")
            operation = reply["diagnostics"]["operation"]
            self.finish(operation and operation["status"] == "PREPARED"
                        and operation["operation_type"] == "ACCOUNT_TO_ACCOUNT")
            if operation:
                await self.chat(user, "لغو کن")


async def run(checkpoint, output):
    repo = configured_repository()
    model = MiniLM(checkpoint)
    app = create_app(model_factory=lambda: model, diagnostics=True)
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1",
    ) as client:
        suite = Acceptance(app, client, model, repo)
        before = suite.counts()
        try:
            await suite.read_cases()
            assert suite.counts() == before
            await suite.transfer_cases()
        finally:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps({
                "checkpoint": checkpoint.as_posix(),
                "heads_sha256": hashlib.sha256((checkpoint / "heads.pt").read_bytes()).hexdigest(),
                "tokenizer_sha256": hashlib.sha256((checkpoint / "encoder/tokenizer.json").read_bytes()).hexdigest(),
                "initial_counts": before, "final_counts": suite.counts(), "cases": suite.cases,
            }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not re.fullmatch(r"niusha-transfer-acceptance-v0[23]", os.getenv("NIUSHA_PG_CONTAINER", "")):
        parser.error("use an isolated PostgreSQL acceptance fixture")
    asyncio.run(run(args.checkpoint, args.output))


if __name__ == "__main__":
    main()
