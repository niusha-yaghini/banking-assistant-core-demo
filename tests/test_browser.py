import json
import socket
from threading import Thread

import pytest
import uvicorn
from conftest import BALANCE, INSTALLMENT, TRANSFER, TRANSFER_MESSAGE

@pytest.fixture
def browser_page(provider_app, ollama_json_app, request):
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome")
        browser_context = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
            options = getattr(request, "param", {})
            app = ollama_json_app(options["json_infer"], profile=options["profile"]) if "json_infer" in options else provider_app(**options)
            server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
            thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            thread.start()
            try:
                yield browser_context.new_page(), origin, playwright.expect
            finally:
                server.should_exit = True
                thread.join(timeout=5)
                browser.close()


def assert_snapshot(page, context):
    sections = page.locator("#context > details")
    assert sections.count() == len(context) == 6
    for field, value in context.items():
        output = page.locator("#current-history" if field == "tools_history" else f'[data-field="{field}"] pre')
        assert json.loads(output.text_content()) == value


def _choice_inference(body):
    proposals = {
        "50 هزار تومان به علی بفرست": {
            "kind": "START", "tool": "money_transfer", "slots": {"amount": "50 هزار تومان", "recipient": "علی"},
        },
        "پایا": {"kind": "CONTINUE", "tool": "money_transfer", "slots": {"transfer_method": "PAYA"}},
    }
    if "Transfer methods are raw Persian phrases:" in body["messages"][0]["content"]:
        proposals["پایا"]["slots"]["transfer_method"] = "پایا"
    return proposals[body["messages"][-1]["content"]]


@pytest.mark.parametrize("browser_page", [
    {"json_infer": _choice_inference, "profile": "p2.3"},
    {"json_infer": _choice_inference, "profile": "p2.4"},
    {"json_infer": _choice_inference, "profile": "p2.5.1"},
], indirect=True)
def test_typed_and_clicked_method_follow_the_same_pipeline(browser_page):
    page, origin, expect = browser_page
    page.goto(origin)
    send = page.get_by_role("button", name="Send Message")
    message = page.get_by_label("User message")
    results = []
    for click in (False, True):
        message.fill("50 هزار تومان به علی بفرست")
        with page.expect_response(lambda response: response.url.endswith("/messages")):
            send.click()
        expect(message).to_be_enabled()
        expect(page.get_by_role("button", name="پایا", exact=True)).to_be_enabled()
        with page.expect_response(lambda response: response.url.endswith("/messages")) as submitted:
            if click:
                page.get_by_role("button", name="پایا", exact=True).click()
            else:
                message.fill("پایا")
                send.click()
        assert submitted.value.request.post_data_json["message"] == "پایا"
        assert submitted.value.json()["messages"][-2]["content"] == "پایا"
        results.append(submitted.value.json()["inference"]["committed_task"]["slots"])
        expect(page.get_by_role("button", name="انتقال را تایید میکنم", exact=True)).to_be_visible()
        with page.expect_response(lambda response: response.url.endswith("/reset")):
            page.get_by_role("button", name="Reset Conversation").click()
    assert results[0] == results[1]
    assert results[0]["transfer_method"] == "PAYA"


def _scale_inference(body):
    if body["messages"][-1]["content"] == "۵۰ میلیون تومان":
        return {"kind": "CORRECT", "tool": "money_transfer", "slots": {"amount": "۵۰ میلیون تومان"}}
    return {"kind": "START", "tool": "money_transfer", "slots": {
        "amount": "50 تومن", "recipient": "مریم", "transfer_method": "پایا",
    }}


@pytest.mark.parametrize("browser_page", [{"json_infer": _scale_inference, "profile": "p2.5.1"}], indirect=True)
def test_typed_and_clicked_scale_choice_reconcile_identically(browser_page):
    page, origin, expect = browser_page
    page.goto(origin)
    message = page.get_by_label("User message")
    send = page.get_by_role("button", name="Send Message")
    slots = []
    for clicked in (False, True):
        message.fill("50 تومن با پایا برای مریم بفرست")
        with page.expect_response(lambda response: response.url.endswith("/messages")):
            send.click()
        option = page.get_by_role("button", name="۵۰ میلیون تومان", exact=True)
        expect(option).to_be_enabled()
        with page.expect_response(lambda response: response.url.endswith("/messages")) as submitted:
            if clicked:
                option.click()
            else:
                message.fill("۵۰ میلیون تومان")
                send.click()
        body = submitted.value.json()
        assert submitted.value.request.post_data_json["message"] == "۵۰ میلیون تومان"
        assert body["inference"]["semantic_proposal"]["kind"] == "CONTINUE"
        assert not body["full_tools_history"][-1]["tool_calls"]
        slots.append(body["inference"]["committed_task"]["slots"])
        with page.expect_response(lambda response: response.url.endswith("/reset")):
            page.get_by_role("button", name="Reset Conversation").click()
    assert slots[0] == slots[1]


def _trace_inference(body):
    return {"kind": "RESPOND", "response": "greeting"}


@pytest.mark.parametrize("browser_page", [{"json_infer": _trace_inference, "profile": "p2.5.1"}], indirect=True)
def test_llm_io_shows_latest_attempt_without_posting(browser_page):
    page, origin, expect = browser_page
    posts = []
    page.on("request", lambda item: posts.append(item.url) if item.method == "POST" and item.url.endswith("/messages") else None)
    page.goto(origin)
    message = page.get_by_label("User message")
    ids = []
    for text in ("سلام", "صبح بخیر"):
        message.fill(text)
        with page.expect_response(lambda response: response.url.endswith("/messages")) as submitted:
            page.get_by_role("button", name="Send Message").click()
        ids.append(submitted.value.json()["planner_input"]["user_request"]["request_id"])
        expect(message).to_have_value("")
    expect(page.get_by_role("heading", name="LLM Input / Output")).to_be_visible()
    expect(page.locator("#llm-io-attempt")).to_contain_text(ids[-1])
    expect(page.locator("#llm-io-attempt")).not_to_contain_text(ids[0])
    page.get_by_text("LLM Output — After Inference", exact=True).click()
    expect(page.get_by_role("button", name="Copy LLM Output")).to_be_enabled()
    assert len(posts) == 2
    with page.expect_response(lambda response: response.url.endswith("/reset")):
        page.get_by_role("button", name="Reset Conversation").click()
    expect(page.locator("#llm-io-attempt")).to_have_text("No attempt recorded.")


def test_conversation_and_inspector_use_the_same_response(browser_page):
    page, origin, expect = browser_page
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    with page.expect_response(lambda response: response.url.endswith("/api/sessions")) as created:
        page.goto(origin)
    send = page.get_by_role("button", name="Send Message")
    expect(send).to_be_enabled()
    initial = created.value.json()
    assert_snapshot(page, initial["planner_input"])
    assert len(initial["planner_input"]["tools_catalog"]) == 3
    catalog = json.loads(page.locator('[data-field="tools_catalog"] pre').text_content())
    assert catalog[0]["parameters"]["properties"]["source_reference"]["type"] == ["string", "null"]
    assert catalog[2]["parameters"]["required"] == list(TRANSFER)
    tools_count = page.locator("#stored-count")
    current_count = page.locator("#current-calls")
    expect(tools_count).to_have_text("Requests: 0 · Tool Calls: 0")
    page.get_by_role("button", name="Expand All").click()
    expect(page.locator("#context details[open]")).to_have_count(8)
    page.get_by_text("Full Session History", exact=False).click()
    expect(page.locator("#current-history")).to_be_visible()
    expect(page.locator("#stored-history")).to_be_hidden()
    page.get_by_role("button", name="Collapse All").click()
    expect(page.locator("#context details[open]")).to_have_count(0)
    page.get_by_role("button", name="Expand All").click()
    textarea = page.get_by_label("User message")
    turns = [
        ("موجودی کارت اصلی", "balance", BALANCE),
        ("پرداخت قسط ازدواج", "installment_payment", INSTALLMENT),
        (TRANSFER_MESSAGE, "money_transfer", TRANSFER),
    ]
    for number, (text, tool, fields) in enumerate(turns, 1):
        textarea.fill(text)
        with page.expect_response(lambda response: response.url.endswith("/messages")) as submitted:
            send.click()
        payload = submitted.value.json()
        planner = payload["planner_input"]
        expect(textarea).to_have_value("")
        expect(page.locator('[data-role="assistant"]').last).to_have_text(tool)
        expect(page.get_by_text("Current Session Snapshot — After Processing", exact=True)).to_be_visible()
        expect(page.locator("#context-view")).to_have_count(0)
        assert json.loads(page.locator("#planner-output").text_content()) == payload["inference"]["output"]
        assert json.loads(page.locator("#diagnostics").text_content())["total_tokens"] == 7
        diagnostics = json.loads(page.locator("#diagnostics").text_content())
        assert diagnostics["reasoning_tokens"] is None
        assert diagnostics["reasoning_requested"] == "provider_default"
        assert diagnostics["reasoning_configuration_sent"] is False
        assert diagnostics["completion_token_budget_reached"] is False
        assert diagnostics["validation_failure"] is None
        assert diagnostics["timings_ms"]["total_backend"] >= 0
        expect(page.locator("#timing-summary")).to_contain_text(f"External HTTP requests: {2 if number == 1 else 1}")
        expect(page.locator("#timing-summary")).to_contain_text(f"Metadata cache: {'miss' if number == 1 else 'hit'}")
        expect(page.locator("#timing-summary")).to_contain_text("HTTP client: shared")
        assert_snapshot(page, planner)
        tasks = planner["state"]["tasks"]
        records = planner["tools_history"]
        stored = payload["full_tools_history"]
        assert len(tasks) == len(stored) == number
        assert records == stored[-1:]
        assert json.loads(page.locator("#stored-history").text_content()) == stored
        assert len({task["task_id"] for task in tasks}) == number
        assert len({entry["request_id"] for entry in stored}) == number
        assert tasks[-1]["tool"] == tool
        assert tasks[-1]["status"] == "SELECTED"
        assert tasks[-1]["slots"] == fields
        assert tasks[-1]["missing_slots"] == []
        assert tasks[-1]["awaiting_clarification_slot"] is None
        assert tasks[-1]["state_version"] == number
        assert planner["state"]["version"] == number
        call, = records[-1]["tool_calls"]
        assert records[-1]["request_id"] == tasks[-1]["request_id"]
        assert records[-1]["text"] == text
        assert call == {
            "call_id": call["call_id"], "step": 1, "tool": tool,
            "arguments": fields, "status": "selected", "result": None,
        }
        expect(tools_count).to_have_text(f"Requests: {number} · Tool Calls: {number}")
        expect(current_count).to_have_text("Tool Calls: 1")
        index = (number - 1) * 2
        assert planner["chat_history"] == payload["messages"][max(0, index - 3):index]

    expect(page.locator('[data-role="assistant"]')).to_have_text([tool for _, tool, _ in turns])
    textarea.fill("سلام")
    with page.expect_response(lambda response: response.url.endswith("/messages")) as unmatched:
        send.click()
    planner = unmatched.value.json()["planner_input"]
    expect(textarea).to_have_value("")
    expect(page.locator('[data-role="assistant"]').last).to_have_text("سلام! چطور می‌توانم کمک کنم؟")
    assert planner["tools_history"][-1]["tool_calls"] == []
    assert len(planner["tools_history"]) == 1
    expect(tools_count).to_have_text("Requests: 4 · Tool Calls: 3")
    expect(current_count).to_have_text("Tool Calls: 0")
    expect(page.locator(".message")).to_have_count(8)
    assert_snapshot(page, planner)
    copy = page.get_by_role("button", name="Copy JSON")
    expect(copy).to_be_enabled()
    copy.click()
    expect(page.get_by_role("status")).to_have_text("Planner JSON copied.")
    assert json.loads(page.evaluate("navigator.clipboard.readText()")) == planner
    page.get_by_role("button", name="Copy Planner Output JSON").click()
    expect(page.get_by_role("status")).to_have_text("Planner Output JSON copied.")
    assert json.loads(page.evaluate("navigator.clipboard.readText()")) == unmatched.value.json()["inference"]["output"]
    assert page.request.get(f"{origin}/api/sessions/{initial['session_id']}/context").json() == planner
    with page.expect_response(lambda response: response.url.endswith("/reset")) as reset:
        page.get_by_role("button", name="Reset Conversation").click()
    assert reset.value.json() == initial
    expect(page.locator(".message")).to_have_count(0)
    assert_snapshot(page, initial["planner_input"])
    expect(tools_count).to_have_text("Requests: 0 · Tool Calls: 0")
    assert not errors


@pytest.mark.parametrize("malformed_field", ["state", "tools_history"])
def test_reload_session_recovers_an_accepted_message_without_resending(browser_page, malformed_field):
    page, origin, expect = browser_page
    page.goto(origin)
    send = page.get_by_role("button", name="Send Message")
    expect(send).to_be_enabled()
    initial_state = page.locator('[data-field="state"] pre').text_content()
    requests = []

    def return_incompatible_response(route):
        requests.append(route.request)
        response = route.fetch()
        payload = response.json()
        if malformed_field == "state":
            del payload["planner_input"]["state"]
        else:
            del payload["planner_input"]["tools_history"][0]["tool_calls"]
        route.fulfill(response=response, json=payload)

    page.route("**/messages", return_incompatible_response)
    textarea = page.get_by_label("User message")
    textarea.fill("پرداخت قسط دوم")
    send.click()
    expected_error = {
        "state": "Expected planner_input.state.tasks",
        "tools_history": "Expected a tool_calls array",
    }
    expect(page.get_by_role("status")).to_contain_text(expected_error[malformed_field])
    expect(send).to_be_disabled()
    expect(page.get_by_role("button", name="Copy JSON")).to_be_disabled()
    expect(page.locator(".message")).to_have_count(0)
    assert page.locator('[data-field="state"] pre').text_content() == initial_state

    page.get_by_role("button", name="Reload Session").click()
    expect(page.get_by_role("status")).to_have_text("Session reloaded.")
    expect(textarea).to_have_value("")
    expect(send).to_be_enabled()
    expect(page.locator('[data-role="assistant"]')).to_have_text("installment_payment")
    assert len(requests) == 1
    assert len(json.loads(page.locator('[data-field="state"] pre').text_content())["tasks"]) == 1
    assert len(json.loads(page.locator("#current-history").text_content())[0]["tool_calls"]) == 1


@pytest.mark.parametrize("browser_page", [
    {"data_collection": "allow", "synthetic_development_mode": True},
], indirect=True)
def test_development_acknowledgement_and_failed_inference_recovery(browser_page):
    page, origin, expect = browser_page
    page.goto(origin)
    send = page.get_by_role("button", name="Send Message")
    textarea = page.get_by_label("User message")
    expect(textarea).to_be_enabled()
    expect(page.locator("#development-warning")).to_be_visible()
    expect(send).to_be_disabled()
    page.locator("#acknowledgement").check()
    textarea.fill("سلام")

    def fail(route):
        expect(send).to_be_disabled()
        expect(page.get_by_role("status")).to_have_text("Planner is processing…")
        expect(textarea).to_have_value("سلام")
        route.fulfill(status=502, json={
            "detail": "پیام ثبت نشد.", "turn_committed": False,
            "diagnostics": {
                "provider_error": None,
                "reasoning_requested": "disabled", "reasoning_configuration_sent": True,
                "reasoning_tokens": 10, "completion_token_budget_reached": True,
                "validation_failure": {"category": "missing_required_argument"},
                "attempted_decision": {"request_id": "REQ_synthetic", "status": "rejected",
                                       "category": "missing_required_argument"},
            },
        })

    page.route("**/messages", fail, times=1)
    send.click()
    expect(page.get_by_role("status")).to_have_text("پیام ثبت نشد.")
    failure = json.loads(page.locator("#diagnostics").text_content())
    assert failure["provider_error"] is None
    assert failure["validation_failure"]["category"] == "missing_required_argument"
    assert failure["reasoning_requested"] == "disabled"
    attempt = json.loads(page.locator("#attempted-decision").text_content())
    assert attempt["request_id"] == "REQ_synthetic" and attempt["status"] == "rejected"
    assert page.locator("#compact-proposal").text_content() == "null"
    expect(page.locator("#timing-summary")).to_contain_text("Reasoning tokens: 10")
    expect(textarea).to_have_value("سلام")
    expect(page.locator(".message")).to_have_count(0)
    expect(send).to_be_enabled()
    send.click()
    expect(page.locator(".message")).to_have_count(2)
    expect(page.locator("#acknowledgement-label")).to_be_hidden()
    page.get_by_role("button", name="Reset Conversation").click()
    expect(page.locator(".message")).to_have_count(0)
    expect(page.locator("#acknowledgement")).to_be_visible()
    expect(send).to_be_disabled()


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
    page.get_by_role("link", name="Switch to V1").click()
    expect(page.get_by_role("heading", name="Niusha Planner Playground")).to_be_visible()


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
