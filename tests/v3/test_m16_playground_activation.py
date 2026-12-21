"""Regression for the M16 health/Playground activation boundary."""
import re
import shutil
from pathlib import Path
from typing import get_args

import pytest

from app.v3.api.contracts import AgentHealth
from app.v3.banking.fixtures import MockBankingReader
from app.v3.runtime import agent_runtime
from app.v3.intelligence.provider import Reply
from test_m02_conversations import ENV, app_for, client, establish, create
from test_m03_agent import agent_repo
from test_m04_tools_graph import DAY, native
from test_m08_hybrid_context import Scenario, names

ROOT = Path(__file__).resolve().parents[2]
ENV_M16 = {**ENV, 'NIUSHA_V3_AGENT_ENABLED': 'true',
           'NIUSHA_V3_MOCK_BANKING_ENABLED': 'true',
           'NIUSHA_V3_INTELLIGENCE_PROVIDER': 'mock',
           'NIUSHA_V3_TOOL_CATALOG_MODE': 'hybrid',
           'NIUSHA_V3_WORKFLOW_FIRST_ENABLED': 'true'}
QUESTION = 'چه حساب‌های بانکی دارم؟'


def test_playground_accepts_every_agent_health_milestone():
    source = (ROOT / 'static/v3/playground.js').read_text('utf-8')
    supported = re.search(r"\[([^\]]+)\]\.includes\(data\.milestone\)", source)
    assert supported
    milestones = set(re.findall(r"'M\d+'", supported[1]))
    assert {repr(m) for m in get_args(AgentHealth.model_fields['milestone'].annotation)} <= milestones


@pytest.fixture
def workflow_app(monkeypatch, agent_repo):
    def choose(messages, tools):
        assert 'query_and_present' in names(tools)
        assert 'list_accounts' not in names(tools)
        return Reply('', (native('query_and_present', {
            'entity': 'accounts', 'fields': ['alias', 'balance_toman'],
            'presentation': 'table', 'completion': 'final'}),))
    provider = Scenario(choose)
    monkeypatch.setattr(agent_runtime, 'build_banking_provider', lambda repo: agent_runtime.BankingProvider( MockBankingReader(DAY)))
    monkeypatch.setattr(agent_runtime, 'MockProvider', lambda: provider)
    return app_for(monkeypatch, env=ENV_M16), provider


def test_enabled_environment_http_run_is_terminal(workflow_app):
    app, provider = workflow_app
    with client(app) as c:
        health = c.get('/api/v3/health')
        assert health.status_code == 200
        assert health.json()['milestone'] == 'M17'
        assert health.json()['workflow_first_available'] is True
        assert health.json()['agent_available'] is True
        establish(c)
        path = '/api/v3/conversations/' + create(c)['conversation_id']
        submitted = c.post(path + '/messages', json={'client_message_id': 'm16-hotfix', 'content': QUESTION, 'expected_version': 0})
        assert submitted.status_code == 202, submitted.text
        run_path = path + '/runs/' + submitted.json()['run_id']
        assert 'RUN_COMPLETED' in c.get(run_path + '/events').text
        assert c.get(run_path).json()['termination_reason'] == 'WORKFLOW_FINAL_RESPONSE'
        messages = c.get(path + '/messages').json()['items']
        response = messages[-1]['response']
        assert response['origin'] == 'BACKEND'
        assert any(b['type'] == 'table' for b in response['blocks'])
        assert len(provider.requests) == 1


@pytest.fixture
def chromium():
    """Use a local browser when available, including Chrome on Windows."""
    pw = pytest.importorskip('playwright.sync_api')
    executable = shutil.which('chromium') or shutil.which('chromium-browser') or shutil.which('google-chrome')
    desktop = Path('C:/Program Files/Google/Chrome/Application/chrome.exe')
    with pw.sync_playwright() as p:
        if not executable and not Path(p.chromium.executable_path).is_file():
            if not desktop.is_file():
                pytest.skip('Chromium unavailable')
            executable = str(desktop)
        browser = p.chromium.launch(executable_path=executable)
        try:
            yield browser
        finally:
            browser.close()


def test_chromium_can_submit_with_m16_enabled(workflow_app, chromium):
    """Optional browser dependency; actual app API via TestClient, fake storage/provider."""
    app, provider = workflow_app
    with client(app) as c:
        page = chromium.new_page()
        try:
            # Execute the real HTML and JavaScript in Chromium. Bridge the
            # browser's fetch/SSE transport to TestClient, so no port, network
            # access, real database, or Ollama server is needed.
            def request(path, options):
                r = c.request(options.get('method', 'GET'), path,
                              headers=options.get('headers', {}), content=options.get('body'))
                return {'status': r.status_code, 'body': r.text}
            page.expose_function('testRequest', request)
            html = c.get('/v3').text
            html = re.sub(r'<script[^>]*src="[^"]+"[^>]*></script>', '', html)
            html = re.sub(r'<link[^>]*rel="stylesheet"[^>]*>', '', html)
            page.set_content(html)
            page.evaluate("""() => {
                window.fetch = async (path, options={}) => {
                    if (options.method === "POST" && path.endsWith("/messages")) await new Promise(resolve=>setTimeout(resolve,1500));
                    const r = await window.testRequest(path, options);
                    return new Response(r.body, {status:r.status});
                };
                window.EventSource = class extends EventTarget {
                    constructor(path) { super(); this.closed=false; this.read(path); }
                    close() { this.closed=true; }
                    async read(path) {
                        const r = await window.testRequest(path, {});
                        if(this.closed)return;
                        for(const chunk of r.body.split('\\n\\n')) {
                            const lines=chunk.split('\\n');
                            const type=lines.find(l=>l.startsWith('event: '));
                            const data=lines.find(l=>l.startsWith('data: '));
                            if(type && data && !this.closed)
                                this.dispatchEvent(new MessageEvent(type.slice(7),{data:data.slice(6)}));
                        }
                    }
                };
            }""")
            page.add_script_tag(content=(ROOT / 'static/v3/execution-graph.js').read_text('utf-8'))
            page.add_script_tag(content=(ROOT / 'static/v3/playground.js').read_text('utf-8'))
            page.locator('#v3-new-chat').click(timeout=6000)
            composer = page.locator('#v3-message')
            composer.fill(QUESTION, timeout=6000)
            page.locator('#v3-send').click(timeout=6000)
            timer=page.locator('.message-wait-timer')
            timer.wait_for(state='visible',timeout=1000)
            page.wait_for_function("document.querySelector('.message-wait-timer')?.textContent.includes('۰۱')",timeout=1400)
            page.wait_for_function("document.getElementById('v3-message-list').textContent.includes('۸۰۰٬۰۰۰٬۰۰۰ ریال')", timeout=10000)
            timer.wait_for(state='detached',timeout=6000)
            assert page.locator('#v3-version').inner_text() == 'V3 · M17'
            assert page.locator('#v3-workflow-first').text_content() == 'Available'
            assert len(provider.requests) == 1
        finally:
            page.close()


def test_omid_shell_in_browser(workflow_app, chromium):
    """Use the real guarded routes, CSP and static assets with an isolated synthetic session."""
    app, provider = workflow_app
    with client(app) as c:
        page = chromium.new_page(viewport={'width': 1366, 'height': 810})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))

        def bridge(route):
            req = route.request
            assert req.url.startswith('http://127.0.0.1/')
            response = c.request(req.method, req.url, content=req.post_data_buffer,
                                 headers={'Content-Type': req.headers.get('content-type', 'application/json')})
            route.fulfill(status=response.status_code, body=response.content, headers=dict(response.headers))

        page.route('**/*', bridge)
        page.set_default_timeout(6000)
        page.goto('http://127.0.0.1/v3')
        page.wait_for_selector('#v3-new-chat:enabled')
        assert not c.get('/api/v3/conversations').json()['items']
        assert page.locator('#v3-sidebar').is_visible()
        page.locator('#v3-theme').click()
        assert page.locator('html').get_attribute('data-theme') == 'dark'
        page.locator('#v3-theme').click()
        page.locator('#v3-collapse').click()
        assert not page.locator('#v3-sidebar').is_visible()
        page.locator('#v3-menu').click()
        page.locator('#v3-inspect').click()
        assert page.locator('#v3-graph-stage').is_visible()
        page.locator('#v3-inspector-close').click()
        page.locator('#v3-message').fill(QUESTION)
        page.locator('#v3-message').press('Enter')
        page.wait_for_selector('.response-table')
        page.wait_for_selector('#v3-new-chat:enabled')
        assert len(provider.requests) == 1
        assert len(c.get('/api/v3/conversations').json()['items']) == 1
        page.reload()
        page.wait_for_selector('.response-table')
        page.set_viewport_size({'width': 375, 'height': 740})
        page.locator('#v3-menu').click()
        page.locator('#v3-search').fill('no match')
        assert page.locator('#v3-chat-list button').count() == 0
        page.locator('#v3-search').fill('')
        page.locator('#v3-chat-list button').first.click()
        page.wait_for_selector('.response-table')
        assert not page.locator('#v3-sidebar').is_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert not errors
        page.close()
