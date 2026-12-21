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
