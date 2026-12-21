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


def test_compound_transaction_choice_resumes_whole_plan_without_inference():
    from test_m11_financial_workflows import fixture
    from test_m17_v12_generalized_recovery import CONFIG32
    from app.v3.interactions.service import EventBody
    from app.v3.workflows.transaction_scope import resume

    plan={'steps':[
        {'id':'balances','tool':'account_overview','arguments':{'presentation':'metric'}},
        {'id':'total','tool':'aggregate_and_present','arguments':{
            'entity':'transactions','operation':'SUM','field':'amount_rial',
            'filter':{'field':'direction','op':'EQ','value':'DEBIT'}}},
        {'id':'rows','tool':'query_and_present','arguments':{
            'entity':'transactions','limit':3,'fields':['date','amount_rial']}}],
        'outputs':['balances','total','rows']}
    provider=Recovering(call('execute_read_plan',plan))
    response,events,reader=asyncio.run(run_case(provider,question='موجودی و جمع برداشت‌ها و سه تراکنش را نشان بده'))
    block=response.blocks[0]
    assert block.continuation=='collect' and block.analysis_request['tool']=='execute_read_plan'
    assert not any(k=='TOOL_STARTED' for k,_ in events)
    run,ctx,_=fixture()
    for choice in (block.options[0],block.options[-1]):
        body=EventBody(client_event_id='choice',expected_version=1,revision=0,selected=(choice.option_id,))
        trace=[]
        async def record(k,v):
            trace.append((k,v))
        result=asyncio.run(resume(block,body,{'data':reader.data,'workflow_data':{}},ctx,CONFIG32,run,record=record))
        assert result.terminal_workflow=='execute_read_plan' and not result.interaction_refs
        assert [b.type for b in result.blocks].count('metric')==2
        assert any(b.type=='table' for b in result.blocks)
        assert len([v for k,v in trace if k=='TOOL_STARTED'])==3
        reads=[v['tool_call']['resolved_arguments'] for k,v in trace if k=='TOOL_COMPLETED']
        assert sum('account_id' in str(read) for read in reads)==(2 if choice==block.options[0] else 0)
    assert len(provider.requests)==1


def test_plan_repair_identifies_invalid_step_without_replaying_its_arguments():
    def plan(field):
        return call('execute_read_plan',{'steps':[
            {'id':'a','tool':'account_overview','arguments':{}},
            {'id':'b','tool':'aggregate_and_present','arguments':{
                'entity':'loans','operation':'SUM','field':field}}],
            'outputs':['a','b']})

    def repair(messages,tools):
        assert {'execute_read_plan','aggregate_and_present'}<=names(tools)
        assert 'READ_PLAN' in messages[0]['content']
        assert 'unrecognized_field' not in str(messages)
        return plan('remaining_debt_rial')

    provider=Recovering(plan('unrecognized_field'),repair)
    result,events,_=asyncio.run(run_case(provider,question='جمع وام‌ها و موجودی را نشان بده'))
    assert result.terminal_workflow=='execute_read_plan'
    rejected=next(v for k,v in events if k=='TOOL_REJECTED')
    assert rejected['tool_diagnostics']['issues'][0]['path'][:2]==['steps',1]
    assert len([k for k,_ in events if k=='TOOL_STARTED'])==3


def test_equivalent_currency_spelling_preserves_both_conditional_amounts():
    from app.v3.workflows.conditional_transfer import ConditionalTransferRequest,grounded_terms
    terms=ConditionalTransferRequest(threshold_phrase='ده میلیون تومان',amount_phrase='دو میلیون تومان',
                                     comparison_phrase='بیشتر از',op='GT')
    text='اگر موجودی بیشتر از ده میلیون تومنه، دو میلیون تومن منتقل کن'
    transfer,threshold=grounded_terms(terms,text)
    assert threshold==100_000_000
    assert (transfer.amount,transfer.scale,transfer.unit)==(2,'MILLION','TOMAN')
    for replacement in ('دو میلیون ریال','سه میلیون تومان','دو هزار تومان',
                        'دو میلیون تومان یا دو میلیون تومن','بیست‌ودو میلیون تومن'):
        with pytest.raises(ProviderError):
            grounded_terms(terms,text.replace('دو میلیون تومن',replacement))
