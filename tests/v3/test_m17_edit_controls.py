"""Targeted edits are scoped sparse revisions, not additional model turns."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import shutil
import pytest
from app.v3.application.contracts import ConversationState
from app.v3.domain.financial.contracts import Plan, Revision
from app.v3.domain.financial.rules import directory, quote, apply
from app.v3.application.workflows.edit_controls import edit_controls
from app.v3.composition.banking import local_workflow
from app.v3.application.workflows.presentation import public
from app.v3.application.workflows.service import binding
from test_m11_financial_workflows import fixture, DAY


def setup(plan_factory):
    run,ctx,seed=fixture()
    rows=directory(seed,{},ctx.customer_id)
    plan=plan_factory(rows)
    q,status=quote(plan,seed,{},ctx.customer_id)
    bank={'data':seed,'workflow_data':{},'generation':1,'bank_revision':0}
    state=ConversationState(**run.scope.model_dump(),version=4)
    expires=datetime.now(timezone.utc)+timedelta(minutes=10)
    row=dict(operation_id='op',revision=0,status=status,plan=plan.model_dump(),quote=q,
             expires_at=expires,receipt=None,error_code=None,generation=1,bank_revision=0,state_version=4,
             challenge='a'*32,digest=binding(ctx,'op',0,plan,q,bank,4,expires),sequence_tail=[{'kind':'PAY_INSTALLMENT'}])
    return ctx,rows,bank,state,row


def menus(view): return {x['slot']:x for x in view['edit_controls']}


def revised(ctx,bank,state,row,changes):
    body=Revision(client_event_id='edit',expected_version=state.version,revision=row['revision'],changes=changes)
    p,rev,exp,q,status,error,challenge,digest=local_workflow(SimpleNamespace())._revision(ctx,state,bank,row,body.changes)
    return {**row,'plan':p.model_dump(),'revision':rev,'expires_at':exp,'quote':q,'status':status,'error_code':error,'challenge':challenge,'digest':digest,'state_version':state.version+1}


def test_transfer_controls_during_collection_change_source_preserves_unrelated_slots():
    ctx,rows,bank,state,row=setup(lambda r:Plan(kind='TRANSFER',source_account_id=r['accounts'][0]['account_id'],destination_account_id=r['accounts'][2]['account_id'],amount=2,scale='MILLION',transfer_method='UNSELECTED'))
    before=deepcopy(bank)
    view=public(row,bank,state);m=menus(view)
    assert view['next_step']['slot']=='unit' and set(m)=={'source_account_id','destination','amount'}
    assert m['amount']['input_value']==2_000_000
    change=m['source_account_id']['options'][0]['changes']
    assert change['source_account_id']==rows['accounts'][1]['account_id']
    new=revised(ctx,bank,state,row,change)
    p=Plan.model_validate(new['plan']);assert p.source_account_id==rows['accounts'][1]['account_id']
    assert p.destination_account_id==row['plan']['destination_account_id'] and p.amount==2 and p.scale=='MILLION' and p.unit is None
    assert new['revision']==1 and new['sequence_tail']==row['sequence_tail'] and bank==before
    assert public(new,bank,state.model_copy(update={'version':5}))['next_step']['slot']=='unit'


def test_card_edit_updates_linked_account_and_invalidates_quote():
    ctx,rows,bank,state,row=setup(lambda r:Plan(kind='TRANSFER',source_account_id=r['accounts'][0]['account_id'],destination_account_id=r['accounts'][2]['account_id'],source_card_id=r['cards'][0]['card_id'],destination_card_id=r['cards'][2]['card_id'],amount=2,scale='MILLION',unit='TOMAN',transfer_method='CARD_TO_CARD'))
    before=deepcopy(bank);m=menus(public(row,bank,state))
    assert 'source_card_id' in m and 'destination_card_id' in m and 'SYN-****' in m['source_card_id']['value']
    choice=m['source_card_id']['options'][0]['changes'];assert choice=={'source_card_id':rows['cards'][1]['card_id'],'source_account_id':rows['accounts'][1]['account_id']}
    new=revised(ctx,bank,state,row,choice)
    assert new['status']=='AWAITING_CONFIRMATION' and new['digest']!=row['digest'] and new['challenge']!=row['challenge']
    assert new['quote']['amount_rial']==20_000_000 and new['quote']['source_card_label']==rows['cards'][1]['alias']
    assert new['plan']['destination_card_id']==row['plan']['destination_card_id'] and bank==before
    m=menus(public(new,bank,state.model_copy(update={'version':5})))
    internal=next(o['changes'] for o in m['transfer_method']['options'] if o['changes']['transfer_method']=='INTERNAL')
    new2=revised(ctx,bank,state.model_copy(update={'version':5}),new,internal)
    assert new2['plan']['source_card_id'] is None and new2['plan']['destination_card_id'] is None
    assert new2['quote']['amount_rial']==20_000_000


def test_loan_change_clears_installment_keeps_source_and_requires_new_preview():
    ctx,rows,bank,state,row=setup(lambda r:Plan(kind='PAY_INSTALLMENT',loan_id=r['loans'][0]['loan_id'],installment_id=r['installments'][1]['installment_id'],source_account_id=r['accounts'][0]['account_id']))
    before=deepcopy(bank);m=menus(public(row,bank,state));assert set(m)=={'source_account_id','loan_id','installment_id'}
    assert all(o['changes']['installment_id']!=rows['installments'][0]['installment_id'] for o in m['installment_id']['options'])
    changed=revised(ctx,bank,state,row,m['loan_id']['options'][0]['changes'])
    assert changed['status']=='WAITING_INPUT' and changed['challenge'] is None and changed['plan']['installment_id'] is None
    assert changed['plan']['source_account_id']==row['plan']['source_account_id'] and changed['plan']['loan_id']==rows['loans'][1]['loan_id']
    assert changed['sequence_tail']==row['sequence_tail'] and bank==before
    state2=state.model_copy(update={'version':5});step=public(changed,bank,state2)['next_step']
    assert step['slot']=='installment_id' and all(o['changes']['loan_id']==rows['loans'][1]['loan_id'] for o in step['options'])
    chosen=next(o['changes'] for o in step['options'] if o['changes']['installment_id']==rows['installments'][3]['installment_id'])
    final=revised(ctx,bank,state2,changed,chosen)
    assert final['status']=='AWAITING_CONFIRMATION' and final['quote']['amount_rial']==70_000_000 and bank==before
    data,_,receipt=apply(Plan.model_validate(final['plan']),final['quote'],bank['data'],{},ctx.customer_id,'new',DAY)
    assert receipt['status']=='SUCCEEDED' and data['accounts']['items'][0]['balance_rial']==180_000_000
    assert data['installments']['items'][1]['status']=='UNPAID'


def test_controls_only_on_live_editable_draft_not_history_list_or_active_run():
    ctx,rows,bank,state,row=setup(lambda r:Plan(kind='PAY_INSTALLMENT',loan_id=r['loans'][0]['loan_id']))
    assert 'edit_controls' in public(row,bank,state)
    assert 'edit_controls' not in public(row,bank,state,include_step=False)
    assert 'edit_controls' not in public({**row,'status':'SUCCEEDED'},bank,state)
    assert 'edit_controls' not in public(row,{**bank,'generation':2},state)
    assert 'edit_controls' not in public(row,bank,state.model_copy(update={'active_run_ref':'run'}))


def test_browser_edit_menu_is_local_and_click_sends_only_sparse_revision():
    pw=pytest.importorskip('playwright.sync_api');chromium=shutil.which('chromium')
    if not chromium: pytest.skip('Optional system Chromium not installed')
    root=Path(__file__).resolve().parents[2];s=(root/'static/v3/playground.js').read_text('utf-8')
    js=s[s.index('function jalaliDate('):s.index('function renderList()')]+s[s.index('const finNames='):s.index('async function loadFinancial()')]+s[s.index('function renderFinancialDetail('):s.index('async function requestMockOtp(')]
    ctx,rows,bank,state,row=setup(lambda r:Plan(kind='PAY_INSTALLMENT',loan_id=r['loans'][0]['loan_id']))
    op=public(row,bank,state);op['expires_at']=op['expires_at'].isoformat()
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page();page.set_content('<div id="detail"></div>')
            page.add_script_tag(content='let financialDetail=document.getElementById("detail"),financialSelected=null,events=[];function setControls(){};async function submitFinancial(o,a,e){events.push([o.operation_id,o.revision,o.expected_version,a,e])};'+js)
            page.evaluate('o=>renderFinancialDetail(o)',op)
            assert page.get_by_role('button',name='تغییر وام',exact=True).count()==1
            page.get_by_role('button',name='تغییر وام',exact=True).click()
            assert page.evaluate('events')==[]
            assert page.get_by_role('button',name='وام مسکن',exact=True).count()==1
            page.get_by_role('button',name='بازگشت',exact=True).click()
            assert page.evaluate('events')==[]
            page.get_by_role('button',name='تغییر وام',exact=True).click()
            page.get_by_role('button',name='وام مسکن',exact=True).click()
            assert page.evaluate('events')==[['op',0,4,'revise',{'changes':{'loan_id':rows['loans'][1]['loan_id'],'installment_id':None}}]]
        finally: browser.close()
