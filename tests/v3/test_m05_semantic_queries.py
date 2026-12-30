"""M05 query contracts, catalog, fixture continuity, scope, coverage and paging."""
import asyncio
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import pytest
from pydantic import ValidationError
from app.v3.domain.queries.catalog import CATALOG, QUERY_SOURCE, visible_fields
from app.v3.domain.queries.contracts import QueryArguments, DescribeArguments, QueryResult
from app.v3.domain.queries.fixture_view import semantic_view, subtract_months
from app.v3.application.data_access.service import SemanticBankingService
from app.v3.application.banking.fixtures import MockBankingReader, PERMISSION
from app.v3.domain.security.context import AccessDenied
from app.v3.application.ports.storage import StorageUnavailable
from app.v3.infrastructure.settings import V3Settings
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry
from app.v3.application.contracts import Observation
from app.v3.infrastructure.llm.provider import Reply, ProviderError
from app.v3.application.responses.binding import render_response
from app.v3.domain.security.synthetic_text import safe_text
from test_m04_tools_graph import SETTINGS, DAY, banking_context, native, project
from test_m03_agent import agent_repo
from test_m02_conversations import app_for, client, establish, create, ENV
from app.v3.composition import agent_runtime


def run(coro): return asyncio.run(coro)


def setup():
    execution,ctx=banking_context(); reader=MockBankingReader(DAY)
    return execution,ctx,reader,SemanticBankingService(reader)


async def query(service,ctx,**kwargs):
    return await service.query(ctx,QueryArguments.model_validate(kwargs))


def test_catalog_types_units_relations_and_no_execution_grants():
    async def scenario():
        _,ctx,_,service=setup(); catalog=await service.catalog(ctx,DescribeArguments())
        assert catalog['catalog_version']==1
        assert {e['entity'] for e in catalog['entities']}==set(CATALOG)
        account=(await service.catalog(ctx,DescribeArguments(entity='accounts')))['entities'][0]
        fields={f['name']:f for f in account['fields']}
        assert fields['balance_rial']['unit']=='IRR' and fields['balance_toman']['unit']=='TOMAN'
        assert 'GT' in fields['balance_rial']['operators']
        assert not fields['account_id']['displayable'] and not fields['account_id']['sortable']
        assert (await service.catalog(ctx,DescribeArguments(entity='cards')))['entities'][0]['relations']==[
            {'name':'account','target':'accounts','local_key':'account_id','remote_key':'account_id'}]
        assert all(not row['execution_enabled'] for row in (await query(service,ctx,entity='transfer_methods'))['items'])
        assert 'customer_id' not in json.dumps(catalog)
    run(scenario())


def test_extended_fixture_preserves_all_legacy_records_and_exact_balances():
    async def scenario():
        _,ctx,reader,service=setup();base=await reader.snapshot(ctx);original=deepcopy(base)
        day,rows=semantic_view(base,ctx.customer_id)
        assert day==DAY and base==original and await reader.snapshot(ctx)==original
        assert rows['accounts']==base['accounts']['items']
        assert rows['cards']==base['cards']['items'] and rows['loans']==base['loans']['items']
        assert [{k:v for k,v in row.items() if k!='category'} for row in rows['transactions'][:12]]==base['transactions']['items']
        assert len(rows['transactions'])>20
        assert sum(r['ledger_balance_rial'] for r in rows['balances'])==1_170_000_000
        assert all(r['available_balance_rial']==r['ledger_balance_rial'] for r in rows['balances'])
        assert len(rows['payment_records'])==sum(r['status']=='PAID' for r in rows['installments'])
        assert semantic_view(base,ctx.customer_id)==(day,rows)
        all_transactions=await query(service,ctx,entity='transactions',limit=100)
        assert all_transactions['count']==len(rows['transactions']) and not all_transactions['page']['has_more']
        assert all_transactions['coverage']['complete'] is False
    run(scenario())


@pytest.mark.parametrize('entity',list(CATALOG))
def test_every_catalog_entity_can_be_queried_and_rendered_without_internal_identifiers(entity):
    async def scenario():
        execution,ctx,_,service=setup();data=await query(service,ctx,entity=entity)
        fields=list(sorted(visible_fields(entity,data['fields'])))[:6]
        obs=Observation(**execution.scope.model_dump(),observation_id='obs',run_id=execution.run_id,
            producer_node_id='node',source=QUERY_SOURCE,tool_name='query_banking',tool_version=1,data=data,
            created_at=datetime.now(timezone.utc),valid_until=datetime.now(timezone.utc)+timedelta(seconds=30))
        text=json.dumps({'kind':'bound_response','parts':[{'ref':{'observation_id':'obs','path':['items']},
            'display':'table','select':{'fields':fields}}]})
        rendered=render_response(text,{'obs':obs},ctx,execution,banking_enabled=True)
        assert rendered.binding_count==1 and rendered.observation_nodes==('node',)
        assert 'تاریخ داده آزمایشی' in rendered.content
        assert 'acct-' not in rendered.content and 'loan-' not in rendered.content and 'recipient-' not in rendered.content
        assert 'next_cursor' not in rendered.content
    run(scenario())


def test_nested_filter_relation_projection_and_multisort():
    async def scenario():
        _,ctx,reader,service=setup();_,rows=semantic_view(await reader.snapshot(ctx),ctx.customer_id)
        result=await query(service,ctx,entity='transactions',include=['account'],fields=['date','amount_toman','direction','account.alias'],
            filter={'op':'AND','children':[{'field':'account.alias','op':'EQ','value':'حساب حقوق'},
                {'op':'OR','children':[{'field':'amount_toman','op':'BETWEEN','value':[10_000,100_000]},
                                     {'field':'direction','op':'EQ','value':'CREDIT'}]}]},
            sort=[{'field':'amount_toman','direction':'DESC'},{'field':'date','direction':'ASC'}],limit=100)
        aid=next(a['account_id'] for a in rows['accounts'] if a['alias']=='حساب حقوق')
        expected=[r for r in rows['transactions'] if r['account_id']==aid and (10_000<=r['amount_toman']<=100_000 or r['direction']=='CREDIT')]
        expected.sort(key=lambda r:(-r['amount_toman'],r['date'],r['transaction_id']))
        assert result['items']==[{**{f:r[f] for f in ('date','amount_toman','direction')},'account.alias':'حساب حقوق'} for r in expected]
        assert result['page']['total_matches']==len(expected)
    run(scenario())


@pytest.mark.parametrize('op,value,count',[('EQ',12_000_000,1),('NE',12_000_000,2),('GT',50_000_000,1),
    ('GTE',25_000_000,2),('LT',25_000_000,1),('LTE',25_000_000,2),('IN',[12_000_000,80_000_000],2),
    ('BETWEEN',[12_000_000,25_000_000],2),('IS_NULL',None,0)])
def test_supported_comparison_operators(op,value,count):
    async def scenario():
        _,ctx,_,service=setup();result=await query(service,ctx,entity='accounts',fields=['alias','balance_toman'],
            filter={'field':'balance_toman','op':op,'value':value})
        assert result['count']==count and result['status']==('SUCCESS' if count else 'EMPTY')
    run(scenario())


def test_date_window_and_period_coverage_are_explicit_and_inclusive():
    async def scenario():
        _,ctx,_,service=setup()
        full=await query(service,ctx,entity='transactions',fields=['date'],limit=100)
        assert full['coverage']['accessible']=={'from':'2026-09-08','to':'2026-12-08'}
        assert full['coverage']['requested']==full['coverage']['effective']==full['coverage']['accessible']
        assert full['coverage']['calendar']=='GREGORIAN' and full['coverage']['timezone']=='UTC'
        assert full['items'][0]['date']=='2026-12-08' and full['items'][-1]['date']=='2026-09-08'
        clipped=await query(service,ctx,entity='transactions',period={'from':'2026-08-01','to':'2026-09-10'},fields=['date'],limit=100)
        assert clipped['coverage']['reason']=='PARTIAL_ACCESS_WINDOW'
        assert clipped['coverage']['effective']=={'from':'2026-09-08','to':'2026-09-10'}
        assert all('2026-09-08'<=r['date']<='2026-09-10' for r in clipped['items'])
        outside=await query(service,ctx,entity='transactions',period={'from':'2026-01-01','to':'2026-02-01'})
        assert outside['status']=='EMPTY' and outside['coverage']['reason']=='OUTSIDE_ACCESS_WINDOW'
        assert 'effective' not in outside['coverage'] and outside['coverage']['complete'] is False
        pred=await query(service,ctx,entity='transactions',fields=['date'],filter={'field':'date','op':'IN_PERIOD','value':['2026-12-03','2026-12-08']})
        assert [x['date'] for x in pred['items']]==['2026-12-08','2026-12-03']
        assert (await query(service,ctx,entity='installments'))['count']==5
    run(scenario())


@pytest.mark.parametrize('day,expected',[(date(2024,5,31),date(2024,2,29)),(date(2025,5,31),date(2025,2,28)),
                                        (date(2026,1,31),date(2025,10,31))])
def test_calendar_month_clipping(day,expected):
    assert subtract_months(day,3)==expected


def test_default_limit_stable_paging_and_exact_scope_bound_cursor():
    async def scenario():
        _,ctx,reader,service=setup();args={'entity':'transactions','fields':['transaction_id','date','direction'],
            'sort':[{'field':'direction','direction':'ASC'}]}
        first=await query(service,ctx,**args)
        assert first['count']==20 and first['page']['has_more'] and first['page']['offset']==0
        token=first['page']['next_cursor'];all_rows=list(first['items']);last=first
        while last['page']['has_more']:
            last=await query(service,ctx,**args,cursor=last['page']['next_cursor']);all_rows.extend(last['items'])
        assert len(all_rows)==first['page']['total_matches']==len({r['transaction_id'] for r in all_rows})
        assert all_rows== (await query(service,ctx,**args,limit=100))['items']
        assert last['page']['offset']>0 and 'next_cursor' not in last['page']
        for changed in [ctx.model_copy(update={'conversation_id':'other'}),ctx.model_copy(update={'customer_id':'other-owner'}),ctx.model_copy(update={'session_id':'another-session'})]:
            with pytest.raises(AccessDenied): await query(service,changed,**args,cursor=token)
        for bad in [token[:-1]+('a' if token[-1]!='a' else 'b'),'2.'+token.split('.')[1]]:
            with pytest.raises(AccessDenied): await query(service,ctx,**args,cursor=bad)
        with pytest.raises(AccessDenied): await query(service,ctx,**{**args,'fields':['date']},cursor=token)
        with pytest.raises(AccessDenied): await query(service,ctx,**args,limit=10,cursor=token)
        with pytest.raises(AccessDenied): await query(SemanticBankingService(reader),ctx,**args,cursor=token)
        reader.as_of=DAY-timedelta(days=1)
        with pytest.raises(AccessDenied): await query(service,ctx,**args,cursor=token)
    run(scenario())


def test_configurable_page_and_window_bounds():
    async def scenario():
        _,ctx,reader,_=setup();settings=V3Settings(transaction_window_months=1,query_default_page_size=4,query_max_page_size=8,query_inline_rows=3)
        service=SemanticBankingService(reader,settings=settings)
        data=await query(service,ctx,entity='transactions');assert data['count']==4
        assert data['coverage']['accessible']['from']=='2026-11-08'
        with pytest.raises(ValueError): await query(service,ctx,entity='transactions',limit=9)
    run(scenario())
    for kwargs in ({'transaction_window_months':4},{'query_max_page_size':101},{'query_max_page_size':5}, {'query_inline_rows':11}):
        with pytest.raises(ValidationError):V3Settings(**kwargs)


@pytest.mark.parametrize('args',[
    {'entity':'accounts','customer_id':'foreign'}, {'entity':'accounts','sql':'SELECT *'}, {'entity':'unknown'},
    {'entity':'accounts','fields':['password']}, {'entity':'accounts','fields':['alias','alias']},
    {'entity':'accounts','fields':['account.alias']}, {'entity':'cards','fields':['account.alias']},
    {'entity':'cards','include':['account','account']}, {'entity':'accounts','include':['cards']},
    {'entity':'cards','include':['account'],'fields':['account.unknown']},
    {'entity':'accounts','filter':{'field':'balance_toman','op':'GT','value':True}},
    {'entity':'accounts','filter':{'field':'balance_toman','op':'GT','value':1.5}},
    {'entity':'accounts','filter':{'field':'balance_toman','op':'GT','value':'500'}},
    {'entity':'accounts','filter':{'field':'balance_toman','op':'GT','value':-1}},
    {'entity':'accounts','filter':{'field':'balance_toman','op':'BETWEEN','value':[2,1]}},
    {'entity':'accounts','filter':{'field':'balance_toman','op':'IN','value':list(range(21))}},
    {'entity':'accounts','filter':{'field':'balance_toman','op':'GT','value':[1,2]}},
    {'entity':'accounts','filter':{'field':'alias','op':'GT','value':'حساب اصلی'}},
    {'entity':'accounts','filter':{'field':'alias','op':'EQ','value':'password: secret'}},
    {'entity':'accounts','filter':{'field':'account_id','op':'GT','value':'acct-test'}},
    {'entity':'accounts','filter':{'field':'status','op':'EQ','value':'unknown'}},
    {'entity':'accounts','filter':{'field':'balance_toman','op':'IS_NULL','value':5}},
    {'entity':'accounts','sort':[{'field':'account_id'}]},
    {'entity':'accounts','sort':[{'field':'alias'},{'field':'alias'}]},
    {'entity':'transactions','filter':{'field':'date','op':'EQ','value':'2026-02-30'}},
    {'entity':'transactions','period':{'from':'2026-12-08','to':'2026-12-07'}},
    {'entity':'transactions','period':{'from':'2026-02-30','to':'2026-03-01'}},
    {'entity':'accounts','period':{'from':'2026-01-01','to':'2026-02-01'}},
    {'entity':'accounts','limit':True}, {'entity':'accounts','limit':101}, {'entity':'accounts','limit':0},
    {'entity':'accounts','cursor':'fake'}, {'entity':'accounts','group_by':['alias']},
    {'entity':'accounts','filter':{'op':'OR','children':[]}},
    {'entity':'accounts','filter':{'op':'AND','children':[{'op':'AND','children':[{'op':'AND','children':[{'op':'AND','children':[{'field':'alias','op':'EQ','value':'x'}]}]}]}]}},
])
def test_invalid_query_contract_fails_closed(args):
    with pytest.raises(ValidationError): QueryArguments.model_validate(args)


def test_permissions_foreign_ids_and_foreign_snapshot_rejected_before_results():
    async def scenario():
        _,ctx,reader,service=setup();foreign=ctx.model_copy(update={'customer_id':'outsider'})
        data=await query(service,ctx,entity='accounts');aid=data['items'][0]['account_id']
        denied=ctx.model_copy(update={'permissions':frozenset({'conversation.read'})})
        expired=ctx.model_copy(update={'expires_at':datetime.now(timezone.utc)-timedelta(seconds=1)})
        for unauth in (denied,expired,ctx.model_copy(update={'authenticated':False}),ctx.model_copy(update={'environment':'PRODUCTION'})):
            with pytest.raises(AccessDenied):await service.catalog(unauth,DescribeArguments())
            with pytest.raises(AccessDenied):await query(service,unauth,entity='accounts')
        for owner in (foreign,):
            with pytest.raises(AccessDenied):await query(service,owner,entity='transactions',filter={'op':'OR','children':[
                {'field':'direction','op':'EQ','value':'CREDIT'},{'field':'account_id','op':'NE','value':aid}]})
            with pytest.raises(AccessDenied):await query(service,owner,entity='cards',include=['account'],filter={'field':'account.account_id','op':'IN','value':[aid]})
        class ForeignReader:
            async def snapshot(self,context):return await reader.snapshot(foreign)
        with pytest.raises(StorageUnavailable):await query(SemanticBankingService(ForeignReader()),ctx,entity='accounts')
        with pytest.raises(ValueError):await query(service,ctx,entity='transactions',filter={'field':'account_id','op':'EQ','value':{'observation_id':'foreign','path':['items',0,'account_id']}})
    run(scenario())


def test_query_result_contract_rejects_bad_types_counts_and_coverage():
    async def scenario():
        _,ctx,_,service=setup();data=await query(service,ctx,entity='transactions',fields=['date','amount_toman'],limit=2)
        for change in ({'count':1},{'entity':'accounts'},{'status':'EMPTY'}, {'coverage':{**data['coverage'],'complete':True}},
                       {'page':{**data['page'],'has_more':False}}, {'items':[{**data['items'][0],'amount_toman':True},data['items'][1]]},
                       {'items':[{**data['items'][0],'date':'2024-01-01'},data['items'][1]]}):
            with pytest.raises(ValidationError):QueryResult.model_validate({**data,**change})
    run(scenario())


class SemanticScript:
    def __init__(self,*steps): self.steps=list(steps);self.requests=[]
    async def infer(self,messages,tools):
        self.requests.append((deepcopy(messages),deepcopy(tools)))
        step=self.steps.pop(0)
        return step(messages) if callable(step) else step


def last_observation(messages): return json.loads(messages[-1]['content'])


def bind_table(observation_id,fields):
    return Reply(json.dumps({'kind':'bound_response','parts':[{'ref':{'observation_id':observation_id,'path':['items']},'display':'table','select':{'fields':fields}}]}))


def test_agent_catalog_query_full_page_binding_and_compact_native_context():
    async def scenario():
        execution,ctx,reader,_=setup();events=[]
        fields=['date','direction','amount_toman','account.alias'];args={'entity':'transactions','include':['account'],'fields':fields}
        provider=SemanticScript(Reply('',(native('describe_banking_catalog',{'entity':'transactions'}),)),
            Reply('',(native('query_banking',args),)),lambda m:bind_table(last_observation(m)['observation_id'],fields))
        async def record(k,p):events.append((k,p))
        answer=await execute(provider,SETTINGS.model_copy(update={'capture':True}),execution,[],record,ctx,banking_registry(reader))
        obs=[p['observation'] for k,p in events if k=='OBSERVATION_CREATED']
        assert len(obs)==2 and obs[-1]['data']['count']==20 and len(obs[-1]['data']['items'])==20
        wire=last_observation(provider.requests[-1][0])['data']
        assert 1<=wire['inline_count']<=10 and wire['page_rows_omitted']==20-wire['inline_count']
        assert len([line for line in answer.splitlines() if line.startswith('|')])==22
        assert 'صورت‌حساب کامل نیست' in answer and 'رکورد منطبق' in answer
        assert all(p['context_bytes']<=SETTINGS.num_ctx-SETTINGS.max_output_tokens for k,p in events if k=='INFERENCE_STARTED')
        assert project(events)['nodes'][-1]['status']=='SUCCESS'
    run(scenario())


def test_agent_reference_to_legacy_id_then_generic_query_and_cursor_reference():
    async def scenario():
        execution,ctx,reader,_=setup();events=[]
        def first_page(m):
            obs=last_observation(m)
            return Reply('',(native('query_banking',{'entity':'transactions','fields':['date','amount_toman'],'limit':3,
                'filter':{'field':'account_id','op':'EQ','value':{'observation_id':obs['observation_id'],'path':['items',1,'account_id']}}}),))
        def next_page(m):
            previous=last_observation(m);account=next(json.loads(x['content']) for x in m if x.get('tool_name')=='list_accounts')
            return Reply('',(native('query_banking',{'entity':'transactions','fields':['date','amount_toman'],'limit':3,
                'filter':{'field':'account_id','op':'EQ','value':{'observation_id':account['observation_id'],'path':['items',1,'account_id']}},
                'cursor':{'observation_id':previous['observation_id'],'path':['page','next_cursor']}}),))
        provider=SemanticScript(Reply('',(native('list_accounts'),)),first_page,next_page,
            lambda m:bind_table(last_observation(m)['observation_id'],['date','amount_toman']))
        async def record(k,p):events.append((k,p))
        answer=await execute(provider,SETTINGS,execution,[],record,ctx,banking_registry(reader))
        observations=[p['observation'] for k,p in events if k=='OBSERVATION_CREATED']
        assert observations[-1]['data']['page']['offset']==3
        assert len(observations[-1]['parent_observations'])==2
        assert observations[-1]['data']['items']!=observations[-2]['data']['items']
        assert 'رکورد منطبق' in answer
        assert project(events)['nodes'][-1]['status']=='SUCCESS'
    run(scenario())


def test_semantic_response_repair_and_no_raw_internal_id_or_cursor_binding():
    async def scenario():
        execution,ctx,reader,_=setup();events=[]
        class Repair(SemanticScript):
            async def finalize(self,messages,schema):
                obs=last_observation(messages);self.schema=schema
                return bind_table(obs['observation_id'],['alias','balance_toman'])
        provider=Repair(Reply('',(native('query_banking',{'entity':'accounts'}),)),Reply('موجودی ۹۹ میلیون تومان است.'))
        async def record(k,p):events.append((k,p))
        answer=await execute(provider,SETTINGS,execution,[],record,ctx,banking_registry(reader))
        assert '۸۰٬۰۰۰٬۰۰۰ تومان' in answer and '۹۹ میلیون' not in answer
        assert sum(k=='TOOL_COMPLETED' for k,p in events)==1
        assert any(p.get('phase')=='RESPONSE_REPAIR' for k,p in events if k=='INFERENCE_STARTED')
        data=next(p['observation'] for k,p in events if k=='OBSERVATION_CREATED')
        obs=Observation(**execution.scope.model_dump(),**data)
        assert not safe_text(obs.data['items'][0]['account_id'])
        for path in (['items',0,'account_id'],['page','next_cursor']):
            proposal=json.dumps({'kind':'bound_response','parts':[{'ref':{'observation_id':obs.observation_id,'path':path}}]})
            with pytest.raises(ProviderError):render_response(proposal,{obs.observation_id:obs},ctx,execution,banking_enabled=True)
    run(scenario())


def test_scoped_http_catalog_query_pagination_no_inference(monkeypatch,agent_repo):
    reader=MockBankingReader(DAY)
    monkeypatch.setattr(agent_runtime, 'build_banking_provider', lambda repo: agent_runtime.BankingProvider(reader))
    env={**ENV,'NIUSHA_V3_AGENT_ENABLED':'true','NIUSHA_V3_INTELLIGENCE_PROVIDER':'mock','NIUSHA_V3_MOCK_BANKING_ENABLED':'true'}
    with client(app_for(monkeypatch,env=env)) as c:
        h=c.get('/api/v3/health').json();assert h['milestone']=='M15' and h['semantic_query_available']
        establish(c);a,b=create(c),create(c)
        path='/api/v3/conversations/'+a['conversation_id']+'/semantic-banking';other='/api/v3/conversations/'+b['conversation_id']+'/semantic-banking'
        catalog=c.get(path+'/catalog?entity=cards');assert catalog.status_code==200,catalog.text
        args={'entity':'transactions','fields':['date','amount_toman'],'limit':5}
        r=c.post(path+'/query',json=args);assert r.status_code==200,r.text
        assert r.json()['count']==5
        cursor=r.json()['page']['next_cursor']
        n=c.post(path+'/query',json={**args,'cursor':cursor});assert n.status_code==200,n.text
        assert n.json()['page']['offset']==5
        assert c.post(other+'/query',json={**args,'cursor':cursor}).status_code==404
        assert c.post(path+'/query',json={**args,'customer_id':'foreign'}).status_code==422
        assert c.get(path+'/catalog?entity=cards&customer_id=foreign').status_code==422
        assert c.post(path+'/query?customer_id=foreign',json=args).status_code==422
        c.cookies.clear();assert c.post(path+'/query',json=args).status_code==401
        establish(c);create(c);assert c.post(path+'/query',json=args).status_code==404
        assert c.get(path+'/catalog').status_code==404


def test_lab_markup_and_health_are_safe():
    root=Path(__file__).resolve().parents[2]
    html=(root/'app/v3/api/playground.html').read_text('utf-8');js=(root/'static/v3/playground.js').read_text('utf-8')
    assert 'Semantic Query Lab' in html and 'v3-semantic-next' in html
    assert 'semantic_query_available' in js and 'M05' in js
    assert 'innerHTML' not in js and "semanticJSON.textContent=JSON.stringify" in js
    assert 'serial===semanticSerial&&current===generation' in js
