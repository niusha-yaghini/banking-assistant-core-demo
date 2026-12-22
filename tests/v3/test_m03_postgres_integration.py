"""Opt-in real Postgres M03 runtime and restart recovery; mock inference only."""
import asyncio
import pytest
from app.v3.application.contracts import RunStatus
from app.v3.composition.agent_runtime import AgentRuntime
from app.v3.composition.postgres import PostgresRepository
from app.v3.storage.migrate import migrate
from app.v3.application.ports.storage import StorageUnavailable
from test_m02_postgres_integration import settings, principal, make_chat, run


def test_real_agent_persists_response_events_and_scope(settings):
    async def scenario():
        await migrate(settings);repo=PostgresRepository(settings)
        _,owner=await principal(repo);a,ctx=await make_chat(repo,owner);b,other=await make_chat(repo,owner)
        runtime=AgentRuntime(settings.model_copy(update={'agent_enabled':True,'intelligence_provider':'mock'}),repo)
        await runtime.start();assert runtime.ready
        try:
            admitted=await runtime.submit(ctx,'first','سلام نیوشا',0)
            await asyncio.wait_for(asyncio.gather(*list(runtime.tasks.values())),10)
            reopened=PostgresRepository(settings)
            final=await reopened.get_run(ctx,admitted.run_id)
            assert final.status==RunStatus.COMPLETED
            assert [m.role for m in await reopened.messages(ctx,100)]==['assistant','user']
            assert (await reopened.state(ctx)).active_run_ref is None
            assert await reopened.messages(other,100)==[]
            events=await reopened.events(ctx,run_id=admitted.run_id)
            assert [e.type for e in events]==['RUN_QUEUED','RUN_RUNNING','GRAPH_STARTED','INFERENCE_STARTED','INFERENCE_COMPLETED','TOOL_STARTED','TOOL_COMPLETED','OBSERVATION_CREATED','INFERENCE_STARTED','INFERENCE_COMPLETED','RESPONSE_VALIDATED','RUN_COMPLETED']
            assert [e.sequence for e in await reopened.events(ctx,run_id=admitted.run_id,after=events[-2].sequence)]==[events[-1].sequence]
            assert (await runtime.submit(ctx,'first','سلام نیوشا',0)).run_id==admitted.run_id
            assert len(await reopened.messages(ctx,100))==2
        finally:await runtime.close()
    run(scenario())


def test_real_restart_recovery_and_exclusive_startup(settings):
    async def scenario():
        await migrate(settings);repo=PostgresRepository(settings);_,owner=await principal(repo)
        _,ctx=await make_chat(repo,owner)
        admitted=await repo.accept_message(ctx,'orphan','درخواست آزمایشی',0)
        runtime=AgentRuntime(settings.model_copy(update={'agent_enabled':True,'intelligence_provider':'mock'}),repo)
        async with repo.agent_ownership():
            other=PostgresRepository(settings)
            with pytest.raises(StorageUnavailable):
                async with other.agent_ownership():pass
        await runtime.start();assert runtime.ready
        try:
            final=await repo.get_run(ctx,admitted.run_id)
            assert final.status==RunStatus.FAILED and final.termination_reason=='SERVER_RESTART'
            assert (await repo.state(ctx)).active_run_ref is None
            assert (await repo.events(ctx,run_id=admitted.run_id))[-1].payload=={'reason':'SERVER_RESTART'}
            assert len(await repo.messages(ctx,100))==1
        finally:await runtime.close()
    run(scenario())
