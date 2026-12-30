"""M17-v7 follow-up: bank-derived amounts retain canonical IRR."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest

from app.v3.application.contracts import ConversationState
from app.v3.infrastructure.llm.provider import ProviderError
from app.v3.domain.financial.contracts import TransferRequest
from app.v3.domain.financial.rules import directory, quote, apply
from app.v3.application.workflows.referenced_amount import ground_referenced_amount
from app.v3.composition.banking import local_workflow
from app.v3.application.workflows.stateful import next_step
from test_m11_financial_workflows import fixture, DAY
from test_m16_financial_routing import run
from test_m16_workflow_first import call
from test_m08_hybrid_context import Scenario, names

QUESTION = 'به اندازه نصف وام ازدواجم از کارت پس اندازم بریز تو کارت حقوقم'
ALIASES = {'source_alias':'کارت پس اندازم','target_alias':'کارت حقوقم'}


def bank_fixture():
    r,ctx,seed=fixture()
    loan=next(x for x in seed['loans']['items'] if x['alias']=='وام ازدواج')
    loan.update(remaining_debt_rial=1_170_000_000,remaining_debt_toman=117_000_000)
    return r,ctx,dict(data=seed,workflow_data={},generation=1,bank_revision=0)


@pytest.mark.parametrize('legacy',[False,True])
def test_direct_or_legacy_read_transfer_uses_fresh_exact_rial(monkeypatch,legacy):
    def select(messages,tools):
        assert 'prepare_transfer' in names(tools)
        return call('prepare_transfer',{**ALIASES,'amount_phrase':'نصف وام ازدواجم'})
    provider=Scenario(call('query_and_present',{'entity':'loans','fields':['alias','remaining_debt_rial'],'completion':'continue'}),
                      call('prepare_transfer',{**ALIASES,'amount':585_000_000,'unit':'TOMAN'})) if legacy else Scenario(select)
    rendered,events=asyncio.run(run(provider,question=QUESTION))
    assert rendered.terminal_workflow=='prepare_transfer'
    assert len(provider.requests)==(2 if legacy else 1)
    assert all(p['context_bytes']<=14336 for k,p in events if k=='INFERENCE_STARTED')
    r,ctx,bank=bank_fixture();before=deepcopy(bank)
    r=r.model_copy(update={'original_request':QUESTION})
    state=ConversationState(**r.scope.model_dump(),active_run_ref=r.run_id)
    monkeypatch.setattr('app.v3.persistence.banking.load_bank',AsyncMock(return_value=bank))
    svc=local_workflow(SimpleNamespace(settings=SimpleNamespace(financial_workflows_enabled=True)))
    svc._create=AsyncMock(return_value={})
    asyncio.run(svc.prepare_for_run(None,ctx,state,r,rendered.financial_plan))
    p=svc._create.call_args.args[4]
    assert p.amount==585_000_000 and p.unit=='IRR' and p.scale is None
    assert p.source_card_id==bank['data']['cards']['items'][2]['card_id']
    assert p.destination_card_id==bank['data']['cards']['items'][1]['card_id']
    assert next_step(p,bank['data'],{},ctx.customer_id)['slot']=='transfer_method'
    assert bank==before
    p=p.model_copy(update={'transfer_method':'CARD_TO_CARD'})
    q,status=quote(p,bank['data'],{},ctx.customer_id)
    assert q['amount_rial']==585_000_000 and status=='AWAITING_CONFIRMATION'
    final,_,_=apply(p,q,bank['data'],{},ctx.customer_id,'a'*32,DAY)
    assert final['accounts']['items'][2]['balance_rial']==215_000_000
    assert final['accounts']['items'][1]['balance_rial']==705_000_000


@pytest.mark.parametrize('phrase,expected',[('نصف وام ازدواجم',585_000_000),('یک سوم وام ازدواجم',390_000_000),('۲۵ درصد مانده بدهی وام ازدواجم',292_500_000),('نصف موجودی حساب حقوقم',60_000_000),('بیست و پنج درصد مانده بدهی وام ازدواجم',292_500_000)])
def test_ratio_uses_bank_amount_not_model_amount(phrase,expected):
    _,ctx,bank=bank_fixture();rows=directory(bank['data'],{},ctx.customer_id)
    req=TransferRequest(kind='financial_transfer_request',amount=1,unit='TOMAN',amount_phrase=phrase)
    result=ground_referenced_amount(req,'به اندازه '+phrase+' از حساب پس اندازم به حساب اصلیم منتقل کن',rows)
    assert result.amount==expected and result.unit=='IRR' and result.scale is None


def test_literal_unit_still_required_and_unverified_number_not_trusted():
    from app.v3.domain.financial.transfer_slots import ground_transfer
    _,ctx,bank=bank_fixture();rows=directory(bank['data'],{},ctx.customer_id)
    req=TransferRequest(kind='financial_transfer_request',amount=2_000_000,unit='IRR')
    text='دو میلیون از حساب اصلی به حساب حقوق منتقل کن'
    result=ground_referenced_amount(ground_transfer(req,text),text,rows)
    assert result.unit is None


@pytest.mark.parametrize('text',[ 'به اندازه نصف وام ناموجود از کارت پس اندازم بریز تو کارت حقوقم',
    'به اندازه نصف وام ازدواجم یا نصف وام مسکنم از کارت پس اندازم بریز تو کارت حقوقم',
    'به اندازه نصف وام ازدواجم و دو میلیون تومان از کارت پس اندازم بریز تو کارت حقوقم',
    'به اندازه صفر درصد وام ازدواجم از کارت پس اندازم بریز تو کارت حقوقم',
    'به اندازه 0 درصد وام ازدواجم از کارت پس اندازم بریز تو کارت حقوقم'])
def test_no_untrusted_reference_or_conflicting_amount(text):
    _,ctx,bank=bank_fixture();rows=directory(bank['data'],{},ctx.customer_id)
    req=TransferRequest(kind='financial_transfer_request',amount=585_000_000,unit='IRR')
    with pytest.raises(ProviderError,match='INVALID_FINANCIAL_PROPOSAL'):
        ground_referenced_amount(req,text,rows)


def test_fraction_not_exact_for_mock_ledger_rejected():
    _,ctx,bank=bank_fixture();rows=directory(bank['data'],{},ctx.customer_id)
    rows['loans'][0]['remaining_debt_rial']=1010
    with pytest.raises(ProviderError,match='INVALID_FINANCIAL_PROPOSAL'):
        ground_referenced_amount(TransferRequest(kind='financial_transfer_request'),QUESTION,rows)
