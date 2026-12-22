"""Combined milestone regression: synthetic only; real DB tests opt in."""
import asyncio
import json
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from uuid import uuid4
import pytest
from pydantic import ValidationError
from app.v3.domain.financial.contracts import BatchPlan, BatchMember, BalanceCondition, CatalogCondition, Funding, Prepare, Revision, Confirm, parse_plan
from app.v3.domain.financial import rules as domain
from app.v3.composition.banking import local_workflow
from app.v3.application.workflows.proposals import parse_proposal
from app.v3.application.workflows.service import binding
from app.v3.domain.security.context import AccessDenied, Session
from app.v3.application.ports.storage import NotFound, VersionConflict
from app.v3.composition.agent_runtime import AgentRuntime
from app.v3.application.observability.evaluation import summarize, project_timeline, redact, compare
from app.v3.application.contracts import RunStatus
from app.v3.application.banking.fixtures import make_snapshot
from app.v3.persistence.banking import PostgresBankingReader
from app.v3.composition.postgres import PostgresRepository
from app.v3.storage.migrate import migrate
from test_m11_financial_workflows import fixture, transfer, DAY, NOW
from test_m03_agent import AgentRepository, make_run, SETTINGS, agent_app, agent_repo, client, establish, create
from test_m02_postgres_integration import settings, principal, make_chat, run as run_real


def batch(s, *members):
    if not members: members=(BatchMember(plan=transfer(s)),BatchMember(plan=transfer(s,amount=200)))
    return BatchPlan(kind='BATCH',members=list(members))


def test_ordered_batch_preflight_is_read_only_and_sequential_effects():
    _,ctx,s=fixture();original=deepcopy(s);p=batch(s)
    q,status=domain.quote(p,s,{},ctx.customer_id)
    assert status=='AWAITING_CONFIRMATION' and q['total_debit_rial']==3000 and s==original
    data,meta,receipt=domain.apply(p,q,s,{},ctx.customer_id,uuid4().hex,DAY)
    assert receipt['status']=='SUCCEEDED' and receipt['executed_count']==2 and s==original
    assert data['accounts']['items'][0]['balance_rial']==s['accounts']['items'][0]['balance_rial']-3000
    assert data['accounts']['items'][1]['balance_rial']==s['accounts']['items'][1]['balance_rial']+3000
    assert len({x['receipt']['operation_id'] for x in receipt['items']})==2
    assert data['accounts']['summary']==s['accounts']['summary']


def test_projected_balance_condition_rechecked_and_false_skipped():
    _,ctx,s=fixture();a=s['accounts']['items'][0];p=batch(s,BatchMember(plan=transfer(s)),
        BatchMember(plan=transfer(s,amount=200),condition=BalanceCondition(account_id=a['account_id'],op='GTE',amount_rial=a['balance_rial'])))
    q,_=domain.quote(p,s,{},ctx.customer_id)
    assert q['items'][1]['condition']['observed_rial']==a['balance_rial']-1000
    assert q['items'][1]['decision']=='SKIP_CONDITION' and q['total_debit_rial']==1000
    data,_,r=domain.apply(p,q,s,{},ctx.customer_id,'operation',DAY)
    assert [x['status'] for x in r['items']]==['SUCCEEDED','SKIPPED'] and r['skipped_count']==1
    tampered=deepcopy(q);tampered['items'][1]['decision']='EXECUTE'
    with pytest.raises(domain.Rejected,match='QUOTE_CHANGED'):domain.apply(p,tampered,s,{},ctx.customer_id,'operation',DAY)


def test_catalog_condition_complete_snapshot_and_paid_installment_skip():
    _,ctx,s=fixture();a=s['accounts']['items'][0];inst=next(x for x in s['installments']['items'] if x['status']=='PAID')
    p=BatchPlan(kind='BATCH',members=[BatchMember(plan={'kind':'PAY_INSTALLMENT','source_account_id':a['account_id'],'installment_id':inst['installment_id']},condition=CatalogCondition(entity='installments',filter={'op':'AND','children':[{'field':'installment_id','op':'EQ','value':inst['installment_id']},{'field':'status','op':'NE','value':'PAID'}]}))])
    q,_=domain.quote(p,s,{},ctx.customer_id);assert q['items'][0]['condition']['match_count']==0
    data,_,receipt=domain.apply(p,q,s,{},ctx.customer_id,'test',DAY);assert data==s and receipt['executed_count']==0
    assert inst['installment_id'] not in json.dumps(q['items'][0]['condition'])


@pytest.mark.parametrize('condition',[{'entity':'transactions','filter':{'field':'amount_rial','op':'GT','value':0}}, {'entity':'accounts','filter':{'field':'balance_rial','op':'GT','value':'100'}},{'entity':'accounts','filter':{'field':'balance_rial','op':'GT','value':{'observation_id':'obs','path':['items',0]}}}])
def test_invalid_or_partial_catalog_predicates_rejected(condition):
    with pytest.raises(ValidationError):CatalogCondition.model_validate(condition)


def test_foreign_predicate_even_negative_or_shortcircuited_fails_closed():
    _,ctx,s=fixture();p=batch(s,BatchMember(plan=transfer(s),condition=CatalogCondition(entity='accounts',quantifier='NOT_EXISTS',filter={'op':'OR','children':[{'field':'balance_rial','op':'GT','value':0},{'field':'account_id','op':'EQ','value':'foreign'}]})))
    with pytest.raises(AccessDenied):domain.quote(p,s,{},ctx.customer_id)
    p=batch(s,BatchMember(plan=transfer(s,source_account_id='foreign'),condition=BalanceCondition(account_id=s['accounts']['items'][0]['account_id'],op='LT',amount_rial=0)))
    with pytest.raises(AccessDenied):domain.quote(p,s,{},ctx.customer_id)


def test_group_shortfall_never_auto_subsets_or_debits():
    _,ctx,s=fixture();a=s['accounts']['items'][0];original=deepcopy(s)
    p=batch(s,BatchMember(plan=transfer(s,amount=a['balance_rial']//10)),BatchMember(plan=transfer(s,amount=1)))
    with pytest.raises(domain.Rejected,match='INSUFFICIENT_FUNDS'):domain.quote(p,s,{},ctx.customer_id)
    assert s==original


def test_delegated_funding_order_exact_caps_reserve_and_shortfall():
    _,ctx,s=fixture();a,b,c=s['accounts']['items'];f=Funding(source_account_ids=[a['account_id'],b['account_id']],destination_account_id=c['account_id'],amount=1500,unit='IRR',reserve_rial=10,max_per_source_rial=1000,max_sources=2)
    p=BatchPlan(kind='BATCH',funding=f);q,_=domain.quote(p,s,{},ctx.customer_id)
    assert [m['quote']['amount_rial'] for m in q['items']]==[1000,500]
    assert q['funding_sources']==[a['alias'],b['alias']]
    d,_,r=domain.apply(p,q,s,{},ctx.customer_id,'fund',DAY);assert r['executed_count']==2 and d['accounts']['items'][2]['balance_rial']==c['balance_rial']+1500
    with pytest.raises(domain.Rejected,match='FUNDING_SHORTFALL'):domain.quote(BatchPlan(kind='BATCH',funding=f.model_copy(update={'max_sources':1})),s,{},ctx.customer_id)
    with pytest.raises(AccessDenied):domain.quote(BatchPlan(kind='BATCH',funding=f.model_copy(update={'source_account_ids':[a['account_id'],'foreign']})),s,{},ctx.customer_id)


@pytest.mark.parametrize('invalid',[{'members':[]},{'members':[{'plan':{'kind':'REGISTER_DESTINATION','alias':'x','destination_kind':'SYNTHETIC_CARD'}}]}, {'members':[{'plan':{'kind':'PAY_INSTALLMENT','source_account_id':'x'}}]},{'policy':'CONTINUE_ON_FAILURE'},{'kind':'BATCH','members':[{'plan':{'kind':'BATCH'}}]}])
def test_batch_strict_contract(invalid):
    with pytest.raises(ValidationError):BatchPlan.model_validate({'kind':'BATCH',**invalid})


def test_digest_changes_when_order_condition_or_revision_changes():
    _,ctx,s=fixture();p=batch(s);q,_=domain.quote(p,s,{},ctx.customer_id);bank={'generation':1,'bank_revision':0};expiry=NOW()+timedelta(minutes=1)
    d=binding(ctx,'op',0,p,q,bank,1,expiry)
    for plan,rev in [(p.model_copy(update={'members':list(reversed(p.members))}),0),(p,1)]:
        qq,_=domain.quote(plan,s,{},ctx.customer_id);assert binding(ctx,'op',rev,plan,qq,bank,1,expiry)!=d
    revised=Revision(client_event_id='r',expected_version=1,revision=0,changes={'members':[p.members[1].model_dump()]})
    assert len(parse_plan({**p.model_dump(),**revised.changes}).members)==1
    assert parse_proposal(json.dumps({'kind':'financial_proposal','plan':p.model_dump()}),allowed=True,context=ctx,run=fixture()[0])==p


@pytest.mark.parametrize('fail_at,expected,states',[(0,'FAILED_BATCH',['FAILED','NOT_EXECUTED','NOT_EXECUTED']),(1,'PARTIAL',['SUCCEEDED','FAILED','NOT_EXECUTED'])])
def test_stop_on_business_failure_and_no_automatic_rollback(monkeypatch,fail_at,expected,states):
    _,ctx,s=fixture();p=batch(s,*[BatchMember(plan=transfer(s)) for _ in range(3)]);q,_=domain.quote(p,s,{},ctx.customer_id)
    from app.v3.domain.financial import single
    original=single.apply
    def injected(plan,approved,snapshot,metadata,owner,operation_id,today):
        if operation_id==f'execute-{fail_at}':raise domain.Rejected('INSUFFICIENT_FUNDS')
        return original(plan,approved,snapshot,metadata,owner,operation_id,today)
    monkeypatch.setattr(single,'apply',injected)
    data,_,r=domain.apply(p,q,s,{},ctx.customer_id,'execute',DAY)
    assert r['status']==expected and [x['status'] for x in r['items']]==states
    assert data['accounts']['items'][0]['balance_rial']==s['accounts']['items'][0]['balance_rial']-1000*fail_at


def test_cancel_running_and_queued_durable_no_replay_or_assistant_message():
    class Held:
        def __init__(self): self.started=asyncio.Event();self.calls=0
        async def infer(self,*args): self.calls+=1;self.started.set();await asyncio.Event().wait()
    async def scenario():
        repo=AgentRepository();_,ctx=make_run();session=Session(session_id=ctx.session_id,customer_id=ctx.customer_id,environment='MOCK',authenticated=True,permissions=ctx.permissions,expires_at=ctx.expires_at)
        a,b=await repo.create(session),await repo.create(session);ca,cb=session.bind_conversation(a.scope),session.bind_conversation(b.scope)
        provider=Held();runtime=AgentRuntime(SETTINGS,repo,provider);await runtime.start()
        try:
            ra=await runtime.submit(ca,'a','سلام',0);await asyncio.wait_for(provider.started.wait(),2)
            rb=await runtime.submit(cb,'b','سلام',0)
            with pytest.raises(NotFound):await runtime.cancel(cb,ra.run_id)
            assert (await runtime.cancel(cb,rb.run_id)).status==RunStatus.CANCELLED
            assert (await runtime.cancel(ca,ra.run_id)).termination_reason=='USER_CANCELLED'
            assert (await runtime.cancel(ca,ra.run_id)).status==RunStatus.CANCELLED
            await asyncio.gather(*list(runtime.tasks.values()),return_exceptions=True)
            assert provider.calls==1 and runtime.ready and runtime.slots._value==1
            assert not (await repo.state(ca)).active_run_ref and not (await repo.state(cb)).active_run_ref
            assert [x.role for x in await repo.messages(ca,100)]==['user']
        finally:await runtime.close()
    asyncio.run(scenario())


def test_scoped_history_evaluation_and_cancel_completed_run(monkeypatch,agent_repo):
    with client(agent_app(monkeypatch)) as c:
        h=c.get('/api/v3/health').json();assert h['milestone']=='M15' and h['release_status']=='acceptance_pending'
        establish(c);a,b=create(c),create(c);path='/api/v3/conversations/'+a['conversation_id'];other='/api/v3/conversations/'+b['conversation_id']
        r=c.post(path+'/messages',json={'content':'سلام نیوشا','client_message_id':'one','expected_version':0});rid=r.json()['run_id'];run=path+'/runs/'+rid
        assert c.get(run+'/events').status_code==200
        history=c.get(path+'/history-export');assert history.status_code==200 and [x['role'] for x in history.json()['messages']]==['user','assistant']
        assert 'customer_id' not in history.text and 'challenge' not in history.text
        assert c.get(other+'/history-export').json()['messages']==[]
        evaluation=c.get(run+'/evaluation').json();assert evaluation['replay_mode']=='RECORDED_EVENTS_ONLY' and evaluation['metrics']['inference_count']>0
        assert 'سلام نیوشا' not in json.dumps(evaluation,ensure_ascii=False)
        assert c.get(other+'/runs/'+rid+'/evaluation').status_code==404
        assert c.post(other+'/runs/'+rid+'/cancel',json={'action':'CANCEL_RUN'}).status_code==404
        assert c.post(run+'/cancel',json={'action':'CANCEL_RUN'}).json()['status']=='COMPLETED'
        c.cookies.clear();assert c.get(path+'/history-export').status_code==401


def test_hardening_duplicate_json_and_rejected_title_never_echo(monkeypatch,agent_repo):
    with client(agent_app(monkeypatch)) as c:
        establish(c);a=create(c);path='/api/v3/conversations/'+a['conversation_id'];headers={'Content-Type':'application/json'}
        r=c.post(path+'/messages',content='{"content":"سلام","content":"متن دیگر","client_message_id":"id","expected_version":0}',headers=headers);assert r.status_code==422
        for body in [{'title':'password: synthetic-secret','expected_version':0},{'title':['synthetic-secret'],'expected_version':0}]:
            r=c.patch(path,json=body);assert r.status_code==422 and 'synthetic-secret' not in r.text
        assert c.get(path+'/state').json()['version']==0


def test_metrics_unknown_tokens_order_wall_vs_inference_and_redaction():
    def ev(i,kind,**p):return {'sequence':i,'type':kind,'timestamp':(NOW()+timedelta(seconds=i)).isoformat(),'payload':p}
    rows=[ev(1,'RUN_QUEUED'),ev(2,'RUN_RUNNING'),ev(3,'INFERENCE_STARTED',context_bytes=1000),ev(4,'INFERENCE_COMPLETED',duration_ms=50,input_tokens=12,output_tokens=8),ev(5,'INFERENCE_STARTED'),ev(6,'INFERENCE_FAILED',duration_ms=30),ev(7,'RUN_FAILED')]
    m=summarize(rows);assert m['input_tokens'] is None and m['output_tokens'] is None and m['observed_inference_ms']==80 and m['context_bytes_peak']==1000 and m['wall_ms']>=5900
    assert compare([m])['goal_correctness']=='NOT_EVALUATED'
    assert redact({'nested':[{'challenge':'a','customer_id':'b','input_tokens':5}]})=={'nested':[{'input_tokens':5}]}
    with pytest.raises(ValueError):project_timeline(list(reversed(rows)))


def test_real_batch_ledger_duplicate_reset_and_migration(settings):
    async def scenario():
        cfg=settings.model_copy(update={'agent_enabled':True,'mock_banking_enabled':True,'financial_workflows_enabled':True,'intelligence_provider':'mock'})
        await migrate(cfg);await migrate(cfg);repo=PostgresRepository(cfg);_,owner=await principal(repo);owner=owner.model_copy(update={'permissions':owner.permissions|domain.CONFIRM_PERMISSION|{'mock_banking.reset'}})
        _,ctx=await make_chat(repo,owner);_,other=await make_chat(repo,owner)
        bank=PostgresBankingReader(repo);s=await bank.snapshot(ctx);p=batch(s);service=local_workflow(repo)
        op=await service.prepare(ctx,Prepare(client_event_id='prepare',expected_version=0,plan=p));assert op['confirmable'] and await bank.snapshot(ctx)==s
        from app.v3.domain.financial.contracts import OtpRequest
        issued=await service.issue_otp(ctx,op['operation_id'],OtpRequest(**{k:op[k] for k in ('expected_version','revision','digest','challenge')}))
        conf=Confirm(otp=issued['demo_code'],client_event_id='confirm',expected_version=op['expected_version'],revision=op['revision'],digest=op['digest'],challenge=op['challenge'],action='CONFIRM_MOCK')
        result,duplicate=await asyncio.gather(service.change(ctx,op['operation_id'],conf,'CONFIRM'),service.change(ctx,op['operation_id'],conf,'CONFIRM'))
        assert result['receipt']==duplicate['receipt'] and result['receipt']['executed_count']==2
        assert (await bank.snapshot(ctx))['accounts']['items'][0]['balance_rial']==s['accounts']['items'][0]['balance_rial']-3000
        pending=await service.prepare(other,Prepare(client_event_id='other',expected_version=0,plan=p))
        await service.reset_mock(ctx,(await repo.state(ctx)).version)
        assert (await service.get(other,pending['operation_id']))['status']=='INVALIDATED'
        assert (await service.get(ctx,op['operation_id']))['receipt']==result['receipt']
        assert len([e for e in await repo.events(ctx) if e.type=='BATCH_MEMBER_RECORDED'])==2
    run_real(scenario())


def test_browser_group_preview_and_partial_receipt():
    import shutil
    pw=pytest.importorskip('playwright.sync_api');chromium=shutil.which('chromium')
    if not chromium:pytest.skip('Optional system Chromium not installed')
    source=(Path(__file__).resolve().parents[2]/'static/v3/playground.js').read_text('utf-8')
    js=source[source.index('function jalaliDate('):source.index('function renderList()')]+source[source.index('const finNames='):source.index('async function loadFinancial()')]+source[source.index('function renderFinancialDetail('):source.index('async function requestMockOtp(')]
    _,ctx,s=fixture();p=batch(s);q,_=domain.quote(p,s,{},ctx.customer_id)
    q['items'][0]['quote']['target_label']='<img src=x onerror=alert(1)>'
    op={'operation_id':'group','revision':0,'expected_version':1,'status':'AWAITING_CONFIRMATION','plan':p.model_dump(),'quote':q,'synthetic':True,'generation_valid':True,'confirmable':True,'otp_status':'NOT_ISSUED','challenge':'a'*32,'digest':'b'*64,'expires_at':(NOW()+timedelta(minutes=2)).isoformat()}
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page();page.set_content('<div id="detail"></div>')
            page.add_script_tag(content='let financialDetail=document.getElementById("detail"),financialSelected=null,events=[];function setControls(){};async function submitFinancial(o,a,e){events.push([a,e])};function requestMockOtp(o){events.push(["issue",o.revision])};'+js)
            page.evaluate('o=>renderFinancialDetail(o)',op)
            assert page.locator('img').count()==0
            assert page.get_by_text('برنامه اجرا',exact=False).count()==2
            page.get_by_role('button',name='تأیید',exact=True).click()
            assert page.evaluate('events[0]')==['issue',0]
            op.update(otp_status='ISSUED',otp_expires_at=op['expires_at'])
            page.evaluate('o=>renderFinancialDetail(o,"1234")',op)
            page.locator('input').fill('۱۲۳۴')
            page.get_by_role('button',name='تأیید رمز').click()
            assert page.evaluate('events[1]')==['confirm',{'action':'CONFIRM_MOCK','challenge':'a'*32,'digest':'b'*64,'otp':'1234'}]
            op.update(status='PARTIAL',confirmable=False,receipt={'quote':q,'executed_count':1,'items':[{'index':0,'status':'SUCCEEDED','receipt':{'quote':q['items'][0]['quote']}},{'index':1,'status':'FAILED','error_code':'INSUFFICIENT_FUNDS'}]})
            page.evaluate('o=>renderFinancialDetail(o)',op)
            assert page.get_by_text('نتیجه: انجام شد',exact=True).count()==1
            assert page.get_by_text('نتیجه: ناموفق',exact=False).count()==1
            assert page.locator('button').count()==0
        finally:browser.close()
