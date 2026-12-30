"""M09 informational contracts, renderer, safe finalization and persistence."""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4
import shutil

import pytest
from pydantic import ValidationError
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry
from app.v3.application.banking.fixtures import MockBankingReader, PERMISSION
from app.v3.application.computation.contracts import AnalysisArguments, ResolvedArithmetic
from app.v3.application.computation.engine import ComputationService, calculate
from app.v3.application.contracts import Message, Observation, Response, RunStatus, ConversationState
from app.v3.domain.queries.catalog import COMPUTE_SOURCE, QUERY_SOURCE
from app.v3.domain.queries.contracts import QueryArguments
from app.v3.application.data_access.service import SemanticBankingService
from app.v3.infrastructure.llm.provider import Reply, ProviderError
from app.v3.application.responses.binding import render_response
from app.v3.application.responses.finalization import response_schema, verified_fallback
from app.v3.composition.agent_runtime import AgentRuntime
from app.v3.domain.security.context import Session
from app.v3.application.state.memory import MemorySession, TaskChange
from test_m04_tools_graph import SETTINGS, DAY, banking_context, native, project
from test_m04_response_binding import evidence, render, bound, ref, text
from test_m03_agent import AgentRepository, agent_repo
from test_m02_postgres_integration import settings, principal, make_chat, run as run_real
from test_m07_state_memory import run_turn
from test_m06_computation import scalar
from test_m02_conversations import app_for, client, establish, create, ENV


def collection(obs='accounts-obs', display='table', fields=('alias','balance_toman'), **select):
    return {**ref(obs,'items'),'display':display,'select':{'fields':list(fields),**select}}


def envelope(rendered,run):
    return Response(**run.scope.model_dump(),response_id=uuid4().hex,run_id=run.run_id,origin='HYBRID',
                    created_at=datetime.now(timezone.utc),blocks=rendered.blocks,binding_refs=rendered.binding_refs)


def obs(run,data,key='semantic'):
    now=datetime.now(timezone.utc)
    return Observation(**run.scope.model_dump(),observation_id=key,run_id=run.run_id,producer_node_id=key+'-node',
        source=data['source'],tool_name='compute_banking' if data['source']==COMPUTE_SOURCE else 'query_banking',
        tool_version=1,data=data,created_at=now,valid_until=now+timedelta(seconds=30))


@pytest.mark.parametrize('display', ['table','list','key_value','collapsible','bar','line'])
def test_same_authoritative_rows_in_all_collection_components(display,evidence):
    result=render(bound(collection(display=display,sort_by='balance_toman',descending=True)),evidence)
    b=result.blocks[0]; expected=['حساب پس انداز','حساب اصلی','حساب حقوق']
    assert result.displayed_rows[0].indices==(2,0,1)
    if display in ('bar','line'):
        assert b.type=='chart' and b.chart_type==display and [p.label for p in b.points]==expected
        assert [p.number for p in b.points]==['80000000','25000000','12000000'] and 'تومان' in b.y_label
        assert b.points[0].value=='۸۰٬۰۰۰٬۰۰۰ تومان'
    else:
        assert b.type==display and [r[0] for r in b.rows]==expected
        assert b.rows[0][1]=='۸۰٬۰۰۰٬۰۰۰ تومان'
    assert result.binding_refs[0].path==('items',)
    assert 'acct-' not in result.content
    response=envelope(result,evidence[0]);assert Response.model_validate_json(response.model_dump_json())==response


def test_mixed_heading_summary_metric_divider_and_inline(evidence):
    result=render(bound({'text':'گزارش موجودی','display':'heading'},
        {'text':'نتیجه بر اساس داده آزمایشی است.','display':'summary'},
        {**ref('accounts-obs','items',0,'balance_toman'),'display':'metric'},
        {'display':'divider'}, text('تعداد حساب‌ها: '),ref('accounts-obs','count')),evidence)
    assert [b.type for b in result.blocks]==['heading','summary','metric','divider','text']
    assert result.blocks[2].label=='حساب اصلی — موجودی (تومان)'
    assert result.blocks[2].value=='۲۵٬۰۰۰٬۰۰۰ تومان' and result.blocks[-1].content=='تعداد حساب‌ها: ۳'
    assert result.binding_count==2 and len(result.binding_refs)==2


@pytest.mark.parametrize('proposal', [
    collection(display='bar',fields=('balance_rial','balance_toman')),
    collection(display='line',fields=('alias','status')),
    collection(display='bar',fields=('alias','account_id')),
    collection(display='bar',fields=('alias','balance_toman','status')),
    collection(display='key_value',fields=('alias',)),
    {**ref('accounts-obs','items',0,'balance_toman'),'display':'progress'},
    {**ref('accounts-obs','items',0,'account_id'),'display':'metric'},
    {**ref('accounts-obs','items',0,'balance_toman'),'display':'metric','value':999},
    {**collection(display='bar'),'points':[{'label':'x','number':'999'}]},
    {'text':'اجرا','display':'confirmation'},
    {'display':'divider','callback':'execute'},
    {'text':'عنوان ۱۲','display':'heading'},
    {'text':'   ','display':'heading'},
    {'text':'OTP: ۱۲۳۴','display':'summary'},
])
def test_invalid_components_literals_and_callbacks_are_rejected(proposal,evidence):
    with pytest.raises(ProviderError):
        render(bound(proposal,ref('accounts-obs','count')),evidence)


@pytest.mark.parametrize('change',[{'customer_id':'foreign'},{'conversation_id':'foreign'}, {'run_id':'foreign'}, {'observation_id':'different'}])
def test_component_binding_and_repair_schema_scope(change,evidence):
    run,ctx,observations=evidence
    bad=observations['accounts-obs'].model_copy(update=change)
    with pytest.raises(ProviderError):render(bound(collection(display='bar')),(run,ctx,{'accounts-obs':bad}))
    with pytest.raises(ProviderError):response_schema({'accounts-obs':bad},ctx,run)


def test_chart_paging_and_exact_coverage():
    async def scenario():
        run,ctx=banking_context();svc=SemanticBankingService(MockBankingReader(DAY))
        data=await svc.query(ctx,QueryArguments(entity='transactions',fields=['date','amount_toman'],limit=3))
        o=obs(run,data);r=render_response(bound(collection(o.observation_id,'line',('date','amount_toman'),limit=2)),{o.observation_id:o},ctx,run,banking_enabled=True)
        assert len(r.blocks[0].points)==2 and r.displayed_rows[0].indices==(0,1)
        assert 'صورت‌حساب کامل نیست' in r.content and 'بخشی از رکوردهای صفحه' in r.content and 'رکورد منطبق' in r.content
        assert 'next_cursor' not in r.content and 'txn-' not in r.content
        assert r.blocks[0].points[0].number==str(data['items'][0]['amount_toman'])
    asyncio.run(scenario())


def test_empty_and_outside_window_chart_is_text_not_invented_zero():
    async def scenario():
        run,ctx=banking_context();svc=SemanticBankingService(MockBankingReader(DAY))
        data=await svc.query(ctx,QueryArguments(entity='transactions',fields=['date','amount_toman'],period={'from':'2025-01-01','to':'2025-01-31'}))
        o=obs(run,data);r=render_response(bound(collection(o.observation_id,'bar',('date','amount_toman'))),{o.observation_id:o},ctx,run,banking_enabled=True)
        assert all(b.type=='text' for b in r.blocks) and 'خارج از محدوده دسترسی' in r.content
        assert not r.displayed_rows[0].indices
    asyncio.run(scenario())


@pytest.mark.parametrize('a,b,display,ok',[ (1,3,'progress',True),(4,3,'progress',False),(1,0,'progress',False),(1,0,'metric',True)])
def test_progress_only_from_bounded_ratio_and_undefined_not_zero(a,b,display,ok):
    run,ctx=banking_context();data=calculate(ctx,ResolvedArithmetic(operation='DIVIDE',left=scalar(a),right=scalar(b)))
    o=obs(run,data);proposal=bound({**ref(o.observation_id,'items',0,'result_ratio'),'display':display})
    if not ok:
        with pytest.raises(ProviderError):render_response(proposal,{o.observation_id:o},ctx,run,banking_enabled=True)
    else:
        r=render_response(proposal,{o.observation_id:o},ctx,run,banking_enabled=True)
        assert r.blocks[0].type==display
        if display=='progress':assert r.blocks[0].basis_points==3333 and r.blocks[0].value=='۰٫۳۳۳۳۳۳'
        else: assert 'تعریف‌نشده' in r.blocks[0].value


class FallbackProvider:
    def __init__(self, *, kind='compute', failure='literal', staged=False):
        self.kind=kind;self.failure=failure;self.staged=staged;self.inferences=0;self.finalizations=0
    async def infer(self,messages,tools):
        self.inferences+=1
        if self.staged and self.inferences==1:
            return Reply('',(native('propose_task_change',{'action':'CREATE','goal':'پیگیری حساب حقوق'}),))
        if self.inferences==1+int(self.staged):
            if self.kind=='compute':return Reply('',(native('compute_banking',{'query':{'entity':'accounts'},'operation':'SUM','field':'balance_rial'}),))
            return Reply('',(native('list_accounts'),))
        return Reply('{"kind":"bound_response","parts":[') # malformed first proposal
    async def finalize(self,messages,schema):
        self.finalizations+=1
        o=json.loads(messages[-1]['content'])
        if self.kind=='chart':
            return Reply(bound(collection(o['observation_id'],'bar',('alias','status'))))
        oid=o['observation_id'] if self.failure!='unknown' else 'unknown-observation'
        if self.failure=='sensitive':return Reply(bound(text('OTP: ۱۲۳۴'),ref(oid,'items',0,'result_toman')))
        return Reply(bound(text('مبلغ ۹۹۹ تومان است.'),ref(oid,'items',0,'result_toman')))


@pytest.mark.parametrize('failure',['literal','unknown','sensitive'])
def test_regression_sum_malformed_then_literal_repair(failure):
    async def scenario():
        run,ctx=banking_context();events=[];p=FallbackProvider(failure=failure)
        async def record(k,v):events.append((k,v))
        call=execute(p,SETTINGS.model_copy(update={'capture':True,'tool_catalog_mode':'hybrid'}),run,[],record,ctx,
            banking_registry(MockBankingReader(DAY)),return_rendered=True)
        if failure!='literal':
            with pytest.raises(ProviderError):await call
            assert not any(k=='RESPONSE_VALIDATED' for k,_ in events)
        else:
            result=await call
            assert result.fallback and result.mode=='VERIFIED_EVIDENCE_FALLBACK'
            assert '۱۱۷٬۰۰۰٬۰۰۰ تومان' in result.content and 'پاسخ کامل تولیدشده تأیید نشد' in result.content
            assert '۹۹۹' not in result.content and 'مبلغ ۹۹۹' not in json.dumps(events,ensure_ascii=False)
            assert project(events)['nodes'][-1]['status']=='SUCCESS'
            assert [v['response_mode'] for k,v in events if k=='RESPONSE_VALIDATED']==['VERIFIED_EVIDENCE_FALLBACK']
        assert (p.inferences,p.finalizations)==(2,1) and sum(k=='TOOL_STARTED' for k,_ in events)==1
    asyncio.run(scenario())


def test_chart_fallback_validates_same_fields_and_never_uses_invalid_ref(evidence):
    run,ctx,observations=evidence
    result=verified_fallback(bound(collection(display='bar',fields=('alias','status'))),observations,ctx,run,'INVALID_RESPONSE_BINDING')
    assert result.fallback and result.blocks[-1].type=='table'
    assert verified_fallback(bound(collection('unknown','bar',('alias','status'))),observations,ctx,run,'INVALID_RESPONSE_BINDING') is None
    assert verified_fallback(bound(collection(display='bar',fields=('alias','account_id'))),observations,ctx,run,'INVALID_RESPONSE_BINDING') is None


@pytest.mark.parametrize('mode',['compute','chart'])
def test_fallback_runtime_snapshot_and_task_rollback(mode):
    async def scenario():
        repo=AgentRepository();_,base=banking_context();owner=Session(**base.model_dump(exclude={'conversation_id'}));_,ctx=await make_chat(repo,owner);_,other=await make_chat(repo,owner)
        p=FallbackProvider(kind=mode,staged=True)
        runtime=AgentRuntime(SETTINGS.model_copy(update={'capture':False,'tool_catalog_mode':'full'}),repo,p,bank=MockBankingReader(DAY))
        await runtime.start()
        try: run=await run_turn(runtime,repo,ctx,'پیگیری حساب حقوق')
        finally: await runtime.close()
        assert run.status==RunStatus.COMPLETED and run.termination_reason=='VERIFIED_EVIDENCE_FALLBACK'
        memory=(await repo.state(ctx)).memory;assert not memory.task_records
        if mode=='chart':assert len(memory.presentations)==1 and len(memory.presentations[0].rows)==3
        response=next(m for m in await repo.messages(ctx,100) if m.role=='assistant')
        assert response.response.origin=='BACKEND' and response.response.binding_refs and response.response_id==response.response.response_id
        assert await repo.messages(other,100)==[]
        terminal=next(e for e in await repo.events(ctx,run_id=run.run_id) if e.type=='RUN_COMPLETED')
        assert terminal.payload['response']==response.response.model_dump(mode='json')
        assert not any(e.type=='LLM_INPUT_CAPTURED' for e in await repo.events(ctx,run_id=run.run_id))
    asyncio.run(scenario())


def test_snapshot_envelope_rejects_cross_scope_invalid_block_and_sensitive_text(evidence):
    run,ctx,_=evidence;res=envelope(render(bound(collection()),evidence),run)
    kwargs=dict(**run.scope.model_dump(),message_id='msg',role='assistant',content='متن تاریخی',created_at=datetime.now(timezone.utc),run_id=run.run_id,response_id=res.response_id)
    Message(**kwargs,response=res)
    for change in ({'customer_id':'foreign'},{'conversation_id':'foreign'},{'run_id':'foreign'},{'response_id':'foreign'}):
        with pytest.raises(ValidationError):Message(**kwargs,response=res.model_copy(update=change))
    for block in ({'type':'confirmation','content':'execute'},{'type':'text','content':'OTP: 1234'},
                  {'type':'chart','chart_type':'bar','x_label':'x','y_label':'y','points':[{'label':'x','value':'1','number':'Infinity'}]},
                  {'type':'table','headers':['a','b'],'rows':[['x']]}):
        with pytest.raises(ValidationError):Response.model_validate({**res.model_dump(),'blocks':[block]})


def test_real_postgres_m09_snapshot_scope_restart_and_atomicity(settings):
    from app.v3.composition.postgres import PostgresRepository
    from app.v3.storage.migrate import migrate
    from app.v3.application.ports.storage import NotFound
    async def scenario():
        cfg=settings.model_copy(update={'agent_enabled':True,'mock_banking_enabled':True,'intelligence_provider':'mock','capture':False,'tool_catalog_mode':'hybrid'})
        await migrate(cfg);repo=PostgresRepository(cfg);_,owner=await principal(repo);owner=owner.model_copy(update={'permissions':owner.permissions|PERMISSION});_,ctx=await make_chat(repo,owner);_,other=await make_chat(repo,owner)
        rt=AgentRuntime(cfg,repo,FallbackProvider(),bank=MockBankingReader(DAY));await rt.start()
        try: run=await run_turn(rt,repo,ctx,'مجموع موجودی حساب‌ها')
        finally: await rt.close()
        reopened=PostgresRepository(cfg);assert (await reopened.get_run(ctx,run.run_id)).status==RunStatus.COMPLETED
        item=next(m for m in await reopened.messages(ctx,100) if m.role=='assistant');assert item.response and item.response.binding_refs
        terminal=next(e for e in await reopened.events(ctx,run_id=run.run_id) if e.type=='RUN_COMPLETED')
        assert terminal.payload['response']==item.response.model_dump(mode='json')
        assert await reopened.messages(other,100)==[]
        with pytest.raises(NotFound):await reopened.get_run(other,run.run_id)
    run_real(scenario())


def test_browser_renders_snapshot_and_does_not_execute_markup(evidence):
    pw=pytest.importorskip('playwright.sync_api');chromium=shutil.which('chromium')
    if not chromium:pytest.skip('Optional system Chromium is not installed')
    root=Path(__file__).resolve().parents[2];source=(root/'static/v3/playground.js').read_text('utf-8')
    js=source[source.index('function jalaliDate('):source.index('function renderList()')]+source[source.index('function chartHasExplicitTable('):source.index('function renderMessages(')]
    rendered=render(bound({'text':'گزارش','display':'heading'},collection(display='bar'),collection(display='line'),
        {**ref('accounts-obs','count'),'display':'metric'},collection(display='collapsible'),text('<img src=x onerror=alert()>')),evidence)
    payload=envelope(rendered,evidence[0]).model_dump(mode='json')
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page();page.set_content('<article id="root"></article>');page.add_script_tag(content=js)
            assert page.evaluate('r=>renderResponseSnapshot(document.getElementById("root"),r)',payload)
            assert page.locator('.response-chart svg').count()==2
            assert page.locator('.response-chart table tbody tr').count()==6
            assert page.locator('details[open] tbody tr').count()==3
            assert page.locator('#root img').count()==0 and '<img src=x' in page.locator('#root').inner_text()
            assert page.locator('.response-metric strong').inner_text()=='۳'
            page.locator('#root').evaluate('(e)=>e.replaceChildren()')
            payload['component_version']=999
            assert not page.evaluate('r=>renderResponseSnapshot(document.getElementById("root"),r)',payload)
            assert page.locator('#root').inner_text()==''
        finally: browser.close()
