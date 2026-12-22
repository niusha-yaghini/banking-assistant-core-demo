"""M17-v4: model-selected financial slots grounded in explicit scoped names."""
import asyncio
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
import shutil
import pytest
from app.v3.application.contracts import ConversationState
from app.v3.domain.financial.contracts import Plan, TransferRequest
from app.v3.domain.financial.rules import directory, quote, apply
from app.v3.composition.banking import local_workflow
from app.v3.application.workflows.service import resolve_queued_step
from app.v3.application.workflows.transfers import resolve_transfer, complete_card_slots
from app.v3.application.workflows.stateful import next_step, transfer_context, transfer_changes
from app.v3.domain.financial.transfer_slots import ground_transfer, ground_named_transfer
from app.v3.application.workflows.routing import TransferContinuation
from test_m11_financial_workflows import fixture, DAY
from test_m16_financial_routing import run
from test_m16_workflow_first import call
from test_m08_hybrid_context import Scenario

QUESTION='از حساب اصلیم دو میلیون به حساب پس اندازم منتقل کن و قسط ازدواجم رو هم بده'


def ground(args,text,*,multiple=False,partial=False):
    _,ctx,seed=fixture();rows=directory(seed,{},ctx.customer_id)
    req=TransferRequest(kind='financial_transfer_request',**args)
    req=ground_transfer(req,text,multiple_transfers=multiple)
    return ground_named_transfer(req,text,rows,multiple_transfers=multiple,allow_partial=partial)


@pytest.mark.parametrize('bad',[
    {'amount':20_000_000,'unit':'TOMAN'},
    {'source_alias':'اصلیم','target_alias':'پس اندازم','amount':2_000_000,'unit':'IRR'},
    {'source_alias':'حساب پس انداز','target_alias':'حساب اصلی','amount':20_000_000,'unit':'IRR','transfer_method':'INTERNAL'},
    {'source_alias':'کارت اصلی','target_alias':'کارت پس انداز','amount':2,'scale':'MILLION'},
    {},
])
def test_original_sequence_recovers_endpoints_and_unknown_currency(monkeypatch,bad):
    # These are adversarial model fixtures, not a reconstruction of redacted
    # arguments from the user's latest screenshot.
    provider=Scenario(call('prepare_sequence',{'steps':[{'kind':'TRANSFER',**bad},{'kind':'PAY_INSTALLMENT','loan_alias':'وام ازدواج'}]}))
    rendered,events=asyncio.run(run(provider,question=QUESTION))
    assert len(provider.requests)==1
    assert rendered.terminal_workflow=='prepare_sequence'
    r,ctx,seed=fixture();r=r.model_copy(update={'original_request':QUESTION})
    state=ConversationState(**r.scope.model_dump(),active_run_ref=r.run_id)
    bank={'data':seed,'workflow_data':{},'generation':1,'bank_revision':0}
    monkeypatch.setattr('app.v3.persistence.banking.load_bank',AsyncMock(return_value=bank))
    service=local_workflow(SimpleNamespace(settings=SimpleNamespace(financial_workflows_enabled=True)))
    service._create=AsyncMock(return_value={})
    asyncio.run(service.prepare_for_run(None,ctx,state,r,rendered.financial_plan))
    p=service._create.call_args.args[4];tail=service._create.call_args.kwargs['sequence_tail']
    assert p.source_account_id==seed['accounts']['items'][0]['account_id']
    assert p.destination_account_id==seed['accounts']['items'][2]['account_id']
    assert p.source_card_id is None and p.destination_card_id is None
    assert p.unit is None and p.transfer_method=='UNSELECTED'
    assert next_step(p,seed,{},ctx.customer_id)['slot']=='unit'
    p=Plan.model_validate({**p.model_dump(),'unit':'TOMAN'})
    assert next_step(p,seed,{},ctx.customer_id)['slot']=='transfer_method'
    p=Plan.model_validate({**p.model_dump(),'transfer_method':'INTERNAL'})
    q,status=quote(p,seed,{},ctx.customer_id)
    assert status=='AWAITING_CONFIRMATION' and q['amount_rial']==20_000_000
    base=deepcopy(seed);changed,meta,receipt=apply(p,q,seed,{},ctx.customer_id,'a'*32,DAY)
    assert seed==base and changed['accounts']['items'][0]['balance_rial']==230_000_000
    second=resolve_queued_step(tail[0],{'plan':p.model_dump(),'status':'SUCCEEDED','receipt':receipt},{'data':changed,'workflow_data':meta},ctx.customer_id)
    assert next_step(second,changed,meta,ctx.customer_id)['slot']=='installment_id'
    assert second.source_account_id is None
    assert len(provider.requests)==1


@pytest.mark.parametrize('text',[
    'از کارت حقوقم پانصد هزار ریال به کارت اصلیم کارت به کارت کن',
    'پانصد هزار ریال از کارت حقوقم به کارت اصلیم کارت به کارت کن',
    'به کارت اصلیم از کارت حقوقم پانصد هزار ریال کارت به کارت کن',
])
def test_cards_keep_endpoint_type_and_direction(text):
    _,ctx,seed=fixture();bank={'data':seed,'workflow_data':{}}
    req=ground({'amount':500_000,'unit':'IRR','transfer_method':'CARD_TO_CARD'},text)
    p=resolve_transfer(req,bank,ctx.customer_id,require_method=True)
    assert p.source_card_id==seed['cards']['items'][1]['card_id']
    assert p.destination_card_id==seed['cards']['items'][0]['card_id']
    assert p.source_account_id==seed['accounts']['items'][1]['account_id']
    assert p.destination_account_id==seed['accounts']['items'][0]['account_id']
    q,status=quote(p,seed,{},ctx.customer_id)
    assert status=='AWAITING_CONFIRMATION' and q['amount_rial']==500_000


@pytest.mark.parametrize('text',[
    'دو میلیون از حساب اصلیم به حساب پس اندازم منتقل کن',
    'از حساب اصلیم به حساب پس اندازم دو میلیون منتقل کن',
    'از حساب اصلیم دو میلیون به حساب پس اندازم منتقل کن و قسط ازدواجم رو از حساب حقوقم بده',
])
def test_literal_scope_recovers_amount_without_borrowing_later_payer(text):
    req=ground({'amount':20_000_000,'unit':'IRR'},text)
    assert (req.source_alias,req.target_alias)==('حساب اصلی','حساب پس انداز') or (req.source_alias,req.target_alias)==('حساب اصلی','حساب پس‌انداز')
    assert req.unit is None
    assert req.amount==2 and req.scale=='MILLION'


def test_ambiguity_and_multiple_transfers_do_not_autofill():
    for text in ['از حساب اصلی یا حساب حقوق به حساب پس انداز منتقل کن','از حساب اصلی به حساب پس انداز دوم منتقل کن','از حساب اصلی به حساب پس انداز منتقل نکن']:
        req=ground({},text)
        assert req.source_alias is None and req.target_alias is None
    req=ground({},QUESTION,multiple=True)
    assert req.source_alias is None and req.target_alias is None
    req=ground({},'از حساب اصلی به حساب پس انداز منتقل کن و از حساب حقوق به حساب اصلی منتقل کن')
    assert req.source_alias is None and req.target_alias is None


def test_invalid_literal_cannot_preserve_a_guessed_amount():
    req=ground({'amount':500,'unit':'IRR'},'از حساب اصلی 0 ریال به حساب پس انداز منتقل کن')
    assert req.amount is None and req.unit=='IRR'


def test_partial_explicit_source_keeps_destination_missing():
    req=ground({},'از حساب حقوقم انتقال بده',partial=True)
    assert req.source_alias=='حساب حقوق' and req.target_alias is None


def test_browser_question_is_plain_and_only_preview_has_actions():
    pw=pytest.importorskip('playwright.sync_api');chromium=shutil.which('chromium')
    if not chromium: pytest.skip('Optional system Chromium not installed')
    root=Path(__file__).resolve().parents[2]
    source=(root/'static/v3/playground.js').read_text('utf-8')
    css=(root/'static/v3/playground.css').read_text('utf-8')
    js=source[source.index('function jalaliDate('):source.index('function renderList()')]+source[source.index('const finNames='):source.index('async function loadFinancial()')]+source[source.index('function renderFinancialDetail('):source.index('async function requestMockOtp(')]
    _,ctx,seed=fixture();p=Plan(kind='TRANSFER',source_account_id=seed['accounts']['items'][0]['account_id'],destination_account_id=seed['accounts']['items'][2]['account_id'],amount=2,scale='MILLION',transfer_method='UNSELECTED')
    def op(plan):
        q,status=quote(plan,seed,{},ctx.customer_id)
        labels=transfer_context({'plan':plan.model_dump()},{'data':seed,'workflow_data':{}},ctx.customer_id)
        return {'operation_id':'op','revision':0,'expected_version':1,'status':status,'plan':plan.model_dump(),'quote':q,'synthetic':True,'generation_valid':True,'confirmable':status=='AWAITING_CONFIRMATION','challenge':'challenge','digest':'digest','expires_at':'2099-01-01T00:00:00Z','otp_status':'NOT_ISSUED','next_step':next_step(plan,seed,{},ctx.customer_id),'draft_labels':labels,'sequence_remaining':1}
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page(viewport={'width':1024,'height':768})
            page.set_content('<article class="history-message assistant"><section class="response-financial financial-active-anchor"><section class="inline-financial"><div id="detail"></div></section></section></article>')
            page.add_style_tag(content=css)
            page.add_script_tag(content='let financialDetail=document.getElementById("detail"),financialSelected=null,events=[];function setControls(){};async function submitFinancial(o,a,e){events.push([a,e])};'+js)
            page.evaluate('o=>renderFinancialDetail(o)',op(p))
            assert page.locator('.financial-question').count()==1
            assert page.locator('.financial-receipt').count()==0
            assert page.locator('.financial-question').evaluate('e=>getComputedStyle(e).borderTopWidth')=='0px'
            assert page.get_by_role('button',name='ویرایش',exact=True).count()==0
            assert page.get_by_role('button',name='لغو',exact=True).count()==0
            text=page.locator('#detail').inner_text();assert 'حساب اصلی' in text and 'پس انداز' in text.replace('\u200c',' ') and '۲۰٬۰۰۰٬۰۰۰' not in text
            assert '۲٬۰۰۰٬۰۰۰' in text
            page.get_by_role('button',name='تومان',exact=True).click()
            assert page.evaluate('events')==[['revise',{'changes':{'unit':'TOMAN'}}]]
            p=Plan.model_validate({**p.model_dump(),'unit':'TOMAN','transfer_method':'INTERNAL'})
            page.evaluate('o=>renderFinancialDetail(o)',op(p))
            assert page.locator('.financial-receipt').count()==1
            assert page.locator('.financial-question').count()==0
            for label in ('تأیید','ویرایش','لغو'): assert page.get_by_role('button',name=label,exact=True).is_visible()
            page.add_style_tag(content=(root/'static/v3/omid/tokens.css').read_text('utf-8'))
            confirm=page.get_by_role('button',name='تأیید',exact=True)
            confirm.hover()
            confirm.evaluate('b=>Promise.all(b.getAnimations().map(a=>a.finished))')
            assert confirm.evaluate('b=>getComputedStyle(b).backgroundColor')=='rgb(23, 78, 143)'
            assert '۲٬۰۰۰٬۰۰۰ تومان' in page.locator('.financial-receipt').inner_text()
            assert '۲۰٬۰۰۰٬۰۰۰ ریال' in page.locator('.financial-total').inner_text()
            page.set_viewport_size({'width':360,'height':740})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            page.evaluate('o=>renderFinancialDetail(o)',op(Plan(kind='TRANSFER',transfer_method='UNSELECTED')))
            amount=page.locator('.financial-amount')
            amount.locator('input').fill('۲٬۰۰۰٬۰۰۰')
            amount.get_by_role('button').click()
            assert len(page.evaluate('events'))==1
            amount.locator('select').select_option('TOMAN')
            assert '۲۰٬۰۰۰٬۰۰۰ ریال' in amount.locator('output').inner_text()
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
            for invalid in ('۲٬۴','1e6','۱.۵','۰'):
                amount.locator('input').fill(invalid)
                amount.get_by_role('button').click()
            assert len(page.evaluate('events'))==1
            amount.locator('input').fill('٢٬٠٠٠٬٠٠٠')
            amount.get_by_role('button').click()
            assert page.evaluate('events')[-1]==['revise',{'changes':{'amount':2000000,'unit':'TOMAN','scale':None}}]
        finally: browser.close()
