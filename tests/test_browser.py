import json
import socket
from threading import Thread

import pytest
import uvicorn

from app.main import create_app


@pytest.fixture
def browser_page():
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chrome")
        browser_context = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
            server = uvicorn.Server(uvicorn.Config(create_app(), log_level="error"))
            thread = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            thread.start()
            try:
                yield browser_context.new_page(), origin, playwright.expect
            finally:
                server.should_exit = True
                thread.join(timeout=5)
                browser.close()


def assert_snapshot(page, context):
    sections = page.locator("#context details")
    assert sections.count() == len(context) == 6
    for field, value in context.items():
        assert json.loads(page.locator(f'[data-field="{field}"] pre').text_content()) == value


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
    tools_count = page.locator('[data-field="tools_history"] .count')
    expect(tools_count).to_have_text("Requests: 0 · Tool Calls: 0")
    page.get_by_role("button", name="Expand All").click()
    textarea = page.get_by_label("User message")
    turns = [
        ("پرداخت قسط دوم", "installment_payment", {"destination": "دوم"}),
        ("موجودی کارت اصلی", "balance", {"source": "اصلی"}),
        ("۵۰۰۰۰ منتقل علی", "money_transfer", {"amount": "۵۰۰۰۰", "destination": "علی"}),
    ]
    for number, (text, tool, fields) in enumerate(turns, 1):
        textarea.fill(text)
        with page.expect_response(lambda response: response.url.endswith("/messages")) as submitted:
            send.click()
        payload = submitted.value.json()
        planner = payload["planner_input"]
        expect(textarea).to_have_value("")
        expect(page.locator('[data-role="assistant"]').last).to_have_text(tool)
        assert_snapshot(page, planner)
        tasks = planner["state"]["tasks"]
        records = planner["tools_history"]
        assert len(tasks) == len(records) == number
        assert len({task["task_id"] for task in tasks}) == number
        assert len({entry["request_id"] for entry in records}) == number
        assert tasks[-1]["tool"] == tool
        assert tasks[-1] == {"task_id": tasks[-1]["task_id"], "request_id": records[-1]["request_id"], "tool": tool, **fields}
        call, = records[-1]["tool_calls"]
        assert records[-1]["request_id"] == tasks[-1]["request_id"]
        assert records[-1]["text"] == text
        assert call == {
            "call_id": call["call_id"], "step": 1, "tool": tool,
            "arguments": fields, "status": "selected", "result": None,
        }
        expect(tools_count).to_have_text(f"Requests: {number} · Tool Calls: {number}")
        index = (number - 1) * 2
        assert planner["chat_history"] == payload["messages"][max(0, index - 3):index]

    expect(page.locator('[data-role="assistant"]')).to_have_text([tool for _, tool, _ in turns])
    textarea.fill("سلام")
    with page.expect_response(lambda response: response.url.endswith("/messages")) as unmatched:
        send.click()
    planner = unmatched.value.json()["planner_input"]
    expect(textarea).to_have_value("")
    expect(page.locator('[data-role="assistant"]').last).to_have_text("عملکرد ناموفق")
    assert planner["tools_history"][-1]["tool_calls"] == []
    expect(tools_count).to_have_text("Requests: 4 · Tool Calls: 3")
    assert_snapshot(page, planner)
    copy = page.get_by_role("button", name="Copy JSON")
    expect(copy).to_be_enabled()
    copy.click()
    expect(page.get_by_role("status")).to_have_text("Planner JSON copied.")
    assert json.loads(page.evaluate("navigator.clipboard.readText()")) == planner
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
    assert len(json.loads(page.locator('[data-field="tools_history"] pre').text_content())) == 1
