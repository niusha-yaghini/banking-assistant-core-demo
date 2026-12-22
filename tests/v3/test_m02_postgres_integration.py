"""Opt-in REAL PostgreSQL integration tests (never silently substitute a fake).

Set NIUSHA_V3_TEST_DATABASE_URL to a dedicated database named niusha_v3_test.
Optional NIUSHA_V3_TEST_REDIS_URL enables the Redis-specific test.
Only randomly named synthetic identities/records are inserted; no drop/flush.
"""
import asyncio
import os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, unquote
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from app import main
from app.v3.infrastructure.settings import V3Settings
from app.v3.application.contracts import ConversationState, ExecutionEvent, RunStatus, ConversationScope
from app.v3.domain.security.context import Session, AccessDenied
from app.v3.composition.postgres import PostgresRepository
from app.v3.storage.migrate import migrate
from app.v3.application.ports.storage import NotFound, StorageUnavailable, VersionConflict, Cursor
from app.v3.persistence.redis_cache import RedisCache
from app.v3.application.conversations.service import COOKIE


def run(coro):
    if os.name == 'nt':
        return asyncio.run(coro, loop_factory=asyncio.SelectorEventLoop)
    return asyncio.run(coro)


def now():
    return datetime.now(timezone.utc)


@pytest.fixture
def settings():
    dsn=os.environ.get('NIUSHA_V3_TEST_DATABASE_URL')
    if not dsn:
        pytest.skip('Real PostgreSQL integration requires NIUSHA_V3_TEST_DATABASE_URL')
    if unquote(urlsplit(dsn).path) != '/niusha_v3_test':
        pytest.fail('Use the dedicated niusha_v3_test database; never point tests at an application database')
    try:
        import psycopg  # noqa: F401
    except ImportError:
        pytest.fail('Install requirements-v3.txt before real integration tests')
    return V3Settings(enabled=True, storage_enabled=True, database_url=dsn)


async def principal(repo):
    token,row=await repo.issue_identity(now()+timedelta(days=1))
    session=Session(session_id='test-'+uuid4().hex,customer_id=row['customer_id'],environment='MOCK',
        authenticated=True,permissions=frozenset({'conversation.read','conversation.write'}),expires_at=row['expires_at'])
    return token,session


async def make_chat(repo,session):
    conv=await repo.create(session)
    return conv,session.bind_conversation(conv.scope)


def test_real_migration_identity_and_restart_persistence(settings):
    async def scenario():
        await migrate(settings);await migrate(settings)
        repo=PostgresRepository(settings)
        await repo.health()
        token,owner=await principal(repo);_,other=await principal(repo)
        a,ctx=await make_chat(repo,owner);b,ctx_b=await make_chat(repo,owner)
        assert (await repo.state(ctx)).version==0
        renamed=await repo.rename(ctx,'تست پایدار',0)
        assert renamed.state_version==1
        reopened=PostgresRepository(settings) # new connection factory; no in-memory fallback
        assert (await reopened.resolve_identity(token))['customer_id']==owner.customer_id
        assert (await reopened.get(owner,a.conversation_id)).title=='تست پایدار'
        assert [x.conversation_id for x in await reopened.list(owner,100)]==[a.conversation_id,b.conversation_id]
        assert await reopened.list(other,100)==[]
        with pytest.raises(NotFound):await reopened.get(other,a.conversation_id)
        with pytest.raises(NotFound):await reopened.state(other.bind_conversation(ConversationScope(customer_id=other.customer_id,conversation_id=a.conversation_id)))
        assert (await reopened.state(ctx_b)).version==0
        assert [e.type for e in await reopened.events(ctx)]==['CONVERSATION_CREATED','CONVERSATION_RENAMED']
        assert await reopened.resolve_identity('forged') is None
        expired_token,_=await reopened.issue_identity(now()-timedelta(seconds=1))
        assert await reopened.resolve_identity(expired_token) is None
    run(scenario())


def test_real_atomic_message_run_transition_and_idempotency(settings):
    async def scenario():
        await migrate(settings);repo=PostgresRepository(settings);_,owner=await principal(repo)
        a,ctx=await make_chat(repo,owner);b,ctx_b=await make_chat(repo,owner)
        request='  سلام، یک پیام آزمایشی  '
        admitted=await repo.accept_message(ctx,'client-1',request,0)
        assert admitted.status==RunStatus.QUEUED and admitted.original_request==request
        same=await repo.accept_message(ctx,'client-1',request,0)
        assert same.run_id==admitted.run_id
        with pytest.raises(VersionConflict):await repo.accept_message(ctx,'client-1','متن دیگر',1)
        with pytest.raises(VersionConflict):await repo.accept_message(ctx,'client-2','متن دیگر',1)
        with pytest.raises(NotFound):await repo.get_run(ctx_b,admitted.run_id)
        assert await repo.messages(ctx_b,100)==[]
        running=await repo.transition_run(ctx,admitted.run_id,expected_run_version=0,expected_state_version=1,status=RunStatus.RUNNING)
        assert running.version==1
        completed=await repo.transition_run(ctx,admitted.run_id,expected_run_version=1,expected_state_version=2,
            status=RunStatus.COMPLETED,assistant_content='پاسخ آزمایشی',termination_reason='FINAL_RESPONSE_ACCEPTED')
        assert completed.version==2
        with pytest.raises(VersionConflict):await repo.transition_run(ctx,admitted.run_id,expected_run_version=2,expected_state_version=3,status=RunStatus.COMPLETED,assistant_content='تکرار')
        reopened=PostgresRepository(settings);conv=await reopened.get(owner,a.conversation_id);state=await reopened.state(ctx)
        assert conv.message_count==2 and conv.state_version==state.version==3
        assert state.active_run_ref is None and state.last_event_sequence==4
        rows=await reopened.messages(ctx,100)
        assert [(r.role,r.content) for r in rows]==[('assistant','پاسخ آزمایشی'),('user',request)]
        older=await reopened.messages(ctx,1,Cursor(rows[0].created_at,rows[0].message_id))
        assert older[0].message_id==admitted.message_id
        assert (await reopened.get_run(ctx,admitted.run_id)).status==RunStatus.COMPLETED
        events=await reopened.events(ctx)
        assert [x.sequence for x in events]==[1,2,3,4]
        assert [x.type for x in events]==['CONVERSATION_CREATED','RUN_QUEUED','RUN_RUNNING','RUN_COMPLETED']
        async with reopened.connection() as conn:
            count=await (await conn.execute('''SELECT count(*) AS n FROM niusha_v3.outbox_events o JOIN niusha_v3.events e USING(event_id)
                WHERE e.customer_id=%s AND e.conversation_id=%s''',(ctx.customer_id,ctx.conversation_id))).fetchone()
        assert count['n']==4
    run(scenario())


def test_real_version_conflict_and_transaction_rollback(settings):
    async def scenario():
        await migrate(settings);repo=PostgresRepository(settings);_,owner=await principal(repo);conv,ctx=await make_chat(repo,owner)
        results=await asyncio.gather(repo.rename(ctx,'نام الف',0),repo.rename(ctx,'نام ب',0),return_exceptions=True)
        assert sum(isinstance(x,VersionConflict) for x in results)==1
        assert (await repo.state(ctx)).version==1
        current=await repo.state(ctx);existing=(await repo.events(ctx))[0]
        proposed=ConversationState.model_validate({**current.model_dump(),'version':2,'last_event_sequence':3})
        duplicate=ExecutionEvent(**ctx.scope.model_dump(),event_id=existing.event_id,sequence=3,type='TEST_ROLLBACK',timestamp=now())
        # Unique event ID fails AFTER state writes; the entire DB transaction must roll back.
        with pytest.raises(StorageUnavailable):await repo.update_state(ctx,1,proposed,duplicate)
        assert await repo.state(ctx)==current
        assert (await repo.get(owner,conv.conversation_id)).state_version==1
        assert len(await repo.events(ctx))==2
        first,second=await asyncio.gather(repo.accept_message(ctx,'a','اول',1),repo.accept_message(ctx,'b','دوم',1),return_exceptions=True)
        assert sum(isinstance(x,VersionConflict) for x in (first,second))==1
        assert len(await repo.messages(ctx,100))==1
    run(scenario())


def test_real_http_recreated_app_and_cookie_scope(settings,monkeypatch):
    run(migrate(settings))
    env={'NIUSHA_V3_ENABLED':'true','NIUSHA_V3_STORAGE_ENABLED':'true','NIUSHA_V3_DATABASE_URL':settings.database_url.get_secret_value()}
    monkeypatch.setattr(main,'read_environment',lambda:env)
    options={'backend_options':{'loop_factory':asyncio.SelectorEventLoop}} if os.name=='nt' else {}
    def client():return TestClient(main.create_app(),base_url='http://127.0.0.1',client=('127.0.0.1',50000),**options)
    with client() as c:
        assert c.get('/api/v3/health').json()['persistence_available']
        assert c.post('/api/v3/demo-session',json={}).status_code==200
        made=c.post('/api/v3/conversations',json={});assert made.status_code==201
        token=c.cookies.get(COOKIE);cid=made.json()['conversation_id']
    with client() as c:
        c.cookies.set(COOKIE,token,path='/api/v3')
        assert c.get('/api/v3/conversations/'+cid).status_code==200
    with client() as c:
        c.post('/api/v3/demo-session',json={})
        assert c.get('/api/v3/conversations/'+cid).status_code==404


def test_real_redis_hint_loss_does_not_change_postgres(settings):
    dsn=os.environ.get('NIUSHA_V3_TEST_REDIS_URL')
    if not dsn:pytest.skip('Real Redis integration requires NIUSHA_V3_TEST_REDIS_URL')
    async def scenario():
        await migrate(settings);repo=PostgresRepository(settings);_,owner=await principal(repo);conv,ctx=await make_chat(repo,owner)
        cache_settings=V3Settings.model_validate({**settings.model_dump(),'redis_url':dsn,'redis_namespace':'niusha:v3:m02test-'+uuid4().hex})
        cache=RedisCache(cache_settings)
        try:
            assert await cache.health()=='ready'
            renamed=await repo.rename(ctx,'حافظه پایدار',0)
            assert await cache.signal_version(conv.scope,renamed.state_version)
            key=cache._key(f'version:{ctx.customer_id}:{ctx.conversation_id}')
            assert await cache._client().get(key)=='1'
            # Delete only this test's exact key. Never flush a Redis database.
            await cache._client().delete(key)
            assert await cache._client().get(key) is None
            assert (await PostgresRepository(settings).state(ctx)).version==1
        finally:
            await cache.close()
    run(scenario())


def test_real_soft_delete_retains_history_and_audit(settings):
    async def scenario():
        await migrate(settings);repo=PostgresRepository(settings);_,owner=await principal(repo);_,other=await principal(repo)
        a,ctx=await make_chat(repo,owner);b,ctx_b=await make_chat(repo,owner)
        foreign=other.bind_conversation(ConversationScope(customer_id=other.customer_id,conversation_id=a.conversation_id))
        with pytest.raises(NotFound):await repo.delete(foreign,0)
        with pytest.raises(VersionConflict):await repo.delete(ctx,1)
        admitted=await repo.accept_message(ctx,'delete-test','پیام آزمایشی',0)
        with pytest.raises(VersionConflict):await repo.delete(ctx,1)
        await repo.transition_run(ctx,admitted.run_id,expected_run_version=0,expected_state_version=1,status=RunStatus.CANCELLED)
        deleted=await repo.delete(ctx,2)
        assert deleted.status=='DELETED' and deleted.state_version==3
        reopened=PostgresRepository(settings)
        assert [x.conversation_id for x in await reopened.list(owner,100)]==[b.conversation_id]
        for operation in (lambda:reopened.get(owner,a.conversation_id),lambda:reopened.state(ctx),lambda:reopened.messages(ctx,100),lambda:reopened.get_run(ctx,admitted.run_id),lambda:reopened.events(ctx),lambda:reopened.rename(ctx,'again',3),lambda:reopened.delete(ctx,3)):
            with pytest.raises(NotFound):await operation()
        assert (await reopened.state(ctx_b)).version==0
        async with reopened.connection() as conn:
            key=(ctx.customer_id,ctx.conversation_id)
            row=await (await conn.execute('SELECT status,state_version,message_count FROM niusha_v3.conversations WHERE customer_id=%s AND conversation_id=%s',key)).fetchone()
            assert row=={'status':'DELETED','state_version':3,'message_count':1}
            messages=await (await conn.execute('SELECT count(*) AS n FROM niusha_v3.messages WHERE customer_id=%s AND conversation_id=%s',key)).fetchone()
            assert messages['n']==1
            events=await (await conn.execute('SELECT e.type,o.event_id FROM niusha_v3.events e JOIN niusha_v3.outbox_events o USING(event_id) WHERE e.customer_id=%s AND e.conversation_id=%s ORDER BY e.sequence',key)).fetchall()
            assert [e['type'] for e in events]==['CONVERSATION_CREATED','RUN_QUEUED','RUN_CANCELLED','CONVERSATION_DELETED']
    run(scenario())
