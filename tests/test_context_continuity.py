"""Real-model dialogue continuity checks with an isolated PostgreSQL child."""
import asyncio
import json
import os
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from niusha.api import create_app
from niusha.banking import configured_repository

pytestmark = pytest.mark.skipif(os.getenv("NIUSHA_RUN_CONTEXT_SMOKE") != "1",
                                reason="requires isolated synthetic PostgreSQL and MiniLM")


class Conversation:
    def __init__(self, client, session, trace):
        self.client, self.session, self.trace = client, session, trace
        self.headers = {"Authorization": "Bearer " + session["token"]}
        self.version = 0

    async def send(self, message):
        reply = await self.client.post("/api/v1/chat", headers=self.headers, json={
            "session_id": self.session["session_id"], "request_id": str(uuid4()),
            "expected_state_version": self.version, "message": message})
        reply.raise_for_status()
        data = reply.json()
        assert data["state_version"] == self.version + 1
        self.version = data["state_version"]
        diagnostics = data["diagnostics"]
        self.trace.append({"user": message, "assistant": data["message"], "response": data["response_type"],
                           "context": diagnostics["dialogue_context"], "tasks": diagnostics["tasks"],
                           "operation": diagnostics["operation"], "intent_scores": diagnostics["intent_scores"],
                           "inference_ms": diagnostics["inference_ms"], "sms_issued": "sms_event" in data})
        assert "sms_event" not in data
        return data

    def tasks(self, reply):
        return reply["diagnostics"]["tasks"]


def snapshot():
    return configured_repository().query("""
      SELECT json_build_object(
        'balances', (SELECT json_object_agg(id,balance_irr) FROM accounts),
        'transfers', (SELECT count(*) FROM transfers),
        'confirmed', (SELECT count(*) FROM transaction_authorizations));
    """)


def operations():
    return configured_repository().query(
        "SELECT coalesce(json_object_agg(id,status), '{}'::json) FROM financial_operations;"
    )


def expected_history():
    return configured_repository().query("""
       SELECT row_to_json(row) FROM (
          SELECT id AS reference,amount_irr,status FROM financial_operations
          WHERE user_id='00000000-0000-0000-0000-000000000001'
            AND status IN ('SUCCEEDED','FAILED','REJECTED','CANCELLED') AND finalized_at IS NOT NULL
          ORDER BY finalized_at DESC,id DESC LIMIT 1
       ) row;
    """)


def assert_latest(task, expected):
    record, = task["result"]["transactions"]
    assert {key: record[key] for key in expected} == expected


async def scenario_a(chat):
    expected = expected_history()
    offer = await chat.send("آخرین تراکنشم رو بگو.")
    assert offer["response_type"] == "OFFER"
    task, = chat.tasks(offer)
    assert task["status"] == "PENDING" and task["result"] is None
    accepted = await chat.send("اوکی بگو")
    latest, = chat.tasks(accepted)
    assert accepted["response_type"] == "RESULT"
    assert latest["candidate"]["candidate_id"] == task["candidate"]["candidate_id"]
    assert latest["status"] == "COMPLETED"
    assert_latest(latest, expected)
    assert accepted["diagnostics"]["dialogue_context"]["control"] == "AFFIRM"
    assert accepted["diagnostics"]["inference_ms"] is None


async def scenario_b(chat):
    prompt = await chat.send("می‌خوام بدونم بعد از خرید دیروز چقدر تو کارتم مونده.")
    assert prompt["response_type"] == "CLARIFICATION_REQUIRED"
    task, = chat.tasks(prompt)
    assert task["status"] == "AWAITING_SELECTION"
    assert [option[-4:] for option in task["resolution"]["options"]] == ["3201", "3202"]
    choice = await chat.send("دومی")
    resolved, = chat.tasks(choice)
    assert resolved["candidate"]["candidate_id"] == task["candidate"]["candidate_id"]
    assert resolved["resolution"]["display"].endswith("3202")
    assert resolved["resolution"]["used_dialogue_selection"]
    assert resolved["result"]["balance_irr"] == 330_000
    assert choice["diagnostics"]["inference_ms"] is None


async def scenario_c(chat):
    prompt = await chat.send("می‌خوام برای علی پول بزنم.")
    assert prompt["diagnostics"]["dialogue_context"]["expected"] == "AMOUNT"
    task = prompt["diagnostics"]["dialogue_context"]["active_task"]
    clarification = await chat.send("۵۰ هزار")
    assert clarification["diagnostics"]["dialogue_context"]["expected"] == "AMOUNT"
    assert clarification["diagnostics"]["dialogue_context"]["active_task"] == task
    prepared = await chat.send("تومن")
    assert prepared["response_type"] == "CONFIRMATION_REQUIRED"
    assert prepared["diagnostics"]["dialogue_context"]["active_task"] == task
    operation = prepared["diagnostics"]["operation"]
    assert operation["amount_irr"] == 500_000
    assert operation["recipient_display"] == "علی رضایی"
    assert operation["destination_display"].endswith("1111")
    assert operation["status"] == "PREPARED"
    cancelled = await chat.send("کنسلش کن")
    assert cancelled["diagnostics"]["operation"]["status"] == "CANCELLED"
    assert cancelled["diagnostics"]["operation"]["operation_id"] == operation["operation_id"]


async def scenario_d(chat):
    expected = expected_history()
    text = "آخرین تراکنشم چقدر بوده و الان چقدر پول تو کارتمه؟"
    reply = await chat.send(text)
    assert reply["response_type"] == "RESULT"
    latest, balance = chat.tasks(reply)
    assert [t["candidate"]["expected_operation"] for t in (latest, balance)] == [
        "get_recent_transactions", "get_balance"]
    assert [t["status"] for t in (latest, balance)] == ["COMPLETED", "COMPLETED"]
    assert_latest(latest, expected)
    assert balance["result"]["balance_irr"] == 34_000_000
    for i, task in enumerate((latest, balance), 1):
        candidate = task["candidate"]
        assert candidate["requested_order"] == i
        assert task["source_text"] == text[slice(*candidate["source_span"])]


async def scenario_e(chat):
    offer = await chat.send("آخرین تراکنشم رو بگو.")
    assert offer["response_type"] == "OFFER"
    greeting = await chat.send("سلام")
    assert greeting["response_type"] == "INFORMATION" and not chat.tasks(greeting)
    stale = await chat.send("اوکی بگو")
    assert stale["response_type"] == "CLARIFICATION_REQUIRED" and not chat.tasks(stale)
    outside = await chat.send("لطفاً قبض برق را پرداخت کن.")
    assert outside["response_type"] == "UNSUPPORTED" and not chat.tasks(outside)
    fresh = await chat.send("می‌خوام بدونم بعد از خرید دیروز چقدر تو کارتم مونده.")
    balance, = chat.tasks(fresh)
    assert balance["candidate"]["expected_operation"] == "get_balance"
    assert balance["result"]["balance_irr"] == 34_000_000
    pending = await chat.send("می‌خوام برای علی پول بزنم.")
    task = pending["diagnostics"]["dialogue_context"]["active_task"]
    unrelated = await chat.send("قبض برق ۲۰ هزار تومان را پرداخت کن.")
    assert unrelated["response_type"] == "UNSUPPORTED"
    assert unrelated["diagnostics"]["operation"] is None
    assert unrelated["diagnostics"]["dialogue_context"]["active_task"] == task
    rejected = await chat.send("آره تأیید می‌کنم")
    assert rejected["diagnostics"]["operation"] is None
    assert (await chat.send("نه ولش کن"))["response_type"] == "CANCELLED"


def test_context_continuity():
    assert os.environ["NIUSHA_PG_CONTAINER"] == "niusha-context-e2e"
    report = {}

    async def run():
        app = create_app(diagnostics=True)
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            before = snapshot()
            previous_operations = operations()
            for name, scenario, fixture in (
                ("A", scenario_a, "demo"), ("B", scenario_b, "multiple_cards"),
                ("C", scenario_c, "demo"), ("D", scenario_d, "demo"), ("E", scenario_e, "demo"),
            ):
                session = (await client.post("/api/v1/sessions", json={"fixture": fixture})).json()
                entry = report[name] = {"turns": []}
                try:
                    await scenario(Conversation(client, session, entry["turns"]))
                    entry["passed"] = True
                except AssertionError as error:
                    entry["passed"] = False
                    entry["failure"] = str(error)
            report["financial_state_unchanged"] = snapshot() == before
            current_operations = operations()
            report["new_operations"] = {key: value for key, value in current_operations.items()
                                        if key not in previous_operations}
            report["prior_operations_unchanged"] = all(current_operations.get(key) == status
                                                        for key, status in previous_operations.items())
    asyncio.run(run())
    path = Path(os.getenv("NIUSHA_CONTEXT_REPORT", "artifacts/niusha_context_trace.json"))
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    assert report["financial_state_unchanged"]
    assert all(report[name]["passed"] for name in "ABCDE"), {
        name: report[name]["failure"] for name in "ABCDE" if not report[name]["passed"]}

    intended = report["C"]["turns"][-1]["operation"]["operation_id"]
    assert report["new_operations"] == {intended: "CANCELLED"}
    assert report["prior_operations_unchanged"]
