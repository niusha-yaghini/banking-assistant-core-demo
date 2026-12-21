"""General routing and recovery using synthetic requests and scoped readers."""
import asyncio

import pytest

from app.v3.intelligence.provider import ProviderError, Reply
from test_m08_hybrid_context import names
from test_m16_workflow_first import call
from test_m17_v12_generalized_recovery import Recovering, run_case


def test_workflow_catalog_independent_of_wording():
    catalogs=[]
    for question in ('جریان نقدی', 'مخارج و اقساط', 'گزارش مالی'):
        provider=Recovering(call('account_overview',{}))
        asyncio.run(run_case(provider,question=question))
        catalogs.append(names(provider.requests[0][1]))
    assert catalogs[0]==catalogs[1]==catalogs[2]
    assert {'compare_spending','installment_affordability','execute_read_plan'} <= catalogs[0]


def test_unverified_number_before_evidence_can_recover_via_fresh_tool():
    provider=Recovering(Reply('موجودی شما ۹۹ ریال است.'),call('account_overview',{}))
    result,events,reader=asyncio.run(run_case(provider,question='چقدر پول دارم؟'))
    assert result.terminal_workflow=='account_overview' and reader.reads==1
    assert len(provider.requests)==2
    assert '۹۹' not in str(provider.requests[1][0])
    assert any(k=='RESPONSE_REJECTED' and v['repair_scheduled'] for k,v in events)


def test_ungrounded_answer_is_never_accepted_and_review_is_bounded():
    provider=Recovering(Reply('موجودی ۹۹ ریال'),Reply('موجودی ۸۸ ریال'))
    with pytest.raises(ProviderError,match='UNVERIFIED_NUMERIC_VALUE'):
        asyncio.run(run_case(provider,question='مجموع دارایی من چقدره؟'))
    assert len(provider.requests)==2


@pytest.mark.parametrize('drop_condition',[False,True])
def test_conditional_terms_checked_before_proposal_and_cannot_be_downgraded(drop_condition):
    from test_m17_v13_goal_orchestration import QUESTION, ARGS
    def corrected(messages,tools):
        assert names(tools)=={'prepare_conditional_transfer'}
        if drop_condition:
            return call('prepare_transfer',{})
        return call('prepare_conditional_transfer',ARGS)

    provider=Recovering(call('prepare_conditional_transfer',{**ARGS,'amount_phrase':'400000 IRR'}),corrected)
    events=[]
    if drop_condition:
        with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
            asyncio.run(run_case(provider,question=QUESTION,events=events))
        assert not any(k=='TOOL_STARTED' for k,_ in events)
    else:
        response,_,_=asyncio.run(run_case(provider,question=QUESTION,events=events))
        assert response.financial_plan.amount_phrase==ARGS['amount_phrase']
        assert [v['name'] for k,v in events if k=='TOOL_STARTED']==['prepare_conditional_transfer']
    assert len(provider.requests)==2
    assert '400000 IRR' not in str(events)
