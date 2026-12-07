"""Browser regression for the balance projection and committed-history fallback."""
from pathlib import Path
from threading import Lock

import pytest
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient

from app.v2.banking_fixtures import make_bank_seed
from app.v2.banking_simulator import BankingSimulator
from app.v2.banking_store import BankingDataStore
from app.v2.intelligence import LLMResponse, LLMToolCall
from app.v2.ollama_provider import OllamaConfig
from app.v2.playground import Playground, install_routes
from app.v2.runtime import build_runtime


@pytest.mark.parametrize('omit_projection', [False, True])
def test_balance_disclosure_in_browser(omit_projection):
    pw = pytest.importorskip('playwright.sync_api')
    import shutil
    chromium = shutil.which('chromium')
    if not chromium:
        pytest.skip('System Chromium not installed')

    class Provider:
        config = OllamaConfig(model='test:1b')
        calls = 0

        def generate(self, request):
            args = [dict(query_type='TOTAL', source_type='account'),
                    dict(query_type='LIST', source_type='account'),
                    dict(query_type='TOTAL', source_type='card'),
                    dict(query_type='SINGLE', source_type='account', source_reference='حساب اصلی')][self.calls]
            self.calls += 1
            return LLMResponse(request_id=request.request_id, tool_calls=[LLMToolCall(
                call_id='call', name='balance', arguments=args)])

    class TestPlayground(Playground):
        def snapshot(self, session):
            snapshot = super().snapshot(session)
            if omit_projection:
                for record in snapshot['chat']:
                    record.pop('balance_inquiries', None)
            return snapshot

    # The real Runtime, stores, Playground HTTP routes and browser assets are used.
    # The model and language evidence initialization are bypassed. Browser fetch
    # is bridged to TestClient so the real HTTP handlers run without network access.
    active = object.__new__(TestPlayground)
    active.provider = Provider()
    active.banking = BankingDataStore(make_bank_seed())
    active.bank = BankingSimulator(active.banking)
    active.runtime = build_runtime(active.provider, active.bank, model='test')
    active.lock = Lock()
    active.readiness_lock = Lock()
    active.sessions = {}
    active.readiness = {'status': 'advertised_ready'}
    app = FastAPI()
    static = Path(__file__).resolve().parents[1] / 'static'
    install_routes(app, lambda: active, static, local_development=True,
                   sensitive=lambda _: False, configuration_error=lambda: None)
    app.mount('/static', StaticFiles(directory=static), name='static')
    with TestClient(app, base_url='http://127.0.0.1', client=('127.0.0.1', 50000)) as client:
        with pw.sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=chromium, args=['--no-sandbox'])
            page = browser.new_page()

            def dispatch(path, method, body):
                response = client.request(method, path, content=body,
                                          headers={'content-type': 'application/json'})
                return {'status': response.status_code, 'body': response.json()}

            page.expose_function('dispatchTestRequest', dispatch)
            page.goto('about:blank')
            def load_page():
                html = (static / 'v2.html').read_text(encoding='utf-8-sig')
                import re
                html = re.sub(r'<script[^>]*src="/static/[^>]*></script>', '', html)
                html = re.sub(r'<link[^>]*href="/static/[^>]*>', '', html)
                page.set_content(html)
                page.add_style_tag(path=str(static / 'v2.css'))
                page.evaluate("""() => {
                    window.fetch = async (path, opts = {}) => {
                        const result = await window.dispatchTestRequest(path, opts.method || 'GET', opts.body || null);
                        return {ok: result.status < 400, json: async () => result.body};
                    };
                }""")
                page.add_script_tag(path=str(static / 'v2-inspector.js'))
                page.add_script_tag(path=str(static / 'v2.js'))
            load_page()
            send = page.locator('#v2-send')
            pw.expect(send).to_be_enabled(timeout=10000)
            details = page.locator('#v2-log .balance-disclosure')
            for i, message in enumerate(['موجودی کل حسابام رو بگو', 'موجودی حسابام رو بگو',
                                         'موجودی کارتام رو بگو', 'موجودی حساب اصلیم رو بگو']):
                page.locator('#v2-message').fill(message)
                send.click()
                pw.expect(page.locator('#v2-log article[data-role=assistant]')).to_have_count(i + 1)
                pw.expect(details).to_have_count(min(i + 1, 3))
                pw.expect(send).to_be_enabled(timeout=10000)
                if i < 3:
                    item = details.nth(i)
                    pw.expect(item.locator('.balance-row')).to_have_count(3)
                    assert not item.evaluate('(el) => el.open')
                    item.locator('summary').click()
                    assert item.evaluate('(el) => el.open')
                    pw.expect(item.locator('.balance-row').first).to_be_visible()
                    assert active.provider.calls == i + 1
            assert details.first.evaluate('(el) => el.open')
            # The real Inspector uses the backend's diagnostic parameter partition.
            pw.expect(page.get_by_text('User parameters', exact=True).first).to_be_attached(timeout=10000)
            pw.expect(page.get_by_text('Derived parameters', exact=True).first).to_be_attached(timeout=10000)
            page.goto("about:blank")
            load_page()
            pw.expect(details).to_have_count(3)
            assert active.provider.calls == 4
            browser.close()
