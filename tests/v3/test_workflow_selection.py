"""General routing and recovery using synthetic requests and scoped readers."""
import asyncio
import json

import pytest

from app.v3.infrastructure.llm.provider import ProviderError, Reply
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
    from app.v3.application.interactions.service import EventBody
    from app.v3.application.workflows.transaction_scope import resume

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
    from app.v3.application.workflows.conditional_transfer import ConditionalTransferRequest,grounded_terms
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


def test_independent_final_reads_share_plan_and_preserve_output_order():
    from test_m04_tools_graph import native
    provider=Recovering(Reply('',(
        native('account_overview',{'presentation':'metric'}),
        native('query_and_present',{'entity':'loans','fields':['alias','remaining_debt_rial']}),
    )))
    result,events,reader=asyncio.run(run_case(provider,question='مجموع موجودی و فهرست وام‌ها'))
    assert result.terminal_workflow=='execute_read_plan'
    assert len(provider.requests)==1 and reader.reads==2
    assert [b.type for b in result.blocks if b.type in ('metric','table')]==['metric','table']
    assert not any(k=='TOOL_REJECTED' for k,_ in events)


@pytest.mark.parametrize('pair',[True,False])
def test_comparison_preserves_both_directions_after_one_scope_question(pair):
    from test_m04_tools_graph import native
    from test_m11_financial_workflows import fixture
    from app.v3.application.workflows.analytical import account_choice,money
    from app.v3.application.interactions.service import EventBody
    directions=('CREDIT','DEBIT') if pair else ('BOTH',)
    calls=tuple(native('compare_spending',{'direction':direction,'period':{'kind':'CURRENT_MONTH'}})
                for direction in directions)
    provider=Recovering(Reply('',calls))
    result,events,reader=asyncio.run(run_case(provider,question='واریز و برداشت این ماهم را مقایسه کن'))
    assert len(provider.requests)==reader.reads==1
    block=result.blocks[0]
    assert block.analysis_request['direction']=='BOTH'
    _,ctx,_=fixture()
    body=EventBody(client_event_id='choose',expected_version=1,revision=0,selected=(block.options[-1].option_id,))
    answer=account_choice(block,body,reader.data,{},ctx,3)
    table=next(b for b in answer.blocks if b.type=='table')
    credit,debit=(sum(r['amount_rial'] for r in reader.data['transactions']['items']
                      if r['direction']==d and '2026-11-22'<=r['date']<='2026-12-08')
                  for d in ('CREDIT','DEBIT'))
    assert table.rows[0][1:]==(money(credit),money(debit),money(credit-debit))


def test_batch_composition_never_combines_mixed_authority_or_periods():
    from test_m04_tools_graph import native
    from app.v3.application.workflows.read_plan import combine_terminal_reads
    exposed={'execute_read_plan','account_overview','compare_spending','prepare_transfer'}
    assert combine_terminal_reads([native('account_overview'),native('prepare_transfer')],exposed) is None
    assert combine_terminal_reads([native('compare_spending',{'direction':'CREDIT','last_n':2}),
                                   native('compare_spending',{'direction':'DEBIT','last_n':3})],exposed) is None


def test_plan_output_may_reference_one_unambiguous_tool_but_not_guess_a_label():
    steps=[{'id':'a','tool':'account_overview','arguments':{}},
           {'id':'b','tool':'query_and_present','arguments':{'entity':'loans'}}]
    result,_,_=asyncio.run(run_case(Recovering(call('execute_read_plan',{
        'steps':steps,'outputs':['account_overview','b']}))))
    assert result.terminal_workflow=='execute_read_plan'
    assert [b.type for b in result.blocks].count('table')==2
    from test_m08_hybrid_context import Scenario
    for outputs in (['invented'],['a','account_overview'],['query_and_present']):
        events=[]
        batch=steps+[{'id':'c','tool':'query_and_present','arguments':{'entity':'cards'}}]
        provider=Scenario(call('execute_read_plan',{'steps':batch,'outputs':outputs}))
        with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
            asyncio.run(run_case(provider,events=events))
        assert not any(k=='TOOL_STARTED' for k,_ in events)
        assert next(v for k,v in events if k=='TOOL_REJECTED')['tool_diagnostics']['issues'][0]['reason']=='INVALID_OUTPUT_STEP_IDS'


def test_conditional_schema_requests_both_roles_and_accepts_unknown_names():
    from test_m17_v13_goal_orchestration import QUESTION, ARGS
    args={**ARGS,'source_alias':None,'target_alias':None}
    provider=Recovering(call('prepare_conditional_transfer',args))
    result,_,_=asyncio.run(run_case(provider,question=QUESTION))
    schema=next(t['function']['parameters'] for t in provider.requests[0][1]
                if t['function']['name']=='prepare_conditional_transfer')
    for field in ('source_alias','target_alias'):
        assert field in schema['required'] and 'null' in schema['properties'][field]['type']
        assert getattr(result.financial_plan,field) is None


class StructuredReview(Recovering):
    async def review_workflow(self,messages,schema):
        assert set(schema['properties']['tool']['enum'])==names(self.requests[0][1])|{'NO_TOOL'}
        assert messages[-1]==self.requests[0][0][-1]
        self.requests.append((messages,schema))
        return self.steps.pop(0)


@pytest.mark.parametrize('initial',[Reply('اطلاعات بیشتری وارد کنید.'),call('account_overview',{})])
def test_routing_review_restores_condition_before_any_read_or_action(initial):
    from test_m17_v13_goal_orchestration import QUESTION, ARGS, CONFIG32
    config=CONFIG32.model_copy(update={'capture':True})
    provider=StructuredReview(initial,Reply(json.dumps({'tool':'prepare_conditional_transfer','arguments':ARGS})))
    result,events,reader=asyncio.run(run_case(provider,question=QUESTION,config=config))
    assert result.financial_plan.threshold_phrase==ARGS['threshold_phrase']
    assert reader.reads==0 and len(provider.requests)==2
    assert [v['name'] for k,v in events if k=='TOOL_STARTED']==['prepare_conditional_transfer']
    review=[v for k,v in events if k=='INFERENCE_STARTED'][-1]
    assert review['selection_protocol']=='STRUCTURED_REVIEW' and review['native_tool_schema_count']==0
    assert review['context_headroom_bytes_proxy']>=0
    capture=[v['capture']['request'] for k,v in events if k=='LLM_INPUT_CAPTURED'][-1]
    assert capture['tools']==[] and capture['format']==provider.requests[1][1]


@pytest.mark.parametrize('text',['سلام', 'موجودی شما ۹۹ ریال است.'])
def test_no_tool_can_only_restore_validated_text(text):
    provider=StructuredReview(Reply(text),Reply('{"tool":"NO_TOOL","arguments":{}}'))
    result,_,reader=asyncio.run(run_case(provider,question='سلام'))
    assert '۹۹' not in result.content and '۹۹' not in str(provider.requests[1])
    if text=='سلام': assert result.content==text
    assert reader.reads==0 and len(provider.requests)==2


@pytest.mark.parametrize('response',[
    Reply('{"tool":"confirm_transfer","arguments":{}}'),
    Reply('{"tool":"list_accounts","arguments":{}}'),
    Reply('{"tool":"NO_TOOL","arguments":{"amount":12}}'),
    Reply('{"tool":"account_overview","tool":"prepare_transfer","arguments":{}}'),
    Reply('{"tool":"account_overview","arguments":[] }'),
    Reply('{"tool":"account_overview","arguments":{},"scope":"foreign"}'),
    call('account_overview',{}),
])
def test_review_does_not_expose_hidden_tools_or_accept_mixed_protocols(response):
    events=[]
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(run_case(StructuredReview(Reply('لطفاً مشخص کنید.'),response),events=events))
    assert not any(k=='TOOL_STARTED' for k,_ in events)


def test_reviewed_arguments_are_subject_to_native_validation():
    from test_m08_hybrid_context import Scenario
    class NoRepair(Scenario):
        review_workflow=StructuredReview.review_workflow
    events=[]
    provider=NoRepair(Reply('سلام'),Reply('{"tool":"account_overview","arguments":{"customer_id":"foreign"}}'))
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(run_case(provider,events=events))
    assert any(k=='TOOL_REJECTED' for k,_ in events)
    assert not any(k=='TOOL_STARTED' for k,_ in events)


def test_review_falls_back_to_native_retry_when_format_exceeds_budget():
    from app.v3.application.agent.routing_review import review_request
    messages=[{'role':'system','content':'policy'},{'role':'user','content':'سلام'}]
    tools=[{'function':{'name':'account_overview'}}]
    request,schema,size=review_request(messages,tools,4096)
    assert request[-1]==messages[-1] and messages[0]['content']=='policy'
    assert review_request(messages,tools,size-1) is None
