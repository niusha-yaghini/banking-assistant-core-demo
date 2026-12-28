"""Explicit opt-in: pytest -q -s tests/v3/live_read_coverage.py

Uses configured Ollama, the dedicated test database and synthetic bank doubles.
The normal regression suite does not require a model or a network connection.
"""
import os
from datetime import timedelta
from uuid import uuid4

import pytest
from dotenv import dotenv_values

from app.v3.application.preferences import AgentPreferences
from app.v3.composition.agent_runtime import AgentRuntime
from app.v3.composition.foundation import build_conversations
from app.v3.composition.postgres import PostgresRepository
from app.v3.infrastructure.llm.provider import OllamaProvider
from app.v3.infrastructure.omidbank.identity import owner
from app.v3.storage.migrate import migrate
from scripts.run import launch_settings
from test_m02_postgres_integration import make_chat, now, run, settings
from test_omidbank_dispatch import BankDouble, config


class MixedBank(BankDouble):
    async def snapshot(self, context, *, private=None):
        data, metadata = await super().snapshot(context, private=private)
        # The richest account is inactive. Neither input order nor limiting
        # before filtering can accidentally produce the right ranking.
        data['accounts']['items'][2]['status'] = 'INACTIVE'
        data['cards']['items'][0]['status'] = 'INACTIVE'
        return data, metadata


MAIN, SALARY, SAVINGS = 'حساب اصلی', 'حساب حقوق', 'حساب پس انداز'
COUNT = ('چند تا حساب فعال دارم؟', (), 'نتیجه عددی: ۲', None)
ASC = ('حساب‌های فعالم رو از کمترین موجودی به بیشترین نشون بده', (SALARY, MAIN), '', 'ASC')
DUAL = ('حساب‌هام رو به ترتیب موجودی از زیاد به کم نشون بده و جمع بدهی همه وام‌هام رو هم بگو.',
        (SAVINGS, MAIN, SALARY), '۵٬۷۰۰٬۰۰۰٬۰۰۰ ریال', 'DESC')
CASES = [
    ('default', [COUNT]),
    ('default', [ASC]),
    ('default', [DUAL]),
    ('default', [('حساب‌هام رو نشون بده', (MAIN, SALARY, SAVINGS), 'غیرفعال', None)]),
    ('default', [('فقط حساب فعال با بالاترین موجودی رو نشونم بده', (MAIN,), '', 'DESC')]),
    ('default', [('کم‌موجودی‌ترین حساب فعالم کدومه؟', (SALARY,), '', 'ASC')]),
    ('default', [('تعداد حساب‌های غیرفعالم رو میخوام', (), 'نتیجه عددی: ۱', None)]),
    ('default', [('در مجموع چند حساب دارم؟', (), 'نتیجه عددی: ۳', None)]),
    ('default', [('جمع موجودی حساب‌های فعال من به تومان چقدره؟', (), '۳۷٬۰۰۰٬۰۰۰ تومان', None)]),
    ('default', [('حساب‌هایم را به ترتیب صعودی موجودی مرتب کن.', (SALARY, MAIN, SAVINGS), '', 'ASC'),
                 ('حالا فقط اونایی که فعالن رو به ترتیب برعکس بیار.', (MAIN, SALARY), '', 'DESC')]),
    ('default', [('فهرست حساب‌های فعال رو به ترتیب نزولی موجودی بده و مجموع مانده بدهی وام‌ها رو هم حساب کن.',
                  (MAIN, SALARY), '۵٬۷۰۰٬۰۰۰٬۰۰۰ ریال', 'DESC')]),
    ('default', [('دو تا حساب با بیشترین موجودی رو به ترتیب از بیشتر به کمتر نشون بده.',
                  (SAVINGS, MAIN), '', 'DESC')]),
    ('on_demand_retrieval', [COUNT, ASC]),
    ('pre_retrieval', [DUAL]),
    ('full_catalog', [ASC, COUNT]),
]


def runtime_config(db):
    model, _ = launch_settings(dotenv_values('.env', interpolate=False), os.environ)
    assert model.intelligence_provider == 'ollama'
    synthetic, identity = config(db)
    keys = ('model', 'ollama_url', 'intelligence_provider', 'num_ctx', 'max_output_tokens',
            'llm_thinking', 'llm_streaming', 'context_profile', 'inference_timeout_seconds',
            'max_iterations', 'max_tool_calls', 'run_timeout_seconds')
    return synthetic.model_copy(update={**{k: getattr(model, k) for k in keys},
                                         'capture': False, 'narration_enabled': False}), identity


async def audit(db, bank, mode, turns):
    cfg, identity = runtime_config(db)
    await migrate(cfg)
    repo = PostgresRepository(cfg)
    agent = AgentRuntime(cfg, repo, OllamaProvider(cfg))
    await agent.start()
    try:
        assert agent.ready
        token = await repo.issue_bank_identity(owner(identity), now() + timedelta(days=1))
        session = await build_conversations(cfg, repo).identify(token)
        prefs = await repo.load_preferences(session)
        await repo.save_preferences(session, prefs.revision, AgentPreferences(retrieval_mode=mode))
        _, ctx = await make_chat(repo, session)
        for question, expected, metric, direction in turns:
            state = await repo.state(ctx)
            submitted = await agent.submit(ctx, uuid4().hex, question, state.version)
            await agent.tasks[submitted.run_id]
            final = await repo.get_run(ctx, submitted.run_id)
            events = await repo.events(ctx, run_id=submitted.run_id)
            calls = [e.payload['tool_call'] for e in events if e.type == 'TOOL_COMPLETED']
            starts = [e.payload for e in events if e.type == 'INFERENCE_STARTED']
            print(cfg.model, mode, final.status.value, len(starts), [c['tool_name'] for c in calls])
            assert not bank.sent and not bank.issued
            assert final.status.value == 'COMPLETED' and final.termination_reason == 'WORKFLOW_FINAL_RESPONSE'
            assert sum(s.get('selection_protocol') == 'READ_COVERAGE' for s in starts) == 1
            answer = (await repo.messages(ctx, 1))[0]
            assert answer.role == 'assistant' and metric in answer.content
            shown = [name for name in (MAIN, SALARY, SAVINGS) if name in answer.content]
            assert tuple(sorted(shown, key=answer.content.index)) == expected
            if direction:
                args = [c['resolved_arguments'] for c in calls]
                assert any(a.get('entity') == 'accounts' and a.get('sort') and
                           a['sort'][0]['direction'] == direction and
                           a['sort'][0]['field'] in ('balance_rial', 'balance_toman') for a in args)
            if len(expected) > 1:
                state = await repo.state(ctx)
                table = next(p for p in state.memory.presentations
                             if p.source_run_id == submitted.run_id and p.entity == 'accounts')
                assert tuple(r.alias for r in table.rows) == expected
    finally:
        await agent.close()


@pytest.mark.parametrize('mode,turns', CASES)
def test_real_read_coverage(settings, monkeypatch, mode, turns):
    bank = MixedBank()
    bank.install(monkeypatch)
    run(audit(settings.database_url, bank, mode, turns))
