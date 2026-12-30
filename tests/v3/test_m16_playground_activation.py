"""Regression for the M16 health/Playground activation boundary."""
import re
import shutil
from pathlib import Path
from typing import get_args

import pytest

from app.v3.api.contracts import AgentHealth
from app.v3.application.banking.fixtures import MockBankingReader
from app.v3.composition import agent_runtime
from app.v3.infrastructure.llm.provider import Reply
from test_m02_conversations import ENV, app_for, client, establish, create
from test_m03_agent import agent_repo
from test_omidbank_login import demo_app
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
            'presentation': 'table', 'completion': 'final'}),), input_tokens=12000, output_tokens=288)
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
        events = c.get(run_path + '/events').text
        assert 'RUN_COMPLETED' in events
        assert '"context_limit_tokens": 16384' in events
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
            page.add_script_tag(content=(ROOT / 'static/v3/omid/dashboard.js').read_text('utf-8'))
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


@pytest.fixture
def omid_page(chromium, request):
    """Use the real guarded routes, CSP and static assets with an isolated synthetic session."""
    profiles = getattr(request, 'param', False)
    app, provider = request.getfixturevalue('demo_app' if profiles else 'workflow_app')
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
        page.wait_for_selector('#v3-profiles[open]' if profiles else '#v3-new-chat:enabled')
        try:
            yield page, c, provider
        finally:
            page.close()
            assert not errors


def test_omid_shell_in_browser(omid_page):
    page, c, provider = omid_page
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


def test_playground_run_summary_and_replay(omid_page):
    page, _, provider = omid_page
    page.locator('#v3-message').fill(QUESTION)
    page.locator('#v3-message').press('Enter')
    page.wait_for_selector('.response-table')
    for replay in (False, True):
        if replay:
            page.reload()
        page.locator('#v3-inspect').click()
        panel = page.locator('#v3-inspector')
        assert panel.bounding_box()['width'] < 300
        assert panel.evaluate('node => node.scrollWidth <= node.clientWidth')
        page.locator('#v3-token-total').filter(has_text='۱۲٬۲۸۸').wait_for()
        assert page.locator('#v3-call-count').inner_text() == '۱'
        assert page.locator('#v3-token-percent').inner_text() == '۷۵٪'
        assert page.locator('#v3-token-window').inner_text() == '۱۲٬۲۸۸ / ۱۶٬۳۸۴'
        assert page.locator('#v3-message-time').get_attribute('datetime')
        page.locator('#v3-response-time').filter(has_text='ثانیه').wait_for()
    page.locator('.inspect-run-button').click()
    page.locator('#v3-token-total').filter(has_text='۱۲٬۲۸۸').wait_for()
    assert page.locator('#v3-summary-label').inner_text() == 'پیام انتخابی'
    page.locator('#v3-new-chat').click()
    for field in ('call-count', 'message-time', 'token-total', 'response-time'):
        assert page.locator('#v3-' + field).inner_text() == '—'
    assert len(provider.requests) == 1


def test_graph_canvas_stays_dark_and_interactive_in_both_themes(omid_page):
    page, _, provider = omid_page
    panel = page.locator('#v3-inspector')
    canvas = page.locator('#v3-graph-svg')
    page.locator('#v3-inspect').click()
    assert page.locator('#v3-graph-empty').is_visible()
    page.locator('#v3-message').fill(QUESTION)
    page.locator('#v3-message').press('Enter')
    page.wait_for_selector('.response-table')
    page.wait_for_selector('#v3-new-chat:enabled')
    node = canvas.locator('.graph-node').first
    node.wait_for()
    for _ in range(2):
        assert canvas.evaluate('el => getComputedStyle(el).backgroundColor') == 'rgb(10, 19, 36)'
        assert panel.evaluate('el => el.scrollWidth <= el.clientWidth')
        page.locator('#v3-theme').click()
    fitted = canvas.get_attribute('viewBox')
    page.locator('#v3-graph-plus').click()
    assert canvas.get_attribute('viewBox') != fitted
    page.locator('#v3-graph-fit').click()
    assert canvas.get_attribute('viewBox') == fitted
    page.locator('#v3-graph-expand').click()
    page.wait_for_selector('#v3-graph-dialog[open] .execution-graph')
    node.press('Enter')
    page.wait_for_selector('#v3-graph-selection-data')
    assert canvas.evaluate('el => getComputedStyle(el).backgroundColor') == 'rgb(10, 19, 36)'
    page.locator('#v3-graph-close').click()
    page.wait_for_selector('#v3-graph-panel .execution-graph')
    page.set_viewport_size({'width': 375, 'height': 740})
    page.locator('#v3-inspect').click()
    assert panel.bounding_box()['width'] < 340
    assert panel.evaluate('el => el.scrollWidth <= el.clientWidth')
    assert node.evaluate('el => el.classList.contains("is-selected")')
    assert len(provider.requests) == 1


def test_playground_peak_is_per_call_and_missing_usage_stays_unknown(omid_page):
    page, _, _ = omid_page
    page.locator('#v3-inspect').click()
    page.evaluate("""() => {
        runSummary.reset({run_id:'sample', created_at:'2026-03-04T10:02:03Z', response_duration_ms:1250});
        runSummary.start('sample');
        const emit = (type, payload) => runSummary.event({run_id:'sample', type, payload});
        emit('INFERENCE_STARTED', {context_limit_tokens:4096, context_bytes:99999});
        emit('INFERENCE_COMPLETED', {input_tokens:3000, output_tokens:72});
        emit('INFERENCE_STARTED', {context_limit_tokens:4096});
        emit('INFERENCE_COMPLETED', {input_tokens:2000, output_tokens:48});
        emit('NARRATION_COMPLETED', {status:'SKIPPED'});
        emit('NARRATION_COMPLETED', {status:'ACCEPTED', input_tokens:100, output_tokens:10});
        emit('RUN_COMPLETED', {});
    }""")
    assert page.locator('#v3-call-count').inner_text() == '۳'
    assert page.locator('#v3-token-total').inner_text() == '۵٬۲۳۰'
    assert page.locator('#v3-token-percent').inner_text() == '۷۵٪'
    assert page.locator('#v3-message-time').inner_text() == '۱۳:۳۲:۰۳'
    assert page.locator('#v3-response-time').inner_text() == '۱٫۲۵ ثانیه'
    page.evaluate("""() => {
        runSummary.start('other');
        runSummary.event({run_id:'sample',type:'INFERENCE_STARTED'});
        runSummary.event({run_id:'other',type:'INFERENCE_STARTED',payload:{context_bytes:1234}});
        runSummary.event({run_id:'other',type:'INFERENCE_COMPLETED',payload:{input_tokens:23}});
        runSummary.event({run_id:'other',type:'RUN_COMPLETED'});
    }""")
    assert page.locator('#v3-call-count').inner_text() == '۱'
    assert page.locator('#v3-token-total').inner_text() == '—'
    assert not page.locator('#v3-context-meter').is_visible()
    page.evaluate("""() => {
        runSummary.start('fast');
        runSummary.event({run_id:'fast',type:'RUN_COMPLETED'});
    }""")
    assert page.locator('#v3-call-count').inner_text() == '۰'
    assert page.locator('#v3-token-total').inner_text() == '۰'


@pytest.mark.parametrize("selected", [False,True])
def test_transfer_shortcut_opens_scoped_questions_without_a_message(omid_page,selected):
    page, _, provider = omid_page
    drafts=[]
    def prepare(route):
        if route.request.method=='GET':
            return route.fulfill(json={'items':drafts})
        body=route.request.post_data_json
        drafts.append(dict(operation_id='test',expected_version=1,revision=0,
                           plan=body['plan'],synthetic=True,status='WAITING_INPUT',
                           generation_valid=True,next_step=dict(slot='amount',input_kind='amount',
                                                               prompt='مبلغ انتقال',options=[])))
        return route.fulfill(json=drafts[-1])
    page.route('**/financial-operations',prepare)
    page.evaluate('()=>{financialReady=true;setControls()}')
    if selected:
        page.locator('#v3-load-accounts').click()
        page.locator('#v3-transfer').click()
    else:
        page.locator('#v3-quick-transfer').click()
    page.wait_for_selector('.financial-amount')
    assert len(drafts)==1 and not provider.requests
    assert drafts[0]['plan']['kind']=='TRANSFER'
    assert bool(drafts[0]['plan'].get('source_account_id'))==selected
    assert not page.locator('.financial-receipt').count()


def test_dashboard_is_scoped_and_read_only(omid_page):
    page, c, provider = omid_page
    assert not c.get('/api/v3/conversations').json()['items']
    page.locator('#v3-load-accounts').click()
    page.wait_for_selector('#v3-privacy')
    assert len(c.get('/api/v3/conversations').json()['items']) == 1
    assert '۲۵۰٬۰۰۰٬۰۰۰ ریال' in page.locator('#v3-balance-value').inner_text()
    assert not page.locator('#v3-transfer').is_visible()
    assert not page.locator('#v3-quick-transfer').is_visible()
    assert 'نمونه' in page.locator('#v3-coverage').inner_text()
    assert page.locator('.quick-grid button:visible').evaluate_all(
        'buttons => buttons.map(el => getComputedStyle(el).animationDelay)'
    ) == ['0.35s', '0.41s', '0.47s', '0.53s', '0.59s', '0.65s']
    page.locator('#v3-privacy').click()
    page.locator('#v3-next-card').click()
    page.wait_for_function("""() => [...document.querySelectorAll('.hero-surfaces span')]
        .map(el => getComputedStyle(el).opacity).join() === '0,1,0'""")
    assert 'حقوق' in page.locator('#v3-balance-label').inner_text()
    assert 'ریال' not in page.locator('#v3-empty').inner_text()
    page.locator('#v3-statement').click()
    assert 'ریال' not in page.locator('#v3-overview-content').inner_text()
    page.keyboard.press('Escape')
    page.locator('#v3-privacy').click()
    assert '۱۲۰٬۰۰۰٬۰۰۰ ریال' in page.locator('#v3-balance-value').inner_text()
    page.locator('#v3-cards').click()
    assert page.locator('.card-row').count() == 3
    assert 'SYN-' not in page.locator('#v3-overview-content').inner_text()
    page.locator('#v3-overview-close').click()
    page.reload()
    page.wait_for_selector('#v3-privacy')
    assert not provider.requests
    page.set_viewport_size({'width': 360, 'height': 760})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.get_by_role('button', name='موجودی حساب', exact=True).click()
    page.wait_for_selector('.response-table')
    assert len(c.get('/api/v3/conversations').json()['items']) == 1
    assert len(provider.requests) == 1
    assert not page.locator('#v3-privacy').is_visible()
    assert not page.locator('#v3-balance-value').text_content()


def test_dashboard_drops_stale_render_and_handles_unavailable_bank(omid_page):
    page, c, provider = omid_page
    page.locator('#v3-load-accounts').click()
    page.wait_for_selector('#v3-privacy')
    page.route('**/mock-banking', lambda route: route.fulfill(status=503, json={}))
    page.locator('#v3-refresh-balance').click()
    page.wait_for_selector('#v3-load-accounts')
    assert 'دسترس نیست' in page.locator('#v3-balance-label').inner_text()
    assert not page.locator('#v3-balance-value').text_content()
    assert not page.locator('#v3-transactions').text_content()
    assert page.locator('#v3-message').is_enabled()
    assert not provider.requests


@pytest.mark.parametrize('omid_page', [True], indirect=True)
def test_login_pointer_light_cards_and_reduced_motion(omid_page):
    page, _, logins = omid_page
    screen = page.locator('.welcome-screen')
    card = page.locator('.card-stack > [data-design="blue"]')
    assert page.locator('.login-particles span').count() == 26
    page.mouse.move(120, 180)
    page.wait_for_function("""() => {
        const el = document.querySelector('.welcome-screen');
        return el.dataset.pointer === 'on' && el.style.getPropertyValue('--px') === '120px'
            && getComputedStyle(el.querySelector('.login-background'), '::after').opacity === '1';
    }""")
    card.evaluate('el => Promise.all(el.getAnimations().map(a => a.finished))')
    initial = card.evaluate('el => getComputedStyle(el).transform')
    box = card.bounding_box()
    page.mouse.move(box['x'] + box['width']/2, box['y'] + box['height']/2, steps=6)
    page.wait_for_selector('.login-tint.active[data-design="blue"]')
    page.wait_for_function("""before =>
        getComputedStyle(document.querySelector('.card-stack > [data-design="blue"]')).transform !== before
    """, arg=initial)
    page.mouse.move(1200, 745)
    page.wait_for_selector('.login-tint.active', state='detached')
    page.locator('#v3-profile-mobile').focus()
    page.wait_for_function("""() =>
        new DOMMatrix(getComputedStyle(document.querySelector('.card-back')).transform).m11 > .99
    """)
    page.emulate_media(reduced_motion='reduce')
    page.mouse.move(210, 400)
    page.wait_for_selector('.welcome-screen[data-pointer]', state='detached')
    assert not page.locator('.login-particles').is_visible()
    assert card.evaluate('el => getComputedStyle(el).animationName') == 'none'
    assert screen.evaluate('el => el.scrollWidth <= el.clientWidth')
    assert not logins


@pytest.mark.parametrize('omid_page', [True], indirect=True)
def test_profile_choice_uses_demo_session_only(omid_page):
    page, c, logins = omid_page
    assert not logins and not page.locator('#v3-profiles input').count()
    assert page.locator('#v3-profile-users').input_value() == 'first'
    assert page.locator('#v3-profile-mobile').inner_text().endswith('12')
    assert not page.locator('.workspace').is_visible()
    page.keyboard.press('Escape')
    assert page.locator('#v3-profiles').is_visible()
    assert c.get('/api/v3/conversations').status_code == 401
    page.locator('#v3-continue').click()
    page.wait_for_selector('.welcome-screen.leaving', state='attached')
    page.wait_for_selector('#v3-profile:enabled')
    assert 'کاربر اول' in page.locator('#v3-welcome').text_content()
    page.reload()
    page.wait_for_selector('#v3-profile:enabled')
    assert not page.locator('#v3-profiles').is_visible()
    assert logins == ['first']
    page.locator('#v3-inspect').click()
    page.locator('#v3-refresh').locator('..').locator('summary').click()
    page.locator('#v3-refresh').click()
    page.wait_for_selector('#v3-refresh:enabled')
    assert not page.locator('#v3-profiles').is_visible()
    page.locator('#v3-profile').click()
    page.locator('#v3-profile-users').select_option('second')
    assert page.locator('#v3-profile-national').inner_text().endswith('21')
    assert page.locator('#v3-profile-username').inner_text() == 'second'
    with page.expect_request('**/demo-users/switch') as switched:
        page.locator('#v3-continue').click()
    page.locator('#v3-welcome').filter(has_text='کاربر دوم').wait_for()
    assert not page.locator('#v3-welcome em').count()
    assert switched.value.post_data_json == {'username':'second'}
    page.goto('http://127.0.0.1/')
    page.wait_for_selector('#v3-profile:enabled')
    assert not page.locator('#v3-profiles').is_visible()
    assert logins == ['first', 'second']
    assert not c.get('/api/v3/conversations').json()['items']
    page.on('dialog', lambda dialog: dialog.accept())
    page.locator('#v3-logout').click()
    page.wait_for_selector('#v3-profiles[open]')
    assert c.get('/api/v3/conversations').status_code == 401
    page.set_viewport_size({'width': 375, 'height': 740})
    assert page.locator('#v3-profiles').evaluate('el => el.scrollWidth <= el.clientWidth')
    assert page.locator('#v3-continue').bounding_box()['y'] < 700
