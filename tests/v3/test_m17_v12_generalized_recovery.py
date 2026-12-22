"""M17-v12: deterministic grouped affordability, bounded repair and read-plan composition."""
import asyncio
from copy import deepcopy
import json
from datetime import date
import pytest
from pydantic import ValidationError
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry, CapabilityRegistry
from app.v3.application.banking.fixtures import MockBankingReader, make_snapshot, PERMISSION
from app.v3.application.contracts import ConversationState
from app.v3.infrastructure.llm.provider import Reply, ProviderError
from app.v3.domain.security.context import AccessDenied
from app.v3.application.state.memory import MemorySession
from app.v3.application.workflows.analytical import AffordabilityArguments, affordability, render_result
from app.v3.composition.banking import local_workflow
from app.v3.application.workflows.read_plan import ReadPlan
from test_m04_tools_graph import native, project
from test_m08_hybrid_context import Scenario, names
from test_m11_financial_workflows import fixture, DAY
from test_m16_financial_routing import CONFIG
from test_m16_workflow_first import call

CONFIG32=CONFIG.model_copy(update={'num_ctx':32768,'max_output_tokens':4096})
QUESTION='میخوام ببینم قسط های معوقه بانک مسکنم چقدره و ایا با حساب پس اندازم میتونم تسویه کنم یا نه'
AFF={'loan_alias':'بانک مسکنم','account_alias':'حساب پس اندازم','selector':'OVERDUE','evaluation':'COLLECTIVE'}

class Reader(MockBankingReader):
    def __init__(self,ctx):
        super().__init__(DAY,version=4)
        self.data=make_snapshot(ctx,DAY,version=4)
        self.reads=0
    async def snapshot(self,ctx):
        self.reads+=1
        await asyncio.sleep(0.005)  # exercise real suspension for parallel-layer assertions
        return deepcopy(self.data)

class Recovering(Scenario):
    async def repair_tools(self,messages,tools):
        return await self.infer(messages,tools)

async def run_case(provider,question=QUESTION,events=None,config=CONFIG32):
    r,ctx,_=fixture(); r=r.model_copy(update={'original_request':question})
    ctx=ctx.model_copy(update={'permissions':ctx.permissions-{'mock_banking.confirm','mock_banking.reset'}})
    reader=Reader(ctx); before=deepcopy(reader.data)
    mem=MemorySession(ctx,r,ConversationState(**r.scope.model_dump(),active_run_ref=r.run_id))
    events=[] if events is None else events
    async def record(k,p): events.append((k,p))
    catalog=banking_registry(reader,settings=config)
    catalog=CapabilityRegistry([*catalog.values(),local_workflow(None).directory_capability()])
    try:
        result=await execute(provider,config,r,[],record,ctx,catalog,memory=mem,return_rendered=True,allow_interactions=True,allow_financial=True)
        return result,events,reader
    finally:
        assert reader.data==before


def test_exact_trace_goal_one_llm_correct_loan_and_account():
    p=Scenario(call('installment_affordability',AFF))
    result,events,reader=asyncio.run(run_case(p))
    assert len(p.requests)==reader.reads==1
    assert 'installment_affordability' in names(p.requests[0][1])
    assert result.terminal_workflow=='installment_affordability' and result.financial_plan is None
    assert len([b for b in result.blocks if b.type=='table'])==2
    assert '۱۵٬۰۰۰٬۰۰۰ ریال' in result.content and '۸۰۰٬۰۰۰٬۰۰۰ ریال' in result.content and '۷۸۵٬۰۰۰٬۰۰۰ ریال' in result.content
    assert 'وام ازدواج' not in result.content and 'حساب حقوق' not in result.content
    assert 'هیچ پرداختی انجام نشده' in result.content
    assert [v['name'] for k,v in events if k=='TOOL_STARTED']==['installment_affordability']


def test_individual_and_collective_are_distinct_and_all_loans_supported():
    _,ctx,_=fixture(); reader=Reader(ctx)
    before=deepcopy(reader.data)
    data=asyncio.run(affordability(reader,ctx,AffordabilityArguments(account_alias='حساب پس‌انداز',selector='UNPAID',evaluation='INDIVIDUAL')))
    assert len(data.installments)==8 and data.installment_rial==5_700_000_000
    assert len(data.accounts)==1 and data.accounts[0].individually_payable==6
    assert not data.accounts[0].payable and data.accounts[0].shortfall_rial==4_900_000_000
    assert {i.loan_alias for i in data.installments}=={'وام مسکن','وام ازدواج'}
    assert all(i.status!='PAID' for i in data.installments)
    assert all(bool(i.eligible_accounts)==(i.amount_rial<=800_000_000) for i in data.installments)
    rendered=render_result(data,'installment_affordability')
    assert 'مستقل از سایر اقساط' in rendered.content and 'امکان پرداخت هم‌زمان' in rendered.content
    assert reader.data==before


def test_individually_payable_but_sum_exceeds_same_account():
    _,ctx,_=fixture(); reader=Reader(ctx)
    # Marriage unpaid 5+45+250+900 million; no assumption that two
    # individually affordable installments can both be paid from one balance.
    data=asyncio.run(affordability(reader,ctx,AffordabilityArguments(loan_alias='وام ازدواج',account_alias='حساب اصلی',selector='UNPAID',evaluation='INDIVIDUAL')))
    assert data.accounts[0].individually_payable==3
    assert data.accounts[0].shortfall_rial==950_000_000 and not data.accounts[0].payable
    assert next(i for i in data.installments if i.amount_rial==250_000_000).eligible_accounts==['حساب اصلی']


@pytest.mark.parametrize('args,status',[
    ({'loan_alias':'وام ناموجود','selector':'OVERDUE'},'NO_MATCH'),
    ({'selector':'FIRST_UNPAID'},'AMBIGUOUS'),
    ({'loan_alias':'وام مسکن','selector':'OVERDUE','account_alias':'حساب ناموجود'},'ACCOUNT_NOT_FOUND'),
    ({'loan_alias':'وام مسکن','selector':'EXACT_DUE_DATE','due_date':'2020-01-01'},'NO_UNPAID'),
])
def test_unknown_or_ambiguous_scope_never_broadens(args,status):
    _,ctx,_=fixture(); reader=Reader(ctx)
    data=asyncio.run(affordability(reader,ctx,AffordabilityArguments(**args)))
    assert data.status==status and not data.accounts and not data.installments
    assert render_result(data,'installment_affordability').content


def test_exact_due_date_and_paid_exclusion():
    _,ctx,_=fixture(); reader=Reader(ctx)
    inst=next(i for i in reader.data['installments']['items'] if i['amount_rial']==15_000_000)
    data=asyncio.run(affordability(reader,ctx,AffordabilityArguments(loan_alias='وام مسکن',selector='EXACT_DUE_DATE',due_date=inst['due_date'])))
    assert data.installment_rial==15_000_000 and len(data.installments)==1 and len(data.accounts)==3
    paid=next(i for i in reader.data['installments']['items'] if i['amount_rial']==20_000_000)
    result=asyncio.run(affordability(reader,ctx,AffordabilityArguments(loan_alias='وام مسکن',selector='EXACT_DUE_DATE',due_date=paid['due_date'])))
    assert result.status=='NO_UNPAID'


@pytest.mark.parametrize('args',[{'selector':'EXACT_DUE_DATE'},{'selector':'OVERDUE','due_date':'2026-01-01'},{'selector':'EXACT_DUE_DATE','due_date':'2026-02-31'},{'selector':'PAID'},{'customer_id':'foreign'}])
def test_invalid_selector_and_scope_rejected(args):
    with pytest.raises(ValidationError): AffordabilityArguments.model_validate(args)


def test_affordability_requires_scoped_read_grant():
    _,ctx,_=fixture(); reader=Reader(ctx)
    with pytest.raises(AccessDenied):
        asyncio.run(affordability(reader,ctx.model_copy(update={'permissions':ctx.permissions-PERMISSION}),AffordabilityArguments(**AFF)))
    assert reader.reads==0


QUERY={'entity':'accounts','fields':['alias','balance_rial'],'completion':'continue'}
AGG={'entity':'installments','filter':{'op':'EQ','field':'status','value':'OVERDUE'},'operation':'SUM','field':'amount_rial','completion':'continue'}


def test_repair_after_real_progress_preserves_observations_and_replans():
    invalid=Reply('',(native('query_and_present',{'entity':'loans'}),native('aggregate_and_present',AGG),native('installment_affordability',AFF)))
    def repair_first(messages,tools):
        assert 'TERMINAL_REQUIRES_SOLE_CALL' in messages[0]['content']
        assert 'discover_capabilities' in names(tools)
        return Reply('',(native('query_and_present',{'entity':'loans','fields':['alias'],'completion':'continue'}),
                         native('query_and_present',{'entity':'installments','filter':{'op':'EQ','field':'status','value':'OVERDUE'},'completion':'continue'}),
                         native('aggregate_and_present',AGG),native('query_and_present',QUERY)))
    def invalid_second(messages,tools):
        assert len([m for m in messages if m['role']=='tool'])==4
        return Reply('',(native('installment_affordability',AFF),native('query_and_present',QUERY)))
    def repair_second(messages,tools):
        assert 'TERMINAL_REQUIRES_SOLE_CALL' in messages[0]['content']
        assert len([m for m in messages if m['role']=='tool'])==4
        assert 'installment_affordability' in names(tools)
        return call('installment_affordability',AFF)
    p=Recovering(invalid,repair_first,invalid_second,repair_second)
    result,events,reader=asyncio.run(run_case(p))
    assert len(p.requests)==4 and result.terminal_workflow=='installment_affordability'
    assert [v['repair_attempt'] for k,v in events if k=='INFERENCE_STARTED' and v.get('phase')=='TOOL_CALL_REPAIR']==[1,2]
    assert [v['repair_scheduled'] for k,v in events if k=='TOOL_REJECTED']==[True,True]
    assert all(v['tool_diagnostics']['issues'][0]['reason']=='TERMINAL_REQUIRES_SOLE_CALL' for k,v in events if k=='TOOL_REJECTED')
    assert len([v for k,v in events if k=='TOOL_STARTED'])==5
    assert len([v for k,v in events if k=='OBSERVATION_CREATED'])==5
    assert '۱۵٬۰۰۰٬۰۰۰ ریال' in result.content and '۲۰٬۰۰۰٬۰۰۰ ریال' not in result.content
    assert project(events)['nodes'][-1]['status']=='SUCCESS'


def test_no_repair_loop_without_new_evidence():
    invalid=Reply('',(native('installment_affordability',AFF),native('query_and_present',QUERY)))
    events=[];p=Recovering(invalid,invalid)
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'): asyncio.run(run_case(p,events=events))
    assert len(p.requests)==2 and not any(k=='TOOL_STARTED' for k,_ in events)
    assert [v['repair_scheduled'] for k,v in events if k=='TOOL_REJECTED']==[True,False]


def test_repair_may_discover_different_read_plan():
    # Keep 16k compatibility: plan not initially advertised, structural repair
    # may explicitly discover it instead of resubmitting the rejected batch.
    config=CONFIG
    invalid=Reply('',(native('query_and_present',{'entity':'accounts'}),native('aggregate_and_present',AGG)))
    plan={'steps':[{'id':'debt','tool':'aggregate_and_present','arguments':{'entity':'loans','operation':'SUM','field':'remaining_debt_rial'}}], 'outputs':['debt']}
    def repair(messages,tools):
        assert 'discover_capabilities' in names(tools)
        return call('discover_capabilities',{'names':['execute_read_plan']})
    p=Recovering(invalid,repair,call('execute_read_plan',plan))
    result,events,_=asyncio.run(run_case(p,question='مجموع بدهی وام هام رو بگو',config=config))
    assert result.terminal_workflow=='execute_read_plan' and len(p.requests)==3
    assert '۵٬۷۰۰٬۰۰۰٬۰۰۰ ریال' in result.content


def test_direct_read_plan_parallel_roots_and_dependent_calculation():
    plan={'steps':[
        {'id':'accounts','tool':'account_overview','arguments':{'presentation':'metric'}},
        {'id':'overdue','tool':'aggregate_and_present','arguments':{'entity':'installments','operation':'SUM','field':'amount_rial','include':['loan'],
            'filter':{'op':'AND','children':[{'field':'status','op':'EQ','value':'OVERDUE'},{'field':'loan.alias','op':'EQ','value':'وام مسکن'}]}}},
        {'id':'difference','tool':'calculate_and_present','arguments':{'operation':'SUBTRACT','left':{'step_ref':'accounts','path':['summary','total_balance_rial']},'right':{'step_ref':'overdue','path':['items',0,'result_rial']}}}],
        'outputs':['overdue','accounts','difference']}
    def choose(messages,tools):
        assert 'execute_read_plan' in names(tools)
        return call('execute_read_plan',plan)
    p=Scenario(choose); result,events,reader=asyncio.run(run_case(p,question='مجموع موجودی و معوقه وام مسکنم رو بگو و اختلافشون چقدره'))
    assert result.terminal_workflow=='execute_read_plan' and len(p.requests)==1
    metrics=[b.value for b in result.blocks if b.type=='metric']
    assert metrics[:2]==['۱۵٬۰۰۰٬۰۰۰ ریال','۱٬۱۷۰٬۰۰۰٬۰۰۰ ریال']
    # Existing computation renderer uses Toman for a derived result by default.
    assert metrics[2] in ('۱۱۵٬۵۰۰٬۰۰۰ تومان','۱٬۱۵۵٬۰۰۰٬۰۰۰ ریال')
    tool_events=[(k,v) for k,v in events if k in ('TOOL_STARTED','TOOL_COMPLETED')]
    started=[v for k,v in events if k=='TOOL_STARTED'];assert len(started)==4
    assert started[-1]['name']=='calculate_and_present' and len(started[-1]['data_parents'])==2
    root_started=[i for i,(k,v) in enumerate(tool_events) if k=='TOOL_STARTED' and v['name'] in ('account_overview','aggregate_and_present')]
    root_completed=[i for i,(k,v) in enumerate(tool_events) if k=='TOOL_COMPLETED' and v['tool_call']['tool_name'] in ('account_overview','aggregate_and_present')]
    assert max(root_started)<min(root_completed)
    assert reader.reads==2 and len(result.binding_refs)==3


def test_bad_read_plan_rejects_all_steps_before_dispatch():
    plan={'steps':[{'id':'valid','tool':'account_overview','arguments':{}},
                   {'id':'bad','tool':'aggregate_and_present','arguments':{'entity':'loans','operation':'SUM','field':'not_a_field'}}], 'outputs':['valid','bad']}
    events=[]
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(run_case(Scenario(call('execute_read_plan',plan)),events=events))
    assert not any(k=='TOOL_STARTED' for k,_ in events)


def test_read_plan_disallows_payment_and_forward_reference():
    for steps in ([{'id':'pay','tool':'prepare_installment_payment','arguments':{}}],
                  [{'id':'forward','tool':'calculate_and_present','arguments':{'left':{'step_ref':'later','path':['items',0,'amount_rial']}}},{'id':'later','tool':'account_overview','arguments':{}}]):
        with pytest.raises(ValidationError): ReadPlan.model_validate({'steps':steps,'outputs':[steps[0]['id']]})


def test_explicit_aliases_are_preserved_when_model_omits_scope():
    p=Scenario(call('installment_affordability',{'selector':'OVERDUE','evaluation':'COLLECTIVE'}))
    result,events,reader=asyncio.run(run_case(p))
    assert '۱۵٬۰۰۰٬۰۰۰ ریال' in result.content and '۷۸۵٬۰۰۰٬۰۰۰ ریال' in result.content
    assert 'وام ازدواج' not in result.content and 'حساب حقوق' not in result.content
    # Original text is internal scope context, not a model parameter or tool log.
    obs=next(v['observation'] for k,v in events if k=='OBSERVATION_CREATED')
    assert 'request_text' not in json.dumps(obs,ensure_ascii=False)
    schema=next(t['function']['parameters'] for t in p.requests[0][1] if t['function']['name']=='installment_affordability')
    assert 'request_text' not in schema['properties']
    assert len(p.requests)==reader.reads==1


@pytest.mark.parametrize('bad',[{'loan_alias':'وام ازدواج'},{'account_alias':'حساب حقوق'}])
def test_explicit_alias_conflicts_are_not_silently_substituted(bad):
    p=Scenario(call('installment_affordability',{**AFF,**bad}))
    result,events,_=asyncio.run(run_case(p))
    assert 'مطابقت ندارد' in result.content and not any(b.type=='table' for b in result.blocks)
    assert result.financial_plan is None


def test_repair_can_switch_to_already_advertised_plan():
    invalid=Reply('',(native('query_and_present',{'entity':'accounts'}),native('aggregate_and_present',AGG)))
    plan={'steps':[{'id':'debt','tool':'aggregate_and_present','arguments':{'entity':'loans','operation':'SUM','field':'remaining_debt_rial'}}],'outputs':['debt']}
    def repaired(messages,tools):
        assert 'execute_read_plan' in names(tools)
        return call('execute_read_plan',plan)
    p=Recovering(invalid,repaired)
    result,events,_=asyncio.run(run_case(p,question='مجموع بدهی وام هام رو بگو'))
    assert result.terminal_workflow=='execute_read_plan' and len(p.requests)==2
    assert '۵٬۷۰۰٬۰۰۰٬۰۰۰ ریال' in result.content
