"""Exercise v0.4 balance requests against the real application and MCP child."""
import asyncio
import os

import httpx
import pytest

from niusha.api import MODEL_PATH, create_app
from niusha.banking import configured_repository
from tools.niusha_mvp.application_acceptance import Acceptance, DEMO_ACCOUNT, SECOND_ACCOUNT
from test_read_runtime import COMPOUND

PHRASES = (
    "موجودی کارتم چقدره؟",
    "چقدر پول توی کارتمه؟",
    "چقدر پول تو کارتم دارم؟",
    "چقد پول تو کارتمه؟",
    "موجودی کارت من چقدره؟",
    "میشه موجودی کارتم رو بگی؟",
    "الان چقدر پول توی کارتم هست؟",
)


@pytest.mark.skipif(os.getenv("NIUSHA_RUN_BALANCE_SMOKE") != "1", reason="requires isolated synthetic PostgreSQL")
def test_live_checkpoint_card_balance_and_scope():
    assert os.environ["NIUSHA_PG_CONTAINER"].startswith("niusha-transfer-balance-")
    assert MODEL_PATH.name == "stage_b_p4"

    async def exercise():
        app = create_app(diagnostics=True)
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1",
        ) as client:
            suite = Acceptance(app, client, app.state.conversation.inference.model, configured_repository())
            balances, counts = suite.balances(), suite.counts()
            for text in PHRASES:
                for fixture in ("demo", "multiple_cards"):
                    suite.begin(f"{fixture}: {text}")
                    user = await suite.session(fixture)
                    reply = await suite.chat(user, text)
                    diagnostics = reply["diagnostics"]
                    assert "BALANCE_INQUIRY" in diagnostics["intent_labels"], text
                    assert diagnostics["intent_thresholds"]["BALANCE_INQUIRY"] == 0.5
                    task, = diagnostics["tasks"]
                    assert task["candidate"]["intent"] == "BALANCE_INQUIRY"
                    assert task["candidate"]["resource_kind"] == "card"
                    call, = suite.calls
                    assert call["tool"] == "get_balance" and call["arguments"]["kind"] == "card"
                    if fixture == "demo":
                        assert reply["response_type"] == "RESULT", text
                        assert call["result"]["balance_irr"] == balances[DEMO_ACCOUNT]
                        assert call["result"]["resolved_resource"]["display"].endswith("1200")
                    else:
                        assert reply["response_type"] == "CLARIFICATION_REQUIRED", text
                        assert call["result"]["status"] == "CLARIFY"
                        assert [item["display"][-4:] for item in call["result"]["options"]] == ["3201", "3202"]
                        chosen = await suite.chat(user, "دومی")
                        assert chosen["response_type"] == "RESULT"
                        call, = suite.calls
                        assert call["tool"] == "get_balance"
                        assert call["result"]["balance_irr"] == balances[SECOND_ACCOUNT]
                        assert call["result"]["resolved_resource"]["display"].endswith("3202")

            suite.begin("compound read with balance below neural threshold")
            compound = await suite.chat(await suite.session(), COMPOUND)
            assert compound["response_type"] == "RESULT"
            diagnostics = compound["diagnostics"]
            assert diagnostics["intent_scores"]["BALANCE_INQUIRY"] < 0.5
            assert [x["tool"] for x in suite.calls] == ["get_recent_transactions", "get_balance"]
            assert [t["status"] for t in diagnostics["tasks"]] == ["COMPLETED", "COMPLETED"]
            assert suite.calls[1]["arguments"]["kind"] == "card"
            assert suite.calls[1]["result"]["balance_irr"] == balances[DEMO_ACCOUNT]

            user = await suite.session("multiple_cards")
            pending = await suite.chat(user, COMPOUND)
            assert pending["response_type"] == "CLARIFICATION_REQUIRED"
            first, second = pending["diagnostics"]["tasks"]
            assert (first["status"], second["status"]) == ("COMPLETED", "AWAITING_SELECTION")
            assert [x["tool"] for x in suite.calls] == ["get_recent_transactions", "get_balance"]
            chosen = await suite.chat(user, "دومی")
            assert chosen["response_type"] == "RESULT"
            assert [x["tool"] for x in suite.calls] == ["get_balance"]
            assert chosen["diagnostics"]["tasks"][0] == first
            assert suite.calls[0]["result"]["balance_irr"] == balances[SECOND_ACCOUNT]

            user = await suite.session("multiple_cards")
            reverse = await suite.chat(user, "الان چقد پول تو کارتمه و ببین آخرین تراکنشم چقد بوده؟")
            assert reverse["response_type"] == "CLARIFICATION_REQUIRED"
            assert [task["status"] for task in reverse["diagnostics"]["tasks"]] == [
                "AWAITING_SELECTION", "PENDING"]
            assert [x["tool"] for x in suite.calls] == ["get_balance"]
            resumed = await suite.chat(user, "دومی")
            assert resumed["response_type"] == "RESULT"
            assert [x["tool"] for x in suite.calls] == ["get_balance", "get_recent_transactions"]

            partial = await suite.chat(await suite.session(), "آخرین تراکنشم رو بگو و موجودی همه حسابام چقدره؟")
            assert partial["response_type"] == "PARTIAL_RESULT"
            assert [x["tool"] for x in suite.calls] == ["get_recent_transactions"]
            assert "روشن‌تر" in partial["message"]

            suite.begin("account and transfer controls")
            account = await suite.chat(await suite.session(), "موجودی حسابم چقدره؟")
            assert account["response_type"] == "RESULT"
            call, = suite.calls
            assert call["tool"] == "get_balance" and call["arguments"]["kind"] == "account"
            assert call["result"]["resolved_resource"]["display"].endswith("1100")
            transfer = await suite.chat(await suite.session(), "برای علی ۵۰ هزار تومن پول بزن.")
            assert transfer["response_type"] == "CONFIRMATION_REQUIRED"
            assert all(call["tool"] != "get_balance" for call in suite.calls)
            assert transfer["diagnostics"]["operation"]["amount_irr"] == 500_000
            assert "sms_event" not in transfer
            assert suite.balances() == balances
            final = suite.counts()
            assert final == {**counts, "operations": counts["operations"] + 1}

    asyncio.run(exercise())
