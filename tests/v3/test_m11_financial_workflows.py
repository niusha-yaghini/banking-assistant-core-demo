"""M11 domain, agent proposal, trusted confirmation and durable opt-in PG tests."""
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone, date
import json
from pathlib import Path
from uuid import uuid4
import pytest
from pydantic import ValidationError
from app.v3.infrastructure.settings import V3Settings
from app.v3.application.banking.fixtures import make_snapshot
from app.v3.persistence.banking import PostgresBankingReader
from app.v3.application.contracts import ConversationState, FinancialBlock, Response, ResponseOrigin, RunStatus
from app.v3.domain.queries.fixture_view import semantic_view
from app.v3.domain.security.context import AccessDenied
from app.v3.application.ports.storage import NotFound, VersionConflict
from app.v3.composition.postgres import PostgresRepository
from app.v3.storage.migrate import migrate
from app.v3.domain.financial.contracts import Plan, Prepare, Revision, Confirm, Cancel, OtpRequest
from app.v3.domain.financial.rules import PERMISSION, CONFIRM_PERMISSION, authorize, quote, apply, Rejected
from app.v3.composition.banking import local_workflow
from app.v3.application.workflows.presentation import public, historical_summary, terminal_summary
from app.v3.application.workflows.proposals import parse_proposal
from app.v3.application.workflows.service import binding
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry
from app.v3.infrastructure.llm.provider import Reply, ProviderError
from app.v3.composition.agent_runtime import AgentRuntime
from test_m03_agent import make_run, Scripted
from test_m02_postgres_integration import settings, principal, make_chat, run as run_real

DAY=date(2026,12,8)
NOW=lambda:datetime.now(timezone.utc)

def fixture():
    run,ctx=make_run();ctx=ctx.model_copy(update={'permissions':ctx.permissions|CONFIRM_PERMISSION})
    return run,ctx,make_snapshot(ctx,DAY)

def transfer(snapshot, **changes):
    a,b,*_=snapshot['accounts']['items']
    return Plan.model_validate({'kind':'TRANSFER','source_account_id':a['account_id'],'destination_account_id':b['account_id'],'amount':100,'unit':'TOMAN',**changes})

def test_internal_transfer_exact_debit_credit_and_read_consistency():
    _,ctx,s=fixture();p=transfer(s);baseline=deepcopy(s)
    q,status=quote(p,s,{},ctx.customer_id)
    assert status=='AWAITING_CONFIRMATION' and q['amount_rial']==1000 and q['fee_rial']==0
    result,meta,receipt=apply(p,q,s,{},ctx.customer_id,uuid4().hex,DAY)
    assert s==baseline and result['accounts']['summary']==s['accounts']['summary']
    old,new=s['accounts']['items'],result['accounts']['items']
    assert new[0]['balance_rial']==old[0]['balance_rial']-1000
    assert new[1]['balance_rial']==old[1]['balance_rial']+1000
    assert new[2]==old[2] and receipt['quote']==q and receipt['synthetic']
    _,rows=semantic_view(result,ctx.customer_id,metadata=meta)
    assert [x['category'] for x in rows['transactions'][:2]]==['TRANSFER','TRANSFER']
    _,oldrows=semantic_view(s,ctx.customer_id)
    categories={r['transaction_id']:r['category'] for r in rows['transactions']}
    assert all(categories[r['transaction_id']]==r['category'] for r in oldrows['transactions'][:12])

@pytest.mark.parametrize('amount,unit,code',[(1,'IRR','INVALID_AMOUNT_OR_UNIT'),(10**12,'TOMAN','INVALID_AMOUNT_OR_UNIT'),(10**10,'IRR','INSUFFICIENT_FUNDS')])
def test_no_rounding_no_silent_amount_or_source_substitution(amount,unit,code):
    _,ctx,s=fixture()
    with pytest.raises(Rejected,match=code):quote(transfer(s,amount=amount,unit=unit),s,{},ctx.customer_id)

@pytest.mark.parametrize('change',[{'amount':True},{'amount':1.1},{'amount':'100'},{'amount':0},{'amount':-1},{'unit':'USD'},{'customer_id':'other'},{'fee_rial':0},{'condition':{}},{'destination_id':'foreign'},{'installment_id':'extra'}])
def test_strict_plan_no_authority_or_unrecognized_constraints(change):
    _,ctx,s=fixture()
    with pytest.raises(ValidationError):transfer(s,**change)

def test_sparse_draft_keeps_and_clears_explicit_values():
    _,ctx,s=fixture();p=transfer(s,amount=None)
    assert quote(p,s,{},ctx.customer_id)==({'missing':['amount']},'WAITING_INPUT')
    patch=Revision(client_event_id='revision',expected_version=2,revision=0,changes={'amount':200,'destination_account_id':None})
    revised=Plan.model_validate({**p.model_dump(),**patch.changes})
    assert revised.source_account_id==p.source_account_id and revised.unit=='TOMAN' and revised.missing()==['destination']
    with pytest.raises(ValidationError):Revision(client_event_id='r',expected_version=2,revision=0,changes={'amount':True})

def test_no_cross_owner_or_same_source_even_in_partial_plan():
    _,ctx,s=fixture();other=ctx.model_copy(update={'customer_id':'foreign'})
    foreign=make_snapshot(other,DAY)['accounts']['items'][0]['account_id']
    with pytest.raises(AccessDenied):quote(Plan(kind='TRANSFER',source_account_id=foreign),s,{},ctx.customer_id)
    with pytest.raises(Rejected,match='SAME_ACCOUNT'):quote(transfer(s,destination_account_id=s['accounts']['items'][0]['account_id']),s,{},ctx.customer_id)

def test_full_installment_and_payment_history_then_reject_duplicate():
    _,ctx,s=fixture();inst=s['installments']['items'][1];account=s['accounts']['items'][0];loan=s['loans']['items'][0]
    p=Plan(kind='PAY_INSTALLMENT',source_account_id=account['account_id'],installment_id=inst['installment_id'])
    q,_=quote(p,s,{},ctx.customer_id);result,meta,receipt=apply(p,q,s,{},ctx.customer_id,uuid4().hex,DAY)
    assert receipt['quote']['amount_rial']==inst['amount_rial']
    assert result['accounts']['items'][0]['balance_rial']==account['balance_rial']-inst['amount_rial']
    assert result['loans']['items'][0]['remaining_debt_rial']==loan['remaining_debt_rial']-inst['amount_rial']
    assert result['installments']['items'][1]['status']=='PAID'
    _,rows=semantic_view(result,ctx.customer_id,metadata=meta)
    assert any(r['installment_id']==inst['installment_id'] and r['paid_date']==DAY.isoformat() for r in rows['payment_records'])
    with pytest.raises(Rejected,match='INSTALLMENT_ALREADY_PAID'):apply(p,q,result,meta,ctx.customer_id,uuid4().hex,DAY)

def test_register_synthetic_destination_and_transfer_to_it():
    _,ctx,s=fixture();p=Plan(kind='REGISTER_DESTINATION',alias='مقصد نمونه تازه',destination_kind='SYNTHETIC_CARD');q,_=quote(p,s,{},ctx.customer_id)
    result,meta,receipt=apply(p,q,s,{},ctx.customer_id,uuid4().hex,DAY)
    assert result==s and receipt['quote']['total_debit_rial']==0
    dest=meta['destinations'][0];assert dest['masked_reference']=='SYN-****-00'
    with pytest.raises(Rejected,match='DESTINATION_ALIAS_EXISTS'):quote(p,result,meta,ctx.customer_id)
    p2=transfer(result,destination_account_id=None,destination_id=dest['destination_id'])
    q2,_=quote(p2,result,meta,ctx.customer_id);s2,_,r=apply(p2,q2,result,meta,ctx.customer_id,uuid4().hex,DAY)
    assert r['quote']['target_type']=='SYNTHETIC_CARD' and s2['accounts']['summary']['total_balance_rial']==s['accounts']['summary']['total_balance_rial']-1000

@pytest.mark.parametrize('alias',['OTP: 1234','1234567890123456','<script>','https://user:pass@host','\nunsafe','حساب\tدیگر'])
def test_registration_rejects_real_like_sensitive_input(alias):
    with pytest.raises(ValidationError):Plan(kind='REGISTER_DESTINATION',alias=alias,destination_kind='SYNTHETIC_ACCOUNT')

def test_binding_covers_exact_scope_revision_plan_quote_generation_and_version():
    _,ctx,s=fixture();p=transfer(s);q,_=quote(p,s,{},ctx.customer_id);bank={'generation':1,'bank_revision':0};expiry=NOW()+timedelta(minutes=10)
    a=binding(ctx,'operation',0,p,q,bank,4,expiry)
    variants=[binding(ctx,'operation',1,p,q,bank,4,expiry),binding(ctx,'operation',0,p,q,{**bank,'generation':2},4,expiry),binding(ctx,'operation',0,p,q,{**bank,'bank_revision':1},4,expiry),binding(ctx,'operation',0,p,q,bank,5,expiry),binding(ctx,'operation',0,p,q,bank,4,expiry+timedelta(seconds=1)),binding(ctx.model_copy(update={'conversation_id':'other'}),'operation',0,p,q,bank,4,expiry),binding(ctx,'operation',0,p,{**q,'fee_rial':10},bank,4,expiry),binding(ctx,'operation',0,transfer(s,amount=101),q,bank,4,expiry)]
    assert len(set([a,*variants]))==9
    with pytest.raises(Rejected,match='QUOTE_CHANGED'):apply(p,{**q,'fee_rial':10},s,{},ctx.customer_id,'op',DAY)

@pytest.mark.parametrize('stale',['bank_revision','generation','state_version','expires_at','active_run'])
def test_confirmation_hidden_on_stale_state(stale):
    _,ctx,s=fixture();p=transfer(s);q,_=quote(p,s,{},ctx.customer_id);bank={'generation':1,'bank_revision':0,'data':s,'workflow_data':{}}
    state=ConversationState(**ctx.scope.model_dump(),version=4)
    row={'operation_id':'op','revision':0,'status':'AWAITING_CONFIRMATION','plan':p.model_dump(),'quote':q,'expires_at':NOW()+timedelta(minutes=10),'receipt':None,'error_code':None,'challenge':'a'*32,'digest':'b'*64,'generation':1,'bank_revision':0,'state_version':4}
    assert public(row,bank,state)['challenge']=='a'*32 and 'challenge' not in public(row,bank,state,include_challenge=False)
    if stale=='active_run':state=state.model_copy(update={'active_run_ref':'run'})
    else:row[stale]=NOW()-timedelta(seconds=1) if stale=='expires_at' else row[stale]+1
    result=public(row,bank,state);assert not result['confirmable'] and 'challenge' not in result and 'digest' not in result

def test_agent_permission_is_not_confirmation_permission_and_mock_only():
    run,ctx,s=fixture();ctx=ctx.model_copy(update={'permissions':PERMISSION})
    authorize(ctx)
    with pytest.raises(AccessDenied):authorize(ctx,confirm=True)
    with pytest.raises(AccessDenied):authorize(ctx.model_copy(update={'environment':'PRODUCTION'}))
    raw=json.dumps({'kind':'financial_proposal','plan':transfer(s).model_dump()})
    assert parse_proposal(raw,allowed=True,context=ctx,run=run).kind=='TRANSFER'
    with pytest.raises(ProviderError):parse_proposal(raw,allowed=False,context=ctx,run=run)
    with pytest.raises(ValidationError):Confirm(client_event_id='e',expected_version=1,revision=0,digest='a'*64,challenge='a'*32,action='yes')

@pytest.mark.parametrize('mode',['full','hybrid'])
def test_agent_only_proposes_never_executes_and_capture_is_sanitized(mode):
    async def scenario():
        run,ctx,s=fixture();cfg=V3Settings().model_copy(update={'mock_banking_enabled':True,'financial_workflows_enabled':True,'tool_catalog_mode':mode,'capture':True,'num_ctx':32768})
        provider=Scripted(Reply(json.dumps({'kind':'financial_proposal','plan':transfer(s).model_dump()})))
        events=[]
        async def record(kind,payload):events.append((kind,payload))
        rendered=await execute(provider,cfg,run,[],record,ctx,banking_registry(),return_rendered=True,allow_financial=True)
        assert rendered.financial_plan==transfer(s) and rendered.mode=='FINANCIAL_PROPOSAL'
        assert not rendered.binding_refs and not rendered.interaction_refs and 'challenge' not in rendered.content
        cap=next(v for k,v in events if k=='LLM_OUTPUT_CAPTURED')['capture'];assert cap['content_status']=='VALIDATED_FINANCIAL_PROPOSAL'
        assert transfer(s).source_account_id not in str(cap)
        assert all(not name.startswith(('execute','confirm','transfer')) for name in banking_registry())
    asyncio.run(scenario())

def test_historical_financial_block_only_backend_and_no_challenge_fields():
    run,ctx,s=fixture();p=transfer(s);q,_=quote(p,s,{},ctx.customer_id)
    row={'plan':p.model_dump(),'quote':q,'status':'AWAITING_CONFIRMATION'}
    text=historical_summary(row);assert '1,000 ریال' in text and p.source_account_id not in text
    block=FinancialBlock(operation_id='op',revision=0,status='AWAITING_CONFIRMATION',content=text)
    kwargs=dict(**ctx.scope.model_dump(),response_id='r',run_id=run.run_id,created_at=NOW(),blocks=(block,))
    with pytest.raises(ValidationError):Response(origin=ResponseOrigin.AGENT,**kwargs)
    Response(origin=ResponseOrigin.WORKFLOW,**kwargs)
    with pytest.raises(ValidationError):FinancialBlock(type='receipt',operation_id='op',revision=0,status='AWAITING_CONFIRMATION',content=text)
    with pytest.raises(ValidationError):FinancialBlock(operation_id='op',revision=0,status='WAITING_INPUT',content=text,challenge='secret')

# The following exercises actual SQL/locks/transactions, no fake DB fallback.
def test_real_financial_workflows_atomic_replay_cross_chat_and_reset(settings):
    async def scenario():
        cfg=settings.model_copy(update={'agent_enabled':True,'mock_banking_enabled':True,'financial_workflows_enabled':True,'intelligence_provider':'mock'})
        await migrate(cfg);repo=PostgresRepository(cfg);_,owner=await principal(repo);_,foreign=await principal(repo)
        owner=owner.model_copy(update={'permissions':owner.permissions|CONFIRM_PERMISSION|{'mock_banking.reset'}})
        foreign=foreign.model_copy(update={'permissions':foreign.permissions|CONFIRM_PERMISSION})
        _,ctx=await make_chat(repo,owner);_,other=await make_chat(repo,owner);_,outsider=await make_chat(repo,foreign)
        service=local_workflow(repo);bank=PostgresBankingReader(repo);seed=await bank.snapshot(ctx)
        plan=transfer(seed)
        body=Prepare(client_event_id='prepare',expected_version=0,plan=plan)
        op=await service.prepare(ctx,body);assert op['confirmable'] and (await bank.snapshot(ctx))==seed
        assert (await service.prepare(ctx,body))['operation_id']==op['operation_id']
        for scope in (other,outsider):
            with pytest.raises(NotFound):await service.get(scope,op['operation_id'])
        def confirmation(op,key='confirm',otp='0000'):
            return Confirm(otp=otp,client_event_id=key,expected_version=op['expected_version'],revision=op['revision'],digest=op['digest'],challenge=op['challenge'],action='CONFIRM_MOCK')
        stale=confirmation(op)
        revised=await service.change(ctx,op['operation_id'],Revision(client_event_id='rev',expected_version=op['expected_version'],revision=0,changes={'amount':200}),'REVISE')
        assert revised['revision']==1 and revised['challenge']!=op['challenge']
        with pytest.raises(VersionConflict):await service.change(ctx,op['operation_id'],stale,'CONFIRM')
        before=await service.change(ctx,op['operation_id'],confirmation(revised,'missing-otp'),'CONFIRM')
        assert before['otp_error']=='OTP_NOT_ISSUED' and await bank.snapshot(ctx)==seed
        issue_body=OtpRequest(**{k:revised[k] for k in ('expected_version','revision','digest','challenge')})
        issued=await service.issue_otp(ctx,revised['operation_id'],issue_body)
        with pytest.raises(VersionConflict):await service.issue_otp(ctx,revised['operation_id'],issue_body)
        wrong='1111' if issued['demo_code']!='1111' else '2222'
        invalid=await service.change(ctx,op['operation_id'],confirmation(revised,'wrong-otp',wrong),'CONFIRM')
        assert invalid['otp_error']=='OTP_INVALID' and await bank.snapshot(ctx)==seed
        conf=confirmation(revised,otp=issued['demo_code'])
        no_authority=ctx.model_copy(update={'permissions':ctx.permissions-{'mock_banking.confirm'}})
        with pytest.raises(AccessDenied):await service.change(no_authority,op['operation_id'],conf,'CONFIRM')
        with pytest.raises(VersionConflict):await service.change(ctx,op['operation_id'],conf.model_copy(update={'challenge':'0'*32}),'CONFIRM')
        # Concurrent identical retries must have one debit and one receipt.
        one,two=await asyncio.gather(service.change(ctx,op['operation_id'],conf,'CONFIRM'),service.change(ctx,op['operation_id'],conf,'CONFIRM'))
        assert one['receipt']==two['receipt'] and one['status']=='SUCCEEDED'
        changed=await bank.snapshot(other);assert changed['accounts']['items'][0]['balance_rial']==seed['accounts']['items'][0]['balance_rial']-2000
        assert [(r['direction'],r['amount_rial']) for r in changed['transactions']['items'][:2]]==[('DEBIT',2000),('CREDIT',2000)]
        assert 'otp_digest' not in one and 'demo_code' not in one
        reopened=local_workflow(PostgresRepository(cfg));assert (await reopened.get(ctx,op['operation_id']))['receipt']==one['receipt']
        msgs=await repo.messages(ctx,100);assert len(msgs)==2 and msgs[0].response.blocks[0].type=='receipt'
        assert len([e for e in await repo.events(ctx) if e.type=='FINANCIAL_CONFIRM'])==1
        # Reset affects all same-owner pending operations but not historical receipts.
        fresh=await service.prepare(other,Prepare(client_event_id='other',expected_version=0,plan=plan))
        await service.reset_mock(ctx,(await repo.state(ctx)).version)
        assert (await service.get(other,fresh['operation_id']))['status']=='INVALIDATED'
        assert (await service.get(ctx,op['operation_id']))['receipt']==one['receipt']
        assert (await bank.snapshot(ctx))['accounts']['summary']==seed['accounts']['summary']
    run_real(scenario())


def test_real_agent_preparation_confirmation_is_zero_inference_and_failure_rolls_back(settings):
    async def scenario():
        cfg=settings.model_copy(update={'agent_enabled':True,'mock_banking_enabled':True,'financial_workflows_enabled':True,'intelligence_provider':'mock','tool_catalog_mode':'hybrid','num_ctx':32768})
        await migrate(cfg);repo=PostgresRepository(cfg);_,owner=await principal(repo);owner=owner.model_copy(update={'permissions':owner.permissions|CONFIRM_PERMISSION});_,ctx=await make_chat(repo,owner)
        bank=PostgresBankingReader(repo);seed=await bank.snapshot(ctx);p=transfer(seed,amount=10000,transfer_method='INTERNAL')
        provider=Scripted(Reply(json.dumps({'kind':'financial_proposal','plan':p.model_dump()})))
        runtime=AgentRuntime(cfg,repo,provider=provider);await runtime.start()
        try:
            r=await runtime.submit(ctx,'agent-fin','انتقال داخلی ده هزار تومان',0);await asyncio.gather(*list(runtime.tasks.values()))
            run=await repo.get_run(ctx,r.run_id);assert run.status==RunStatus.COMPLETED and run.termination_reason=='FINANCIAL_PREPARATION'
            service=runtime.financial;op=await service.get(ctx,run.checkpoint_ref);assert op['confirmable'] and (await bank.snapshot(ctx))==seed
            issued=await service.issue_otp(ctx,op['operation_id'],OtpRequest(**{k:op[k] for k in ('expected_version','revision','digest','challenge')}))
            conf=Confirm(otp=issued['demo_code'],client_event_id='confirm-agent',expected_version=op['expected_version'],revision=op['revision'],digest=op['digest'],challenge=op['challenge'],action='CONFIRM_MOCK')
            # Inject failure after bank UPDATE but before ledger/history transaction commits.
            original=service._terminal_history
            async def fail(*args,**kwargs):raise RuntimeError('injected rollback')
            service._terminal_history=fail
            with pytest.raises(RuntimeError):await service.change(ctx,op['operation_id'],conf,'CONFIRM')
            assert (await bank.snapshot(ctx))==seed and (await service.get(ctx,op['operation_id']))['status']=='AWAITING_CONFIRMATION'
            service._terminal_history=original
            assert (await service.change(ctx,op['operation_id'],conf,'CONFIRM'))['status']=='SUCCEEDED'
            assert len(provider.requests)==1
        finally:await runtime.close()
    run_real(scenario())

@pytest.mark.parametrize('variant',['valid','expired','missing_expiry','other_run','wrong_tool','other_scope','wrong_revision'])
def test_agent_revision_requires_fresh_directory_evidence(variant):
    from app.v3.application.contracts import Observation
    from app.v3.domain.financial.contracts import DraftRevision
    run,ctx,_=fixture();stamp=NOW()
    data={'source':'financial-draft-directory-v1','items':[{'operation_id':'op','revision':1,'kind':'TRANSFER','status':'WAITING_INPUT'}]}
    raw=json.dumps({'kind':'financial_revision','operation_id':'op','revision':1,'changes':{'amount':500}})
    kwargs={**run.scope.model_dump(),'observation_id':'obs','run_id':run.run_id,'producer_node_id':'node',
            'tool_name':'list_financial_drafts','source':'financial-draft-directory-v1','tool_version':1,'data':data,
            'created_at':stamp-timedelta(minutes=2),'valid_until':stamp+timedelta(seconds=30)}
    if variant=='expired':kwargs['valid_until']=stamp-timedelta(seconds=1)
    if variant=='missing_expiry':kwargs['valid_until']=None
    if variant=='other_run':kwargs['run_id']='other'
    if variant=='wrong_tool':kwargs['tool_name']='query_banking'
    if variant=='other_scope':kwargs['conversation_id']='other'
    if variant=='wrong_revision':data['items'][0]['revision']=2
    obs=Observation(**kwargs)
    if variant=='valid':assert isinstance(parse_proposal(raw,allowed=True,context=ctx,run=run,observations={'obs':obs}),DraftRevision)
    else:
        with pytest.raises(ProviderError):parse_proposal(raw,allowed=True,context=ctx,run=run,observations={'obs':obs})


def test_browser_financial_summary_and_trusted_confirmation_control():
    import shutil
    pw=pytest.importorskip('playwright.sync_api');chromium=shutil.which('chromium')
    if not chromium:pytest.skip('Optional system Chromium not installed')
    source=(Path(__file__).resolve().parents[2]/'static/v3/playground.js').read_text('utf-8')
    js=source[source.index('function jalaliDate('):source.index('function renderList()')]+source[source.index('const finNames='):source.index('async function loadFinancial()')]+source[source.index('function renderFinancialDetail('):source.index('async function requestMockOtp(')]
    _,ctx,s=fixture();plan=transfer(s);q,_=quote(plan,s,{},ctx.customer_id);q['target_label']='<img src=x onerror=alert(1)>'
    op={'operation_id':'op','revision':0,'expected_version':1,'status':'AWAITING_CONFIRMATION','plan':plan.model_dump(),'quote':q,'synthetic':True,'generation_valid':True,'confirmable':True,'otp_status':'NOT_ISSUED','challenge':'a'*32,'digest':'b'*64,'expires_at':(NOW()+timedelta(minutes=2)).isoformat()}
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page();page.set_content('<div id="detail"></div>')
            page.add_script_tag(content='let financialDetail=document.getElementById("detail"),financialSelected=null,events=[];function setControls(){};async function submitFinancial(o,a,e){events.push([a,e])};function requestMockOtp(o){events.push(["issue",o.revision])};'+js)
            page.evaluate('o=>renderFinancialDetail(o)',op)
            assert page.locator('img').count()==0
            page.get_by_role('button',name='تأیید',exact=True).click()
            assert page.evaluate('events[0]')==['issue',0]
            op.update(otp_status='ISSUED',otp_expires_at=op['expires_at'])
            page.evaluate('o=>renderFinancialDetail(o,"1234")',op)
            page.locator('input').fill('۱۲۳۴')
            page.get_by_role('button',name='تأیید رمز').click()
            assert page.evaluate('events[1]')==['confirm',{'action':'CONFIRM_MOCK','challenge':'a'*32,'digest':'b'*64,'otp':'1234'}]
            op['confirmable']=False;page.evaluate('o=>renderFinancialDetail(o)',op)
            assert page.get_by_role('button',name='تأیید رمز').count()==0
            op['status']='SUCCEEDED';page.evaluate('o=>renderFinancialDetail(o)',op)
            assert page.locator('button').count()==0
        finally:browser.close()
