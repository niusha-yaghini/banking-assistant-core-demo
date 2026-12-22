"""Recovery is a revision of the pending draft, not a new execution or LLM call."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timedelta, timezone
import shutil
import pytest
from app.v3.application.contracts import ConversationState
from app.v3.domain.financial.contracts import Plan, Revision
from app.v3.domain.financial.rules import directory, quote, apply
from app.v3.application.workflows.stateful import next_step
from app.v3.composition.banking import local_workflow
from app.v3.application.workflows.presentation import public
from test_m11_financial_workflows import fixture, DAY


def data_after_transfer():
    run,ctx,seed=fixture()
    a,_,b=seed['accounts']['items']
    transfer=Plan(kind='TRANSFER',source_account_id=a['account_id'],destination_account_id=b['account_id'],amount=2,scale='MILLION',unit='TOMAN',transfer_method='INTERNAL')
    q,_=quote(transfer,seed,{},ctx.customer_id)
    changed,metadata,receipt=apply(transfer,q,seed,{},ctx.customer_id,'a'*32,DAY)
    rows=directory(changed,metadata,ctx.customer_id)
    loan=next(l for l in rows['loans'] if 'ازدواج' in l['alias'])
    insts=[i for i in rows['installments'] if i['loan_id']==loan['loan_id'] and i['status'] in ('UNPAID','OVERDUE')]
    small,large=sorted(insts,key=lambda i:i['amount_rial'])
    return run,ctx,changed,metadata,receipt,loan,small,large


def test_recovery_same_loan_then_fresh_source_and_independent_quote():
    run,ctx,seed,meta,receipt,loan,small,large=data_after_transfer()
    bank={'data':seed,'workflow_data':meta,'generation':1,'bank_revision':1}
    baseline=deepcopy(bank); old_receipt=deepcopy(receipt)
    plan=Plan(kind='PAY_INSTALLMENT',loan_id=loan['loan_id'],installment_id=large['installment_id'])
    q,status=quote(plan,seed,meta,ctx.customer_id)
    row=dict(operation_id='payment',revision=0,status=status,plan=plan.model_dump(),quote=q,expires_at=datetime.now(timezone.utc)+timedelta(minutes=5),receipt=None,error_code=None,generation=1,bank_revision=1,state_version=2,sequence_tail=[{'plan':'future'}])
    state=ConversationState(**run.scope.model_dump(),version=2)
    step=public(row,bank,state)['next_step']
    assert step['slot']=='installment_id' and step['recovery'] and step['can_stop']
    assert '1,170,000,000 ریال' in step['prompt']
    choices=[o for o in step['options'] if o['changes']['installment_id']]
    assert [o['changes']['installment_id'] for o in choices]==[small['installment_id']]
    changes=choices[0]['changes'];assert changes['source_account_id'] is None
    service=local_workflow(SimpleNamespace())
    # Use the actual revision method; no model, no execution, same operation.
    p,rev,expiry,q,status,error,challenge,digest=service._revision(ctx,state,bank,row,Revision(client_event_id='select',expected_version=2,revision=0,changes=changes).changes)
    assert rev==1 and status=='WAITING_INPUT' and challenge is None and error is None
    assert p.installment_id==small['installment_id'] and p.source_account_id is None
    step=next_step(p,seed,meta,ctx.customer_id)
    assert step['slot']=='source_account_id' and '30,000,000 ریال' in step['prompt']
    payer=next(o['changes'] for o in step['options'] if 'حقوق' in o['label'] and not o['disabled'])
    revised_row={**row,'revision':rev,'plan':p.model_dump(),'quote':q}
    p,rev,expiry,q,status,error,challenge,digest=service._revision(ctx,state,bank,revised_row,payer)
    assert rev==2 and status=='AWAITING_CONFIRMATION' and challenge and error is None
    assert q['amount_rial']==30_000_000 and bank==baseline and receipt==old_receipt
    final,meta2,result=apply(p,q,seed,meta,ctx.customer_id,'b'*32,DAY)
    assert final['accounts']['items'][1]['balance_rial']==90_000_000
    assert next(i for i in final['installments']['items'] if i['installment_id']==small['installment_id'])['status']=='PAID'
    assert next(i for i in final['installments']['items'] if i['installment_id']==large['installment_id'])['status']!='PAID'
    assert final['accounts']['items'][0]['balance_rial']==seed['accounts']['items'][0]['balance_rial']
    assert bank==baseline and receipt==old_receipt


def test_no_affordable_installment_has_explicit_stop_not_a_disabled_question():
    _,ctx,seed,meta,_,loan,small,large=data_after_transfer()
    # Pay the only affordable installment. Other mortgage arrears may remain;
    # other loans can only be opened by explicit selection.
    p=Plan(kind='PAY_INSTALLMENT',loan_id=loan['loan_id'],installment_id=small['installment_id'],source_account_id=seed['accounts']['items'][1]['account_id'])
    q,_=quote(p,seed,meta,ctx.customer_id)
    seed,meta,_=apply(p,q,seed,meta,ctx.customer_id,'c'*32,DAY)
    blocked=Plan(kind='PAY_INSTALLMENT',loan_id=loan['loan_id'],installment_id=large['installment_id'])
    step=next_step(blocked,seed,meta,ctx.customer_id)
    assert step['can_stop'] and step['recovery']
    assert all(o['changes']=={'installment_id':None,'loan_id':None,'source_account_id':None} for o in step['options'])
    paid=Plan(kind='PAY_INSTALLMENT',loan_id=loan['loan_id'],installment_id=small['installment_id'],source_account_id=p.source_account_id)
    assert next_step(paid,seed,meta,ctx.customer_id,error='INSTALLMENT_ALREADY_PAID')['can_stop']


def test_all_accounts_empty_returns_stop_with_no_fake_alternative():
    _,ctx,seed,meta,_,loan,small,large=data_after_transfer()
    seed=deepcopy(seed)
    for account in seed['accounts']['items']:
        account['balance_rial']=account['balance_toman']=0
    seed['accounts']['summary']['total_balance_rial']=0
    seed['accounts']['summary']['total_balance_toman']=0
    plan=Plan(kind='PAY_INSTALLMENT',loan_id=loan['loan_id'],installment_id=large['installment_id'])
    step=next_step(plan,seed,meta,ctx.customer_id)
    assert step['recovery'] and step['can_stop'] and step['options']==[]
    initial=Plan(kind='PAY_INSTALLMENT',loan_id=loan['loan_id'])
    step=next_step(initial,seed,meta,ctx.customer_id)
    assert step['recovery'] and step['can_stop'] and step['options']==[]


def test_insufficient_transfer_can_return_to_amount_without_changing_endpoints():
    _,ctx,seed,meta,_,_,_,_=data_after_transfer()
    plan=Plan(kind='TRANSFER',source_account_id=seed['accounts']['items'][0]['account_id'],destination_account_id=seed['accounts']['items'][2]['account_id'],amount=900_000_000,unit='IRR',transfer_method='INTERNAL')
    step=next_step(plan,seed,meta,ctx.customer_id,error='INSUFFICIENT_FUNDS')
    assert step['recovery'] and step['can_stop'] and step['slot']=='amount'
    changed=Plan.model_validate({**plan.model_dump(),**step['options'][0]['changes']})
    assert changed.amount is None and changed.source_account_id==plan.source_account_id and changed.destination_account_id==plan.destination_account_id
    assert next_step(changed,seed,meta,ctx.customer_id)['input_kind']=='amount'


def test_browser_recovery_clicks_only_revise_or_stop():
    pw=pytest.importorskip('playwright.sync_api');chromium=shutil.which('chromium')
    if not chromium: pytest.skip('Optional system Chromium not installed')
    root=Path(__file__).resolve().parents[2];source=(root/'static/v3/playground.js').read_text('utf-8')
    js=source[source.index('function jalaliDate('):source.index('function renderList()')]+source[source.index('const finNames='):source.index('async function loadFinancial()')]+source[source.index('function renderFinancialDetail('):source.index('async function requestMockOtp(')]
    _,ctx,seed,meta,_,loan,small,large=data_after_transfer()
    p=Plan(kind='PAY_INSTALLMENT',loan_id=loan['loan_id'],installment_id=large['installment_id'])
    q,status=quote(p,seed,meta,ctx.customer_id);step=next_step(p,seed,meta,ctx.customer_id)
    op={'operation_id':'payment','revision':0,'expected_version':2,'status':status,'plan':p.model_dump(),'quote':q,'synthetic':True,'generation_valid':True,'confirmable':False,'next_step':step}
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page();page.set_content('<div id="detail"></div>')
            page.add_script_tag(content='let financialDetail=document.getElementById("detail"),financialSelected=null,events=[];function setControls(){};async function submitFinancial(o,a,e){events.push([o.operation_id,a,e])};'+js)
            page.evaluate('o=>renderFinancialDetail(o)',op)
            assert page.locator('.financial-question').count()==1 and page.locator('.financial-receipt').count()==0
            assert page.get_by_role('button',name='تأیید',exact=True).count()==0
            page.get_by_role('button',name=step['options'][0]['label'],exact=True).click()
            page.get_by_role('button',name='فعلاً پرداخت نکن',exact=True).click()
            assert page.evaluate('events')==[['payment','revise',{'changes':step['options'][0]['changes']}],['payment','cancel',{}]]
        finally: browser.close()
