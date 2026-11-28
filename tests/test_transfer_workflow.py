"""Synthetic transfer acceptance tests against an isolated PostgreSQL instance."""
import asyncio
import os
import json
from pathlib import Path
import time
from uuid import uuid4

import httpx
import pytest

from niusha.api import create_app
from niusha.banking import BankingContext, DEMO_USER, configured_repository, signed
from niusha.transfer_banking import TransferInput, eligible_card, run_transfer
from niusha.transfer_dialogue import amount, clean


@pytest.mark.parametrize("source, expected", [
    ("۵۰ هزار تومن برای علی بزن", 500_000),
    ("پنجاه هزار تومان", 500_000),
    ("۵ میلیون", None),
    ("دو میلیون و پانصد هزار تومن", 25_000_000),
    ("-۱۰ تومان", None),
])
def test_amount(source, expected):
    assert amount(clean(source))[0] == expected


@pytest.mark.skipif(os.getenv("NIUSHA_RUN_TRANSFER_SMOKE") != "1", reason="requires isolated synthetic PostgreSQL")
def test_complete_transfer_and_dialogue():
    assert os.environ["NIUSHA_PG_CONTAINER"].startswith("niusha-transfer-")
    repo = configured_repository()
    source = "10000000-0000-0000-0000-000000000001"
    destination = "10000000-0000-0000-0000-000000000011"

    def snapshot():
        return repo.query("""
          SELECT json_build_object('source',(SELECT balance_irr FROM accounts WHERE id=:'src'::uuid),
             'destination',(SELECT balance_irr FROM accounts WHERE id=:'dst'::uuid));
        """, src=source, dst=destination)

    async def go():
        app = create_app(diagnostics=True)
        async with app.router.lifespan_context(app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            async def make_session(fixture="demo"):
                s = (await client.post("/api/v1/sessions", json={"fixture": fixture})).json()
                return s["session_id"], {"Authorization": "Bearer " + s["token"]}

            async def chat(session, text):
                sid, headers = session
                response = await client.post("/api/v1/chat", headers=headers, json={
                    "session_id": sid, "request_id": str(uuid4()), "message": text})
                response.raise_for_status()
                return response.json()

            async def submit(session, event, request_id=None):
                sid, headers = session
                return await client.post("/api/v1/chat/events", headers=headers, json={
                    "type": "SUBMIT_MOCK_OTP", "session_id": sid, "request_id": request_id or str(uuid4()),
                    **{k: event[k] for k in ("operation_id", "detail_revision", "challenge_id", "code")}})

            user = await make_session()
            read_offer = await chat(user, "آخرین تراکنشم چه مبلغی بود؟")
            # Phrasings containing an explicit amount request read directly.
            assert read_offer["response_type"] in {"OFFER", "RESULT"}

            isolated = await make_session()
            assert (await chat(isolated, "اوکی بگو"))["response_type"] == "CLARIFICATION_REQUIRED"
            before = snapshot()
            prepared = await chat(user, "برای علی ۵۰ هزار تومن پول واریز کن")
            assert prepared["response_type"] == "CONFIRMATION_REQUIRED"
            operation = prepared["diagnostics"]["operation"]
            assert operation["amount_irr"] == 500_000 and operation["status"] == "PREPARED"
            assert snapshot() == before
            explained = await chat(user, "چرا؟")
            assert explained["response_type"] == "INFORMATION"
            assert explained["diagnostics"]["operation"]["operation_id"] == operation["operation_id"]
            assert "تأیید" in explained["message"]
            assert "sms_event" not in await chat(user, "شاید")
            assert "sms_event" not in await chat(user, "آره؟")
            confirmed = await chat(user, "آره تأیید می‌کنم")
            event = confirmed["sms_event"]
            assert len(event["code"]) == 6 and event["code"] not in str(confirmed["diagnostics"])
            assert snapshot() == before
            assert (await submit(isolated, event)).status_code == 409
            assert (await chat(user, "نه مبلغ رو عوض کن"))["response_type"] == "CLARIFICATION_REQUIRED"
            revised = await chat(user, "۶۰ هزار تومن")
            assert revised["diagnostics"]["operation"]["operation_id"] == operation["operation_id"]
            assert revised["diagnostics"]["operation"]["detail_revision"] == 2
            assert (await submit(user, event)).status_code == 409
            event = (await chat(user, "آره تأیید می‌کنم"))["sms_event"]
            bad = {**event, "code": "000000" if event["code"] != "000000" else "000001"}
            retry = str(uuid4())
            assert (await submit(user, bad, retry)).json()["response_type"] == "OTP_REJECTED"
            assert (await submit(user, bad, retry)).json()["response_type"] == "OTP_REJECTED"
            assert snapshot() == before
            assert revised["diagnostics"]["operation"]["amount_irr"] == 600_000
            original_transfer = app.state.banking.transfer

            async def lose_commit_response(tool, data):
                result = await original_transfer(tool, data)
                if tool == "execute_transfer" and result["status"] == "SUCCEEDED":
                    await app.state.banking.close()
                    return {"status": "UNCERTAIN"}
                return result

            app.state.banking.transfer = lose_commit_response
            uncertain = (await submit(user, event)).json()
            assert uncertain["response_type"] == "UNKNOWN_OUTCOME"
            app.state.banking.transfer = original_transfer
            final = await chat(user, "وضعیت انتقال")
            assert final["response_type"] == "RESULT" and operation["operation_id"] in final["message"]
            assert (await submit(user, event)).json()["response_type"] == "RESULT"
            after = snapshot()
            assert after == {"source": before["source"] - 600_000,
                                  "destination": before["destination"] + 600_000}
            assert repo.query("SELECT to_json(count(*)) FROM transfers WHERE operation_id=:'op'::uuid;",
                              op=operation["operation_id"]) == 1
            sid, headers = user
            history = (await client.get("/api/v1/banking/transactions",
                params={"session_id": sid}, headers=headers)).json()["transactions"]
            assert history[0]["amount_irr"] == 600_000 and history[0]["status"] == "SUCCEEDED"
            assert history[0]["reference"] == operation["operation_id"]
            recovery, recovery_headers = await make_session()
            recovered = await client.get("/api/v1/banking/operations/" + operation["operation_id"],
                                         params={"session_id": recovery}, headers=recovery_headers)
            assert recovered.json()["status"] == "SUCCEEDED"
            recipients = (await client.get("/api/v1/banking/recipients",
                params={"session_id": sid}, headers=headers)).json()["recipients"]
            assert recipients[0]["mask"].endswith("1111") and recipients[0]["transaction_count"] >= 2

            other = await make_session("multiple_cards")
            other_sid, other_headers = other
            other_recipients = (await client.get("/api/v1/banking/recipients",
                params={"session_id": other_sid}, headers=other_headers)).json()["recipients"]
            ambiguous = await chat(other, "۵ هزار تومن برای علی بزن")
            assert "1111" in ambiguous["message"] and "4444" in ambiguous["message"]
            options = await chat(other, "همون دومی")
            assert "3201" in options["message"] and "3202" in options["message"]
            other_prepared = await chat(other, "اولی")
            assert other_prepared["response_type"] == "CONFIRMATION_REQUIRED"
            assert other_prepared["diagnostics"]["operation"]["destination_display"] == other_recipients[1]["mask"]
            assert (await chat(other, "کنسلش کن"))["response_type"] == "CANCELLED"

            for wording in ("می‌خوام برای علی کارت به کارت کنم", "یه مبلغی برای علی انتقال بده"):
                pending = await make_session()
                reply = await chat(pending, wording)
                assert reply["diagnostics"]["dialogue_context"]["expected"] == "AMOUNT"
                follow = await chat(pending, "خب بعدش چی؟")
                assert "مبلغ دقیق" in follow["message"] and follow["diagnostics"]["operation"] is None
                assert (await chat(pending, "کنسلش کن"))["response_type"] == "CANCELLED"
            unsupported = await make_session()
            denied = await chat(unsupported, "قبض برق را پرداخت کن")
            explanation = await chat(unsupported, "چرا؟")
            assert denied["response_type"] == "UNSUPPORTED"
            assert explanation["response_type"] == "INFORMATION"
            assert "پرداخت قبض" in explanation["message"]
            assert explanation["diagnostics"]["inference_ms"] is None
            assert explanation["diagnostics"]["operation"] is None

            unknown = await make_session()
            asked = await chat(unknown, "۵۰ هزار تومن برای فرناز بزن")
            assert asked["response_type"] == "CLARIFICATION_REQUIRED"
            assert "معتبر نیست" in (await chat(unknown, "12345"))["message"]
            assert eligible_card("4012888888881881")
            assert "پیدا نشد" in (await chat(unknown, "4012888888881881"))["message"]
            found = await chat(unknown, "۵۵۵۵ ۵۵۵۵ ۵۵۵۵ ۴۴۴۴")
            assert found["diagnostics"]["operation"]["destination_display"].endswith("4444")
            assert (await chat(unknown, "نه ولش کن"))["response_type"] == "CANCELLED"
            evidence = {
                "operation_id": operation["operation_id"],
                "detail_revision": revised["diagnostics"]["operation"]["detail_revision"],
                "preparation_amount_irr": operation["amount_irr"],
                "committed_amount_irr": history[0]["amount_irr"],
                "balances_before": before,
                "balances_after": after,
                "commit_response_injected": "UNKNOWN_OUTCOME",
                "reconciled_status": recovered.json()["status"],
                "authoritative_reply": final["message"],
                "matching_transfer_rows": 1,
                "history_record": history[0],
            }
            path = Path("artifacts/niusha_transfer_evidence.json")
            path.parent.mkdir(exist_ok=True)
            path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    asyncio.run(go())


@pytest.mark.skipif(os.getenv("NIUSHA_RUN_TRANSFER_SMOKE") != "1", reason="requires isolated synthetic PostgreSQL")
def test_same_account_and_cancel_execution_race():
    assert os.environ["NIUSHA_PG_CONTAINER"].startswith("niusha-transfer-")
    repo, key = configured_repository(), b"test-proof-local"
    src = "20000000-0000-0000-0000-000000000001"
    dst = "20000000-0000-0000-0000-000000000011"
    operation, task, session = uuid4(), uuid4(), uuid4()

    def call(tool, **fields):
        context = signed(BankingContext(request_id=str(uuid4()), user_reference=DEMO_USER,
                         session_id=str(session), expires_at=int(time.time()) + 25), key)
        return run_transfer(tool, TransferInput(context=context, operation_id=operation,
                            task_id=task, **fields), key, repo)

    assert call("validate_transfer", source=src, destination=src, amount_irr=10)["status"] == "SAME_ACCOUNT"
    assert call("validate_transfer", source=src, destination=dst, amount_irr=10)["status"] == "PREPARED"
    assert call("execute_transfer")["status"] == "INVALID_STATE"
    e = call("confirm_transfer", source=src, destination=dst, amount_irr=10)["sms_event"]
    assert call("verify_mock_otp", challenge_id=e["challenge_id"], otp=e["code"])["status"] == "AUTHORIZED"

    async def race():
        return await asyncio.gather(asyncio.to_thread(call, "execute_transfer"),
                                    asyncio.to_thread(call, "cancel_transfer"))
    executed, cancelled = asyncio.run(race())
    status = call("get_operation_status")["status"]
    assert status in {"SUCCEEDED", "CANCELLED"}
    assert executed["status"] == cancelled["status"] == status
    count = repo.query("SELECT to_json(count(*)) FROM transfers WHERE operation_id=:'op'::uuid;", op=str(operation))
    assert count == (1 if status == "SUCCEEDED" else 0)
