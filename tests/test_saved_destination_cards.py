"""Ledger-backed saved destination cards through FastAPI, MiniLM, MCP and PostgreSQL."""
import asyncio
import os
from uuid import uuid4

import httpx
import pytest

from niusha.api import create_app
from niusha.banking import configured_repository
from tools.niusha_mvp.application_acceptance import Acceptance, ALI_ACCOUNT, DEMO_ACCOUNT

NEW_CARD = "20000000-0000-0000-0000-000000000012"
NEW_ACCOUNT = "10000000-0000-0000-0000-000000000012"
REQUEST = "۵۰ هزار تومن به این شماره کارت بزن: ۵۵۵۵\u202f٥٥٥٥‑5555 ۴۴۴۴"


@pytest.mark.skipif(os.getenv("NIUSHA_RUN_TRANSFER_SMOKE") != "1", reason="requires isolated synthetic PostgreSQL")
def test_saved_destinations_follow_authoritative_success_and_restart():
    assert os.environ["NIUSHA_PG_CONTAINER"].startswith("niusha-transfer-saved-")
    repo = configured_repository()

    async def saved(suite, user):
        body, http = await suite.request(user, "/api/v1/banking/recipients")
        assert http == 200 and "5555555555554444" not in str(body)
        return {item["reference"]: item for item in body["recipients"]}

    async def exercise():
        app = create_app(diagnostics=True)
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1",
        ) as client:
            suite = Acceptance(app, client, app.state.conversation.inference.model, repo)
            suite.begin("saved destinations")
            user, other = await suite.session(), await suite.session("multiple_cards")
            other_history = await saved(suite, other)
            initial_saved = await saved(suite, user)
            assert NEW_CARD not in initial_saved
            _, forbidden = await suite.request(user, "/api/v1/chat/events", payload={
                "type": "START_TRANSFER", "recipient_reference": NEW_CARD})
            assert forbidden == 403

            existing = await suite.chat(user, "۵۰۰ تومن به کارت 4111111111111111 بزن.")
            assert existing["diagnostics"]["operation"]["destination_display"].endswith("1111")
            await suite.complete(user, existing, DEMO_ACCOUNT, ALI_ACCOUNT, 5000)

            for number, message, lookup in (
                ("5555555555554445", "معتبر نیست", False),
                ("4012888888881881", "پیدا نشد", True),
            ):
                before = suite.counts()
                invalid = await suite.chat(user, f"۵۰ هزار تومن به این شماره کارت بزن: {number}")
                assert invalid["response_type"] == "CLARIFICATION_REQUIRED"
                assert message in invalid["message"] and number not in str(invalid)
                assert any(call["tool"] == "resolve_recipient" for call in suite.calls) == lookup
                assert suite.counts() == before
                await suite.chat(user, "لغو کن")

            prepared = await suite.chat(user, REQUEST)
            operation = prepared["diagnostics"]["operation"]
            assert operation["amount_irr"] == 500_000 and operation["destination_display"].endswith("4444")
            assert "۵۵۵۵" not in str(prepared)
            assert NEW_CARD not in (await saved(suite, user))
            assert (await suite.chat(user, "لغو کن"))["response_type"] == "CANCELLED"
            assert suite.financial(operation["operation_id"])["operation"]["status"] == "CANCELLED"
            assert NEW_CARD not in (await saved(suite, user))

            failed = await suite.chat(user, REQUEST)
            failed_id = failed["diagnostics"]["operation"]["operation_id"]
            challenge = (await suite.chat(user, "آره تأیید می‌کنم"))["sms_event"]
            balances = suite.balances()
            repo.query("UPDATE cards SET status='INACTIVE' WHERE id=:'id'::uuid RETURNING to_json(id);",
                       id=NEW_CARD, mutation=True)
            try:
                result, http = await suite.otp(user, challenge)
                assert http == 200 and result["response_type"] == "FAILED"
            finally:
                repo.query("UPDATE cards SET status='ACTIVE' WHERE id=:'id'::uuid RETURNING to_json(id);",
                           id=NEW_CARD, mutation=True)
            failed_evidence = suite.financial(failed_id)
            assert failed_evidence["operation"]["status"] == "FAILED" and not failed_evidence["transfers"]
            assert suite.balances() == balances and NEW_CARD not in (await saved(suite, user))

            # Supply a corrected number after an invalid first turn.
            await suite.chat(user, "۵۰ هزار تومن به شماره کارت مقصد 12345 بزن.")
            prepared = await suite.chat(user, "۵۵۵۵ ٥٥٥٥ 5555 ۴۴۴۴")
            oid = prepared["diagnostics"]["operation"]["operation_id"]
            assert prepared["diagnostics"]["operation"]["amount_irr"] == 500_000
            assert not suite.financial(oid)["authorizations"]
            assert "sms_event" not in await suite.chat(user, "شاید")
            challenge = (await suite.chat(user, "آره تأیید می‌کنم"))["sms_event"]
            assert NEW_CARD not in (await saved(suite, user))
            banking = app.state.banking
            real_transfer = banking.transfer

            async def defer_execution(tool, data):
                if tool == "execute_transfer":
                    return {"status": "UNCERTAIN"}
                return await real_transfer(tool, data)

            banking.transfer = defer_execution
            try:
                uncertain, http = await suite.otp(user, challenge)
                assert http == 200 and uncertain["response_type"] == "UNKNOWN_OUTCOME"
            finally:
                banking.transfer = real_transfer
            assert suite.financial(oid)["operation"]["status"] == "AUTHORIZED"
            assert (await suite.chat(user, "آره"))["response_type"] == "UNKNOWN_OUTCOME"
            assert suite.financial(oid)["operation"]["status"] == "AUTHORIZED"
            assert NEW_CARD not in (await saved(suite, user))
            sid, headers = user
            reconciled = await client.post("/api/v1/chat", headers=headers, json={
                "session_id": sid, "request_id": str(uuid4()), "message": "وضعیت انتقال"})
            assert reconciled.json()["response_type"] == "RESULT"
            committed = suite.financial(oid)
            assert committed["operation"]["status"] == "SUCCEEDED"
            assert committed["authorizations"][0]["authorization"] == "CONSUMED"
            assert committed["authorizations"][0]["challenge"] == "VERIFIED"
            assert len(committed["transfers"]) == 1
            assert suite.balances() == {**balances, DEMO_ACCOUNT: balances[DEMO_ACCOUNT] - 500_000,
                                        NEW_ACCOUNT: balances[NEW_ACCOUNT] + 500_000}
            assert (await suite.otp(user, challenge))[0]["response_type"] == "RESULT"
            assert suite.financial(oid) == committed
            saved_card = (await saved(suite, user))[NEW_CARD]
            assert saved_card["mask"] == "•••• 4444"
            assert saved_card["cardholder_name"] == "علی احمدی" and saved_card["last_success_at"]

            repeated = await suite.chat(user, "برای علی احمدی ۲۰۰ تومن پول بزن.")
            await suite.complete(user, repeated, DEMO_ACCOUNT, NEW_ACCOUNT, 2000)
            owned, http = await suite.request(user, "/api/v1/banking/cards")
            assert http == 200 and len(owned["cards"]) == 1
            assert all(item["resource"]["reference"] != NEW_CARD for item in owned["cards"])
            _, denied = await suite.request(other, f"/api/v1/banking/operations/{oid}")
            assert denied == 404 and await saved(suite, other) == other_history
            final_saved = await saved(suite, user)
            assert final_saved.keys() == initial_saved.keys() | {NEW_CARD}
            assert final_saved[NEW_CARD]["last_success_at"] > saved_card["last_success_at"]

        restarted = create_app(diagnostics=True)
        async with restarted.router.lifespan_context(restarted), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=restarted), base_url="http://127.0.0.1",
        ) as client:
            suite = Acceptance(restarted, client, restarted.state.conversation.inference.model, repo)
            suite.begin("restarted")
            user = await suite.session()
            assert await saved(suite, user) == final_saved

    asyncio.run(exercise())
