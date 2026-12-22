"""M17 acceptance tests with controlled model outputs and synthetic fixtures."""
import asyncio
from datetime import date
from copy import deepcopy
import pytest
from pydantic import ValidationError
from app.v3.domain.calendar import resolve_period, jalali_to_date
from app.v3.domain.queries.contracts import SemanticPeriod
from app.v3.domain.financial.contracts import Plan
from app.v3.application.workflows.stateful import next_step, transfer_changes
from app.v3.application.workflows.routing import TransferContinuation
from app.v3.domain.financial.rules import quote, apply
from app.v3.application.workflows.read_plan import ReadPlan
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry, CapabilityRegistry
from app.v3.application.banking.fixtures import MockBankingReader
from app.v3.composition.banking import local_workflow
from app.v3.application.contracts import ConversationState
from app.v3.application.state.memory import MemorySession
from test_m16_workflow_first import run, call
from test_m16_financial_routing import CONFIG
from test_m08_hybrid_context import Scenario, names
from test_m11_financial_workflows import fixture, DAY

@pytest.mark.parametrize('spec,expected',[
    ({'kind':'LAST_N','amount':3,'unit':'MONTH'},('2026-09-08','2026-12-08')),
    ({'kind':'JALALI_MONTH','month':8},('2026-10-23','2026-11-21')),
    ({'kind':'PREVIOUS_MONTH'},('2026-10-23','2026-11-21')),
    ({'kind':'YESTERDAY'},('2026-12-07','2026-12-07')),
    ({'kind':'YEAR_TO_DATE'},('2026-03-21','2026-12-08')),
])
def test_period(spec,expected):
    assert tuple(x.isoformat() for x in resolve_period(SemanticPeriod(**spec),DAY))==expected

def test_invalid_period():
    with pytest.raises(ValidationError):SemanticPeriod(kind='LAST_N',amount=3)
    with pytest.raises(ValueError):jalali_to_date(1405,8,31)

@pytest.mark.parametrize('spec', [{'kind':'LAST_N','amount':3,'unit':'MONTH'},{'kind':'JALALI_MONTH','month':8}])
def test_transaction_query_one_inference(spec):
    p=Scenario(call('query_and_present',{'entity':'transactions','period':spec,'fields':['date','amount_toman','direction','category']}))
    result,events=asyncio.run(run(p,request='تراکنش‌هایم را نشان بده'))
    data=next(v['observation']['data'] for k,v in events if k=='OBSERVATION_CREATED')
    assert data['count']>0 and data['coverage']['requested']['from'].startswith('2026-')
    assert len(p.requests)==1 and result.terminal_workflow=='query_and_present'
    assert '۱۴۰۵/' in result.content


def test_slot_choices_and_quote_without_mutating_balance():
    _,ctx,s=fixture(); original=deepcopy(s)
    plan=Plan(kind='TRANSFER',amount=500,unit='TOMAN')
    first=next_step(plan,s,{},ctx.customer_id)
    assert first['slot']=='source_account_id' and len(first['options'])==3
    plan=Plan.model_validate({**plan.model_dump(),**first['options'][0]['changes']})
    second=next_step(plan,s,{},ctx.customer_id)
    assert second['slot']=='destination'
    assert all(x['changes'].get('destination_account_id')!=plan.source_account_id for x in second['options'])
    dest=next(x for x in second['options'] if x['changes'].get('destination_account_id'))
    plan=Plan.model_validate({**plan.model_dump(),**dest['changes']})
    assert next_step(plan,s,{},ctx.customer_id) is None
    q,status=quote(plan,s,{},ctx.customer_id)
    assert status=='AWAITING_CONFIRMATION' and q['amount_rial']==5000 and original==s
    changed,_,_=apply(plan,q,s,{},ctx.customer_id,'f'*32,DAY)
    assert [x['amount_rial'] for x in changed['transactions']['items'][:2]]==[5000,5000]


def test_natural_language_continuation_keeps_existing_amount():
    r,ctx,seed=fixture();r=r.model_copy(update={'original_request':'از حساب حقوقم'})
    ctx=ctx.model_copy(update={'permissions':ctx.permissions-{'mock_banking.confirm','mock_banking.reset'}})
    registry=banking_registry(MockBankingReader(DAY),settings=CONFIG)
    registry=CapabilityRegistry([*registry.values(),local_workflow(None).directory_capability()])
    mem=MemorySession(ctx,r,ConversationState(**r.scope.model_dump(),active_run_ref=r.run_id))
    active={'operation_id':'a'*32,'revision':1,'summary':{'kind':'TRANSFER','amount':500,'unit':'TOMAN','missing':['source_account_id','destination']}}
    def choose(messages,tools):
        assert 'continue_transfer' in names(tools)
        schema=next(t['function']['parameters'] for t in tools if t['function']['name']=='continue_transfer')
        assert 'operation_id' not in schema['properties']
        return call('continue_transfer',{'source_alias':'حساب حقوق'})
    p=Scenario(choose);events=[]
    async def record(k,v):events.append((k,v))
    result=asyncio.run(execute(p,CONFIG,r,[],record,ctx,registry,memory=mem,return_rendered=True,allow_interactions=True,allow_financial=True,active_transfer=active))
    assert isinstance(result.financial_plan,TransferContinuation) and len(p.requests)==1
    changes=transfer_changes(result.financial_plan,{'data':seed,'workflow_data':{}},ctx.customer_id)
    assert changes=={'source_account_id':seed['accounts']['items'][1]['account_id'],'source_card_id':None}


def test_composed_read_plan():
    plan={'steps':[{'id':'b','tool':'query_and_present','arguments':{'entity':'accounts','fields':['alias','balance_rial'],'filter':{'op':'EQ','field':'alias','value':'حساب حقوق'},'limit':1}},
                   {'id':'c','tool':'calculate_and_present','arguments':{'operation':'MULTIPLY','left':{'step_ref':'b','path':['items',0,'balance_rial']},'right':{'phrase':'پنجاه درصد','unit':'PERCENT'}}}], 'outputs':['c']}
    p=Scenario(call('discover_capabilities',{'names':['execute_read_plan']}),call('execute_read_plan',plan))
    result,events=asyncio.run(run(p,request='پنجاه درصد موجودی حساب حقوقم چقدر است؟'))
    assert '۶٬۰۰۰٬۰۰۰ تومان' in result.content and result.terminal_workflow=='execute_read_plan'
    assert len(p.requests)==2


def test_plan_rejects_forward_and_external_refs():
    for reference in ({'step_ref':'later','path':['items',0]}, {'observation_id':'foreign','path':['items',0]}):
        with pytest.raises(ValidationError):ReadPlan.model_validate({'steps':[{'id':'first','tool':'calculate_and_present','arguments':{'left':reference}}],'outputs':['first']})


def test_browser_slot_click_dispatches_revision_inside_chat():
    from pathlib import Path
    import shutil
    pw=pytest.importorskip('playwright.sync_api');chromium=shutil.which('chromium')
    if not chromium:pytest.skip('Optional system Chromium not installed')
    root=Path(__file__).resolve().parents[2]
    source=(root/'static/v3/playground.js').read_text('utf-8')
    html=(root/'app/v3/api/playground.html').read_text('utf-8')
    js=source[source.index('function jalaliDate('):source.index('function renderList()')]+source[source.index('const finNames='):source.index('async function loadFinancial()')]+source[source.index('function renderFinancialDetail('):source.index('async function requestMockOtp(')]
    _,ctx,s=fixture();plan=Plan(kind='TRANSFER',amount=500,unit='TOMAN');q,status=quote(plan,s,{},ctx.customer_id)
    op={'operation_id':'op','revision':0,'expected_version':1,'status':status,'plan':plan.model_dump(),'quote':q,'synthetic':True,'generation_valid':True,'confirmable':False,'next_step':next_step(plan,s,{},ctx.customer_id)}
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page();page.set_content(html)
            assert page.locator('#v3-history #v3-financial-panel').count()==1
            page.set_content('<div id="detail"></div>')
            page.add_script_tag(content='let financialDetail=document.getElementById("detail"),financialSelected=null,events=[];function setControls(){};async function submitFinancial(o,a,e){events.push([a,e])};'+js)
            page.evaluate('o=>renderFinancialDetail(o)',op)
            page.get_by_role('button',name=op['next_step']['options'][0]['label'],exact=True).click()
            assert page.evaluate('events')==[['revise',{'changes':op['next_step']['options'][0]['changes']}]]
        finally:browser.close()


def test_three_month_credit_sum_preserves_coverage():
    p=Scenario(call('aggregate_and_present',{'query':{'entity':'transactions','period':{'kind':'LAST_N','amount':3,'unit':'MONTH'},'filter':{'op':'EQ','field':'direction','value':'CREDIT'}},'operation':'SUM','field':'amount_toman'}))
    result,events=asyncio.run(run(p,request='سه ماه اخیر چقدر واریزی داشتم؟'))
    data=next(v['observation']['data'] for k,v in events if k=='OBSERVATION_CREATED')
    assert data['input_count']>0 and not data['complete']
    assert data['evidence'][0]['requested']=={'from':'2026-09-08','to':'2026-12-08'}
    assert len(p.requests)==1 and result.terminal_workflow=='aggregate_and_present'
