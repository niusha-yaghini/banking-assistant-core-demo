"""Opt-in live-weight and live-PostgreSQL tests over the production path."""
import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from niusha.api import create_app
from niusha.banking import ReadInput, signed
from niusha.contracts import BankingResult
from niusha.parser import parse_tasks
from test_read_runtime import COMPOUND, context

pytestmark = pytest.mark.skipif(os.getenv("NIUSHA_RUN_SMOKE") != "1",
                                reason="enable explicitly for checkpoint and PostgreSQL smoke")


def test_checkpoint_to_postgres_mcp_and_ui():
    assert os.getenv("NIUSHA_PG_CONTAINER") or os.getenv("NIUSHA_PSQL")

    async def go():
        app = create_app(diagnostics=True)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="http://127.0.0.1") as client:
                page = await client.get("/")
                assert page.status_code == 200 and 'dir="rtl"' in page.text
                assert "/api/v1/chat" in page.text
                created = await client.post("/api/v1/sessions", json={})
                assert created.status_code == 201
                assert created.headers["cache-control"] == "no-store"
                session = created.json()
                headers = {"Authorization": "Bearer " + session["token"]}

                async def chat(text):
                    response = await client.post("/api/v1/chat", headers=headers, json={
                        "session_id": session["session_id"], "request_id": str(uuid4()), "message": text})
                    response.raise_for_status()
                    return response.json()

                for asset, media in (("dashboard.css", "text/css"), ("dashboard.js", "javascript")):
                    served = await client.get("/ui/" + asset)
                    assert served.status_code == 200 and media in served.headers["content-type"]
                assert (await client.get("/ui/api.py")).status_code == 404
                scope = {"session_id": session["session_id"]}
                refused = await client.get("/api/v1/banking/cards", params=scope)
                assert refused.status_code == 401
                cards = (await client.get("/api/v1/banking/cards", params=scope, headers=headers)).json()["cards"]
                assert len(cards) == 1 and cards[0]["balance_irr"] == 34_000_000
                assert cards[0]["linked_account"].endswith("1100")
                assert cards[0]["resource"]["display"].endswith("1200")
                assert "synthetic-card" not in str(cards)
                tx = (await client.get("/api/v1/banking/transactions", params=scope, headers=headers)).json()
                assert [item["amount_irr"] for item in tx["transactions"]][:2] == [2_500_000, 750_000]
                filtered = await client.get("/api/v1/banking/transactions", headers=headers,
                    params={**scope, "card": cards[0]["resource"]["reference"]})
                assert filtered.json() == tx
                foreign = await client.get("/api/v1/banking/transactions", headers=headers,
                    params={**scope, "card": "20000000-0000-0000-0000-000000000002"})
                assert foreign.status_code == 403 and "7500" not in foreign.text
                body = await chat(COMPOUND)
                evidence = body["diagnostics"]
                assert body["response_type"] == "RESULT"
                assert "ACCOUNT_CARD_INQUIRY" in evidence["intent_labels"]
                assert evidence["model_identifier"] == "microsoft/Multilingual-MiniLM-L12-H384"
                assert evidence["original_message"] == evidence["analysis_message"] == COMPOUND
                assert len(evidence["intent_logits"]) == len(evidence["intent_thresholds"]) == 5
                assert set(evidence["intent_thresholds"].values()) == {0.5}
                assert evidence["primary_intent"] in evidence["intent_labels"]
                assert evidence["operation"] is None
                assert 0 <= evidence["mcp_ms"] <= evidence["orchestration_ms"] <= evidence["turn_ms"]
                tasks = evidence["tasks"]
                assert [t["candidate"]["expected_operation"] for t in tasks] == [
                    "get_recent_transactions", "get_balance"]
                assert [t["status"] for t in tasks] == ["COMPLETED", "COMPLETED"]
                history = tasks[0]["result"]["transactions"]
                assert history == [{"amount_irr": 2500000, "transaction_type": "CARD_TO_CARD",
                                    "reference": "30000000-0000-0000-0000-000000000001",
                                    "timestamp": history[0]["timestamp"], "status": "SUCCEEDED",
                                    "masked_resource": "\u2022\u2022\u2022\u2022 1200"}]
                recorded_at = datetime.fromisoformat(history[0]["timestamp"].replace("Z", "+00:00"))
                assert recorded_at == datetime(2026, 11, 20, 10, tzinfo=timezone.utc)
                assert tasks[1]["result"]["balance_irr"] == 34_000_000
                assert tasks[0]["resolution"] is None
                resolved = tasks[1]["resolution"]
                assert resolved["ownership_validation"] == "VALIDATED"
                assert resolved["display"].endswith("1200") and "reference" not in resolved
                assert tasks[1]["source_text"] == COMPOUND[slice(*tasks[1]["candidate"]["source_span"])]
                assert "۲۵۰٬۰۰۰ تومان" in body["message"] and "۳٬۴۰۰٬۰۰۰ تومان" in body["message"]
                assert "7500" not in str(evidence) and "99000000" not in str(evidence)
                assert session["token"] not in str(body)
                cases = [
                    "آخرین تراکنشم چقدر بوده و موجودی کارتم چقدره؟",
                    "موجودیمو بگو و آخرین تراکنشم رو هم چک کن.",
                    "اول ببین آخرین پولی که جابه‌جا کردم چقدر بوده، بعد موجودی حسابمو بگو.",
                    "چقدر تو کارتم پول دارم؟",
                    "آخرین تراکنش حسابم چی بوده؟",
                    "موجودی حسابم رو بررسی کن.",
                    "لطفاً مبلغ آخرین تراکنش ثبت‌شده را اعلام کنید.",
                    "هوا امروز خوبه، لطفاً موجودی کارت من رو اعلام کنید.",
                    "می‌خوام بدونم بعد از خرید دیروز چقدر تو کارتم مونده.",
                    "لطفاً درخواست وام من را ثبت کن.",
                ]
                variations = {}
                for text in cases:
                    session = (await client.post("/api/v1/sessions", json={})).json()
                    headers = {"Authorization": "Bearer " + session["token"]}
                    answer = await chat(text)
                    variations[text] = {"outcome": answer["response_type"],
                                        "labels": answer["diagnostics"]["intent_labels"],
                                        "tools": [t["candidate"]["expected_operation"]
                                                  for t in answer["diagnostics"]["tasks"]]}
                assert variations[cases[-2]]["outcome"] == "RESULT"
                assert variations[cases[-2]]["tools"] == ["get_balance"]
                assert variations[cases[-1]]["outcome"] == "UNSUPPORTED"
                assert not variations[cases[-1]]["tools"]

                session = (await client.post("/api/v1/sessions", json={"fixture": "multiple_cards"})).json()
                headers = {"Authorization": "Bearer " + session["token"]}
                ambiguous = await chat(cases[-2])
                assert ambiguous["response_type"] == "CLARIFICATION_REQUIRED"
                assert "3201" in ambiguous["message"] and "3202" in ambiguous["message"]
                clarified = await chat("دومی")
                assert clarified["response_type"] == "RESULT"
                assert "۳۳٬۰۰۰ تومان" in clarified["message"]
                bank = app.state.banking
                for tool in ("get_recent_transactions", "get_balance"):
                    foreign = ReadInput(context=signed(context(), bank.secret),
                                        reference="20000000-0000-0000-0000-000000000002")
                    reply = await bank.rpc("tools/call", {"name": tool, "arguments": foreign.model_dump()})
                    denial = BankingResult.model_validate_json(reply["content"][0]["text"])
                    assert denial.status == "UNAUTHORIZED_RESOURCE" and not denial.transactions
                by_date = ReadInput(context=signed(context(), bank.secret), limit=2,
                                    reference="20000000-0000-0000-0000-000000000001", kind="card")
                result = await bank.rpc("tools/call", {"name": "get_recent_transactions",
                                                       "arguments": by_date.model_dump()})
                records = BankingResult.model_validate_json(result["content"][0]["text"]).transactions
                assert [r.amount_irr for r in records] == [2500000, 750000]
                path = Path("artifacts/niusha_read_flow.json")
                path.parent.mkdir(exist_ok=True)
                path.write_text(json.dumps({"request": COMPOUND, "response": body["message"],
                                            "response_type": body["response_type"], "diagnostics": evidence,
                                            "variations": variations}, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8")
    asyncio.run(go())
