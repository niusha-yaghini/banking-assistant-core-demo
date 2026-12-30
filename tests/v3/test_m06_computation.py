"""M06 acceptance: exact arithmetic, coverage, scope, API and real agent wiring."""
import asyncio
import json
from datetime import datetime, timezone, timedelta
from fractions import Fraction
import pytest
from pydantic import ValidationError
from app.v3.application.computation.contracts import AnalysisArguments, ResolvedArithmetic, Scalar, Evidence, ComputationResult, MAX_INT, toman, round_even
from app.v3.application.computation.engine import ComputationService, calculate
from app.v3.application.computation.references import scalar_ref, exact_user_operand
from app.v3.domain.queries.fixture_view import semantic_view
from app.v3.infrastructure.llm.provider import Reply, ProviderError
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry
from app.v3.application.contracts import Observation
from app.v3.composition import agent_runtime
from test_m05_semantic_queries import setup, SemanticScript, last_observation, bind_table
from test_m04_tools_graph import SETTINGS, DAY, native, project
from test_m03_agent import agent_repo
from test_m02_conversations import app_for, client, establish, create, ENV


def run(coro): return asyncio.run(coro)

async def compute(service, ctx, query, operation, **kw):
    return await ComputationService(service).compute(ctx, AnalysisArguments(query=query, operation=operation, **kw))

@pytest.mark.parametrize('op,field,key,expected', [
    ('SUM','balance_toman','result_rial',1170000000),
    ('SUM','balance_rial','result_toman',117000000),
    ('COUNT',None,'result_count',3),
    ('MIN','balance_rial','result_rial',120000000),
    ('MAX','balance_rial','result_rial',800000000),
    ('AVG','balance_rial','result_rial',390000000),
])
def test_exact_accounts(op,field,key,expected):
    async def scenario():
        _,ctx,_,service=setup(); r=await compute(service,ctx,{'entity':'accounts'},op,field=field)
        assert r['items'][0][key]==expected and r['complete'] and r['input_count']==3
        ComputationResult.model_validate(r)
    run(scenario())

def test_all_matching_transactions_not_first_page_and_groups():
    async def scenario():
        _,ctx,reader,service=setup(); _,rows=semantic_view(await reader.snapshot(ctx),ctx.customer_id)
        transactions=rows['transactions']; assert len(transactions)>20
        q={'entity':'transactions'}
        r=await compute(service,ctx,q,'SUM',field='amount_toman')
        assert r['items'][0]['result_rial']==sum(x['amount_rial'] for x in transactions)
        assert r['input_count']==len(transactions) and not r['complete']
        g=await compute(service,ctx,q,'SUM',field='amount_rial',group_by=['direction'])
        assert {x['direction']:x['result_rial'] for x in g['items']}=={d:sum(x['amount_rial'] for x in transactions if x['direction']==d) for d in ('CREDIT','DEBIT')}
        signed=await compute(service,ctx,q,'SUM',field='amount_rial',sign={'field':'direction','positive':'CREDIT','negative':'DEBIT'})
        assert signed['items'][0]['result_rial']==sum(x['amount_rial']*(1 if x['direction']=='CREDIT' else -1) for x in transactions)
        cumulative=await compute(service,ctx,{'entity':'transactions','fields':['date'],'sort':[{'field':'date','direction':'ASC'}]},'CUMSUM',field='amount_rial')
        assert cumulative['items'][-1]['result_rial']==r['items'][0]['result_rial']
        assert len(cumulative['items'])==len(transactions)
    run(scenario())

@pytest.mark.parametrize('op,expected',[('COUNT','SUCCESS'),('SUM','SUCCESS'),('AVG','EMPTY'),('MIN','EMPTY'),('MAX','EMPTY')])
def test_empty_known_set(op,expected):
    async def scenario():
        _,ctx,_,service=setup(); r=await compute(service,ctx,{'entity':'accounts','filter':{'field':'balance_rial','op':'GT','value':900000000}},op,field=None if op=='COUNT' else 'balance_rial')
        assert r['status']==expected and r['input_count']==0
        if expected=='SUCCESS': assert next(iter(r['items'][0].values()))==0
    run(scenario())

def test_outside_window_not_zero():
    async def scenario():
        _,ctx,_,service=setup();r=await compute(service,ctx,{'entity':'transactions','period':{'from':'2025-01-01','to':'2025-02-01'}},'SUM',field='amount_rial')
        assert r['status']=='EMPTY' and not r['complete'] and not r['items']
    run(scenario())

@pytest.mark.parametrize('query,kw',[
    ({'entity':'accounts','limit':1},{'operation':'SUM','field':'balance_rial'}),
    ({'entity':'accounts'},{'operation':'SUM','field':'account_id'}),
    ({'entity':'cards','include':['account']},{'operation':'SUM','field':'account.balance_rial'}),
    ({'entity':'accounts'},{'operation':'COUNT','group_by':['account_id']}),
    ({'entity':'accounts'},{'operation':'SUM','field':'balance_rial','group_by':['alias','alias']}),
    ({'entity':'accounts'},{'operation':'RATIO','field':'balance_rial'}),
])
def test_invalid_plans(query,kw):
    with pytest.raises(ValidationError):AnalysisArguments(query=query,**kw)


def ev(): return Evidence(entity='accounts',as_of=DAY.isoformat(),complete=True,reason='SNAPSHOT')

def scalar(n,unit='IRR',d=1):return Scalar(numerator=n,denominator=d,unit=unit,evidence=[ev()])

@pytest.mark.parametrize('op,a,b,key,expected',[
    ('ADD',scalar(12),scalar(3),'result_rial',15),
    ('SUBTRACT',scalar(3),scalar(12),'result_toman','-0.9'),
    ('MULTIPLY',scalar(15),scalar(1,'RATIO',2),'result_rial',8),
    ('DIVIDE',scalar(15),scalar(2,'COUNT'),'result_rial',8),
    ('DIVIDE',scalar(1),scalar(3),'result_ratio','0.333333'),
    ('COMPARE',scalar(1),scalar(3),'result_comparison','LT'),
    ('DIVIDE',scalar(1),scalar(0),'result_ratio',None),
])
def test_arithmetic(op,a,b,key,expected):
    _,ctx,_,_=setup();r=calculate(ctx,ResolvedArithmetic(operation=op,left=a,right=b))
    assert r['items'][0][key]==expected
    assert r['status']==('UNDEFINED' if expected is None else 'SUCCESS')
    if op=='DIVIDE' and b.numerator==3: assert r['exact_ratios']==[{'numerator':'1','denominator':'3'}]


def test_money_rounding_and_overflow():
    assert toman(-11)=='-1.1' and toman(MAX_INT)=='922337203685477580.7'
    assert round_even(Fraction(-5,2))==(-2,True)
    _,ctx,_,_=setup()
    with pytest.raises(ProviderError,match='COMPUTATION_OVERFLOW'): calculate(ctx,ResolvedArithmetic(operation='ADD',left=scalar(MAX_INT),right=scalar(1)))
    with pytest.raises(ValidationError):ResolvedArithmetic(operation='MULTIPLY',left=scalar(1),right=scalar(1))

@pytest.mark.parametrize('target,expected',[(500000000,'SUCCESS'),(2000000000,'INSUFFICIENT')])
def test_allocation_read_only(target,expected):
    async def scenario():
        _,ctx,reader,service=setup(); before=await reader.snapshot(ctx)
        r=await compute(service,ctx,{'entity':'balances'},'ALLOCATE',allocation={'target_rial':target,'fee_per_source_rial':1000,'reserve_per_source_rial':10000,'max_per_source_rial':400000000,'max_sources':2})
        assert r['status']==expected and r['count']<=2
        assert r['allocation']['total_allocated_rial']+r['allocation']['shortfall_rial']==target
        assert await reader.snapshot(ctx)==before
    run(scenario())


def test_composed_agent_graph_and_binding():
    async def scenario():
        execution,ctx,reader,_=setup(); events=[]
        def next_compute(m):
            o=last_observation(m)['observation_id'];ref={'observation_id':o,'path':['items',0,'result_rial']}
            return Reply('',(native('compute_values',{'operation':'ADD','left':ref,'right':ref}),))
        p=SemanticScript(Reply('',(native('compute_banking',{'query':{'entity':'accounts'},'operation':'SUM','field':'balance_rial'}),)),next_compute,lambda m:bind_table(last_observation(m)['observation_id'],['result_toman']))
        async def record(k,p):events.append((k,p))
        answer=await execute(p,SETTINGS,execution,[],record,ctx,banking_registry(reader))
        obs=[x['observation'] for k,x in events if k=='OBSERVATION_CREATED']
        assert len(obs)==2 and obs[-1]['data']['items'][0]['result_rial']==2340000000
        assert obs[-1]['parent_observations']==[obs[0]['observation_id']]
        assert '۲۳۴٬۰۰۰٬۰۰۰' in answer
        assert project(events)['nodes'][-1]['status']=='SUCCESS'
    run(scenario())


def test_direct_compute_api(monkeypatch,agent_repo):
    from app.v3.application.banking.fixtures import MockBankingReader
    reader=MockBankingReader(DAY);monkeypatch.setattr(agent_runtime, 'build_banking_provider', lambda repo: agent_runtime.BankingProvider(reader))
    env={**ENV,'NIUSHA_V3_AGENT_ENABLED':'true','NIUSHA_V3_INTELLIGENCE_PROVIDER':'mock','NIUSHA_V3_MOCK_BANKING_ENABLED':'true'}
    with client(app_for(monkeypatch,env=env)) as c:
        establish(c);a=create(c);path='/api/v3/conversations/'+a['conversation_id']+'/semantic-banking/compute'
        body={'query':{'entity':'accounts'},'operation':'SUM','field':'balance_rial'}
        r=c.post(path,json=body);assert r.status_code==200,r.text
        assert r.json()['items'][0]['result_rial']==1170000000
        assert c.post(path,json={**body,'query':{'entity':'accounts','limit':1}}).status_code==422
        c.cookies.clear();assert c.post(path,json=body).status_code==401
        establish(c);create(c);assert c.post(path,json=body).status_code==404


def test_ratio_uses_exact_companion_unit_and_preserves_fraction():
    async def scenario():
        _,ctx,_,service=setup()
        r=await compute(service,ctx,{'entity':'accounts'},'RATIO',field='balance_rial',other_field='balance_toman')
        assert r['items']==[{'result_ratio':'1'}] and r['exact_ratios']==[{'numerator':'1','denominator':'1'}]
    run(scenario())


def test_computation_reference_is_same_run_only_and_typed():
    async def scenario():
        execution,ctx,_,service=setup()
        data=await compute(service,ctx,{'entity':'accounts'},'SUM',field='balance_rial')
        now=datetime.now(timezone.utc)
        obs=Observation(**execution.scope.model_dump(),observation_id='obs',run_id=execution.run_id,
            producer_node_id='node',source=data['source'],tool_name='compute_banking',tool_version=1,data=data,
            created_at=now,valid_until=now+timedelta(seconds=30))
        ref={'observation_id':'obs','path':['items',0,'result_toman']};parents=set()
        value=scalar_ref(ref,{'obs':obs},ctx,execution,parents)
        assert value.unit=='IRR' and value.numerator==1170000000 and parents=={'obs'}
        for invalid in (obs.model_copy(update={'run_id':'other'}),obs.model_copy(update={'valid_until':now-timedelta(seconds=1)})):
            with pytest.raises(ProviderError,match='INVALID_REFERENCE'):scalar_ref(ref,{'obs':invalid},ctx,execution,set())
        with pytest.raises(ProviderError,match='INVALID_REFERENCE'):scalar_ref({'observation_id':'obs','path':['evidence',0,'as_of']},{'obs':obs},ctx,execution,set())
    run(scenario())


def test_user_operand_must_be_grounded_in_current_request():
    assert exact_user_operand({'phrase':'پنجاه میلیون تومان','unit':'TOMAN'},'پنجاه میلیون تومان از موجودی کم کن').numerator==500000000
    assert exact_user_operand({'phrase':'ده درصد','unit':'PERCENT'},'ده درصد از موجودی').denominator==10
    with pytest.raises(ProviderError):exact_user_operand({'phrase':'پنجاه میلیون تومان','unit':'TOMAN'},'بیست میلیون تومان از موجودی کم کن')
