"""M17-v6: actual runtime routing, not a real model quality benchmark."""
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import pytest
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry, CapabilityRegistry
from app.v3.application.banking.fixtures import MockBankingReader
from app.v3.application.contracts import ConversationState
from app.v3.infrastructure.llm.provider import ProviderError, ollama_metrics
from app.v3.application.state.memory import MemorySession
from app.v3.domain.financial.contracts import Plan
from app.v3.domain.financial.rules import quote, apply
from app.v3.composition.banking import local_workflow
from app.v3.application.workflows.presentation import public
from test_m16_workflow_first import call
from test_m16_financial_routing import CONFIG
from test_m08_hybrid_context import Scenario, names
from test_m17_v5_workflow_recovery import data_after_transfer
from test_m11_financial_workflows import DAY


class CurrentReader(MockBankingReader):
    def __init__(self, data):
        super().__init__(DAY);self.data=data;self.reads=0
    async def snapshot(self,ctx):
        self.reads+=1
        return deepcopy(self.data)


class RepairProvider(Scenario):
    async def repair_tools(self,messages,tools):
        return await self.infer(messages,tools)


async def pending_case(provider,events=None, config=CONFIG, reproduce_trace=False):
    run,ctx,seed,meta,receipt,loan,small,large=data_after_transfer()
    if reproduce_trace:
        a,_,b=seed['accounts']['items']
        payment=Plan(kind='PAY_INSTALLMENT',loan_id=loan['loan_id'],installment_id=small['installment_id'],source_account_id=b['account_id'])
        seed,meta,_=apply(payment,quote(payment,seed,meta,ctx.customer_id)[0],seed,meta,ctx.customer_id,'b'*32,DAY)
        transfer=Plan(kind='TRANSFER',source_account_id=a['account_id'],destination_account_id=b['account_id'],amount=2,scale='MILLION',unit='TOMAN',transfer_method='INTERNAL')
        seed,meta,receipt=apply(transfer,quote(transfer,seed,meta,ctx.customer_id)[0],seed,meta,ctx.customer_id,'c'*32,DAY)
    run=run.model_copy(update={'original_request':'بگو حالا تو حسابام چقد پول دارم'})
    ctx=ctx.model_copy(update={'permissions':ctx.permissions-{'mock_banking.confirm','mock_banking.reset'}})
    before=deepcopy(seed);receipt_before=deepcopy(receipt)
    plan=Plan(kind='PAY_INSTALLMENT',loan_id=loan['loan_id'],installment_id=large['installment_id'])
    quote_data,status=quote(plan,seed,meta,ctx.customer_id)
    row=dict(operation_id='payment',revision=0,status=status,plan=plan.model_dump(),quote=quote_data,
             expires_at=datetime.now(timezone.utc)+timedelta(minutes=5),receipt=None,error_code=None,generation=1,bank_revision=1,state_version=2)
    prior=deepcopy(row)
    state=ConversationState(**run.scope.model_dump(),version=2,active_run_ref=run.run_id)
    memory=MemorySession(ctx,run,state)
    active={'operation_id':'payment','revision':0,'summary':{'kind':'PAY_INSTALLMENT','loan_alias':loan['alias'],'source_alias':None,'due_date':large['due_date'],'missing':['source_account_id']}}
    reader=CurrentReader(seed);registry=banking_registry(reader,settings=config)
    registry=CapabilityRegistry([*registry.values(),local_workflow(None).directory_capability()])
    events=[] if events is None else events
    async def record(k,p):events.append((k,p))
    result=await execute(provider,config,run,[],record,ctx,registry,memory=memory,return_rendered=True,
                         allow_interactions=True,allow_financial=True,active_transfer=active)
    assert seed==before and receipt==receipt_before and row==prior
    # Independently verify the preserved draft can still present its recovery options.
    reopened=public(row,{'data':seed,'workflow_data':meta,'generation':1,'bank_revision':1},state.model_copy(update={'version':8,'active_run_ref':None}))
    assert reopened['next_step']['recovery'] and not reopened['confirmable'] and reopened['needs_revision']
    return result,events,reader


@pytest.mark.parametrize('args',[{'entity':'accounts','operation':'SUM','field':'balance_rial'},
    {'query':{'entity':'accounts'},'operation':'SUM','field':'balance_rial'}])
def test_original_failed_call_normalizes_and_finishes_once(args):
    p=Scenario(call('aggregate_and_present',args))
    result,events,reader=asyncio.run(pending_case(p))
    assert result.terminal_workflow=='aggregate_and_present' and result.financial_plan is None
    assert '۱٬۱۷۰٬۰۰۰٬۰۰۰ ریال' in result.content
    assert reader.reads==1 and len(p.requests)==1
    assert not any(k=='TOOL_REJECTED' for k,_ in events)
    first=next(v for k,v in events if k=='INFERENCE_STARTED')
    assert first['context_bytes']<=14336 and first['pending_financial_draft']
    assert first['context_headroom_bytes_proxy']>1000
    if 'entity' in args:
        assert next(v for k,v in events if k=='TOOL_STARTED')['argument_normalization'][0]['operation']=='nest_flat_query_fields'


def test_account_overview_current_rows_and_total_from_one_read():
    p=Scenario(call('account_overview',{'presentation':'table','include_total':True}))
    result,events,reader=asyncio.run(pending_case(p))
    assert result.terminal_workflow=='account_overview' and len(p.requests)==1 and reader.reads==1
    assert result.financial_plan is None and len(result.binding_refs)==2
    table=next(b for b in result.blocks if b.type=='table');metric=next(b for b in result.blocks if b.type=='metric')
    assert '۲۳۰٬۰۰۰٬۰۰۰ ریال' in str(table.rows) and '۸۲۰٬۰۰۰٬۰۰۰ ریال' in str(table.rows)
    assert metric.value=='۱٬۱۷۰٬۰۰۰٬۰۰۰ ریال'
    assert sum(k=='TOOL_STARTED' for k,_ in events)==1



def test_recorded_balance_scenario_after_prior_payment_and_two_transfers():
    p=Scenario(call('account_overview',{'presentation':'table'}))
    result,events,reader=asyncio.run(pending_case(p,reproduce_trace=True))
    assert reader.reads==1 and len(p.requests)==1
    table=next(b for b in result.blocks if b.type=='table')
    assert '۲۱۰٬۰۰۰٬۰۰۰ ریال' in str(table.rows) and '۸۱۰٬۰۰۰٬۰۰۰ ریال' in str(table.rows)
    assert next(b for b in result.blocks if b.type=='metric').value=='۱٬۱۴۰٬۰۰۰٬۰۰۰ ریال'

def test_flat_filter_keeps_all_constraints_and_nested_conflicts_rejected():
    args={'entity':'accounts','operation':'SUM','field':'balance_rial','filter':{'op':'AND','children':[
        {'field':'status','op':'EQ','value':'ACTIVE'},{'field':'balance_rial','op':'GT','value':200_000_000}]}}
    result,_,_=asyncio.run(pending_case(Scenario(call('aggregate_and_present',args))))
    assert '۱٬۰۵۰٬۰۰۰٬۰۰۰ ریال' in result.content
    events=[]
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(pending_case(Scenario(call('aggregate_and_present',{**args,'query':{'entity':'loans'}})),events))
    assert not any(k=='TOOL_STARTED' for k,_ in events)


def test_targeted_repair_uses_only_rejected_schema_and_no_bank_effect():
    def repair(messages,tools):
        assert names(tools)=={'aggregate_and_present'}
        assert 'NO calls in that batch ran' in messages[0]['content']
        return call('aggregate_and_present',{'entity':'accounts','operation':'SUM','field':'balance_rial'})
    p=RepairProvider(call('aggregate_and_present',{'entity':'accounts','operation':'SUM','field':'wrong_field'}),repair)
    result,events,reader=asyncio.run(pending_case(p))
    assert result.terminal_workflow=='aggregate_and_present' and len(p.requests)==2 and reader.reads==1
    first,second=[v for k,v in events if k=='INFERENCE_STARTED']
    assert second['repair_schema_scope']==['aggregate_and_present'] and second['native_tool_schema_bytes']<first['native_tool_schema_bytes']
    assert second['context_bytes']<=14336 and sum(k=='TOOL_STARTED' for k,_ in events)==1


def test_too_small_context_reports_budget_without_fake_inference():
    events=[];p=Scenario()
    with pytest.raises(ProviderError,match='CONTEXT_BUDGET'):
        asyncio.run(pending_case(p,events,CONFIG.model_copy(update={'num_ctx':3072,'max_output_tokens':2048})))
    failure=next(v for k,v in events if k=='CONTEXT_BUDGET_REJECTED')
    assert failure['context_bytes']>failure['context_budget_bytes_proxy']
    assert not p.requests and not any(k=='INFERENCE_STARTED' for k,_ in events)


def test_provider_diagnostics_no_raw_thinking_or_unknown_metrics():
    assert ollama_metrics({'total_duration':3_500_000,'prompt_eval_duration':2_000_000,'eval_duration':True,
        'load_duration':-1,'done_reason':'length','thinking':'secret'})=={'provider_total_ms':3,'provider_prefill_ms':2,'provider_finish_reason':'length'}


def test_browser_resume_is_explicit_and_no_mutation_on_dismiss():
    pw=pytest.importorskip('playwright.sync_api');chromium=shutil.which('chromium')
    if not chromium:pytest.skip('Optional system Chromium not installed')
    source=(Path(__file__).resolve().parents[2]/'static/v3/playground.js').read_text('utf-8')
    js=source[source.index('const finNames='):source.index('function finPath(')]+source[source.index('function renderFinancialResume('):source.index('async function loadFinancial(')]
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page();page.set_content('<article id="result">موجودی حساب‌ها</article>')
            page.add_script_tag(content='let opened=[];async function openFinancialOperation(id){opened.push(id)};'+js)
            page.evaluate('renderFinancialResume(document.getElementById("result"),[{operation_id:"payment",plan:{kind:"PAY_INSTALLMENT"}}])')
            page.get_by_role('button',name='فعلاً نه').click();assert page.evaluate('opened')==[]
            page.evaluate('renderFinancialResume(document.getElementById("result"),[{operation_id:"payment",plan:{kind:"PAY_INSTALLMENT"}}])')
            page.get_by_role('button',name='ادامه پرداخت کامل قسط').click();assert page.evaluate('opened')==['payment']
            assert 'موجودی حساب‌ها' in page.locator('#result').inner_text()
        finally:browser.close()
