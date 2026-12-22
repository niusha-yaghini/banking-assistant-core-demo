"""Varied, versioned installment seed and owner-scoped saved destination inspector."""
import asyncio
from collections import Counter
from copy import deepcopy
from pathlib import Path
from uuid import uuid4
import pytest
from app.v3.api.banking_routes import inspect_snapshot
from app.v3.application.banking.fixtures import make_snapshot, MockBankingReader
from app.v3.persistence.banking import current_fixture_version
from app.v3.domain.queries.fixture_view import semantic_view
from app.v3.domain.security.context import AccessDenied
from app.v3.application.ports.storage import StorageUnavailable
from app.v3.domain.financial.contracts import Plan
from app.v3.domain.financial.rules import quote, apply
from app.v3.domain.financial.recipient_resolution import destination_token
from test_m11_financial_workflows import fixture, DAY


def test_varied_seed_preserves_outstanding_debt_and_legacy_versions():
    _, ctx, _ = fixture()
    snapshot = make_snapshot(ctx, DAY, version=4)
    _, rows = semantic_view(snapshot, ctx.customer_id, metadata={'financial_enabled': True})
    assert len(rows['installments']) == 12
    assert Counter(i['status'] for i in rows['installments']) == {'PAID':4,'OVERDUE':2,'UNPAID':6}
    assert len({i['amount_rial'] for i in rows['installments']}) == 12
    for loan in rows['loans']:
        items = [i for i in rows['installments'] if i['loan_id'] == loan['loan_id']]
        assert len(items) == 6
        assert sum(i['amount_rial'] for i in items if i['status'] != 'PAID') == loan['remaining_debt_rial']
    pending = [i for i in rows['installments'] if i['status'] != 'PAID']
    balances = [a['balance_rial'] for a in rows['accounts']]
    assert any(i['amount_rial'] < min(balances) for i in pending)
    assert any(min(balances) < i['amount_rial'] <= max(balances) for i in pending)
    assert any(i['amount_rial'] > max(balances) for i in pending)
    assert any(i['amount_rial'] in balances for i in pending)
    assert len(rows['recipients']) == 10
    assert next(m for m in rows['transfer_methods'] if m['alias'] == 'انتقال بین بانکی')['execution_enabled']
    assert [len(make_snapshot(ctx,DAY,version=v)['installments']['items']) for v in (1,2,3)] == [5,22,12]
    assert [i['amount_rial'] for i in make_snapshot(ctx,DAY,version=3)['installments']['items']][:6] == [30_000_000,30_000_000,100_000_000,200_000_000,300_000_000,600_000_000]


def test_small_installment_payment_keeps_seed_debt_consistent():
    _,ctx,_=fixture(); snapshot=make_snapshot(ctx,DAY,version=4)
    installment=next(i for i in snapshot['installments']['items'] if i['status']=='OVERDUE')
    plan=Plan(kind='PAY_INSTALLMENT',source_account_id=snapshot['accounts']['items'][0]['account_id'],installment_id=installment['installment_id'])
    q,status=quote(plan,snapshot,{},ctx.customer_id)
    assert status=='AWAITING_CONFIRMATION' and q['amount_rial']==5_000_000
    updated,meta,receipt=apply(plan,q,snapshot,{},ctx.customer_id,uuid4().hex,DAY)
    assert updated['accounts']['items'][0]['balance_rial']==245_000_000
    _,rows=semantic_view(updated,ctx.customer_id,metadata=meta)
    assert next(i for i in rows['installments'] if i['installment_id']==installment['installment_id'])['status']=='PAID'
    for loan in rows['loans']:
        assert sum(i['amount_rial'] for i in rows['installments'] if i['loan_id']==loan['loan_id'] and i['status']!='PAID')==loan['remaining_debt_rial']


@pytest.mark.parametrize('schema,seed',[(2,1),(7,2),(8,3),(9,4)])
def test_current_fixture_version(schema,seed):
    class Connection:
        async def execute(self,query): return self
        async def fetchone(self): return {'version':schema}
    assert asyncio.run(current_fixture_version(Connection()))==seed


def test_directory_uses_persisted_metadata_from_single_snapshot():
    _,ctx,_=fixture();snapshot=make_snapshot(ctx,DAY,version=4)
    raw='0000000000000173'
    token=destination_token(raw,'CARD_TO_CARD',ctx.customer_id)
    plan=Plan(kind='TRANSFER',source_account_id=snapshot['accounts']['items'][0]['account_id'],amount=1000,unit='IRR',transfer_method='CARD_TO_CARD',source_card_id=snapshot['cards']['items'][0]['card_id'],target_hint='گیرنده جدید',destination_reference=token)
    q,status=quote(plan,snapshot,{},ctx.customer_id)
    assert status=='AWAITING_CONFIRMATION'
    updated,metadata,_=apply(plan,q,snapshot,{},ctx.customer_id,uuid4().hex,DAY)
    baseline=deepcopy((updated,metadata))
    class Reader:
        reads=0
        async def snapshot_with_metadata(self,context):
            self.reads+=1
            return updated,metadata
        async def snapshot(self,context):
            raise AssertionError('Must use metadata-bearing read')
    reader=Reader(); result=asyncio.run(inspect_snapshot(reader,ctx)); items=result['saved_destinations']['items']
    assert reader.reads==1 and result['entities']==updated
    assert result['saved_destinations']['count']==11
    assert {'recipient':'گیرنده جدید','alias':'گیرنده جدید','kind':'SYNTHETIC_CARD','masked_reference':'SYN-****-73'} in items
    assert raw not in str(result) and token not in str(result)
    assert all(set(i)=={'recipient','alias','kind','masked_reference'} for i in items)
    assert baseline==(updated,metadata)
    assert sum(i['recipient'].startswith('علی ') for i in items)==2
    with pytest.raises(AccessDenied):
        asyncio.run(inspect_snapshot(reader,ctx.model_copy(update={'permissions':ctx.permissions-{'mock_banking.read'}})))
    with pytest.raises(StorageUnavailable):
        asyncio.run(inspect_snapshot(reader,ctx.model_copy(update={'customer_id':'foreign'})))
    assert len(asyncio.run(inspect_snapshot(MockBankingReader(DAY,version=1),ctx))['saved_destinations']['items'])==2


def test_browser_mock_directory_displays_names_masks_and_types():
    import shutil
    pw=pytest.importorskip('playwright.sync_api');chromium=shutil.which('chromium')
    if not chromium:pytest.skip('Optional system Chromium not installed')
    _,ctx,_=fixture();result=asyncio.run(inspect_snapshot(MockBankingReader(DAY,version=4),ctx))
    source=(Path(__file__).resolve().parents[2]/'static/v3/playground.js').read_text('utf-8')
    js=source[source.index('function jalaliDate('):source.index('function renderList()')]+source[source.index('function renderSavedDestinations('):source.index('async function loadBankData(')]
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page();page.set_content('<p id="status"></p><div id="data"></div>')
            page.add_script_tag(content='const mockData=document.getElementById("data"),mockStatus=document.getElementById("status"),financialReady=true;'+js)
            page.evaluate('snapshot=>renderMock(snapshot)',result)
            page.get_by_text('Saved Destinations · 10',exact=True).click()
            assert page.locator('.mock-destination').count()==10
            assert page.locator('.mock-destination').filter(has_text='علی رضایی').locator('code').inner_text()=='SYN-****-21'
            assert page.locator('.mock-destination').filter(has_text='علی محمدی').locator('code').inner_text()=='SYN-****-22'
            assert page.locator('.mock-destination').filter(has_text='علی رضایی').locator('.mock-destination-kind').inner_text()=='Card'
            assert page.get_by_text('Installments · 12',exact=True).count()==1
            page.evaluate('snapshot=>renderMock(snapshot)',result)
            assert page.locator('.mock-destinations').count()==1
        finally:browser.close()
