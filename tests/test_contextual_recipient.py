"""Completed-transfer recipient continuity through FastAPI, MiniLM and PostgreSQL."""
import asyncio
import os
from uuid import uuid4

import httpx
import pytest

from niusha.api import create_app
from niusha.banking import configured_repository
from niusha.contracts import NLUResult
from niusha.transfer_dialogue import clean, is_transfer_command
from tools.niusha_mvp.prepare import normalize


@pytest.mark.parametrize(("wording", "expected"), [
    ("به علی زنگ بزن", False),
    ("از حساب اولم به حساب دومم چقدر منتقل کنم؟", False),
    ("کارمزد کارت به کارت چقدره؟", False),
    ("فرض کن مبلغی به کارت علی بریز", False),
    ("دوباره برای همون شخص بزن", True),
    ("می‌خوام برای علی پول بزنم.", True),
    ("برای علی چقدر پول بزنم؟", False),
    ("۵۰ هزار تومن برای علی بزن", True),
    ("می‌خوام ۵۰ هزار تومن کارت به کارت کنم.", True),
])
def test_transfer_command_boundary(wording, expected):
    assert is_transfer_command(clean(wording)) is expected


@pytest.mark.skipif(os.getenv("NIUSHA_RUN_TRANSFER_SMOKE") != "1",
                    reason="requires isolated synthetic PostgreSQL")
def test_completed_transfer_recipient_context():
    assert os.environ["NIUSHA_PG_CONTAINER"].startswith("niusha-transfer-")
    repo = configured_repository()

    async def exercise():
        app = create_app(diagnostics=True)
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1",
        ) as client:
            async def session(fixture="demo"):
                response = await client.post("/api/v1/sessions", json={"fixture": fixture})
                response.raise_for_status()
                body = response.json()
                return body["session_id"], {"Authorization": "Bearer " + body["token"]}

            async def post(user, path, **fields):
                sid, headers = user
                response = await client.post(path, headers=headers, json={
                    "session_id": sid, "request_id": str(uuid4()), **fields,
                })
                response.raise_for_status()
                body = response.json()
                print(fields.get("message", "[OTP submission]"), "=>", body["message"], flush=True)
                return body

            async def chat(user, message):
                return await post(user, "/api/v1/chat", message=message)

            async def otp(user, event):
                return await post(user, "/api/v1/chat/events", type="SUBMIT_MOCK_OTP",
                                  **{k: event[k] for k in ("operation_id", "detail_revision", "challenge_id", "code")})

            def count_transfers():
                return repo.query("SELECT count(*) FROM transfers;")

            def balance_snapshot():
                return repo.query("SELECT json_object_agg(id, balance_irr) FROM accounts;")

            user = await session()
            start = count_transfers()
            initial = balance_snapshot()
            first = await chat(user, "برای علی ۵۰۰ تومن پول بزن")
            assert first["response_type"] == "CONFIRMATION_REQUIRED"
            pending = await chat(user, "حالا برای همون شماره کارت ۲۰۰ تومن بزن")
            assert pending["response_type"] == "CLARIFICATION_REQUIRED"
            assert pending["diagnostics"]["operation"] == first["diagnostics"]["operation"]
            assert balance_snapshot() == initial
            first_event = (await chat(user, "آره تأیید می‌کنم"))["sms_event"]
            assert (await otp(user, first_event))["response_type"] == "RESULT"
            assert count_transfers() == start + 1

            second = await chat(user, "حالا برای همون شماره کارت ۲۰۰ تومن بزن")
            assert second["response_type"] == "CONFIRMATION_REQUIRED"
            first_op, second_op = (item["diagnostics"]["operation"] for item in (first, second))
            assert second_op["operation_id"] != first_op["operation_id"]
            assert second_op["detail_revision"] == 1 and second_op["amount_irr"] == 2_000
            assert second_op["destination_display"] == first_op["destination_display"]
            assert "sms_event" not in second
            assert "sms_event" not in await chat(user, "آره؟")
            second_event = (await chat(user, "آره تأیید می‌کنم"))["sms_event"]
            assert second_event["challenge_id"] != first_event["challenge_id"]
            assert (await otp(user, {**second_event, "challenge_id": first_event["challenge_id"]})
                    )["response_type"] == "OTP_REJECTED"
            assert count_transfers() == start + 1
            assert (await otp(user, second_event))["response_type"] == "RESULT"
            assert count_transfers() == start + 2
            after = balance_snapshot()
            source_account = "10000000-0000-0000-0000-000000000001"
            ali_account = "10000000-0000-0000-0000-000000000011"
            assert after == {**initial, source_account: initial[source_account] - 7000,
                             ali_account: initial[ali_account] + 7000}
            committed = repo.query("""
                SELECT json_agg(json_build_array(amount_irr, source_account_id, destination_account_id)
                                ORDER BY amount_irr)
                FROM transfers WHERE operation_id IN (:'one'::uuid, :'two'::uuid);
            """, one=first_op["operation_id"], two=second_op["operation_id"])
            assert committed == [[2000, source_account, ali_account], [5000, source_account, ali_account]]

            assert (await chat(user, "برای همون علی دوباره پول بزن"))["response_type"] == "CLARIFICATION_REQUIRED"
            named = await chat(user, "۳۰۰ تومن")
            assert named["diagnostics"]["operation"]["destination_display"] == first_op["destination_display"]
            await chat(user, "لغو کن")
            unrelated = await chat(user, "برای سارا ۲۰۰ تومن بزن")
            assert unrelated["response_type"] == "CLARIFICATION_REQUIRED"
            assert "شماره کارت" in unrelated["message"]
            await chat(user, "لغو کن")
            repo.query("UPDATE cards SET status='INACTIVE' WHERE right(card_number,4)='1111' RETURNING to_json(id);",
                       mutation=True)
            try:
                invalid = await chat(user, "برای همون کارت قبلی ۲۰۰ تومن بزن")
                assert invalid["response_type"] == "CLARIFICATION_REQUIRED"
                assert "شماره کارت" in invalid["message"]
                assert not invalid["diagnostics"]["operation"]
                await chat(user, "لغو کن")
            finally:
                repo.query("UPDATE cards SET status='ACTIVE' WHERE right(card_number,4)='1111' RETURNING to_json(id);",
                           mutation=True)

            same_user = await session()
            other_user = await session("multiple_cards")
            for isolated in (same_user, other_user):
                reply = await chat(isolated, "برای همون گیرنده ۲۰۰ تومن بزن")
                assert reply["response_type"] == "CLARIFICATION_REQUIRED"
                assert not reply["diagnostics"].get("operation")
                await chat(isolated, "لغو کن")

            prepared = await chat(other_user, "برای علی ۵۰۰ تومن بزن")
            assert "1111" in prepared["message"] and "4444" in prepared["message"]
            await chat(other_user, "اولی")
            prepared = await chat(other_user, "اولی")
            assert prepared["response_type"] == "CONFIRMATION_REQUIRED"
            event = (await chat(other_user, "آره تأیید می‌کنم"))["sms_event"]
            assert (await otp(other_user, event))["response_type"] == "RESULT"
            ambiguous = await chat(other_user, "برای همون علی ۲۰۰ تومن بزن")
            assert ambiguous["response_type"] == "CLARIFICATION_REQUIRED"
            assert "1111" in ambiguous["message"] and "4444" in ambiguous["message"]
            assert count_transfers() == start + 3

            def count_operations():
                return repo.query("SELECT count(*) FROM financial_operations;")

            before = count_operations()
            for wording in (
                "کارمزد کارت به کارت چقدره؟", "چرا انتقال پولم انجام نشده؟",
                "هزینه کارت به کارت چقدره؟", "برای کارت به کارت چقدر کارمزد می‌گیرین؟",
                "اگر بخوام پول منتقل کنم چه میشه؟", "چطور از حساب اول به حساب دوم پول منتقل کنم؟",
                "از حساب اولم به حساب دومم چقدر منتقل کنم؟",
                "مثلاً از حساب اولم به حساب دومم ۲۰۰ تومن بریز.",
            ):
                reply = await chat(await session(), wording)
                assert reply["response_type"] in {"CLARIFICATION_REQUIRED", "UNSUPPORTED"}
                assert not reply["diagnostics"]["operation"]
                assert reply["diagnostics"]["dialogue_context"]["expected"] != "AMOUNT"
            assert count_operations() == before
            actual_request = await chat(await session(), "می‌خوام ۵۰ هزار تومن کارت به کارت کنم.")
            assert actual_request["diagnostics"]["dialogue_context"]["expected"] == "DESTINATION"

            await chat(other_user, "لغو کن")
            balances = balance_snapshot()
            account_first = "10000000-0000-0000-0000-000000000003"
            account_second = "10000000-0000-0000-0000-000000000004"
            for verb in ("منتقل کن", "انتقال بده", "جابه‌جا کن", "بریز", "واریز کن"):
                account_user = await session("multiple_cards")
                reply = await chat(account_user, f"از حساب اولم به حساب دومم پول {verb}.")
                assert reply["diagnostics"]["dialogue_context"]["expected"] == "AMOUNT"
                account_reply = await chat(account_user, "۲۰۰ تومن")
                op = account_reply["diagnostics"]["operation"]
                assert op["status"] == "PREPARED" and op["amount_irr"] == 2000
                assert "3101" in op["source_display"] and "3102" in op["destination_display"]
                assert balance_snapshot() == balances
                assert count_transfers() == start + 3
                if verb != "منتقل کن":
                    await chat(account_user, "لغو کن")
                    continue
                challenge = (await chat(account_user, "آره تأیید می‌کنم"))["sms_event"]
                assert balance_snapshot() == balances
                assert (await otp(account_user, challenge))["response_type"] == "RESULT"
                balances[account_first] -= 2000
                balances[account_second] += 2000
                assert balance_snapshot() == balances
                followup = await chat(account_user, "به همون حساب قبلی ۱۰۰ تومن واریز کن.")
                assert followup["diagnostics"]["dialogue_context"]["expected"] == "SOURCE"
                prepared = await chat(account_user, "اولی")
                assert prepared["diagnostics"]["operation"]["destination_display"] == op["destination_display"]
                await chat(account_user, "لغو کن")
                start += 1

            async def balance_nlu(text):
                return NLUResult(normalized_text=normalize(text)[0], intent_scores={"BALANCE_INQUIRY": 1},
                                 predicted_capabilities=("BALANCE_INQUIRY",), model_identifier="valid-test-nlu",
                                 model_revision="control", inference_ms=0)

            # Isolate the downstream balance fixes from the audited MiniLM misses.
            app.state.conversation.inference.infer = balance_nlu
            for wording in ("پول تو حسابم چقدره؟", "موجودی حسابم چقدره؟", "حسابم چقدر پول داره؟"):
                result = await chat(await session(), wording)
                assert result["response_type"] == "RESULT"
                assert result["diagnostics"]["tasks"][0]["candidate"]["expected_operation"] == "get_balance"
            for wording, masked in (("موجودی کارت اولم رو بگو.", "3201"), ("موجودی کارت دومم رو بگو.", "3202"),
                                    ("موجودی حساب اولم رو بگو.", "3101")):
                result = await chat(await session("multiple_cards"), wording)
                assert result["response_type"] == "RESULT"
                assert masked in str(result["diagnostics"]["tasks"][0]["resolution"])
            choosing = await session("multiple_cards")
            out_of_range = await chat(choosing, "موجودی کارت سومم رو بگو.")
            assert out_of_range["response_type"] == "CLARIFICATION_REQUIRED"
            assert "3201" in out_of_range["message"] and "3202" in out_of_range["message"]
            selected = await chat(choosing, "موجودی کارت دومم رو بگو.")
            assert selected["response_type"] == "RESULT"
            assert "3202" in selected["diagnostics"]["tasks"][0]["resolution"]["display"]
            assert selected["diagnostics"]["tasks"][0]["result"]["balance_irr"] == balances[account_second]
            for fixture in ("demo", "multiple_cards"):
                collective = await chat(await session(fixture), "موجودی همه حسابام چقدره؟")
                assert collective["response_type"] == "CLARIFICATION_REQUIRED"
                assert "همهٔ منابع" in collective["message"]
                assert not collective["diagnostics"]["tasks"]
            assert count_transfers() == start + 3 and balance_snapshot() == balances

    asyncio.run(exercise())
