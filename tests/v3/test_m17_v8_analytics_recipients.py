"""Deterministic workflow and mock directory regression tests."""
import asyncio
from collections import Counter
from uuid import uuid4
import pytest
from app.v3.application.banking.fixtures import make_snapshot
from app.v3.domain.financial.rules import directory, quote, apply
from app.v3.domain.financial.contracts import Plan, TransferRequest
from app.v3.application.workflows.transfers import resolve_transfer, complete_card_slots
from app.v3.application.workflows.stateful import next_step
from app.v3.domain.financial.recipient_resolution import recipient_matches, destination_token, unauthorized_source
from test_m16_workflow_first import run, call
from test_m08_hybrid_context import Scenario, names
from test_m11_financial_workflows import fixture, DAY


def test_affordability_one_inference_read_only():
    p=Scenario(call('installment_affordability',{'loan_alias':'وام ازدواجم','selector':'FIRST_UNPAID','evaluation':'COLLECTIVE'}))
    result,events=asyncio.run(run(p,request='قسط اول پرداخت نشده وام ازدواجم رو با کدوم حسابم میتونم پرداخت کنم'))
    assert 'installment_affordability' in names(p.requests[0][1])
    assert len(p.requests)==1 and result.terminal_workflow=='installment_affordability'
    assert result.financial_plan is None and 'قسط' in result.content
    assert any(b.type=='table' for b in result.blocks)

@pytest.mark.parametrize('args',[{'months':[{'month':8},{'month':9}]},{'last_n':3}])
def test_month_comparison_chart_table_one_inference(args):
    p=Scenario(call('compare_spending',{**args,'all_accounts':True}))
    result,events=asyncio.run(run(p,request='خرج و مخارج همه حسابام رو در ماه های اخیر مقایسه کن'))
    assert len(p.requests)==1 and result.terminal_workflow=='compare_spending'
    assert 'compare_spending' in names(p.requests[0][1])
    tables=[b for b in result.blocks if b.type=='table']; charts=[b for b in result.blocks if b.type=='chart']
    assert len(tables)==len(charts)==1 and len(tables[0].rows)==(args.get('last_n') or 2)
    assert 'نمونه محدود' in result.content
    for point in charts[0].points:
        assert any(row[0]==point.label and row[1]==point.value for row in tables[0].rows)


def setup():
    _,ctx,_=fixture();s=make_snapshot(ctx,DAY,version=2)
    return ctx,s,directory(s,{},ctx.customer_id)


def test_expanded_seed_and_duplicate_recipients():
    ctx,s,rows=setup()
    assert Counter(i['status'] for i in rows['installments'])=={'PAID':6,'OVERDUE':4,'UNPAID':12}
    for loan in rows['loans']:
        assert sum(i['amount_rial'] for i in rows['installments'] if i['loan_id']==loan['loan_id'] and i['status']!='PAID')==loan['remaining_debt_rial']
    assert len(recipient_matches(rows['destinations'],'علی'))==2
    assert len(recipient_matches(rows['destinations'],'مریم'))==1
    req=TransferRequest(kind='financial_transfer_request',source_alias='حساب اصلی',target_alias='علی',amount=1000,unit='IRR')
    plan=resolve_transfer(req,{'data':s,'workflow_data':{}},ctx.customer_id,require_method=True)
    step=next_step(plan.model_dump(),s,{},ctx.customer_id)
    assert step['slot']=='destination' and len(step['options'])==2
    req=unauthorized_source(req,'از کارت علی به کارت من پول بزن',rows)
    plan=resolve_transfer(req,{'data':s,'workflow_data':{}},ctx.customer_id,require_method=True)
    assert plan.source_account_id is None and 'در اختیار شما نیست' in next_step(plan.model_dump(),s,{},ctx.customer_id)['prompt']

@pytest.mark.parametrize('method,raw',[('CARD_TO_CARD','0000000000000123'),('INTERNAL','0000000123'),('INTERBANK','IR000000000000000000000123')])
def test_new_mock_destination_registration_and_payment(method,raw):
    ctx,s,rows=setup();bank={'data':s,'workflow_data':{}}
    req=TransferRequest(kind='financial_transfer_request',source_alias='حساب اصلی',target_alias='شخص جدید',amount=1000,unit='IRR',transfer_method=method)
    p=resolve_transfer(req,bank,ctx.customer_id,require_method=True)
    assert p.target_hint=='شخص جدید'
    p=complete_card_slots(p,bank,ctx.customer_id)
    step=next_step(p.model_dump(),s,{},ctx.customer_id)
    assert step['input_kind']=='destination'
    token=destination_token(raw,method,ctx.customer_id)
    assert raw not in token
    p=Plan.model_validate({**p.model_dump(),'destination_reference':token})
    q,status=quote(p,s,{},ctx.customer_id)
    assert status=='AWAITING_CONFIRMATION'
    updated,meta,_=apply(p,q,s,{},ctx.customer_id,uuid4().hex,DAY)
    assert updated['accounts']['items'][0]['balance_rial']==s['accounts']['items'][0]['balance_rial']-1000
    assert len(recipient_matches(directory(updated,meta,ctx.customer_id)['destinations'],'شخص جدید'))==1
    assert raw not in str(meta)
    with pytest.raises(ValueError):destination_token('1111111111111111',method,ctx.customer_id)
