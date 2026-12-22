"""Sequential draft workflows: model routing, trusted slots, and ordinal identity."""
import asyncio
from datetime import datetime, timezone
from copy import deepcopy
import pytest
from pydantic import ValidationError
from app.v3.application.contracts import MemorySnapshot, HistoricalEntity, PresentedCollection, ConversationState, RunStatus
from app.v3.application.workflows.routing import SequenceRequest, InstallmentRequest, InstallmentContinuation, resolve_installment
from app.v3.application.workflows.stateful import next_step, installment_changes
from app.v3.domain.financial.contracts import Plan, Revision, Confirm, OtpRequest
from app.v3.domain.financial.rules import quote, apply, directory, CONFIRM_PERMISSION
from app.v3.composition.banking import local_workflow
from app.v3.application.workflows.transfers import resolve_transfer
from test_m11_financial_workflows import fixture, DAY
from test_m16_financial_routing import run, CONFIG
from test_m16_workflow_first import call
from test_m08_hybrid_context import Scenario, names
from test_m02_postgres_integration import settings, principal, make_chat, run as run_real

SEQUENCE={'steps':[{'kind':'TRANSFER','source_alias':'حساب اصلی','target_alias':'حساب پس انداز','amount':2_000_000}, {'kind':'PAY_INSTALLMENT','loan_alias':'وام ازدواج'}]}
QUESTION='از حساب اصلیم دو میلیون به حساب پس اندازم منتقل کن و قسط ازدواجم رو هم بده'


def test_initial_sequence_is_one_call_and_keeps_unknown_unit():
    def choose(messages,tools):
        assert 'prepare_sequence' in names(tools)
        return call('prepare_sequence',SEQUENCE)
    provider=Scenario(choose); result,events=asyncio.run(run(provider,question=QUESTION))
    assert isinstance(result.financial_plan,SequenceRequest)
    assert len(provider.requests)==1 and result.terminal_workflow=='prepare_sequence'
    r,ctx,seed=fixture();bank={'data':seed,'workflow_data':{}}
    p=resolve_transfer(result.financial_plan.steps[0].request(),bank,ctx.customer_id)
    assert p.missing()==['unit']
    step=next_step(p,seed,{},ctx.customer_id)
    assert step['slot']=='unit' and [o['changes']['unit'] for o in step['options']]==['TOMAN','IRR']
    p=Plan.model_validate({**p.model_dump(),'unit':'TOMAN'})
    q,status=quote(p,seed,{},ctx.customer_id)
    assert status=='AWAITING_CONFIRMATION' and q['amount_rial']==20_000_000
    changed,meta,_=apply(p,q,seed,{},ctx.customer_id,'a'*32,DAY)
    assert changed['accounts']['items'][0]['balance_rial']==230_000_000
    second=resolve_installment(result.financial_plan.steps[1].request(),{'data':changed,'workflow_data':meta},ctx.customer_id)
    assert second.loan_id and second.installment_id is None
    choice=next_step(second,changed,meta,ctx.customer_id)
    assert choice['slot']=='installment_id' and len(choice['options'])==2
    assert all('ازدواج' in opt['label'] and 'ریال' in opt['label'] for opt in choice['options'])
    second=Plan.model_validate({**second.model_dump(),**choice['options'][0]['changes']})
    assert next_step(second,changed,meta,ctx.customer_id)['slot']=='source_account_id'

@pytest.mark.parametrize('extra',[{'otp':'1234'},{'condition':{'op':'GT'}},{'loan_alias':'وام ازدواج'},{'amount':True}])
def test_sequence_rejects_invalid_member(extra):
    data=deepcopy(SEQUENCE);data['steps'][0].update(extra)
    with pytest.raises(ValidationError):SequenceRequest.model_validate(data)


def presentation(run,ctx,ids):
    scope=run.scope.model_dump();base=dict(**scope,source_run_id='prior-run',source_message_id='prior-msg',observation_id='prior-obs',entity='installments')
    rows=tuple(HistoricalEntity(**base,entity_id=x,row_index=i) for i,x in enumerate(ids))
    p=PresentedCollection(**base,presentation_id='prior-presentation',rows=rows,fields=('amount_rial','due_date','status'),version=1,created_at=datetime.now(timezone.utc))
    return MemorySnapshot(version=1,presentations=(p,))


def test_ordinal_is_previous_displayed_identity_not_dataset_position():
    r,ctx,seed=fixture();bank={'data':seed,'workflow_data':{}}
    rows=directory(seed,{},ctx.customer_id)['installments'];unpaid=[i for i in rows if i['status']=='UNPAID']
    # Exact screenshot order: mortgage, marriage first, marriage later.
    ids=[i['installment_id'] for i in sorted(unpaid,key=lambda r: (r['due_date'], -r['amount_rial']))]; assert len(ids)==3
    mem=presentation(r,ctx,ids)
    p=resolve_installment(InstallmentRequest(row_number=3),bank,ctx.customer_id,memory=mem)
    assert p.installment_id==ids[2] and p.missing()==['source_account_id']
    step=next_step(p,seed,{},ctx.customer_id)
    assert step['slot']=='installment_id' and step['recovery'] and step['can_stop']
    assert '1,170,000,000 ریال' in step['prompt']
    assert any(o['changes'].get('installment_id') not in (None,p.installment_id) for o in step['options'])
    assert resolve_installment(InstallmentRequest(row_number=3),bank,ctx.customer_id).installment_id is None
    other=mem.presentations[0].model_copy(update={'presentation_id':'other'})
    assert resolve_installment(InstallmentRequest(row_number=3),bank,ctx.customer_id,memory=mem.model_copy(update={'presentations':(mem.presentations[0],other)})).installment_id is None
    change=installment_changes(InstallmentContinuation(operation_id='active',revision=1,source_alias='حساب حقوق'),p,bank,ctx.customer_id,mem)
    assert change=={'source_account_id':seed['accounts']['items'][1]['account_id']}


def test_sequence_full_postgres_ledger_and_independent_otp(settings, monkeypatch):
    # Exercise the original sequence with its fixed balances and 30M installment.
    async def original_fixture(conn):
        return 1
    monkeypatch.setattr("app.v3.persistence.banking.current_fixture_version", original_fixture)
    from app.v3.composition.postgres import PostgresRepository
    from app.v3.storage.migrate import migrate
    from app.v3.composition.agent_runtime import AgentRuntime
    from app.v3.persistence.banking import PostgresBankingReader
    async def scenario():
        cfg=settings.model_copy(update={'agent_enabled':True,'mock_banking_enabled':True,'financial_workflows_enabled':True,'workflow_first_enabled':True,'intelligence_provider':'mock','tool_catalog_mode':'hybrid','num_ctx':16384,'max_output_tokens':2048})
        await migrate(cfg);repo=PostgresRepository(cfg);_,owner=await principal(repo)
        owner=owner.model_copy(update={'permissions':owner.permissions|CONFIRM_PERMISSION});_,ctx=await make_chat(repo,owner)
        bank=PostgresBankingReader(repo);seed=await bank.snapshot(ctx)
        provider=Scenario(call('prepare_sequence',SEQUENCE),call('account_overview',{'presentation':'table'}));runtime=AgentRuntime(cfg,repo,provider=provider)
        await runtime.start()
        async def revise(op,changes,tag):
            return await runtime.financial.change(ctx,op['operation_id'],Revision(client_event_id=tag,expected_version=op['expected_version'],revision=op['revision'],changes=changes),'REVISE')
        async def confirm(op,tag):
            challenge={k:op[k] for k in ('expected_version','revision','digest','challenge')}
            issued=await runtime.financial.issue_otp(ctx,op['operation_id'],OtpRequest(**challenge))
            body=Confirm(**challenge,otp=issued['demo_code'],client_event_id=tag,action='CONFIRM_MOCK')
            return await runtime.financial.change(ctx,op['operation_id'],body,'CONFIRM'),body
        try:
            r=await runtime.submit(ctx,'sequence-start',QUESTION,0)
            await asyncio.gather(*list(runtime.tasks.values()));completed=await repo.get_run(ctx,r.run_id)
            assert completed.status==RunStatus.COMPLETED
            op=await runtime.financial.get(ctx,completed.checkpoint_ref)
            assert op['next_step']['slot']=='unit' and op['sequence_remaining']==1
            op=await revise(op,{'unit':'TOMAN'},'unit');assert op['next_step']['slot']=='transfer_method' and not op['confirmable']
            op=await revise(op,{'transfer_method':'INTERNAL'},'method');assert op['confirmable'] and await bank.snapshot(ctx)==seed
            first,body=await confirm(op,'confirm-first');assert first['status']=='SUCCEEDED'
            next_op=await runtime.financial.get(ctx,first['next_operation_id']);assert next_op['next_step']['slot']=='installment_id'
            again=await runtime.financial.change(ctx,op['operation_id'],body,'CONFIRM');assert again['next_operation_id']==first['next_operation_id']
            blocked=next(o for o in next_op['next_step']['options'] if '1,170,000,000 ریال' in o['label'])
            next_op=await revise(next_op,blocked['changes'],'select-blocked-installment')
            assert next_op['next_step']['slot']=='installment_id' and next_op['next_step']['recovery']
            assert not next_op['confirmable'] and not next_op.get('challenge')
            assert (await bank.snapshot(ctx))['accounts']['items'][0]['balance_rial']==230_000_000
            # Interrupt blocked payment with an unrelated read. No debit or
            # implicit financial revision; the same operation is recoverable.
            before_read=await bank.snapshot(ctx);pending_before=next_op
            state=await repo.state(ctx)
            read=await runtime.submit(ctx,'read-after-block','بگو حالا تو حسابام چقد پول دارم',state.version)
            await asyncio.gather(*list(runtime.tasks.values()))
            read_result=await repo.get_run(ctx,read.run_id)
            assert read_result.status==RunStatus.COMPLETED and read_result.termination_reason=='WORKFLOW_FINAL_RESPONSE'
            assert await bank.snapshot(ctx)==before_read
            next_op=await runtime.financial.get(ctx,pending_before['operation_id'])
            assert next_op['revision']==pending_before['revision'] and next_op['plan']==pending_before['plan']
            assert next_op['next_step']['recovery'] and not next_op['confirmable']
            selected=next(o for o in next_op['next_step']['options'] if '30,000,000 ریال' in o['label'])
            next_op=await revise(next_op,selected['changes'],'select-alternative-installment')
            assert next_op['next_step']['slot']=='source_account_id'
            source=next(o for o in next_op['next_step']['options'] if 'حقوق' in o['label'])
            next_op=await revise(next_op,source['changes'],'select-source')
            second,_=await confirm(next_op,'confirm-second')
            assert second['status']=='SUCCEEDED' and not second.get('next_operation_id') and len(provider.requests)==2
            latest=await bank.snapshot(ctx);assert latest['accounts']['items'][0]['balance_rial']==230_000_000
            assert latest['accounts']['items'][1]['balance_rial']==90_000_000
            assert any(i['installment_id']==second['plan']['installment_id'] and i['status']=='PAID' for i in latest['installments']['items'])
            assert latest['transactions']['items'][0]['amount_rial']==30_000_000
        finally:await runtime.close()
    run_real(scenario())


def test_browser_numbered_rows_rial_and_plain_text():
    from pathlib import Path
    import shutil
    pw=pytest.importorskip('playwright.sync_api');chromium=shutil.which('chromium')
    if not chromium:pytest.skip('Optional system Chromium not installed')
    source=(Path(__file__).resolve().parents[2]/'static/v3/playground.js').read_text('utf-8')
    js=source[source.index('function jalaliDate('):source.index('function renderList()')]+source[source.index('function renderResponseSnapshot('):source.index('function renderMessages(')]
    payload={'schema_version':1,'component_version':1,'origin':'BACKEND','blocks':[{'type':'text','content':'**اقساط**'},{'type':'table','headers':['نام','مبلغ','مبلغ'],'rows':[['<img src=x onerror=alert(1)>','۳۰٬۰۰۰٬۰۰۰ ریال','۳٬۰۰۰٬۰۰۰ تومان'],['وام ازدواج','۱٬۱۷۰٬۰۰۰٬۰۰۰ ریال','۱۱۷٬۰۰۰٬۰۰۰ تومان']]}]}
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page();page.set_content('<div id="result"></div>');page.add_script_tag(content=js)
            assert page.evaluate('p=>renderResponseSnapshot(document.getElementById("result"),p)',payload)
            assert page.locator('th').all_text_contents()==['ردیف','نام','مبلغ']
            assert page.locator('tbody tr td:first-child').all_text_contents()==['۱','۲']
            assert '**' not in page.locator('#result').inner_text() and 'تومان' not in page.locator('#result').inner_text()
            assert page.locator('img').count()==0
        finally:browser.close()

@pytest.mark.parametrize('continuation',[False,True])
def test_row_routing_with_history_at_real_context_budget(continuation):
    from app.v3.application.agent.loop import execute
    from app.v3.application.agent.registry import banking_registry, CapabilityRegistry
    from app.v3.application.banking.fixtures import MockBankingReader
    from app.v3.application.state.memory import MemorySession
    r,ctx,seed=fixture();r=r.model_copy(update={'original_request':'از حساب حقوقم' if continuation else 'سومی رو پرداخت کن'})
    ctx=ctx.model_copy(update={'permissions':ctx.permissions-{'mock_banking.confirm','mock_banking.reset'}})
    rows=directory(seed,{},ctx.customer_id)['installments'];ids=[i['installment_id'] for i in sorted((r for r in rows if r['status']=='UNPAID'),key=lambda r:(r['due_date'],-r['amount_rial']))]
    mem=MemorySession(ctx,r,ConversationState(**r.scope.model_dump(),active_run_ref=r.run_id,memory=presentation(r,ctx,ids)))
    registry=banking_registry(MockBankingReader(DAY),settings=CONFIG)
    registry=CapabilityRegistry([*registry.values(),local_workflow(None).directory_capability()])
    active={'operation_id':'active','revision':1,'summary':{'kind':'PAY_INSTALLMENT','source_alias':None,'loan_alias':'وام ازدواج','due_date':'2027-01-07','missing':['source_account_id']}} if continuation else None
    def choose(messages,tools):
        assert 'Latest installment list: 3 numbered rows' in messages[0]['content']
        name='continue_installment_payment' if continuation else 'prepare_installment_payment'
        assert name in names(tools)
        return call(name,{'source_alias':'حساب حقوق'} if continuation else {'row_number':3})
    provider=Scenario(choose);events=[]
    async def record(k,p):events.append((k,p))
    result=asyncio.run(execute(provider,CONFIG,r,[],record,ctx,registry,memory=mem,return_rendered=True,allow_interactions=True,allow_financial=True,active_transfer=active))
    assert len(provider.requests)==1 and all(p['context_bytes']<=14336 for k,p in events if k=='INFERENCE_STARTED')
    if continuation: assert isinstance(result.financial_plan,InstallmentContinuation)
    else: assert result.financial_plan.row_number==3
