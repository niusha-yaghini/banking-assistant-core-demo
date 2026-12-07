import json
import socket
from threading import Thread

import pytest
import uvicorn
from app import main

@pytest.fixture
def browser_page(monkeypatch):
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome")
        browser_context = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
            # Existing browser cases intercept the V2 API and need only the static page.
            monkeypatch.setattr(main, "read_environment", lambda: {})
            app = main.create_app()
            server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
            thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            thread.start()
            try:
                yield browser_context.new_page(), origin, playwright.expect
            finally:
                server.should_exit = True
                thread.join(timeout=5)
                browser.close()


def test_v2_studio_renders_correlated_tool_cards_and_exact_transport(browser_page):
    page, origin, expect = browser_page
    request_id = "synthetic-attempt"
    raw_request = '  {"model":"synthetic:v2","options":{}}\n'
    raw_response = ' {"message":{"tool_calls":[{},{}]}}\n'
    calls = [
        {"call_id": "first", "name": "balance", "arguments": {"source_reference": "حساب اصلی"}},
        {"call_id": "second", "name": "balance", "arguments": {"source_reference": None}},
    ]
    session = {"session_id": "synthetic-session", "state": {"version": 1, "tasks": []}, "chat": [],
               "actions": [], "latest_committed_request_id": request_id}
    config = {"provider": "ollama", "settings": {"model": "synthetic:v2", "timeout_seconds": 180}}
    bank = {"customer": {"name": "مشتری آزمایشی", "customer_id": "customer", "status": "ACTIVE"},
            "accounts": [{"account_id": "a", "alias": "حساب اصلی", "balance_rial": 125, "status": "ACTIVE"},
                         {"account_id": "b", "alias": "حساب دوم", "balance_rial": 25, "status": "RESTRICTED"}],
            "cards": [{"card_id": "c1", "account_id": "a", "alias": "کارت اصلی", "masked_reference": "***1", "status": "ACTIVE"},
                      {"card_id": "c2", "account_id": "a", "alias": "کارت دوم", "masked_reference": "***2", "status": "BLOCKED"}],
            "recipients": [], "loans": [], "installments": [], "transactions": [], "execution_status": []}
    trace = {"request_id": request_id, "stages": {"logical_context": {
        "user_request": "موجودی", "chat_history": [], "state": {"tasks": []},
        "tools_catalog": [{"name": "balance", "description": "Read balance", "parameters": {
            "properties": {"source_reference": {"type": "string"}, "task_id": {"type": "string"}},
        }}], "tools_history": [],
    }}, "intelligence_output": {"tool_calls": calls}, "tool_records": [
        {"call_id": "first", "request_id": request_id, "call_status": "PROCESSED",
         "validated_arguments": {"source_reference": "حساب اصلی", "task_id": None},
         "result": {"status": "COMPLETED", "data": {"kind": "balance", "source_label": "حساب اصلی", "balance_rial": 125}}},
        {"call_id": "second", "request_id": request_id, "call_status": "REJECTED", "validated_arguments": None},
    ]}
    payloads = {
        "readiness": {"status": "advertised_ready"}, "session": session, "configuration": config, "banking": bank,
        "trace": {"trace": trace, "transport": {"request": {"status": "exact", "text": raw_request},
                                               "response": {"status": "exact", "text": raw_response}}},
    }
    requests = []

    def intercept(route):
        path = route.request.url.split("/api/v2/")[1]
        requests.append(path)
        if path == "messages":
            payload = route.request.post_data_json
            assert payload["message"] == "سلام"
            route.fulfill(json={**session, "response": {"assistant_message_id": None, "error": {
                "code": "OLLAMA_INCOMPLETE_GENERATION",
                "message": "پاسخ مدل کامل نشد. لطفاً درخواست خود را دوباره ارسال کنید.",
            }}})
        elif path.startswith("trace?request_id="):
            failed_id = path.split("=", 1)[1]
            route.fulfill(json={"trace": {"request_id": failed_id, "stages": {"provider_failure": {
                "done": False, "done_reason": None, "output_token_budget": 512, "generated_tokens": 13,
                "has_thinking": True, "has_content": False, "has_tool_calls": False,
            }}, "error": {"code": "OLLAMA_INCOMPLETE_GENERATION", "message": "پاسخ مدل کامل نشد."}, "tool_records": []},
                "transport": {"response": {"status": "provider_body_unavailable", "text": None}}})
        else:
            route.fulfill(json=payloads[path])

    page.route("**/api/v2/**", intercept)
    page.goto(origin + "/v2")
    expect(page.locator(".studio-panels > .studio-panel")).to_have_count(3)
    expect(page.locator("#v2-model")).to_have_text("synthetic:v2")
    expect(page.locator("#v2-inspector-panel")).to_be_hidden()
    expect(page.locator("#v2-banking-panel")).to_be_hidden()
    mode = page.get_by_role("button", name="حالت توسعه‌دهنده")
    mode.click()
    expect(page.locator("#v2-correlation")).to_contain_text(request_id)
    expect(page.locator("[data-call-id]")).to_have_count(2)
    expect(page.locator('[data-call-id="first"]')).to_contain_text("Omitted")
    expect(page.locator('[data-call-id="second"]')).to_contain_text("Not validated")
    expect(page.locator("#v2-bank-content")).to_contain_text("125 rial")
    accounts = page.locator("#v2-bank-content .bank-account")
    expect(accounts).to_have_count(2)
    expect(accounts.nth(0)).to_contain_text("کارت اصلی")
    expect(accounts.nth(0)).to_contain_text("کارت دوم")
    expect(accounts.nth(0)).to_contain_text("BLOCKED")
    expect(accounts.nth(0).get_by_text("125 rial", exact=True)).to_have_count(1)
    expect(accounts.nth(1)).to_contain_text("RESTRICTED")
    expect(accounts.nth(1)).to_contain_text("No linked cards.")
    expect(page.locator("#v2-bank-content")).to_contain_text("150 rial")
    page.get_by_text("Model Inputs", exact=True).click()
    expect(page.get_by_text("User Request", exact=True)).to_be_visible()
    page.get_by_text("Raw LLM Input / Output", exact=True).click()
    for title, raw in [("LLM Input — Before Inference", raw_request), ("LLM Output — After Inference", raw_response)]:
        pane = page.get_by_text(title, exact=True)
        pane.click()
        assert pane.locator("..").locator("pre").text_content() == raw
        pane.locator("..").get_by_role("button", name="Copy Exact Body").click()
        assert page.evaluate("navigator.clipboard.readText()") == raw
    page.get_by_label("پیام شما").fill("سلام")
    prior_requests = requests.copy()
    mode.click()
    expect(page.locator("#v2-inspector-panel")).to_be_hidden()
    expect(page.get_by_label("پیام شما")).to_have_value("سلام")
    mode.click()
    expect(page.get_by_text("User Request", exact=True)).to_be_visible()
    assert requests == prior_requests
    page.get_by_role("button", name="ارسال", exact=True).click()
    expect(page.locator("#v2-status")).to_contain_text("پاسخ مدل کامل نشد.")
    expect(page.locator("#v2-log [data-role=user]")).to_have_text("سلام")
    expect(page.locator("#v2-log [data-role=assistant]")).to_contain_text("پاسخ مدل کامل نشد.")
    expect(page.get_by_text("Provider completion evidence")).to_be_visible()
    assert requests.count("messages") == 1
    expect(page.locator("[data-call-id]")).to_have_count(0)
    expect(page.get_by_text("LLM Output — After Inference", exact=True).locator("..").locator("pre")).to_have_text(
        "No body was available for this attempt."
    )
    page.get_by_role("button", name="Inspector", exact=True).click()
    expect(page.locator("#v2-inspector-panel")).to_be_hidden()


def test_v2_banking_loads_before_chat_when_inspector_initialization_fails(browser_page):
    page, origin, expect = browser_page
    session = {"architecture": "V2", "session_id": "initial-session", "state": {"version": 0, "tasks": []},
               "chat": [], "actions": [], "latest_committed_request_id": None}
    bank = {"customer": {"customer_id": "customer", "name": "Synthetic Customer", "status": "ACTIVE"},
            "accounts": [{"account_id": "account", "alias": "Main", "balance_rial": 125, "status": "ACTIVE"}],
            "cards": [], "recipients": [], "loans": [], "installments": [], "transactions": [], "execution_status": []}
    bank_reads = []

    def intercept(route):
        path = route.request.url.split("/api/v2/")[1]
        if path == "readiness":
            route.fulfill(json={"status": "configured"})
        elif path == "session":
            route.fulfill(json=session)
        elif path == "configuration":
            route.fulfill(status=503, json={"detail": "Inspector unavailable"})
        elif path == "banking":
            bank_reads.append(path)
            if len(bank_reads) == 2:
                route.fulfill(json={"data": bank})
            elif len(bank_reads) == 3:
                route.fulfill(status=404, json={"detail": "V2_SESSION_UNAVAILABLE"})
            else:
                accounts = bank["accounts"] if len(bank_reads) == 1 else [
                    {**bank["accounts"][0], "balance_rial": 90},
                ]
                route.fulfill(json={**bank, "accounts": accounts})
        elif path == "reset":
            route.fulfill(json={**session, "session_id": "reset-session"})
        elif path == "trace":
            route.fulfill(json={"trace": None})
        else:
            pytest.fail(f"Unexpected request: {path}")

    page.route("**/api/v2/**", intercept)
    page.goto(origin + "/v2")
    page.get_by_role("button", name="حالت توسعه‌دهنده").click()
    refresh = page.locator("#v2-bank-refresh")
    status = page.locator("#v2-bank-status")
    content = page.locator("#v2-bank-content")
    expect(content).to_contain_text("Synthetic Customer")
    expect(content).to_contain_text("125 rial")
    expect(page.locator("#v2-send")).to_be_disabled()
    expect(refresh).to_be_enabled()
    assert len(bank_reads) == 1

    refresh.click()
    expect(status).to_contain_text("Snapshot may be stale · Invalid banking response.")
    expect(content).to_contain_text("125 rial")
    refresh.click()
    expect(status).to_contain_text("Snapshot may be stale · The V2 session is unavailable.")
    expect(refresh).to_be_enabled()

    page.get_by_role("button", name="گفت‌وگوی جدید").click()
    expect(status).to_contain_text("Current synthetic banking state")
    expect(status).to_contain_text("Observed snapshot changes: Account balances")
    expect(content).to_contain_text("90 rial")
    assert len(bank_reads) == 4


def test_v2_banking_reports_invalid_session_without_fetching_bank(browser_page):
    page, origin, expect = browser_page
    requests = []

    def intercept(route):
        path = route.request.url.split("/api/v2/")[1]
        requests.append(path)
        route.fulfill(json={"status": "configured"} if path == "readiness" else {"session_id": "incomplete"})

    page.route("**/api/v2/**", intercept)
    page.goto(origin + "/v2")
    expect(page.locator("#v2-bank-status")).to_have_text("Session unavailable · Invalid V2 session response.")
    expect(page.locator("#v2-bank-refresh")).to_be_disabled()
    assert requests == ["readiness", "session"]
