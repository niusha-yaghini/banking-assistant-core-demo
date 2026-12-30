"""Opt-in real M04 PostgreSQL migration, bank seed, DAG and isolation proof."""
import asyncio
import pytest
from app.v3.application.agent.graph import project_graph
from app.v3.application.banking.fixtures import PERMISSION
from app.v3.composition.postgres import SCHEMA_VERSION
from app.v3.persistence.banking import PostgresBankingReader
from app.v3.application.contracts import RunStatus
from app.v3.composition.agent_runtime import AgentRuntime
from app.v3.domain.security.context import AccessDenied
from app.v3.composition.postgres import PostgresRepository
from app.v3.application.ports.storage import NotFound
from app.v3.storage.migrate import migrate
from test_m02_postgres_integration import settings, principal, make_chat, run


def test_real_m04_migration_snapshot_graph_restart_and_scope(settings):
    async def scenario():
        enabled=settings.model_copy(update={'agent_enabled':True,'num_ctx':32768,'mock_banking_enabled':True,'intelligence_provider':'mock'})
        await migrate(enabled);await migrate(enabled)
        repo=PostgresRepository(enabled);_,owner=await principal(repo);_,foreign=await principal(repo)
        owner=owner.model_copy(update={'permissions':owner.permissions|PERMISSION})
        foreign=foreign.model_copy(update={'permissions':foreign.permissions|PERMISSION})
        a,ctx=await make_chat(repo,owner);b,other=await make_chat(repo,owner);_,outsider=await make_chat(repo,foreign)
        runtime=AgentRuntime(enabled,repo);await runtime.start();assert runtime.ready
        try:
            first,second=await asyncio.gather(runtime.bank.snapshot(ctx),runtime.bank.snapshot(other))
            assert first==second and first['accounts']['count']==3
            foreign_data=await runtime.bank.snapshot(outsider)
            assert first['accounts']['items'][0]['account_id']!=foreign_data['accounts']['items'][0]['account_id']
            with pytest.raises(AccessDenied):await runtime.bank.read(outsider,'installments',loan_id=first['loans']['items'][0]['loan_id'])
            admitted=await runtime.submit(ctx,'m04-first','آزمایش ابزارهای خواندنی',0)
            await asyncio.wait_for(asyncio.gather(*list(runtime.tasks.values())),30)
            assert (await repo.get_run(ctx,admitted.run_id)).status==RunStatus.COMPLETED
        finally:await runtime.close()
        # Reopen the real connection factory and bank adapter, not in-memory state.
        reopened=PostgresRepository(enabled);bank=PostgresBankingReader(reopened)
        assert await bank.snapshot(ctx)==first
        graph=project_graph(await reopened.events(ctx,run_id=admitted.run_id))
        assert graph['available'] and graph['nodes'][-1]['status']=='SUCCESS'
        assert len([n for n in graph['nodes'] if n['node_type']=='OBSERVATION'])==3
        assert await reopened.messages(other,100)==[]
        with pytest.raises(NotFound):await reopened.events(other,run_id=admitted.run_id)
        async with reopened.connection() as conn:
            versions=await (await conn.execute('SELECT version FROM niusha_v3.schema_migrations ORDER BY version')).fetchall()
            assert [v['version'] for v in versions]==list(range(1,SCHEMA_VERSION+1))
            rows=await (await conn.execute('SELECT count(*) AS n FROM niusha_v3.mock_bank_snapshots WHERE customer_id=%s',(ctx.customer_id,))).fetchone()
            assert rows['n']==1
    run(scenario())


def test_real_m04_opt_in_llm_capture_persists_and_is_scoped(settings):
    async def scenario():
        enabled=settings.model_copy(update={'agent_enabled':True,'num_ctx':32768,'mock_banking_enabled':True,'intelligence_provider':'mock','capture':True})
        await migrate(enabled);repo=PostgresRepository(enabled);_,owner=await principal(repo)
        owner=owner.model_copy(update={'permissions':owner.permissions|PERMISSION})
        _,ctx=await make_chat(repo,owner);_,other=await make_chat(repo,owner)
        runtime=AgentRuntime(enabled,repo);await runtime.start();assert runtime.ready
        try:
            admitted=await runtime.submit(ctx,'capture','آزمایش ثبت پایدار مدل',0)
            await asyncio.wait_for(asyncio.gather(*list(runtime.tasks.values())),30)
        finally:await runtime.close()
        reopened=PostgresRepository(enabled)
        assert (await reopened.get_run(ctx,admitted.run_id)).status==RunStatus.COMPLETED
        events=await reopened.events(ctx,run_id=admitted.run_id)
        captures=[e for e in events if e.type in ('LLM_INPUT_CAPTURED','LLM_OUTPUT_CAPTURED')]
        assert len(captures)==6
        assert all('capture' in e.payload and 'node_id' not in e.payload for e in captures)
        assert project_graph(events)['nodes'][-1]['status']=='SUCCESS'
        assert await reopened.events(other,run_id=None) and not any(e.type.startswith('LLM_') for e in await reopened.events(other))
        with pytest.raises(NotFound):await reopened.events(other,run_id=admitted.run_id)
    run(scenario())
