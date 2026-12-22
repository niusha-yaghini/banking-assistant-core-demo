"""M02 API tests with an explicitly fake repository (no DB durability claims)."""
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app import main
from app.v3.infrastructure.settings import V3Settings
from app.v3.application.contracts import Conversation, ConversationState, ConversationScope, Message
from app.v3.domain.security.context import Session, AccessDenied
from app.v3.composition.postgres import PostgresRepository, session_owner
from app.v3.application.ports.storage import NotFound, StorageUnavailable, VersionConflict
from app.v3.api.conversation_routes import parse_cursor, page
from app.v3.composition import runtime as storage_runtime
from app.v3.persistence.redis_cache import RedisCache
from app.v3.application.conversations.service import COOKIE

NOW=lambda: datetime.now(timezone.utc)
ENV={"NIUSHA_V3_ENABLED":"true","NIUSHA_V3_STORAGE_ENABLED":"true",
     "NIUSHA_V3_DATABASE_URL":"postgresql://demo:synthetic@127.0.0.1:5433/niusha_v3"}

class FakeRepository:
    def __init__(self):
        self.identities={};self.convs={};self.states={};self.rows={};self.available=True
        self.clock=NOW()
    def tick(self):
        self.clock+=timedelta(microseconds=1)
        return self.clock
    async def health(self):
        if not self.available: raise StorageUnavailable('OFFLINE')
    async def resolve_identity(self,token):
        await self.health()
        row=self.identities.get(token)
        return row if row and row['expires_at']>NOW() else None
    async def issue_identity(self,expires):
        await self.health()
        token=uuid4().hex+uuid4().hex
        row={'customer_id':'demo-'+uuid4().hex,'expires_at':expires}
        self.identities[token]=row
        return token,row
    async def create(self,session):
        await self.health(); owner=session_owner(session,'conversation.write'); stamp=self.tick()
        conv=Conversation(customer_id=owner,conversation_id=uuid4().hex,title='گفت‌وگوی جدید',created_at=stamp,updated_at=stamp)
        key=(owner,conv.conversation_id)
        self.convs[key]=conv;self.states[key]=ConversationState(customer_id=owner,conversation_id=conv.conversation_id,last_event_sequence=1);self.rows[key]=[]
        return conv
    async def list(self,session,limit,cursor=None):
        await self.health();owner=session_owner(session,'conversation.read')
        rows=sorted((v for (o,_),v in self.convs.items() if o==owner and v.status=='ACTIVE'),key=lambda x:(x.updated_at,x.conversation_id),reverse=True)
        if cursor: rows=[x for x in rows if (x.updated_at,x.conversation_id)<(cursor.timestamp,cursor.identifier)]
        return rows[:limit]
    async def get(self,session,conversation_id):
        await self.health();owner=session_owner(session,'conversation.read')
        conv=self.convs.get((owner,conversation_id))
        if conv is None or conv.status!='ACTIVE':raise NotFound()
        return conv
    async def state(self,context):
        context.require_access(context.scope,permissions=frozenset({'conversation.read'}))
        return self.states[context.customer_id,context.conversation_id]
    async def messages(self,context,limit,cursor=None):
        context.require_access(context.scope,permissions=frozenset({'conversation.read'}))
        rows=sorted(self.rows[context.customer_id,context.conversation_id],key=lambda x:(x.created_at,x.message_id),reverse=True)
        if cursor: rows=[x for x in rows if (x.created_at,x.message_id)<(cursor.timestamp,cursor.identifier)]
        return rows[:limit]
    async def rename(self,context,title,expected_version):
        context.require_access(context.scope,permissions=frozenset({'conversation.write'}))
        key=(context.customer_id,context.conversation_id);state=self.states[key];conv=self.convs[key]
        if state.version!=expected_version:raise VersionConflict()
        self.states[key]=state.model_copy(update={'version':state.version+1,'last_event_sequence':state.last_event_sequence+1})
        self.convs[key]=conv.model_copy(update={'title':title,'updated_at':self.tick(),'state_version':state.version+1})
        return self.convs[key]

    async def delete(self,context,expected_version):
        context.require_access(context.scope,permissions=frozenset({'conversation.write'}))
        key=(context.customer_id,context.conversation_id)
        state=self.states[key];conv=self.convs[key]
        if conv.status!='ACTIVE':raise NotFound()
        if state.version!=expected_version or state.active_run_ref or state.open_task_refs or state.pending_interaction_refs:
            raise VersionConflict()
        self.states[key]=state.model_copy(update={'version':state.version+1,'last_event_sequence':state.last_event_sequence+1})
        self.convs[key]=Conversation.model_validate({**conv.model_dump(),'status':'DELETED','updated_at':self.tick(),'state_version':state.version+1})
        return self.convs[key]

@pytest.fixture
def fake(monkeypatch):
    repo=FakeRepository()
    monkeypatch.setattr(storage_runtime,'PostgresRepository',lambda settings:repo)
    return repo

def app_for(monkeypatch,env=None,**kwargs):
    monkeypatch.setattr(main,'read_environment',lambda:ENV if env is None else env)
    return main.create_app(**kwargs)

def client(app,**kwargs):
    return TestClient(app,base_url=kwargs.pop('base_url','http://127.0.0.1'),client=kwargs.pop('client',('127.0.0.1',50000)),**kwargs)

def establish(c):
    r=c.post('/api/v3/demo-session',json={});assert r.status_code==200
    return r

def create(c):
    r=c.post('/api/v3/conversations',json={});assert r.status_code==201
    return r.json()

def test_storage_health_and_no_agent_routes(monkeypatch,fake,caplog):
    caplog.set_level('INFO',logger='niusha.v3.foundation')
    with client(app_for(monkeypatch)) as c:
        h=c.get('/api/v3/health');assert h.status_code==200
        assert h.json()=={'assistant_version':'v3','milestone':'M02','schema_version':1,'status':'foundation_ready','ready':True,'environment':'MOCK','agent_available':False,'persistence_available':True,'banking_available':False,'storage_status':'ready','redis_status':'disabled'}
        assert c.get('/api/v3/conversations').status_code==401
        r=establish(c);assert r.json()['new_identity']
        assert 'HttpOnly' in r.headers['set-cookie'] and 'SameSite=strict' in r.headers['set-cookie']
        assert 'Path=/api/v3' in r.headers['set-cookie']
        assert c.post('/api/v3/demo-session',json={}).json()['new_identity'] is False
        conv=create(c);path='/api/v3/conversations/'+conv['conversation_id']
        assert c.get(path).json()['message_count']==0
        assert c.get(path+'/messages').json()=={'items':[],'next_cursor':None}
        assert c.get(path+'/state').json()['last_event_sequence']==1
        assert c.post(path+'/messages',json={'content':'سلام'}).status_code==405
        assert c.get('/api/v3/mock-banking/data').status_code==404
    assert 'STORAGE_READY' in caplog.text and 'synthetic@' not in caplog.text

def test_create_two_chats_and_rename_conflict(monkeypatch,fake):
    with client(app_for(monkeypatch)) as c:
        establish(c);a,b=create(c),create(c)
        assert a['conversation_id']!=b['conversation_id']
        path='/api/v3/conversations/'+a['conversation_id']
        r=c.patch(path,json={'title':'تست ذخیره سازی','expected_version':0});assert r.status_code==200
        assert r.json()['state_version']==1
        assert c.get(path+'/state').json()['version']==1
        assert c.get('/api/v3/conversations/'+b['conversation_id']+'/state').json()['version']==0
        assert c.patch(path,json={'title':'نسخه قدیمی','expected_version':0}).status_code==409
        assert c.get(path).json()['title']=='تست ذخیره سازی'
        assert c.get('/api/v3/conversations').json()['items'][0]['conversation_id']==a['conversation_id']

@pytest.mark.parametrize('title',['','   ','123456','شماره ۱۲۳۴ ۵۶۷۸','x\x00y','a'*161])
def test_bad_title_rejected(monkeypatch,fake,title):
    with client(app_for(monkeypatch)) as c:
        establish(c);a=create(c);path='/api/v3/conversations/'+a['conversation_id']
        assert c.patch(path,json={'title':title,'expected_version':0}).status_code==422
        assert c.get(path).json()['state_version']==0

def test_foreign_owner_and_forged_ids(monkeypatch,fake):
    app=app_for(monkeypatch)
    with client(app) as a,client(app) as b:
        establish(a);establish(b);conv=create(a);path='/api/v3/conversations/'+conv['conversation_id']
        assert b.get('/api/v3/conversations').json()['items']==[]
        for suffix in ('','/state','/messages'):
            assert b.get(path+suffix).status_code==404
        assert b.patch(path,json={'title':'foreign','expected_version':0}).status_code==404
        assert b.post('/api/v3/conversations',json={'customer_id':conv['customer_id']}).status_code==422
        assert b.post('/api/v3/demo-session',json={'customer_id':conv['customer_id']}).status_code==422
        assert a.get(path).status_code==200

def test_expired_demo_identity(monkeypatch,fake):
    with client(app_for(monkeypatch)) as c:
        establish(c);a=create(c);token=c.cookies.get(COOKIE)
        fake.identities[token]['expires_at']=NOW()-timedelta(seconds=1)
        assert c.get('/api/v3/conversations').status_code==401
        assert establish(c).json()['new_identity'] is True
        assert c.get('/api/v3/conversations/'+a['conversation_id']).status_code==404
        assert len(fake.convs)==1 # old conversation retained, no automatic deletion

def test_recreated_application_reads_same_fake_store(monkeypatch,fake):
    with client(app_for(monkeypatch)) as c:
        establish(c);a=create(c);token=c.cookies.get(COOKIE)
    with client(app_for(monkeypatch)) as c:
        c.cookies.set(COOKIE,token,path='/api/v3')
        assert c.get('/api/v3/conversations/'+a['conversation_id']).status_code==200
        assert c.get('/api/v3/conversations').json()['items'][0]['conversation_id']==a['conversation_id']

def test_keyset_pagination_and_message_order(monkeypatch,fake):
    with client(app_for(monkeypatch)) as c:
        establish(c);a,b,d=create(c),create(c),create(c)
        first=c.get('/api/v3/conversations',params={'limit':2}).json()
        second=c.get('/api/v3/conversations',params={'limit':2,'cursor':first['next_cursor']}).json()
        assert [x['conversation_id'] for x in first['items']+second['items']]==[d['conversation_id'],b['conversation_id'],a['conversation_id']]
        key=(a['customer_id'],a['conversation_id']);stamp=NOW()
        fake.rows[key]=[Message(customer_id=key[0],conversation_id=key[1],message_id='m'+str(i),role='user',content='نمونه '+str(i),created_at=stamp+timedelta(seconds=i)) for i in range(5)]
        path='/api/v3/conversations/'+a['conversation_id']+'/messages'
        first=c.get(path,params={'limit':2}).json();second=c.get(path,params={'limit':2,'cursor':first['next_cursor']}).json()
        assert [x['message_id'] for x in first['items']]==['m3','m4']
        assert [x['message_id'] for x in second['items']]==['m1','m2']
        assert c.get(path,params={'cursor':'invalid'}).status_code==422
        assert c.get(path,params={'limit':101}).status_code==422

def test_database_outage_keeps_root_and_recovers(monkeypatch,fake):
    fake.available=False
    with client(app_for(monkeypatch)) as c:
        h=c.get('/api/v3/health');assert h.status_code==503
        assert h.json()['status']=='storage_unavailable' and not h.json()['persistence_available']
        assert c.get('/').status_code==200
        assert c.post('/api/v3/demo-session',json={}).status_code==503
        fake.available=True
        assert c.get('/api/v3/health').json()['persistence_available']
        establish(c);assert create(c)['message_count']==0

def test_lan_boundary_preserved(monkeypatch,fake):
    env={**ENV,'NIUSHA_V3_ALLOW_LAN':'true','NIUSHA_V3_ALLOWED_NETWORKS':'192.168.250.0/24','NIUSHA_V3_ALLOWED_HOSTS':'192.168.250.56,localhost,127.0.0.1'}
    app=app_for(monkeypatch,env)
    with client(app,base_url='http://192.168.250.56:8000',client=('192.168.250.20',50000)) as c:
        establish(c);assert create(c)['message_count']==0
        assert c.get('/api/v3/conversations',headers={'Origin':'http://evil.example'}).status_code==404
    with client(app,base_url='http://192.168.250.56:8000',client=('192.168.251.20',50000)) as c:
        assert c.get('/api/v3/conversations').status_code==404
        assert c.post('/api/v3/demo-session',json={}).status_code==404

@pytest.mark.parametrize('overrides',[{'NIUSHA_V3_DATABASE_URL':''},{'NIUSHA_V3_DATABASE_URL':'sqlite:///tmp/x'},{'NIUSHA_V3_REDIS_URL':'http://bad'},{'NIUSHA_V3_REDIS_NAMESPACE':'niusha:v2'},{'NIUSHA_V3_STORAGE_ENABLED':'yes'}])
def test_invalid_storage_settings(overrides):
    with pytest.raises(ValidationError):V3Settings.from_environment({**ENV,**overrides})

def test_secret_repr_and_disabled_redis():
    s=V3Settings.from_environment(ENV)
    assert 'synthetic@' not in repr(s)
    assert asyncio.run(RedisCache(s).health())=='disabled'

def test_redis_failure_is_optional(monkeypatch,fake):
    async def offline(self):return 'unavailable'
    monkeypatch.setattr(RedisCache,'health',offline)
    with client(app_for(monkeypatch,{**ENV,'NIUSHA_V3_REDIS_URL':'redis://127.0.0.1:6380'})) as c:
        h=c.get('/api/v3/health');assert h.status_code==200
        assert h.json()['redis_status']=='unavailable' and h.json()['persistence_available']
        establish(c);assert create(c)['message_count']==0

def test_real_repository_rejects_untrusted_scope_before_connecting():
    settings=V3Settings.from_environment(ENV);repo=PostgresRepository(settings)
    session=Session(session_id='s',customer_id='owner',environment='MOCK',authenticated=True,
                    expires_at=NOW()+timedelta(minutes=1),permissions=frozenset({'conversation.read'}))
    with pytest.raises(AccessDenied):asyncio.run(repo.create(session))
    expired=session.model_copy(update={'expires_at':NOW()-timedelta(seconds=1)})
    with pytest.raises(AccessDenied):asyncio.run(repo.list(expired,20))
    context=session.bind_conversation(ConversationScope(customer_id='owner',conversation_id='a'))
    with pytest.raises(AccessDenied):asyncio.run(repo.accept_message(context,'client-1','سلام',0))

def test_cursor_preserves_tie_breaker():
    item=Conversation(customer_id='owner',conversation_id='a',title='test',created_at=NOW(),updated_at=NOW())
    result=page([item,item],1,'updated_at','conversation_id')
    parsed=parse_cursor(result['next_cursor']);assert parsed.timestamp==item.updated_at and parsed.identifier=='a'

def test_html_keeps_three_panel_layout_and_disabled_composer():
    root=Path(__file__).resolve().parents[2];html=(root/'app/v3/api/playground.html').read_text('utf-8');js=(root/'static/v3/playground.js').read_text('utf-8');css=(root/'static/v3/playground.css').read_text('utf-8')
    assert html.index('inspector-sidebar')<html.index('class="conversation"')<html.index('banking-sidebar')
    assert 'grid-template-areas: "inspector chat banking"' in css
    assert 'id="v3-message"' in html and 'autocomplete="off" disabled></textarea>' in html
    assert 'composer.disabled=!agentReady' in js
    assert 'innerHTML' not in js and 'textContent=item.content' in js


def test_equal_timestamp_keyset_order(monkeypatch,fake):
    with client(app_for(monkeypatch)) as c:
        establish(c)
        chats=[create(c) for _ in range(3)]
        stamp=NOW()
        for chat in chats:
            key=(chat['customer_id'],chat['conversation_id'])
            fake.convs[key]=fake.convs[key].model_copy(update={'updated_at':stamp})
        first=c.get('/api/v3/conversations?limit=2').json()
        second=c.get('/api/v3/conversations',params={'limit':2,'cursor':first['next_cursor']}).json()
        assert [x['conversation_id'] for x in first['items']+second['items']]==sorted([x['conversation_id'] for x in chats],reverse=True)
        assert second['next_cursor'] is None


def test_delete_owned_chat_and_keep_other(monkeypatch,fake):
    app=app_for(monkeypatch)
    with client(app) as c,client(app) as other:
        establish(c);establish(other);a,b=create(c),create(c)
        path='/api/v3/conversations/'+a['conversation_id']
        assert other.delete(path,params={'expected_version':0}).status_code==404
        assert c.delete(path).status_code==422
        assert c.delete(path,params={'expected_version':1}).status_code==409
        assert c.get(path).status_code==200
        r=c.delete(path,params={'expected_version':0});assert r.status_code==200
        assert r.json()['status']=='DELETED' and r.json()['state_version']==1
        assert r.headers['cache-control']=='no-store'
        assert [x['conversation_id'] for x in c.get('/api/v3/conversations').json()['items']]==[b['conversation_id']]
        for suffix in ('','/state','/messages'):
            assert c.get(path+suffix).status_code==404
        assert c.patch(path,json={'title':'again','expected_version':1}).status_code==404
        assert c.delete(path,params={'expected_version':1}).status_code==404
        assert fake.convs[a['customer_id'],a['conversation_id']].status=='DELETED'
        assert c.get('/api/v3/conversations/'+b['conversation_id']).status_code==200


def test_delete_rejects_pending_run(monkeypatch,fake):
    with client(app_for(monkeypatch)) as c:
        establish(c);a=create(c);key=(a['customer_id'],a['conversation_id'])
        fake.states[key]=fake.states[key].model_copy(update={'active_run_ref':'run-1'})
        assert c.delete('/api/v3/conversations/'+a['conversation_id'],params={'expected_version':0}).status_code==409
        assert fake.convs[key].status=='ACTIVE'
