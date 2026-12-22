"""M04 deterministic checkpoint tests: typed tools, dependency DAG, scope and API."""
import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
import pytest
from pydantic import ValidationError
from app.v3.infrastructure.settings import V3Settings
from app.v3.application.contracts import Observation, Contract, NonNegativeInt, ConversationScope
from app.v3.application.agent.capabilities import Capability, EmptyArguments
from app.v3.application.agent.registry import CapabilityRegistry, banking_registry
from app.v3.application.agent.executor import resolve
from app.v3.application.agent.graph import Graph, GraphIntegrityError, project_graph
from app.v3.application.agent.loop import execute
from app.v3.application.banking.fixtures import MockBankingReader, PERMISSION, ENTITIES
from app.v3.domain.banking.contracts import validate_result
from app.v3.infrastructure.llm.provider import MockProvider, ProviderError, Reply
from app.v3.domain.security.context import AccessDenied
from app.v3.domain.security.synthetic_text import safe_text, safe_observed_response
from app.v3.composition import agent_runtime
from test_m03_agent import make_run, Scripted, agent_repo
from test_m02_conversations import app_for, client, establish, create, ENV

SETTINGS=V3Settings(enabled=True,storage_enabled=True,agent_enabled=True,mock_banking_enabled=True,
    intelligence_provider='mock',database_url='postgresql://demo:synthetic@127.0.0.1:5433/niusha_v3')
DAY=date(2026,12,8)


def banking_context():
    run,ctx=make_run()
    return run,ctx.model_copy(update={'permissions':ctx.permissions|PERMISSION})


def native(name,args=None):return {'function':{'name':name,'arguments':args or {}}}


def project(events,terminal='RUN_COMPLETED'):
    rows=[SimpleNamespace(type=k,payload=p) for k,p in events]
    if terminal:rows.append(SimpleNamespace(type=terminal,payload={}))
    return project_graph(rows)


async def perform(provider,settings=SETTINGS,registry=None,ctx=None):
    run,default_ctx=banking_context();events=[]
    async def record(kind,payload):events.append((kind,payload))
    result=await execute(provider,settings,run,[],record,ctx or default_ctx,registry)
    return result,events


def test_configuration_opt_in_and_isolation():
    assert not V3Settings().mock_banking_enabled
    with pytest.raises(ValidationError):V3Settings(mock_banking_enabled=True)
    s=V3Settings.from_environment({**ENV,'NIUSHA_V3_AGENT_ENABLED':'true','NIUSHA_V3_MOCK_BANKING_ENABLED':'true',
        'NIUSHA_V2_MOCK_BANKING_ENABLED':'false','NIUSHA_V3_READ_TOOL_TIMEOUT_SECONDS':'7'})
    assert s.mock_banking_enabled and s.read_tool_timeout_seconds==7


def test_registry_general_and_read_only():
    catalog=banking_registry(MockBankingReader(DAY))
    assert set(catalog)=={'available_capabilities','get_customer_profile','list_accounts','list_cards','list_transactions','list_loans','list_installments','describe_banking_catalog','query_banking','compute_banking','compute_values'}
    assert all(c.effect=='READ_ONLY' and c.result_schema for c in catalog.values())
    assert 'customer_id' not in json.dumps([c.native_schema() for c in catalog.values()])
    cap=catalog['list_accounts']
    with pytest.raises(ValueError):CapabilityRegistry([cap,cap])
    with pytest.raises(ValueError):CapabilityRegistry([Capability('bad','bad',EmptyArguments,lambda *_:{},effect='FINANCIAL_EXECUTION')])


def test_seed_relationships_currency_coverage_and_no_secrets():
    async def scenario():
        _,ctx=banking_context();reader=MockBankingReader(DAY);snapshot=await reader.snapshot(ctx)
        assert set(snapshot)==set(ENTITIES)
        assert {k:v['count'] for k,v in snapshot.items()}=={'customer':1,'accounts':3,'cards':3,'loans':2,'transactions':12,'installments':5}
        accounts=snapshot['accounts'];assert [r['balance_rial'] for r in accounts['items']]==[250_000_000,120_000_000,800_000_000]
        assert accounts['summary']=={'total_balance_rial':1_170_000_000,'total_balance_toman':117_000_000}
        ids={r['account_id'] for r in accounts['items']}
        assert {r['account_id'] for r in snapshot['cards']['items']}==ids
        assert all(r['masked_reference'].startswith('SYN-****-') for r in snapshot['cards']['items'])
        assert all(r['account_id'] in ids for r in snapshot['transactions']['items'])
        assert snapshot['transactions']['coverage']=={'from':'2026-10-14','to':'2026-12-08','complete':False,'note':'Limited synthetic sample; not a full statement.'}
        for loan in snapshot['loans']['items']:
            items=(await reader.read(ctx,'installments',loan_id=loan['loan_id']))['items']
            assert all(i['loan_id']==loan['loan_id'] for i in items)
            assert sum(i['amount_rial'] for i in items if i['status']!='PAID')==loan['remaining_debt_rial']
        assert {i['status'] for i in snapshot['installments']['items']}=={'PAID','UNPAID','OVERDUE'}
        assert not any(key in json.dumps(snapshot) for key in ['card_number','cvv2','iban','password','otp','pin'])
        assert (await reader.read(ctx,'transactions',account_id=accounts['items'][0]['account_id']))['count']==4
    asyncio.run(scenario())


def test_bank_identity_isolation_same_owner_shared_data():
    async def scenario():
        _,ctx=banking_context();reader=MockBankingReader(DAY)
        other_chat=ctx.model_copy(update={'conversation_id':'another-chat'})
        foreign=ctx.model_copy(update={'customer_id':'different-owner'})
        assert await reader.snapshot(ctx)==await reader.snapshot(other_chat)
        first=await reader.read(ctx,'accounts');second=await reader.read(foreign,'accounts')
        assert first['items'][0]['account_id']!=second['items'][0]['account_id']
        with pytest.raises(AccessDenied):await reader.read(foreign,'transactions',account_id=first['items'][0]['account_id'])
        with pytest.raises(AccessDenied):await reader.read(ctx.model_copy(update={'permissions':frozenset()}),'accounts')
        with pytest.raises(AccessDenied):await reader.read(ctx.model_copy(update={'environment':'PRODUCTION'}),'accounts')
        with pytest.raises(AccessDenied):await reader.read(ctx.model_copy(update={'expires_at':datetime.now(timezone.utc)-timedelta(seconds=1)}),'accounts')
        with pytest.raises(ValueError):await reader.read(ctx,'cards',account_id=first['items'][0]['account_id'])
    asyncio.run(scenario())


def test_typed_result_rejects_bad_currency_count_and_entity():
    async def scenario():
        _,ctx=banking_context();r=await MockBankingReader(DAY).read(ctx,'accounts')
        with pytest.raises(ValidationError):validate_result('accounts',{**r,'count':4})
        with pytest.raises(ValidationError):validate_result('accounts',{**r,'items':[{**r['items'][0],'balance_rial':True}], 'count':1})
        with pytest.raises(ValueError):validate_result('accounts',{**r,'summary':{'total_balance_rial':1,'total_balance_toman':1}})
    asyncio.run(scenario())


def test_mock_loop_parallel_then_explicit_dependency_and_graph_provenance():
    result,events=asyncio.run(perform(MockProvider(),registry=banking_registry(MockBankingReader(DAY))))
    assert 'Mock Provider' in result
    observations=[p['observation'] for k,p in events if k=='OBSERVATION_CREATED']
    assert len(observations)==3
    loan=next(o for o in observations if o['tool_name']=='list_loans')
    inst=next(o for o in observations if o['tool_name']=='list_installments')
    assert inst['parent_observations']==[loan['observation_id']]
    assert inst['data']['count']==3
    assert all(i['loan_id']==loan['data']['items'][0]['loan_id'] for i in inst['data']['items'])
    graph=project(events);nodes=graph['nodes'];by_id={n['node_id']:n for n in nodes}
    tools=[n for n in nodes if n['node_type']=='DATA_QUERY']
    assert len(tools)==3 and tools[0]['parents']==tools[1]['parents']==['inference-1']
    last=next(n for n in tools if n['name']=='list_installments')
    assert loan['producer_node_id'] in last['data_parents']
    assert last['details']['tool_call']['resolved_arguments']['loan_id']==loan['data']['items'][0]['loan_id']
    assert last['details']['tool_call']['proposed_arguments']['loan_id']['observation_id']==loan['observation_id']
    assert by_id['response']['status']=='SUCCESS'
    assert all(e['from'] in by_id and e['to'] in by_id for e in graph['edges'])
    assert 'سلام نیوشا' not in json.dumps(events,ensure_ascii=False)


class NumberResult(Contract):
    value:NonNegativeInt


def test_independent_new_tools_run_concurrently_without_loop_changes():
    async def scenario():
        entered=0;peak=0;active=0;both=asyncio.Event();finished=[]
        def handler(value):
            async def tool(ctx,args):
                nonlocal entered,peak,active
                entered+=1;active+=1;peak=max(peak,active)
                if entered==2:both.set()
                await asyncio.wait_for(both.wait(),1)
                if value==1:await asyncio.sleep(.02)
                active-=1;finished.append(value)
                return {'value':value}
            return tool
        caps=CapabilityRegistry([Capability('test_a','a',EmptyArguments,handler(1),result_schema=NumberResult),
                                 Capability('test_b','b',EmptyArguments,handler(2),result_schema=NumberResult)])
        provider=Scripted(Reply('',(native('test_a'),native('test_b'))),Reply('آزمایش موفق'))
        _,events=await perform(provider,registry=caps)
        assert peak==2 and finished==[2,1]
        tool_msgs=[m for m in provider.requests[1] if m['role']=='tool']
        assert [m['tool_name'] for m in tool_msgs]==['test_a','test_b']
        assert [json.loads(m['content'])['data']['value'] for m in tool_msgs]==[1,2]
        assert [k for k,_ in events].count('OBSERVATION_CREATED')==2
    asyncio.run(scenario())


def test_parallel_limit_is_enforced():
    async def scenario():
        active=0;peak=0
        async def handler(ctx,args):
            nonlocal active,peak
            active+=1;peak=max(peak,active);await asyncio.sleep(.005);active-=1;return {'value':1}
        caps=CapabilityRegistry(Capability(f'test_{i}','test',EmptyArguments,handler,result_schema=NumberResult) for i in range(4))
        await perform(Scripted(Reply('',tuple(native(k) for k in caps)),Reply('پایان')),
            settings=SETTINGS.model_copy(update={'max_parallel_read_tools':2}),registry=caps)
        assert peak==2
    asyncio.run(scenario())


def test_fresh_observation_reuse_once_no_second_read():
    class Counting(MockBankingReader):
        calls=0
        async def read(self,*args,**kwargs):self.calls+=1;return await super().read(*args,**kwargs)
    reader=Counting(DAY);call=native('list_accounts')
    class BoundReuse(Scripted):
        async def infer(self,messages,tools):
            if sum(m['role']=='tool' for m in messages)==2:
                from test_m04_response_binding import bound,ref
                obs=json.loads(messages[-1]['content'])
                return Reply(bound(ref(obs['observation_id'],'summary','total_balance_toman')))
            return await super().infer(messages,tools)
    _,events=asyncio.run(perform(BoundReuse(Reply('',(call,)),Reply('',(call,))),registry=banking_registry(reader)))
    assert reader.calls==1
    assert [k for k,_ in events].count('OBSERVATION_CREATED')==1
    reused=next(p for k,p in events if k=='TOOL_REUSED')
    assert reused['status']=='REUSED' and reused['data_parents']
    with pytest.raises(ProviderError,match='REPEATED_TOOL_CALL'):
        asyncio.run(perform(Scripted(Reply('',(call,)),Reply('',(call,)),Reply('',(call,))),registry=banking_registry(reader)))


@pytest.mark.parametrize('bad',[native('transfer'),native('list_accounts',{'customer_id':'foreign'}),
    native('list_installments',{'loan_id':{'observation_id':'unknown','path':['items',0,'loan_id']}}),native('list_accounts')])
def test_whole_batch_invalid_no_sibling_dispatch(bad):
    async def scenario():
        run,ctx=banking_context();events=[]
        async def record(kind,payload):events.append((kind,payload))
        with pytest.raises(ProviderError):
            await execute(Scripted(Reply('',(native('list_accounts'),bad))),SETTINGS,run,[],record,ctx,banking_registry(MockBankingReader(DAY)))
        assert any(k=='TOOL_REJECTED' for k,_ in events)
        assert not any(k in ('TOOL_STARTED','TOOL_COMPLETED','OBSERVATION_CREATED') for k,_ in events)
        assert 'foreign' not in json.dumps(events)
    asyncio.run(scenario())


def test_reference_rejects_foreign_run_chat_expiry_and_bad_path():
    run,ctx=banking_context();now=datetime.now(timezone.utc)
    base=Observation(**run.scope.model_dump(),observation_id='obs',run_id=run.run_id,producer_node_id='node',source='test',
        tool_name='list_accounts',tool_version=1,data={'items':[{'value':123}]},created_at=now,valid_until=now+timedelta(seconds=30))
    ref={'observation_id':'obs','path':['items',0,'value']};parents=set()
    assert resolve(ref,{'obs':base},ctx,run.run_id,parents)==123 and parents=={'obs'}
    for ob in (base.model_copy(update={'conversation_id':'other'}),base.model_copy(update={'customer_id':'other'}),
               base.model_copy(update={'run_id':'other'}),base.model_copy(update={'created_at':now-timedelta(seconds=60),'valid_until':now-timedelta(seconds=30)})):
        with pytest.raises(ProviderError,match='INVALID_REFERENCE'):resolve(ref,{'obs':ob},ctx,run.run_id,set())
    for path in (['items',1],['items',-1],['items',0,'not_present'],['items','wrong'],['items']*20):
        with pytest.raises(ProviderError,match='INVALID_REFERENCE'):resolve({'observation_id':'obs','path':path},{'obs':base},ctx,run.run_id,set())


def test_graph_rejects_unknown_parent_cycle_and_rewrite():
    graph=Graph();root={'node_id':'request','node_type':'USER_INTERACTION','name':'user_request','status':'SUCCESS','parents':[]}
    graph.commit(graph.propose(root))
    node={'node_id':'inference-1','node_type':'INFERENCE','name':'inference-1','status':'RUNNING','parents':['request']}
    for parents in (['unknown'],['inference-1'],['request','request']):
        with pytest.raises(GraphIntegrityError):graph.propose({**node,'parents':parents})
    graph.commit(graph.propose(node))
    with pytest.raises(GraphIntegrityError):graph.propose({'node_id':'inference-1','parents':['inference-1'],'status':'SUCCESS'})
    graph.commit(graph.propose({'node_id':'inference-1','status':'SUCCESS'}))
    with pytest.raises(GraphIntegrityError):graph.propose({'node_id':'inference-1','status':'RUNNING'})
    assert graph.snapshot()['edges']==[{'from':'request','to':'inference-1','kind':'CONTROL'}]


def test_tool_failure_and_timeout_are_sanitized():
    async def scenario(handler,reason):
        run,ctx=banking_context();events=[]
        async def record(kind,payload):events.append((kind,payload))
        caps=CapabilityRegistry([Capability('test_error','test',EmptyArguments,handler,result_schema=NumberResult)])
        with pytest.raises(ProviderError,match=reason):
            await execute(Scripted(Reply('',(native('test_error'),))),SETTINGS.model_copy(update={'read_tool_timeout_seconds':1}),run,[],record,ctx,caps)
        assert any(k=='TOOL_FAILED' and p['error_code']==reason for k,p in events)
        assert 'sensitive-exception' not in json.dumps(events)
        assert not any(k=='OBSERVATION_CREATED' for k,_ in events)
    async def broken(ctx,args):raise RuntimeError('sensitive-exception')
    async def slow(ctx,args):await asyncio.sleep(10)
    asyncio.run(scenario(broken,'TOOL_FAILED'));asyncio.run(scenario(slow,'TOOL_TIMEOUT'))


def test_observed_amounts_require_binding_and_unknown_numbers_and_otp_rejected():
    assert not safe_text('۲۵٬۰۰۰٬۰۰۰')
    call=native('list_accounts')
    ok='موجودی حساب اصلی ۲۵٬۰۰۰٬۰۰۰ تومان است.'
    with pytest.raises(ProviderError,match='INVALID_RESPONSE_BINDING'):
        asyncio.run(perform(Scripted(Reply('',(call,)),Reply(ok)),registry=banking_registry(MockBankingReader(DAY))))
    for answer,code in (('موجودی ۹۹٬۹۹۹٬۹۹۹ تومان است.','UNVERIFIED_NUMERIC_VALUE'),('OTP: ۲۵٬۰۰۰٬۰۰۰','SENSITIVE_CONTENT_DETECTED'),('کد تأیید: ۲۵۰۰۰۰۰۰','SENSITIVE_CONTENT_DETECTED')):
        with pytest.raises(ProviderError,match=code):
            asyncio.run(perform(Scripted(Reply('',(call,)),Reply(answer)),registry=banking_registry(MockBankingReader(DAY))))


def test_scoped_http_mock_banking_and_durable_event_graph(monkeypatch,agent_repo):
    reader=MockBankingReader(DAY)
    # Explicit fake adapter and fake repository; never silently fallback in runtime.
    monkeypatch.setattr(agent_runtime, 'build_banking_provider', lambda repo: agent_runtime.BankingProvider(reader))
    env={**ENV,'NIUSHA_V3_AGENT_ENABLED':'true','NIUSHA_V3_INTELLIGENCE_PROVIDER':'mock','NIUSHA_V3_MOCK_BANKING_ENABLED':'true'}
    with client(app_for(monkeypatch,env=env)) as c:
        health=c.get('/api/v3/health').json();assert health['milestone']=='M15' and health['banking_available'] and health['semantic_query_available']
        establish(c);a,b=create(c),create(c);path='/api/v3/conversations/'+a['conversation_id'];other='/api/v3/conversations/'+b['conversation_id']
        snapshot=c.get(path+'/mock-banking');assert snapshot.status_code==200
        assert snapshot.json()==c.get(other+'/mock-banking').json()
        loan=snapshot.json()['entities']['loans']['items'][0]['loan_id']
        assert c.get(path+'/mock-banking/installments',params={'loan_id':loan}).json()['count']==3
        assert c.get(path+'/mock-banking/accounts?customer_id=foreign').status_code==422
        assert c.get(path+'/mock-banking?customer_id=foreign').status_code==422
        assert c.post(path+'/mock-banking/accounts',json={}).status_code==405
        r=c.post(path+'/messages',json={'client_message_id':'m04','content':'آزمایش گراف','expected_version':0});assert r.status_code==202,r.text
        run_id=r.json()['run_id'];run_path=path+'/runs/'+run_id
        sse=c.get(run_path+'/events');assert sse.status_code==200 and 'OBSERVATION_CREATED' in sse.text and 'RUN_COMPLETED' in sse.text
        g=c.get(run_path+'/graph');assert g.status_code==200,g.text
        assert g.json()['available'] and len(g.json()['nodes'])==11
        assert g.json()['nodes'][-1]['status']=='SUCCESS'
        assert len([n for n in g.json()['nodes'] if n['node_type']=='OBSERVATION'])==3
        assert c.get(other+'/runs/'+run_id+'/graph').status_code==404
        assert c.get(run_path+'/graph').json()==g.json()
        c.cookies.clear();assert c.get(run_path+'/graph').status_code==401
        establish(c);foreign=create(c);foreign_path='/api/v3/conversations/'+foreign['conversation_id']
        assert c.get(path+'/mock-banking').status_code==404
        assert c.get(run_path+'/graph').status_code==404
        assert c.get(foreign_path+'/mock-banking/installments',params={'loan_id':loan}).status_code==404
        assert c.get(foreign_path+'/mock-banking/loans').json()['items'][0]['loan_id']!=loan


def test_ui_layout_graph_controls_and_safe_dom():
    root=Path(__file__).resolve().parents[2]
    html=(root/'app/v3/api/playground.html').read_text('utf-8');css=(root/'static/v3/playground.css').read_text('utf-8')
    js=(root/'static/v3/playground.js').read_text('utf-8');graph=(root/'static/v3/execution-graph.js').read_text('utf-8')
    for id in ('v3-graph-svg','v3-graph-expand','v3-graph-dialog','v3-graph-selection-data','v3-mock-data','v3-message'):
        assert f'id="{id}"' in html
    assert 'height: 100dvh' in css and '.empty-state, .history-messages { flex: 1 1 0; min-height: 0; overflow-y: auto' in css
    assert 'innerHTML' not in js and 'innerHTML' not in graph and 'createElementNS' in graph
    assert 'graph.event(item)' in js and 'Inspect run' in js and '/mock-banking' in js
    assert "svg.toggleAttribute('hidden'" in graph
