import asyncio
import pytest
from test_m17_v12_generalized_recovery import Recovering, run_case, AFF
from test_m16_workflow_first import call

@pytest.mark.parametrize('account', ['حساب حقوق','حساب اصلی','حساب پس انداز'])
def test_scope_repair_uses_original_entity(account):
    question=f'قسط های معوقه وام مسکنم چقدره و با {account}م میتونم پرداخت کنم؟'
    wrong='حساب اصلی' if account!='حساب اصلی' else 'حساب حقوق'
    def corrected(messages,tools):
        assert [t['function']['name'] for t in tools]==['installment_affordability']
        assert 'ACCOUNT_SCOPE_MISMATCH' in messages[0]['content']
        return call('installment_affordability',{**AFF,'account_alias':account})
    p=Recovering(call('installment_affordability',{**AFF,'account_alias':wrong}),corrected)
    result,events,reader=asyncio.run(run_case(p,question=question))
    assert len(p.requests)==2 and reader.reads==2
    assert account in result.content and 'مطابقت ندارد' not in result.content
    assert result.financial_plan is None


def test_missing_semantic_arguments_repaired_before_read():
    p=Recovering(call('installment_affordability',{}),call('installment_affordability',AFF))
    result,events,reader=asyncio.run(run_case(p))
    assert len(p.requests)==2 and reader.reads==1
    assert any(k=='TOOL_REJECTED' for k,v in events)
    assert result.financial_plan is None


def test_repeated_conflict_is_bounded():
    bad=call('installment_affordability',{**AFF,'account_alias':'حساب حقوق'})
    p=Recovering(bad,bad)
    result,events,reader=asyncio.run(run_case(p))
    assert len(p.requests)==2 and 'مطابقت ندارد' in result.content
    assert result.financial_plan is None


def test_semantic_retry_cannot_switch_to_financial_preparation():
    p=Recovering(call('installment_affordability',{**AFF,'account_alias':'حساب حقوق'}),
                 call('prepare_transfer',{'source_alias':'حساب حقوق','target_alias':'علی','amount':1000,'unit':'IRR'}))
    result,events,reader=asyncio.run(run_case(p))
    assert reader.reads==1 and result.financial_plan is None
    assert 'مطابقت ندارد' in result.content
    assert not any(k=='TOOL_STARTED' and v['name']=='prepare_transfer' for k,v in events)


def test_no_tool_retry_preserves_backend_clarification():
    from app.v3.infrastructure.llm.provider import Reply
    p=Recovering(call('installment_affordability',{**AFF,'account_alias':'حساب حقوق'}),Reply(''))
    result,events,reader=asyncio.run(run_case(p))
    assert reader.reads==1 and result.financial_plan is None
    assert 'مطابقت ندارد' in result.content
