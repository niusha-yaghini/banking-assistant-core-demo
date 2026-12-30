"""Settings only narrow the authenticated agent. All data and providers are synthetic."""
import asyncio
import json
import os
import pytest
from fastapi.testclient import TestClient
from app import main
from app.v3.application.agent.catalog import permits_resume
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry, CapabilityRegistry
from app.v3.application.banking.fixtures import MockBankingReader
from app.v3.application.contracts import ConversationState
from app.v3.application.preferences import AgentPreferences, PreferenceSnapshot
from app.v3.application.state.memory import MemorySession
from app.v3.composition.banking import local_workflow
from app.v3.infrastructure.llm.provider import ProviderError, Reply
from app.v3.storage.migrate import migrate
from test_m02_postgres_integration import settings, run
from test_m08_hybrid_context import Scenario, names, started
from test_m11_financial_workflows import fixture, DAY
from test_m16_workflow_first import call
from test_m16_playground_activation import chromium
from test_m16_financial_routing import CONFIG

CFG = CONFIG.model_copy(update={"num_ctx": 32768, "max_output_tokens": 4096})
DISCOVER = "discover_capabilities"


def turn(provider, prefs, *, request="انتقال وجه", events=None, cfg=CFG, denied=False):
    r, ctx, _ = fixture()
    r = r.model_copy(update={"original_request": request})
    if denied:
        ctx = ctx.model_copy(update={"permissions": ctx.permissions - {"mock_banking.prepare"}})
    memory = MemorySession(ctx, r, ConversationState(**r.scope.model_dump(), active_run_ref=r.run_id))
    registry = CapabilityRegistry([*banking_registry(MockBankingReader(DAY), settings=cfg).values(),
                                   local_workflow(None).directory_capability()])
    async def record(kind, data):
        if events is not None:
            events.append((kind, data))
    return asyncio.run(execute(provider, cfg, r, [], record, ctx, registry, memory=memory,
                               return_rendered=True, allow_financial=True, allow_interactions=True,
                               snapshot=PreferenceSnapshot(revision=4, preferences=prefs)))


def test_full_catalog_native_payload_includes_primitives_and_terminal_workflows():
    provider = Scenario(call("prepare_transfer", {}))
    events = []
    result = turn(provider, AgentPreferences(retrieval_mode="full_catalog"), events=events)
    assert result.terminal_workflow == "prepare_transfer"
    tools = provider.requests[0][1]
    assert {"prepare_batch", "list_accounts", "account_overview", "query_banking", "query_and_present",
            "execute_read_plan", "propose_memory_note"} <= names(tools)
    assert DISCOVER not in names(tools)
    metrics = started(events)[0]
    assert metrics["settings_revision"] == 4
    assert metrics["authorized_tool_count"] == len(tools) == len(names(tools))
    assert metrics["context_bytes"] <= CFG.num_ctx - CFG.max_output_tokens
    assert CFG.tool_catalog_mode == "hybrid" and metrics["tool_catalog_mode"] == "full_catalog"


def test_on_demand_discovery_only_and_pins():
    provider = Scenario(call(DISCOVER, {"names": ["prepare_transfer"]}), call("prepare_transfer", {}))
    turn(provider, AgentPreferences(retrieval_mode="on_demand_retrieval", pinned=("list_cards",)))
    assert names(provider.requests[0][1]) == {DISCOVER, "list_cards"}
    assert names(provider.requests[1][1]) == {DISCOVER, "list_cards", "prepare_transfer"}


def test_lexical_retrieval_is_bounded_and_does_not_execute_automatically():
    events = []
    provider = Scenario(call("prepare_transfer", {}))
    turn(provider, AgentPreferences(retrieval_mode="pre_retrieval", top_k=1, pinned=("list_cards",), context_profile='minimal'), events=events)
    assert started(events)[0]['context_profile'] == 'minimal'
    assert CFG.context_profile != 'minimal'
    assert names(provider.requests[0][1]) == {DISCOVER, "list_cards", "prepare_transfer"}
    assert started(events)[0]["retrieved_tool_names"] == ["prepare_transfer"]
    provider = Scenario(Reply("سلام", ()), Reply("سلام", ()))
    turn(provider, AgentPreferences(retrieval_mode="pre_retrieval"), request="سلام")
    assert names(provider.requests[0][1]) == {DISCOVER}


@pytest.mark.parametrize("mode", ["default", "full_catalog", "on_demand_retrieval", "pre_retrieval"])
def test_disabled_tools_are_absent_from_discovery_workflows_and_nested_steps(mode):
    disabled = ("list_accounts", "compute_values", "prepare_transfer", "propose_memory_note")
    provider = Scenario(Reply("سلام", ()), Reply("سلام", ()))
    turn(provider, AgentPreferences(retrieval_mode=mode, disabled=disabled), request="سلام")
    tools = json.dumps(provider.requests[0][1])
    for name in (*disabled, "calculate_and_present", "account_overview", "execute_read_plan",
                 "prepare_conditional_transfer", "prepare_sequence", "prepare_batch"):
        assert '"'+name+'"' not in tools
    assert "prepare_installment_payment" in tools


@pytest.mark.parametrize("attempt", [call("prepare_transfer", {}), call(DISCOVER, {"names": ["prepare_transfer"]}),
    Reply(json.dumps({"kind": "financial_transfer_request"}), ())])
def test_blocked_calls_cannot_expand_or_create_a_draft(attempt):
    events = []
    provider = Scenario(attempt, attempt, attempt, attempt)
    with pytest.raises(ProviderError):
        turn(provider, AgentPreferences(disabled=("prepare_transfer",)), events=events)
    assert not any(k == "TOOL_STARTED" for k, _ in events)


def test_no_permission_no_preparation_even_when_pinned():
    provider = Scenario(Reply("سلام", ()), Reply("سلام", ()))
    turn(provider, AgentPreferences(retrieval_mode="on_demand_retrieval", pinned=("prepare_transfer",)),
         request="سلام", denied=True)
    assert "prepare_transfer" not in json.dumps(provider.requests)


def test_selection_cannot_reopen_disabled_workflows():
    pending = {"kind": "transaction_scope", "tool": "execute_read_plan",
               "arguments": {"steps": [{"tool": "account_overview"}]}}
    assert not permits_resume(pending, ("account_overview",))
    assert not permits_resume(pending, ("compute_values",))
    assert not permits_resume({"direction": "DEBIT"}, ("compare_spending",))
    assert permits_resume(pending, ("list_cards",))


@pytest.fixture
def studio_app(settings, monkeypatch):
    run(migrate(settings))
    config = {"ENABLED":"true", "STORAGE_ENABLED":"true", "AGENT_ENABLED":"true",
              "DATABASE_URL":settings.database_url.get_secret_value(), "INTELLIGENCE_PROVIDER":"mock",
              "MOCK_BANKING_ENABLED":"true", "WORKFLOW_FIRST_ENABLED":"true", "TOOL_CATALOG_MODE":"hybrid"}
    monkeypatch.setattr(main, "read_environment", lambda: {"NIUSHA_V3_"+k:v for k,v in config.items()})
    options = {"backend_options":{"loop_factory":asyncio.SelectorEventLoop}} if os.name == "nt" else {}
    def client():
        return TestClient(main.create_app(), base_url="http://127.0.0.1", client=("127.0.0.1", 50000), **options)
    return client


def test_http_revision_scope_isolation_and_persistence(studio_app):
    client = studio_app
    url = "/api/v3/agent-settings"
    with client() as c:
        assert c.get(url).status_code == 401
        c.post("/api/v3/demo-session", json={})
        initial = c.get(url)
        assert initial.headers["cache-control"] == "no-store"
        body = initial.json()
        assert "prepare_transfer" not in {entry["name"] for entry in body["catalog"]}
        change = {k:body[k] for k in ("revision", "scope", "preferences")}
        for invalid in ({"disabled":["unknown"]}, {"pinned":["prepare_transfer"]}, {"top_k":0},
                        {"retrieval_mode":"legacy"}, {"max_output_tokens":1}, {"history_enabled":"yes"},
                        {"disabled":["compute_banking"], "pinned":["aggregate_and_present"]}):
            assert c.put(url, json={**change, "preferences":invalid}).status_code == 422
        change["preferences"].update(disabled=["list_cards"], retrieval_mode="on_demand_retrieval")
        saved = c.put(url, json=change).json()
        assert saved["revision"] == 1
        assert c.put(url, json=change).status_code == 409
        cookies = dict(c.cookies)
        c.cookies.clear()
        c.post("/api/v3/demo-session", json={})
        assert c.get(url).json()["revision"] == 0
        assert c.put(url, json=change).status_code == 409
    with client() as c:
        c.cookies.update(cookies)
        assert c.get(url).json() == saved


def test_browser_preferences_apply_to_real_next_message(studio_app, chromium, monkeypatch):
    from app.v3.composition import agent_runtime
    provider = Scenario(call("account_overview", {}))
    monkeypatch.setattr(agent_runtime, "MockProvider", lambda: provider)
    with studio_app() as client:
        page = chromium.new_page(viewport={"width": 1366, "height": 810})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def bridge(route):
            req = route.request
            assert req.url.startswith("http://127.0.0.1/")
            response = client.request(req.method, req.url, content=req.post_data_buffer,
                                      headers={"Content-Type": req.headers.get("content-type", "application/json")})
            route.fulfill(status=response.status_code, body=response.content, headers=dict(response.headers))

        page.route("**/*", bridge)
        page.set_default_timeout(6000)
        page.goto("http://127.0.0.1/v3")
        page.click("#v3-agent-settings")
        page.wait_for_selector("#studio-nav button")
        assert page.is_visible('#v3-studio')
        assert not page.is_visible('#v3-message')
        assert page.get_attribute('#v3-agent-settings', 'aria-current') == 'page'
        assert page.is_checked('[value="default"]')
        page.check('[value="on_demand_retrieval"]')
        page.click('[data-section="tools"]')
        page.fill("#studio-body input[type=search]", "list_cards")
        page.uncheck("#studio-tool-list_cards")
        page.fill("#studio-body input[type=search]", "حساب")
        page.uncheck("#studio-tool-list_accounts")
        page.click('[data-section="workflows"]')
        assert page.is_disabled("#studio-tool-account_overview")
        page.click('[data-section="tools"]')
        page.check("#studio-tool-list_accounts")
        page.click('[data-section="workflows"]')
        page.locator(".studio-row").filter(has=page.locator("#studio-tool-account_overview")).locator(".studio-pin").click()
        page.click('[data-section="behavior"]')
        page.locator("#studio-body input").first.uncheck()
        page.click("#studio-save")
        page.get_by_text("تنظیمات ذخیره شد").wait_for()
        page.click("#studio-close")
        page.reload()
        page.click("#v3-theme")
        page.click("#v3-agent-settings")
        assert page.locator('[value="on_demand_retrieval"]').is_checked(timeout=6000)
        page.click('[data-section="tools"]')
        assert not page.is_checked("#studio-tool-list_cards")
        assert page.is_visible('#v3-studio')
        page.set_viewport_size({"width": 375, "height": 720})
        page.click('[data-section="workflows"]')
        assert page.is_visible('#studio-save')
        for selector in ("#v3-studio", "#studio-body"):
            assert page.locator(selector).evaluate("node => node.scrollWidth <= node.clientWidth")
        page.click("#studio-close")
        path = "/api/v3/conversations/" + client.post("/api/v3/conversations", json={}).json()["conversation_id"]
        submitted = client.post(path + "/messages", json={"client_message_id": "studio1", "content": "موجودی حساب‌ها", "expected_version": 0})
        events = client.get(path + "/runs/" + submitted.json()["run_id"] + "/events").text
        assert "RUN_COMPLETED" in events
        assert names(provider.requests[0][1]) == {DISCOVER, "account_overview"}
        assert "list_cards" not in json.dumps(provider.requests[0][1])
        page.set_viewport_size({"width": 1366, "height": 810})
        page.reload()
        title = page.locator('#v3-chat-list bdi').first
        assert title.inner_text() == 'موجودی حساب‌ها'
        title.click()
        page.locator('#chat-heading').filter(has_text='موجودی حساب‌ها').wait_for()
        assert page.locator('#chat-heading').inner_text() == 'موجودی حساب‌ها'
        assert len(provider.requests) == 1
        page.close()
        assert not errors


def test_mixed_discovery_keeps_explicit_terminal_schema_and_projects_fields_once():
    def count(messages, tools):
        assert 'count_and_present' in names(tools)
        assert json.dumps(tools).count('remaining_debt_rial') == 1
        return call('count_and_present', {'entity': 'loans'})

    events = []
    provider = Scenario(call(DISCOVER, {'names': ['list_cards', 'count_and_present']}), count)
    result = turn(provider, AgentPreferences(retrieval_mode='on_demand_retrieval', pinned=('list_cards',)),
                  request='چند وام دارم؟', events=events)
    assert result.terminal_workflow == 'count_and_present'
    assert started(events)[1]['discovered_tool_names'] == ['count_and_present']
    assert not any(kind == 'TOOL_REJECTED' for kind, _ in events)


def test_mixed_discovery_rejects_entire_request_for_disabled_name():
    provider = Scenario(call(DISCOVER, {'names': ['list_cards', 'count_and_present', 'list_accounts']}))
    events = []
    with pytest.raises(ProviderError, match='INVALID_TOOL_CALL'):
        turn(provider, AgentPreferences(retrieval_mode='on_demand_retrieval', pinned=('list_cards',),
                                        disabled=('list_accounts',)), events=events)
    assert not any(kind == 'TOOL_STARTED' for kind, _ in events)


@pytest.mark.parametrize("value", ["count_and_present", '["count_and_present"]'])
def test_discovery_normalizes_unambiguous_transport_forms_only(value):
    provider = Scenario(call(DISCOVER, {"names":value}), call("count_and_present", {"entity":"cards"}))
    result = turn(provider, AgentPreferences(retrieval_mode="on_demand_retrieval"), request="تعداد کارت‌ها")
    assert result.terminal_workflow == "count_and_present"
    provider = Scenario(call(DISCOVER, {"names":"count_and_present,list_cards"}))
    with pytest.raises(ProviderError, match="INVALID_TOOL_CALL"):
        turn(provider, AgentPreferences(retrieval_mode="on_demand_retrieval"))
