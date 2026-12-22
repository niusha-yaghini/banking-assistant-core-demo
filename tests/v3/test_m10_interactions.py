"""M10 typed interactions, zero-inference continuation, isolation and UI."""
import asyncio
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError
from app.v3.application.agent.loop import execute
from app.v3.application.contracts import InteractionSpec, Response, RunStatus, ExecutionOwner, TextBlock
from app.v3.application.interactions.service import (EventBody, InvalidInteraction, proposal, resolve,
    fingerprint, historical_text, TTL)
from app.v3.infrastructure.llm.provider import Reply, ProviderError
from app.v3.application.context.initial import context_messages
from app.v3.application.ports.storage import VersionConflict, NotFound
from app.v3.composition.agent_runtime import AgentRuntime
from app.v3.composition import agent_runtime
from test_m03_agent import make_run, Scripted, AgentRepository, agent_repo, SETTINGS, agent_app
from test_m02_conversations import app_for, client, establish, create, ENV
from test_m04_response_binding import evidence
from test_m02_postgres_integration import settings, principal, make_chat, run as run_real

NOW=lambda: datetime.now(timezone.utc)

def raw(kind='single_select',continuation='collect',**kw):
    spec={'kind':kind,'prompt':'شیوه نمایش را انتخاب کنید','continuation':continuation,**kw}
    if kind in ('single_select','multi_select','action_buttons') and 'options' not in spec:spec['options']=['جدول','فهرست']
    return json.dumps({'kind':'interaction','spec':spec},ensure_ascii=False)

def issued(**kw):
    run,ctx=make_run()
    return proposal(raw(**kw),allowed=True,observations={},context=ctx,run=run)

def event(block,**kw):
    return EventBody(client_event_id='event-a',expected_version=7,revision=block.revision,**kw)

@pytest.mark.parametrize('kind',['single_select','multi_select','action_buttons'])
def test_selection_backend_ids_and_display_order(kind):
    b=issued(kind=kind);assert b.options[0].option_id!=b.options[0].label
    assert b.interaction_id!=issued(kind=kind).interaction_id
    selected=[b.options[-1].option_id,b.options[0].option_id] if kind=='multi_select' else [b.options[0].option_id]
    result=resolve(b,event(b,selected=selected),'درخواست اصلی',NOW())
    assert result.owner==ExecutionOwner.BACKEND and 'جدول' in result.display
    if kind=='multi_select':assert result.display.index('جدول')<result.display.index('فهرست')
    assert b.interaction_id not in result.display and b.options[0].option_id not in result.display

@pytest.mark.parametrize('change',[{'selected':['forged']},{'selected':[]},{'values':{'bad':'x'}}, {'selected':['forged'],'values':{'bad':1}}])
def test_invalid_selection_never_dispatches(change):
    b=issued()
    with pytest.raises(InvalidInteraction):resolve(b,event(b,**change),'درخواست',NOW())


def test_single_multi_cardinality_and_duplicate_ids():
    b=issued()
    with pytest.raises(InvalidInteraction):resolve(b,event(b,selected=[o.option_id for o in b.options]),'درخواست',NOW())
    with pytest.raises(ValidationError):event(b,selected=[b.options[0].option_id]*2)
    with pytest.raises(ValidationError):event(b,action='cancel',selected=[b.options[0].option_id])

@pytest.mark.parametrize('kind,field,value,expected',[
    ('text_input',{'kind':'text','label':'توضیح'},'نمونه','نمونه'),
    ('amount_input',{'kind':'amount','label':'بودجه فرضی','unit':'TOMAN'},12000000,'12,000,000 تومان'),
    ('amount_input',{'kind':'amount','label':'بودجه فرضی','unit':'IRR'},12000,'12,000 ریال'),
    ('date_input',{'kind':'date','label':'تاریخ'},'2026-12-08','2026-12-08'),
    ('date_range_input',{'kind':'date_range','label':'بازه'}, {'start':'2026-12-01','end':'2026-12-08'},'2026-12-01 تا 2026-12-08')])
def test_typed_values_and_agent_reentry_preserve_original(kind,field,value,expected):
    b=issued(kind=kind,fields=[field],continuation='agent')
    result=resolve(b,event(b,values={b.fields[0].field_id:value}),'هدف اصلی کاربر',NOW())
    assert result.owner==ExecutionOwner.AGENT and result.request.startswith('هدف اصلی کاربر') and expected in result.request
    run,_=make_run();run=run.model_copy(update={'original_request':result.request,'interaction_ref':b.interaction_id})
    assert context_messages([],run,SETTINGS,[])[-1]['content']==result.request

@pytest.mark.parametrize('field,value',[
    ({'kind':'amount','label':'مبلغ','unit':'IRR'},True),({'kind':'amount','label':'مبلغ','unit':'IRR'},'1000'),
    ({'kind':'amount','label':'مبلغ','unit':'IRR'},1.5),({'kind':'amount','label':'مبلغ','unit':'IRR'},0),
    ({'kind':'amount','label':'مبلغ','unit':'IRR'},10**12+1),({'kind':'date','label':'تاریخ'},'2026-02-30'),
    ({'kind':'date','label':'تاریخ'},'20261208'),({'kind':'date','label':'تاریخ'},'2200-01-01'),
    ({'kind':'date_range','label':'بازه'},{'start':'2026-12-08','end':'2026-12-01'}),
    ({'kind':'date_range','label':'بازه'},{'start':'2026-12-01','end':'2026-12-08','extra':1}),
    ({'kind':'text','label':'توضیح'},'OTP: 1234'),({'kind':'text','label':'توضیح'},'1234567890'),
    ({'kind':'text','label':'توضیح'},''),({'kind':'text','label':'توضیح'},'a'*481)])
def test_reject_invalid_typed_values(field,value):
    b=issued(kind='form',fields=[field]);
    with pytest.raises(InvalidInteraction):resolve(b,event(b,values={b.fields[0].field_id:value}),'درخواست',NOW())


def test_sparse_form_no_clear_and_expiry_revision_cancel():
    b=issued(kind='form',fields=[{'kind':'text','label':'الزامی'},{'kind':'text','label':'اختیاری','required':False}])
    values={b.fields[0].field_id:'نمونه'};body=event(b,values=values)
    assert 'اختیاری' not in resolve(b,body,'درخواست',NOW()).display
    with pytest.raises(InvalidInteraction):resolve(b,event(b,values={b.fields[1].field_id:'نمونه'}),'درخواست',NOW())
    with pytest.raises(InvalidInteraction):resolve(b,event(b,values={**values,'unknown':'x'}),'درخواست',NOW())
    with pytest.raises(VersionConflict):resolve(b,body,'درخواست',b.expires_at)
    with pytest.raises(VersionConflict):resolve(b,body.model_copy(update={'revision':1}),'درخواست',NOW())
    assert resolve(b,event(b,action='cancel'),'درخواست',NOW()).owner==ExecutionOwner.BACKEND
    assert fingerprint(b.interaction_id,body)==fingerprint(b.interaction_id,body.model_copy(update={'expected_version':99}))
    assert fingerprint(b.interaction_id,body)!=fingerprint(b.interaction_id,body.model_copy(update={'values':{b.fields[0].field_id:'تغییر'}}))

@pytest.mark.parametrize('spec',[
    {'kind':'confirmation','prompt':'تأیید','options':['بله']},
    {'kind':'single_select','prompt':'انتخاب','options':['الف'],'callback':'transfer'},
    {'kind':'single_select','prompt':'انتخاب','options':['الف'],'interaction_id':'model-id'},
    {'kind':'single_select','prompt':'انتخاب','options':['الف','الف']},
    {'kind':'single_select','prompt':'انتخاب','options':[]},
    {'kind':'single_select','prompt':'رمز را وارد کن','options':['الف']},
    {'kind':'text_input','prompt':'وارد کنید','fields':[{'kind':'text','label':'شماره کارت'}]},
    {'kind':'amount_input','prompt':'بودجه','fields':[{'kind':'amount','label':'مبلغ'}]},
    {'kind':'date_input','prompt':'تاریخ','fields':[{'kind':'text','label':'توضیح'}]},
    {'kind':'form','prompt':'اطلاعات','fields':[{'kind':'text','label':'توضیح','unit':'IRR'}]},
    {'kind':'form','prompt':'اطلاعات','fields':[{'kind':'text','label':'توضیح','required':1}]},
    {'kind':'single_select','prompt':'انتخاب','options':['الف'],'continuation':'execute_payment'}])
def test_invalid_proposals_fail_closed(spec):
    run,ctx=make_run()
    with pytest.raises(ProviderError):proposal(json.dumps({'kind':'interaction','spec':spec}),allowed=True,observations={},context=ctx,run=run)


def test_bank_evidence_not_replaced_by_unbound_interaction(evidence):
    run,ctx,observations=evidence
    with pytest.raises(ProviderError):proposal(raw(),allowed=True,observations=observations,context=ctx,run=run)
    with pytest.raises(ProviderError):proposal(raw(),allowed=False,observations={},context=ctx,run=run)


def test_snapshot_scope_and_exact_refs():
    b=issued();run,_=make_run();r=Response(**run.scope.model_dump(),response_id='r',run_id=run.run_id,origin='HYBRID',created_at=NOW(),blocks=(b,),interaction_refs=(b.interaction_id,))
    assert Response.model_validate_json(r.model_dump_json())==r
    assert 'جدول' in historical_text(b) and b.interaction_id not in historical_text(b)
    for refs in [[],['foreign'],[b.interaction_id,'extra']]:
        with pytest.raises(ValidationError):Response.model_validate({**r.model_dump(),'interaction_refs':refs})


def test_agent_proposal_is_final_not_a_tool():
    async def scenario():
        run,ctx=make_run();events=[];provider=Scripted(Reply(raw(),()))
        async def record(kind,payload):events.append((kind,payload))
        rendered=await execute(provider,SETTINGS,run,[],record,ctx,return_rendered=True,allow_interactions=True)
        assert rendered.interaction_refs and rendered.mode=='INTERACTION' and len(provider.requests)==1
        assert events[-1][1]['stop_reason']=='PENDING_INTERACTION'
        assert not any(k=='TOOL_COMPLETED' for k,_ in events)
        assert 'interaction' in provider.requests[0][0]['content']
    asyncio.run(scenario())


def test_http_zero_inference_retry_and_scope(monkeypatch,agent_repo):
    provider=Scripted(Reply(raw(),()),Reply(raw(continuation='agent'),()),Reply('تحلیل ادامه پیدا کرد.',()),Reply(raw(),()),Reply('درخواست جدید پذیرفته شد.',()))
    monkeypatch.setattr(agent_runtime,'MockProvider',lambda:provider)
    with client(agent_app(monkeypatch)) as c:
        establish(c);a,b=create(c),create(c);path='/api/v3/conversations/'+a['conversation_id'];other='/api/v3/conversations/'+b['conversation_id']
        assert c.get('/api/v3/health').json()['interaction_available']
        def ask(text,client_id):
            version=c.get(path+'/state').json()['version'];r=c.post(path+'/messages',json={'client_message_id':client_id,'expected_version':version,'content':text});assert r.status_code==202,r.text
            c.get(path+'/runs/'+r.json()['run_id']+'/events');return r.json()['run_id']
        def block():
            return next(b for b in c.get(path+'/messages').json()['items'][-1]['response']['blocks'] if b['type']=='interaction')
        def body(b,client_id):
            return {'client_event_id':client_id,'expected_version':c.get(path+'/state').json()['version'],'revision':b['revision'],'selected':[b['options'][0]['option_id']]}
        first=ask('شیوه نمایش را بپرس','a');b=block();p=path+'/interactions/'+b['interaction_id']+'/events';e=body(b,'event-1')
        assert c.get(path+'/state').json()['pending_interaction_refs']==[b['interaction_id']]
        assert c.get(path+'/runs/'+first).json()['termination_reason']=='PENDING_INTERACTION'
        assert c.post(other+'/interactions/'+b['interaction_id']+'/events',json=e).status_code==409
        assert c.post(p,json={**e,'revision':1}).status_code==409
        assert c.post(p,json={**e,'selected':['forged']}).status_code==422
        assert c.post(p,json={**e,'customer_id':'foreign'}).status_code==422
        before=len(provider.requests);r=c.post(p,json=e);assert r.status_code==200,r.text
        run=r.json();assert run['status']=='COMPLETED' and run['execution_owner']=='BACKEND' and len(provider.requests)==before
        assert c.post(p,json=e).json()['run_id']==run['run_id']
        assert c.post(p,json={**e,'selected':[b['options'][1]['option_id']]}).status_code==409
        assert c.post(p,json={**e,'client_event_id':'new'}).status_code==409
        assert c.get(path+'/state').json()['pending_interaction_refs']==[]
        trace=c.get(path+'/runs/'+run['run_id']+'/trace').json();assert not any(x['type']=='INFERENCE_STARTED' for x in trace['events']);assert 'event_fingerprint' not in str(trace)
        graph=c.get(path+'/runs/'+run['run_id']+'/graph').json();assert [n['node_type'] for n in graph['nodes']]==['USER_INTERACTION','RESPONSE'];assert 'event_fingerprint' not in str(graph)
        # Agent continuation is queued from original goal plus validated selection.
        ask('هدف اولیه را حفظ کن','b');b=block();p=path+'/interactions/'+b['interaction_id']+'/events';r=c.post(p,json=body(b,'event-2'));assert r.status_code==202,r.text
        c.get(path+'/runs/'+r.json()['run_id']+'/events');assert 'هدف اولیه را حفظ کن' in provider.requests[-1][-1]['content'] and 'جدول' in provider.requests[-1][-1]['content']
        # Free text supersedes pending interaction, with normal agent inference.
        ask('یک انتخاب دیگر','c');b=block();p=path+'/interactions/'+b['interaction_id']+'/events';e=body(b,'event-3')
        ask('به جای آن درخواست جدید دارم','d');assert c.get(path+'/state').json()['pending_interaction_refs']==[]
        assert c.post(p,json={**e,'expected_version':c.get(path+'/state').json()['version']}).status_code==409
        c.cookies.clear();assert c.post(p,json=e).status_code==401;establish(c);assert c.post(p,json=e).status_code==404


def test_real_postgres_interaction_restart_atomic_retry_and_supersession(settings):
    from app.v3.composition.postgres import PostgresRepository
    from app.v3.storage.migrate import migrate
    async def scenario():
        cfg=settings.model_copy(update={'agent_enabled':True,'intelligence_provider':'mock','capture':False})
        await migrate(cfg);repo=PostgresRepository(cfg);_,owner=await principal(repo);_,ctx=await make_chat(repo,owner);_,other=await make_chat(repo,owner)
        provider=Scripted(Reply(raw(),()),Reply(raw(),()))
        rt=AgentRuntime(cfg,repo,provider);await rt.start()
        async def ask(text):
            run=await rt.submit(ctx,uuid4().hex,text,(await repo.state(ctx)).version)
            await rt.tasks[run.run_id]
            assert (await repo.get_run(ctx,run.run_id)).termination_reason=='PENDING_INTERACTION'
            return next(b for m in await repo.messages(ctx,10) if m.response and m.run_id==run.run_id for b in m.response.blocks if b.type=='interaction')
        try:
            b=await ask('یک انتخاب آزمایشی');await rt.close()
            reopened=PostgresRepository(cfg);state=await reopened.state(ctx);assert state.pending_interaction_refs==(b.interaction_id,)
            body=EventBody(client_event_id='event-1',expected_version=state.version,revision=b.revision,selected=(b.options[0].option_id,))
            with pytest.raises(VersionConflict):await reopened.accept_interaction(other,b.interaction_id,body)
            with pytest.raises(InvalidInteraction):await reopened.accept_interaction(ctx,b.interaction_id,body.model_copy(update={'selected':('forged',)}))
            assert (await reopened.state(ctx)).version==state.version
            results=await asyncio.gather(reopened.accept_interaction(ctx,b.interaction_id,body),reopened.accept_interaction(ctx,b.interaction_id,body))
            assert results[0].run_id==results[1].run_id and results[0].status==RunStatus.COMPLETED
            assert len(await reopened.messages(ctx,100))==4
            assert (await reopened.state(ctx)).pending_interaction_refs==()
            assert len(provider.requests)==1
            rt=AgentRuntime(cfg,reopened,provider);await rt.start();repo=reopened
            b=await ask('انتخاب دیگر');state=await repo.state(ctx)
            await repo.delete(ctx,state.version)
            with pytest.raises(NotFound):await repo.accept_interaction(ctx,b.interaction_id,body)
        finally:await rt.close()
    run_real(scenario())


def test_browser_interaction_snapshot_controls_and_xss():
    pw=pytest.importorskip('playwright.sync_api');chromium=shutil.which('chromium')
    if not chromium:pytest.skip('Optional system Chromium not installed')
    root=Path(__file__).resolve().parents[2];source=(root/'static/v3/playground.js').read_text('utf-8')
    js=source[source.index('function jalaliDate('):source.index('function renderList()')]+source[source.index('function renderInteraction('):source.index('async function submitInteraction(')]+source[source.index('function renderResponseSnapshot('):source.index('function renderMessages(')]
    b=issued(options=['جدول','<img src=x onerror=alert()>']);run,_=make_run()
    payload=Response(**run.scope.model_dump(),response_id='r',run_id=run.run_id,origin='HYBRID',created_at=NOW(),blocks=(b,),interaction_refs=(b.interaction_id,)).model_dump(mode='json')
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page();page.set_content('<article id="root"></article>');page.add_script_tag(content='let active={},busy=false,runPending=false;let events=[];function clientId(){return "id"};async function submitInteraction(b,e){events.push(e)};'+js)
            assert page.evaluate('r=>renderResponseSnapshot(document.getElementById("root"),r)',payload)
            assert page.locator('input[type=radio]').first.is_disabled() and page.locator('img').count()==0
            page.locator('fieldset').evaluate('(e)=>e.disabled=false');page.locator('input[type=radio]').first.check();page.get_by_role('button',name='ثبت ورودی').click()
            assert page.evaluate('events[0].selected')==[b.options[0].option_id]
            assert page.evaluate('events[0].client_event_id')=='id'
            page.locator('#root').evaluate('(e)=>e.replaceChildren()');payload['interaction_refs']=['forged'];assert not page.evaluate('r=>renderResponseSnapshot(document.getElementById("root"),r)',payload)
        finally:browser.close()


def test_form_revisions_sparse_set_keep_clear_new_checkpoint():
    b=issued(kind='form',continuation='agent',fields=[{'kind':'text','label':'عنوان'},{'kind':'amount','label':'بودجه فرضی','unit':'TOMAN','required':False},{'kind':'date','label':'تاریخ','required':False}]);a,m,d=(f.field_id for f in b.fields)
    one=resolve(b,event(b,action='revise',values={m:12000000,d:'2026-12-08'}),'هدف اصلی',NOW())
    assert one.owner==ExecutionOwner.BACKEND and one.request=='هدف اصلی'
    r=one.next_block;assert r.revision==1 and r.interaction_id!=b.interaction_id and r.expires_at==b.expires_at
    assert r.draft_values=={m:12000000,d:'2026-12-08'}
    with pytest.raises(InvalidInteraction):resolve(r,event(r),'هدف اصلی',NOW())
    two=resolve(r,event(r,action='revise',values={a:'نمونه'},clear_fields=[d]),'هدف اصلی',NOW()).next_block
    assert two.revision==2 and two.draft_values=={a:'نمونه',m:12000000}
    assert resolve(two,event(two),'هدف اصلی',NOW()).request.endswith('بودجه فرضی: 12,000,000 تومان')
    assert 'بودجه' not in resolve(two,event(two,clear_fields=[m]),'هدف اصلی',NOW()).request.split('\nپاسخ کاربر به تعامل ساختاریافته:\n')[1].splitlines()[-1]
    with pytest.raises(VersionConflict):resolve(two,event(two).model_copy(update={'revision':1}),'هدف اصلی',NOW())
    with pytest.raises(InvalidInteraction):resolve(two,event(two,action='revise'),'هدف اصلی',NOW())
    with pytest.raises(ValidationError):type(two).model_validate({**two.model_dump(),'draft_values':{a:'password: abc'}})
    with pytest.raises(ValidationError):event(two,values={a:'نمونه'},clear_fields=[a])


def test_http_draft_revisions_zero_inference_and_retry(monkeypatch,agent_repo):
    provider=Scripted(Reply(raw(kind='form',continuation='agent',fields=[{'kind':'text','label':'نام گزارش'},{'kind':'amount','label':'بودجه','unit':'IRR','required':False}]),()),Reply('تحلیل ادامه پیدا کرد.',()))
    monkeypatch.setattr(agent_runtime,'MockProvider',lambda:provider)
    with client(agent_app(monkeypatch)) as c:
        establish(c);chat=create(c);path='/api/v3/conversations/'+chat['conversation_id']
        first=c.post(path+'/messages',json={'client_message_id':'start','expected_version':0,'content':'گزارش فرضی را آماده کن'});assert first.status_code==202
        c.get(path+'/runs/'+first.json()['run_id']+'/events')
        def block():return next(b for b in c.get(path+'/messages').json()['items'][-1]['response']['blocks'] if b['type']=='interaction')
        b=block();a,m=[f['field_id'] for f in b['fields']];p=path+'/interactions/'+b['interaction_id']+'/events'
        body={'client_event_id':'revise','expected_version':c.get(path+'/state').json()['version'],'revision':0,'action':'revise','values':{m:12345678}}
        r=c.post(p,json=body);assert r.status_code==200,r.text
        assert r.json()['termination_reason']=='INTERACTION_REVISED' and len(provider.requests)==1
        assert c.post(p,json=body).json()['run_id']==r.json()['run_id']
        new=block();assert new['revision']==1 and new['draft_values']=={m:12345678} and new['interaction_id']!=b['interaction_id']
        assert c.post(p,json={**body,'client_event_id':'stale','expected_version':c.get(path+'/state').json()['version']}).status_code==409
        trace=c.get(path+'/runs/'+r.json()['run_id']+'/trace').json();assert '12345678' not in str(trace) and 'draft_values' not in str(trace)
        r=c.post(path+'/interactions/'+new['interaction_id']+'/events',json={'client_event_id':'submit','expected_version':c.get(path+'/state').json()['version'],'revision':1,'values':{a:'گزارش نمونه'}});assert r.status_code==202,r.text
        c.get(path+'/runs/'+r.json()['run_id']+'/events');assert len(provider.requests)==2 and '12,345,678 ریال' in provider.requests[-1][-1]['content'] and 'گزارش فرضی را آماده کن' in provider.requests[-1][-1]['content']


def test_browser_form_draft_and_clear():
    pw=pytest.importorskip('playwright.sync_api');chromium=shutil.which('chromium')
    if not chromium:pytest.skip('Optional system Chromium not installed')
    root=Path(__file__).resolve().parents[2];source=(root/'static/v3/playground.js').read_text('utf-8')
    js=source[source.index('function jalaliDate('):source.index('function renderList()')]+source[source.index('function renderInteraction('):source.index('async function submitInteraction(')]+source[source.index('function renderResponseSnapshot('):source.index('function renderMessages(')]
    b=issued(kind='form',fields=[{'kind':'text','label':'عنوان'},{'kind':'amount','label':'بودجه','unit':'TOMAN','required':False},{'kind':'date_range','label':'بازه','required':False}]);a,m,d=(f.field_id for f in b.fields)
    b=resolve(b,event(b,action='revise',values={m:12000000,d:{'start':'2026-12-01','end':'2026-12-08'}}),'درخواست',NOW()).next_block
    run,_=make_run();payload=Response(**run.scope.model_dump(),response_id='r',run_id=run.run_id,origin='BACKEND',created_at=NOW(),blocks=(b,),interaction_refs=(b.interaction_id,)).model_dump(mode='json')
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page();page.set_content('<article id="root"></article>');page.add_script_tag(content='let active={},busy=false,runPending=false;let events=[];function clientId(){return "id"};async function submitInteraction(b,e){events.push(e)};'+js)
            assert page.evaluate('r=>renderResponseSnapshot(document.getElementById("root"),r)',payload)
            page.locator('fieldset').evaluate('(e)=>e.disabled=false')
            assert page.locator('input[type=number]').input_value()=='12000000' and page.locator('input[data-calendar=persian]').first.input_value()=='۱۴۰۵/۰۹/۱۰'
            page.locator('input[type=number]').fill('');page.get_by_role('button',name='ذخیره پیش‌نویس').click()
            assert page.evaluate('events[0].action')=='revise' and page.evaluate('events[0].clear_fields')==[m]
            assert page.evaluate('events[0].values')[d]=={'start':'2026-12-01','end':'2026-12-08'}
        finally:browser.close()
