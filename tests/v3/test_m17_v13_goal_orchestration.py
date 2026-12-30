import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import pytest
from pydantic import ValidationError
from app.v3.domain.calendar import resolve_period
from app.v3.domain.queries.contracts import SemanticPeriod
from app.v3.domain.queries.fixture_view import semantic_view
from app.v3.application.workflows.analytical import SpendingArguments, spending_from_rows, ALL_ACCOUNTS
from app.v3.application.workflows.transaction_scope import resume, PendingTransaction, scope_from_text
from app.v3.application.workflows.conditional_transfer import ConditionalTransferRequest, resolve
from app.v3.domain.financial.rules import quote, apply, Rejected
from app.v3.domain.financial.contracts import Plan
from app.v3.infrastructure.llm.provider import ProviderError
from app.v3.application.interactions.service import EventBody
from app.v3.application.banking.fixtures import make_snapshot
from test_m17_v12_generalized_recovery import run_case, CONFIG32, Reader
from test_m11_financial_workflows import fixture, DAY
from test_m08_hybrid_context import Scenario, names
from test_m16_workflow_first import call

@pytest.mark.parametrize('kind,expected',[('CURRENT_MONTH',('2026-11-22','2026-12-08')),('CURRENT_WEEK',('2026-12-05','2026-12-08')),('PREVIOUS_WEEK',('2026-11-28','2026-12-04'))])
def test_period(kind,expected):
    assert tuple(d.isoformat() for d in resolve_period(SemanticPeriod(kind=kind),DAY))==expected


def test_each_account_current_month_direct():
    p=Scenario(call('compare_spending',{'direction':'DEBIT','period':{'kind':'CURRENT_MONTH'},'account_scope':'EACH_ACCOUNT'}))
    result,events,reader=asyncio.run(run_case(p,question='مجموع برداشت های این ماه هر حسابم چقدر بوده'))
    assert len(p.requests)==1 and not result.interaction_refs
    table=next(b for b in result.blocks if b.type=='table')
    assert len(table.rows)==3 and any(b.type=='chart' for b in result.blocks)
    _,ctx,_=fixture();day,rows=semantic_view(reader.data,ctx.customer_id)
    expected=spending_from_rows(day,rows,SpendingArguments(direction='DEBIT',period={'kind':'CURRENT_MONTH'},account_scope='EACH_ACCOUNT'),3)
    assert len(expected.months)==3
    assert sum(r.amount_rial for r in expected.months)==sum(t['amount_rial'] for t in rows['transactions'] if t['direction']=='DEBIT' and '2026-11-22'<=t['date']<=DAY.isoformat())

QUERY={'entity':'transactions','period':{'kind':'JALALI_MONTH','month':8},'fields':['date','amount_rial','direction','category'],'completion':'final'}

@pytest.mark.parametrize('tool,args', [('query_and_present',QUERY),('aggregate_and_present',{'entity':'transactions','period':{'kind':'CURRENT_MONTH'},'operation':'SUM','field':'amount_rial','filter':{'op':'EQ','field':'direction','value':'DEBIT'}}),('count_and_present',{'entity':'transactions','period':{'kind':'CURRENT_MONTH'}})])
def test_scope_choice_zero_inference_and_preserve_period(tool,args):
    p=Scenario(call(tool,args));result,events,reader=asyncio.run(run_case(p,question='کل تراکنش های ماه آبانم رو بگو'))
    assert len(p.requests)==1 and result.interaction_refs
    assert not any(k=='TOOL_STARTED' and v['name']==tool for k,v in events)
    block=result.blocks[0];assert block.options[-1].label==ALL_ACCOUNTS
    assert len(block.options)==4
    assert PendingTransaction.model_validate(block.analysis_request).tool==tool
    r,ctx,_=fixture()
    for choice in (block.options[1],block.options[-1]):
        body=EventBody(client_event_id='choice',expected_version=1,revision=0,selected=(choice.option_id,))
        rendered=asyncio.run(resume(block,body,{'data':reader.data,'workflow_data':{}},ctx,CONFIG32,r))
        assert not rendered.interaction_refs and rendered.terminal_workflow==tool
        assert any(b.type in ('table','metric','list') for b in rendered.blocks)
        assert choice.label.split(' (')[0] in rendered.content or 'همه حساب‌ها' in rendered.content
    assert len(p.requests)==1


def test_named_scope_and_max_transfer():
    q={**QUERY,'period':{'kind':'CURRENT_MONTH'},'filter':{'op':'AND','children':[{'field':'category','op':'EQ','value':'TRANSFER'},{'field':'direction','op':'EQ','value':'DEBIT'}]},'sort':[{'field':'amount_rial','direction':'DESC'}],'limit':1}
    p=Scenario(call('query_and_present',q));result,events,_=asyncio.run(run_case(p,question='بیشترین انتقال این ماه از حساب حقوقم چقدر بوده'))
    assert len(p.requests)==1 and not result.interaction_refs
    args=next(v['tool_call']['resolved_arguments'] for k,v in events if k=='TOOL_COMPLETED' and v['tool_call']['tool_name']=='query_and_present')
    assert 'account_id' in str(args['filter']) and 'salary' in str(args['filter'])
    assert args['limit']==1 and args['period']['kind']=='CURRENT_MONTH'


def test_all_transactions_is_not_all_accounts():
    _,ctx,data=fixture();accounts=data['accounts']['items']
    assert scope_from_text('کل تراکنش های ماه آبانم',accounts)[0]=='ASK'
    assert scope_from_text('کل تراکنش های همه حسابام',accounts)[0]=='ALL'
    assert scope_from_text('مجموع برداشت هر حسابم',accounts)[0]=='EACH'

QUESTION='ببین تو کارت حقوقم چقدر پول هست، اگر بیشتر از 500 هزار تومن بود 400 هزار تومن کارت به کارت کن واسه علی'
ARGS={'source_alias':'کارت حقوقم','target_alias':'علی','threshold_phrase':'500 هزار تومن','amount_phrase':'400 هزار تومن','comparison_phrase':'بیشتر از','op':'GT','transfer_method':'CARD_TO_CARD'}

def test_conditional_transfer_one_llm_and_ambiguous_recipient():
    p=Scenario(call('prepare_conditional_transfer',ARGS));result,events,reader=asyncio.run(run_case(p,question=QUESTION))
    assert len(p.requests)==1 and isinstance(result.financial_plan,ConditionalTransferRequest)
    assert 'prepare_conditional_transfer' in names(p.requests[0][1])
    _,ctx,_=fixture();bank={'data':reader.data,'workflow_data':{}}
    plan=resolve(result.financial_plan,bank,ctx.customer_id,QUESTION)
    q,status=quote(plan,bank['data'],{},ctx.customer_id)
    assert status=='WAITING_INPUT' and q['balance_condition']['matched'] and q['balance_condition']['observed_rial']==120_000_000
    assert plan.balance_condition.amount_rial==5_000_000 and plan.amount==400 and plan.scale=='THOUSAND'
    assert plan.target_hint=='علی'
    from app.v3.application.workflows.stateful import next_step
    step=next_step(plan.model_dump(),bank['data'],{},ctx.customer_id)
    assert len([o for o in step['options'] if 'علی' in o['label']])==2
    option=next(o for o in step['options'] if 'علی' in o['label'])
    from app.v3.composition.banking import local_workflow
    r,_,_=fixture(); row={'plan':plan.model_dump(),'revision':0,'operation_id':'a'*32}
    from app.v3.application.contracts import ConversationState
    bank.update(generation=1,bank_revision=0)
    state=ConversationState(**ctx.scope.model_dump())
    revised,_,_,preview,stage,_,_,_=local_workflow(None)._revision(ctx,state,bank,row,option['changes'])
    assert stage=='AWAITING_CONFIRMATION' and preview['amount_rial']==4_000_000
    assert preview['balance_condition']['matched'] and revised.balance_condition==plan.balance_condition
    data=deepcopy(bank['data']);salary=data['accounts']['items'][1];salary.update(balance_rial=5_000_000,balance_toman=500_000);data['accounts']['summary']={'total_balance_rial':1_055_000_000,'total_balance_toman':105_500_000}
    with pytest.raises(Rejected):apply(revised,preview,data,{},ctx.customer_id,'f'*32,DAY)
    assert quote(revised,data,{},ctx.customer_id)[1]=='FAILED'

@pytest.mark.parametrize('changes',[{'op':'GTE'},{'threshold_phrase':'400 هزار تومن','amount_phrase':'500 هزار تومن'},{'source_alias':'علی','target_alias':'کارت حقوقم'}])
def test_condition_must_match_literal(changes):
    _,ctx,_=fixture();bank={'data':make_snapshot(ctx,DAY,version=4),'workflow_data':{}}
    with pytest.raises(ProviderError):resolve(ConditionalTransferRequest(**{**ARGS,**changes}),bank,ctx.customer_id,QUESTION)


def test_goal_guard_replans_early_balance_final():
    p=Scenario(call('query_and_present',{'entity':'accounts','fields':['alias','balance_rial'],'completion':'final'}),call('prepare_conditional_transfer',ARGS))
    result,events,_=asyncio.run(run_case(p,question=QUESTION))
    assert len(p.requests)==2 and isinstance(result.financial_plan,ConditionalTransferRequest)
    assert [v['name'] for k,v in events if k=='TOOL_STARTED']==['prepare_conditional_transfer']
    assert any(v.get('tool_diagnostics',{}).get('stage')=='GOAL_COVERAGE' for k,v in events if k=='TOOL_REJECTED')


def test_goal_guard_rejects_unconditional_transfer():
    unguarded=call('prepare_transfer',{'source_alias':'کارت حقوقم','target_alias':'علی','amount':400,'scale':'THOUSAND','unit':'TOMAN','transfer_method':'CARD_TO_CARD'})
    events=[]
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(run_case(Scenario(unguarded,unguarded),question=QUESTION,events=events))
    assert not any(k=='TOOL_STARTED' for k,v in events)


def test_partial_reads_after_failed_repair():
    from test_m17_v12_generalized_recovery import Recovering
    invalid=call('query_and_present',{'entity':'nonexistent'})
    p=Recovering(call('account_overview',{'completion':'continue'}),invalid,invalid)
    result,events,_=asyncio.run(run_case(p,question='موجودی حساب هام و قسط های قابل پرداخت رو بگو'))
    assert result.fallback and result.financial_plan is None and not result.interaction_refs
    assert 'به‌طور کامل تکمیل نشد' in result.content and 'حساب پس انداز' in result.content
    assert any(v.get('stop_reason')=='VERIFIED_EVIDENCE_FALLBACK' for k,v in events if k=='RESPONSE_VALIDATED')
