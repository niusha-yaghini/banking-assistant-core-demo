"""One model route; trusted arithmetic and an independently confirmed payment."""
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from pydantic import ValidationError
from app.v3.application.contracts import ConversationState
from app.v3.application.workflows import installment_funding as funding
from app.v3.domain.financial.rules import quote, apply, directory
from app.v3.composition.banking import local_workflow
from app.v3.application.workflows.presentation import public
from app.v3.application.workflows.service import resolve_queued_step
from app.v3.application.ports.storage import VersionConflict
from app.v3.infrastructure.llm.provider import ProviderError
from test_m11_financial_workflows import fixture, DAY
from test_m16_financial_routing import run
from test_m16_workflow_first import call
from test_m08_hybrid_context import Scenario, names
from test_m02_postgres_integration import settings

QUESTION='ببین حساب اصلیم چقد کم داره برای قسط وام ازدواجم همون مقدار از حساب پس اندازم بردار بهش اضافه کن و پرداخت کن'
ARGS={'funding_source_alias':'حساب پس اندازم','payment_account_alias':'حساب اصلیم','loan_alias':'وام ازدواجم'}


def seed_bank(main=10_000_000,savings=800_000_000,salary=120_000_000):
    r,ctx,seed=fixture()
    for a,balance in zip(seed['accounts']['items'],(main,salary,savings),strict=True):
        a.update(balance_rial=balance,balance_toman=balance//10)
    total=main+salary+savings
    seed['accounts']['summary'].update(total_balance_rial=total,total_balance_toman=total//10)
    return r,ctx,{'data':seed,'workflow_data':{},'generation':1,'bank_revision':0}


def operation(p,tail,bank,ctx):
    service=local_workflow(SimpleNamespace())
    q,status,error=service._quote(p,bank,ctx,tail)
    return dict(operation_id='funding',revision=0,status=status,plan=p.model_dump(),quote=q,
                expires_at=datetime.now(timezone.utc)+timedelta(minutes=5),receipt=None,error_code=error,
                generation=1,bank_revision=0,state_version=2,sequence_tail=tail)


def test_funding_one_inference_and_two_confirmable_operations(monkeypatch):
    def choose(messages,tools):
        assert 'prepare_installment_funding' in names(tools)
        return call('prepare_installment_funding',ARGS)
    provider=Scenario(choose)
    rendered,events=asyncio.run(run(provider,question=QUESTION))
    assert len(provider.requests)==1 and rendered.terminal_workflow=='prepare_installment_funding'
    assert isinstance(rendered.financial_plan,funding.FundingRequest)
    r,ctx,bank=seed_bank();before=deepcopy(bank)
    r=r.model_copy(update={'original_request':QUESTION})
    state=ConversationState(**r.scope.model_dump(),active_run_ref=r.run_id)
    monkeypatch.setattr('app.v3.persistence.banking.load_bank',AsyncMock(return_value=bank))
    service=local_workflow(SimpleNamespace(settings=SimpleNamespace(financial_workflows_enabled=True)))
    service._create=AsyncMock(return_value={})
    asyncio.run(service.prepare_for_run(None,ctx,state,r,rendered.financial_plan))
    p=service._create.call_args.args[4];tail=service._create.call_args.kwargs['sequence_tail']
    assert p.amount==20_000_000 and p.unit=='IRR' and p.scale is None and p.transfer_method=='UNSELECTED'
    assert p.source_account_id==bank['data']['accounts']['items'][2]['account_id']
    assert p.destination_account_id==bank['data']['accounts']['items'][0]['account_id']
    state=ConversationState(**r.scope.model_dump(),version=2)
    row=operation(p,tail,bank,ctx);view=public(row,bank,state)
    assert view['next_step']['slot']=='transfer_method' and view['funding_summary']['shortfall_rial']==20_000_000
    assert view['funding_summary']['payment_balance_rial']==10_000_000
    assert view['funding_summary']['installment_amount_rial']==30_000_000
    assert view['funding_summary']['funding_balance_rial']==800_000_000
    assert not {'unit','amount','destination'} & {c['slot'] for c in view['edit_controls']}
    revised,rev,expiry,q,status,error,challenge,digest=service._revision(ctx,state,bank,row,{'transfer_method':'INTERNAL'})
    assert status=='AWAITING_CONFIRMATION' and challenge and error is None and q['amount_rial']==20_000_000
    assert bank==before
    changed,metadata,receipt=apply(revised,q,bank['data'],bank['workflow_data'],ctx.customer_id,'a'*32,DAY)
    fresh={**bank,'data':changed,'workflow_data':metadata,'bank_revision':1}
    second=resolve_queued_step(tail[0],{'status':'SUCCEEDED','plan':revised.model_dump(),'receipt':receipt},fresh,ctx.customer_id)
    assert second.source_account_id==p.destination_account_id and second.installment_id
    q2,status=quote(second,changed,metadata,ctx.customer_id)
    assert q2['amount_rial']==30_000_000 and status=='AWAITING_CONFIRMATION'
    assert next(a for a in changed['accounts']['items'] if a['account_id']==second.source_account_id)['balance_rial']==30_000_000
    final,meta2,_=apply(second,q2,changed,metadata,ctx.customer_id,'b'*32,DAY)
    assert final['accounts']['items'][0]['balance_rial']==0
    assert final['accounts']['items'][2]['balance_rial']==780_000_000
    assert next(i for i in final['installments']['items'] if i['installment_id']==second.installment_id)['status']=='PAID'
    assert final['transactions']['items'][0]['amount_rial']==30_000_000
    assert len(provider.requests)==1 and bank==before


def test_already_funded_skips_transfer():
    r,ctx,bank=seed_bank(main=40_000_000)
    p,tail=funding.resolve(funding.FundingRequest(**ARGS),bank,ctx.customer_id,QUESTION)
    assert p.kind=='PAY_INSTALLMENT' and tail is None
    assert quote(p,bank['data'],{},ctx.customer_id)[0]['amount_rial']==30_000_000


@pytest.mark.parametrize('salary,has_alternative',[(120_000_000,True),(5_000_000,False)])
def test_insufficient_source_checked_before_method(salary,has_alternative):
    r,ctx,bank=seed_bank(savings=5_000_000,salary=salary)
    p,tail=funding.resolve(funding.FundingRequest(**ARGS),bank,ctx.customer_id,QUESTION)
    view=public(operation(p,tail,bank,ctx),bank,ConversationState(**r.scope.model_dump(),version=2))
    step=view['next_step']
    assert step['recovery'] and step['can_stop'] and step['slot']=='source_account_id'
    assert bool(step['options'])==has_alternative
    assert view['funding_summary']['remaining_shortfall_rial']==15_000_000
    assert view['error_code']=='FUNDING_SHORTFALL' and not view['confirmable']


def test_revision_recalculates_shortfall_and_protects_dependency():
    r,ctx,bank=seed_bank();p,tail=funding.resolve(funding.FundingRequest(**ARGS),bank,ctx.customer_id,QUESTION)
    row=operation(p,tail,bank,ctx);state=ConversationState(**r.scope.model_dump(),version=2)
    svc=local_workflow(SimpleNamespace())
    for changes in ({'unit':'TOMAN'},{'amount':1_000_000},{'destination_account_id':bank['data']['accounts']['items'][1]['account_id']}):
        with pytest.raises(VersionConflict,match='FUNDING_DEPENDENCY_CHANGED'):
            svc._revision(ctx,state,bank,row,changes)
    _,_,fresh=seed_bank(main=15_000_000)
    revised,_,_,q,status,_,_,_=svc._revision(ctx,state,fresh,row,{'transfer_method':'INTERNAL'})
    assert status=='AWAITING_CONFIRMATION' and revised.amount==15_000_000 and q['amount_rial']==15_000_000


def test_invalid_identity_and_model_amount_are_rejected():
    _,ctx,bank=seed_bank()
    with pytest.raises(ValidationError): funding.FundingRequest(**ARGS,amount=980_000_000)
    with pytest.raises(ProviderError,match='INVALID_FINANCIAL_PROPOSAL'):
        funding.resolve(funding.FundingRequest(**{**ARGS,'funding_source_alias':'حساب ناموجود'}),bank,ctx.customer_id,QUESTION)


def test_browser_shows_computation_before_method_and_no_unit_choice():
    from pathlib import Path
    import shutil
    pw=pytest.importorskip('playwright.sync_api');chromium=shutil.which('chromium')
    if not chromium: pytest.skip('Optional system Chromium not installed')
    root=Path(__file__).resolve().parents[2];s=(root/'static/v3/playground.js').read_text('utf-8')
    js=s[s.index('function jalaliDate('):s.index('function renderList()')]+s[s.index('const finNames='):s.index('async function loadFinancial()')]+s[s.index('function renderFinancialDetail('):s.index('async function requestMockOtp(')]
    r,ctx,bank=seed_bank();p,tail=funding.resolve(funding.FundingRequest(**ARGS),bank,ctx.customer_id,QUESTION)
    op=public(operation(p,tail,bank,ctx),bank,ConversationState(**r.scope.model_dump(),version=2));op['expires_at']=op['expires_at'].isoformat()
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page();page.set_content('<div id="detail"></div>')
            page.add_script_tag(content='let financialDetail=document.getElementById("detail"),financialSelected=null,events=[];function setControls(){};async function submitFinancial(o,a,e){events.push([o.operation_id,a,e])};'+js)
            page.evaluate('o=>renderFinancialDetail(o)',op)
            assert page.locator('#detail').inner_text().find('کسری لازم برای انتقال')>=0
            assert '۲۰٬۰۰۰٬۰۰۰ ریال' in page.locator('#detail').inner_text()
            assert page.get_by_role('button',name='تومان',exact=True).count()==0
            assert page.get_by_role('button',name='تغییر مبلغ',exact=True).count()==0
            page.get_by_role('button',name='انتقال داخلی (حساب به حساب)',exact=True).click()
            assert page.evaluate('events')==[['funding','revise',{'changes':{'transfer_method':'INTERNAL'}}]]
        finally: browser.close()


def test_real_funding_transfer_then_payment_with_separate_confirmation(settings, monkeypatch):
    # Exercise the original sequence with its fixed balances and 30M installment.
    async def original_fixture(conn):
        return 1
    monkeypatch.setattr("app.v3.persistence.banking.current_fixture_version", original_fixture)
    from app.v3.persistence.banking import PostgresBankingReader
    from app.v3.domain.financial.contracts import Plan, Prepare, Revision, Confirm, OtpRequest
    from app.v3.domain.financial.rules import CONFIRM_PERMISSION
    from app.v3.composition.postgres import PostgresRepository
    from app.v3.storage.migrate import migrate
    from app.v3.composition.agent_runtime import AgentRuntime
    from app.v3.application.contracts import RunStatus
    from test_m02_postgres_integration import principal, make_chat, run as run_real
    async def scenario():
        cfg=settings.model_copy(update={'agent_enabled':True,'mock_banking_enabled':True,'financial_workflows_enabled':True,'workflow_first_enabled':True,'intelligence_provider':'mock','tool_catalog_mode':'hybrid','num_ctx':16384,'max_output_tokens':2048})
        await migrate(cfg);repo=PostgresRepository(cfg);_,owner=await principal(repo)
        owner=owner.model_copy(update={'permissions':owner.permissions|CONFIRM_PERMISSION});_,ctx=await make_chat(repo,owner)
        bank=PostgresBankingReader(repo);seed=await bank.snapshot(ctx)
        provider=Scenario(call('prepare_installment_funding',ARGS));runtime=AgentRuntime(cfg,repo,provider=provider)
        await runtime.start()
        async def confirm(op,tag):
            challenge={k:op[k] for k in ('expected_version','revision','digest','challenge')}
            issued=await runtime.financial.issue_otp(ctx,op['operation_id'],OtpRequest(**challenge))
            body=Confirm(**challenge,otp=issued['demo_code'],client_event_id=tag,action='CONFIRM_MOCK')
            return await runtime.financial.change(ctx,op['operation_id'],body,'CONFIRM'),body
        try:
            a,_,s=seed['accounts']['items']
            # Set up a real shortfall via the same trusted mock ledger, not SQL.
            p=Plan(kind='TRANSFER',source_account_id=a['account_id'],destination_account_id=s['account_id'],amount=a['balance_rial']-10_000_000,unit='IRR',transfer_method='INTERNAL')
            setup=await runtime.financial.prepare(ctx,Prepare(client_event_id='funding-setup',expected_version=(await repo.state(ctx)).version,plan=p))
            await confirm(setup,'funding-setup-confirm')
            before=await bank.snapshot(ctx)
            r=await runtime.submit(ctx,'funding-start',QUESTION,(await repo.state(ctx)).version)
            await asyncio.gather(*list(runtime.tasks.values()));completed=await repo.get_run(ctx,r.run_id)
            assert completed.status==RunStatus.COMPLETED
            op=await runtime.financial.get(ctx,completed.checkpoint_ref)
            assert op['next_step']['slot']=='transfer_method' and op['funding_summary']['shortfall_rial']==20_000_000
            op=await runtime.financial.change(ctx,op['operation_id'],Revision(client_event_id='funding-method',expected_version=op['expected_version'],revision=op['revision'],changes={'transfer_method':'INTERNAL'}),'REVISE')
            assert op['confirmable'] and await bank.snapshot(ctx)==before
            first,body=await confirm(op,'funding-first');assert first['status']=='SUCCEEDED'
            next_op=await runtime.financial.get(ctx,first['next_operation_id']);assert next_op['confirmable'] and next_op['plan']['source_account_id']==a['account_id']
            duplicate=await runtime.financial.change(ctx,op['operation_id'],body,'CONFIRM');assert duplicate['next_operation_id']==first['next_operation_id']
            middle=await bank.snapshot(ctx);assert middle['accounts']['items'][0]['balance_rial']==30_000_000
            assert next(i for i in middle['installments']['items'] if i['installment_id']==next_op['plan']['installment_id'])['status']!='PAID'
            second,_=await confirm(next_op,'funding-second');assert second['status']=='SUCCEEDED'
            final=await bank.snapshot(ctx);assert final['accounts']['items'][0]['balance_rial']==0
            assert next(i for i in final['installments']['items'] if i['installment_id']==next_op['plan']['installment_id'])['status']=='PAID'
            assert final['transactions']['items'][0]['amount_rial']==30_000_000 and len(provider.requests)==1
        finally:await runtime.close()
    run_real(scenario())
