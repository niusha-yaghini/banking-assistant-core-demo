"""Persian transfer confirmation vocabulary and authoritative stage boundaries."""
import asyncio
import os

import httpx
import pytest

from niusha.api import create_app
from niusha.banking import configured_repository
from niusha.transfer_dialogue import TRANSFER_NO, TRANSFER_YES, transfer_reply_key
from tools.niusha_mvp.application_acceptance import Acceptance, ALI_ACCOUNT, DEMO_ACCOUNT

YES = ("آره", "اره", "بله", "بلی", "اوکی", "باشه", "تأیید می‌کنم", "تایید میکنم",
       "تاييدش ميكنم", "انجام بده", "انجامش بده", "درسته", "موافقم", "حله",
       "آره، انجامش بده", "اوکی   انجام بده")
NO = ("نه", "خیر", "نمی‌خوام", "بی‌خیالش", "لغوش کن", "منصرف شدم", "انجام نده")


@pytest.mark.parametrize("text", YES)
def test_affirmative_spelling(text):
    assert TRANSFER_YES.fullmatch(transfer_reply_key(text))


@pytest.mark.parametrize("text", NO)
def test_negative_spelling(text):
    assert transfer_reply_key(text) in TRANSFER_NO


@pytest.mark.parametrize("text", ("آره؟", "شاید", "آره ولی صبر کن", "بله، مبلغ رو عوض کن", "آره بگو"))
def test_ambiguous_and_nontransfer_affirmatives(text):
    assert not TRANSFER_YES.fullmatch(transfer_reply_key(text))


@pytest.mark.skipif(os.getenv("NIUSHA_RUN_TRANSFER_SMOKE") != "1", reason="requires isolated synthetic PostgreSQL")
def test_confirmation_only_authorizes_prepared_transfer_and_fresh_revision():
    assert os.environ["NIUSHA_PG_CONTAINER"].startswith("niusha-transfer-confirm-")

    async def exercise():
        app = create_app(diagnostics=True)
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1",
        ) as client:
            suite = Acceptance(app, client, app.state.conversation.inference.model, configured_repository())
            suite.begin("confirmation bounds")
            baseline, counts = suite.balances(), suite.counts()
            unrelated = await suite.session()
            assert "sms_event" not in await suite.chat(unrelated, "آره")
            card = await suite.session()
            await suite.chat(card, "۵۰۰ تومن برای سارا بزن")
            reply = await suite.chat(card, "آره")
            assert reply["diagnostics"]["dialogue_context"]["expected"] == "DESTINATION"
            assert "sms_event" not in reply
            selection = await suite.session("multiple_cards")
            await suite.chat(selection, "۵۰۰ تومن برای علی بزن")
            reply = await suite.chat(selection, "آره")
            assert reply["diagnostics"]["dialogue_context"]["expected"] == "RECIPIENT_SELECTION"
            assert "sms_event" not in reply
            assert suite.counts() == counts

            for phrase in ("آره", "بله", "اوکی", "باشه", "تأیید می‌کنم", "انجامش بده", "اوکی انجام بده"):
                user = await suite.session()
                prepared = await suite.chat(user, "برای علی ۵۰۰ تومن پول بزن")
                oid = prepared["diagnostics"]["operation"]["operation_id"]
                assert "sms_event" not in await suite.chat(unrelated, phrase)
                confirmed = await suite.chat(user, phrase)
                assert confirmed["response_type"] == "OTP_REQUIRED" and confirmed["sms_event"]["operation_id"] == oid
                authorized = suite.financial(oid)
                assert len(authorized["authorizations"]) == 1 and not authorized["transfers"]
                assert authorized["authorizations"][0]["challenge"] == "ACTIVE"
                assert "sms_event" not in await suite.chat(user, phrase)
                assert suite.financial(oid) == authorized
                assert (await suite.chat(user, "لغو کن"))["response_type"] == "CANCELLED"
                assert "sms_event" not in await suite.chat(user, phrase)
                assert suite.financial(oid)["operation"]["status"] == "CANCELLED"

            for phrase in NO:
                user = await suite.session()
                prepared = await suite.chat(user, "برای علی ۵۰۰ تومن پول بزن")
                oid = prepared["diagnostics"]["operation"]["operation_id"]
                assert (await suite.chat(user, phrase))["response_type"] == "CANCELLED"
                assert not suite.financial(oid)["authorizations"]

            user = await suite.session()
            first = await suite.chat(user, "برای علی ۵۰۰ تومن پول بزن")
            oid = first["diagnostics"]["operation"]["operation_id"]
            confirmation = await suite.chat(user, "آره")
            old = confirmation["sms_event"]
            revised = await suite.chat(user, "نه، مبلغ رو بکن ۱۰۰ هزار تومان")
            op = revised["diagnostics"]["operation"]
            assert op["operation_id"] == oid and op["detail_revision"] == 2 and op["amount_irr"] == 1_000_000
            stale, code = await suite.request(user, "/api/v1/chat", payload={
                "message": "آره", "expected_state_version": confirmation["state_version"]})
            assert code == 409 and "sms_event" not in stale
            assert (await suite.otp(user, old))[1] == 409
            row = suite.financial(oid)
            assert row["authorizations"][0]["authorization"] == "INVALIDATED"
            assert row["authorizations"][0]["challenge"] == "INVALIDATED"
            assert not row["transfers"] and suite.balances() == baseline
            fresh = (await suite.chat(user, "انجام بده"))["sms_event"]
            assert fresh["detail_revision"] == 2 and fresh["challenge_id"] != old["challenge_id"]
            assert suite.balances() == baseline
            assert (await suite.otp(user, fresh))[0]["response_type"] == "RESULT"
            settled = suite.financial(oid)
            assert len(settled["transfers"]) == 1 and settled["transfers"][0]["amount_irr"] == 1_000_000
            assert settled["authorizations"][-1]["challenge"] == "VERIFIED"
            assert settled["authorizations"][-1]["authorization"] == "CONSUMED"
            assert "sms_event" not in await suite.chat(user, "آره")
            assert suite.financial(oid) == settled

            user = await suite.session()
            prepared = await suite.chat(user, "برای علی ۵۰۰ تومن پول بزن")
            oid = prepared["diagnostics"]["operation"]["operation_id"]
            update = await suite.chat(user, "نه، مبلغ رو تغییر بده")
            assert update["diagnostics"]["dialogue_context"]["expected"] == "AMOUNT"
            assert "sms_event" not in await suite.chat(user, "آره")
            await suite.chat(user, "۶۰۰ تومن")
            redirect = await suite.chat(user, "نه، برای کارت دیگه‌ای بزن")
            assert redirect["diagnostics"]["dialogue_context"]["expected"] == "DESTINATION"
            assert "sms_event" not in await suite.chat(user, "آره")
            updated = await suite.chat(user, "5555555555554444")
            op = updated["diagnostics"]["operation"]
            assert op["operation_id"] == oid and op["detail_revision"] == 3
            assert op["destination_display"].endswith("4444") and not suite.financial(oid)["authorizations"]
            await suite.chat(user, "لغو کن")
            assert suite.counts()["transfers"] == counts["transfers"] + 1
            assert suite.balances() == {**baseline, DEMO_ACCOUNT: baseline[DEMO_ACCOUNT] - 1_000_000,
                                        ALI_ACCOUNT: baseline[ALI_ACCOUNT] + 1_000_000}

    asyncio.run(exercise())
