"""Regression: rejected proposals never execute, even in a mixed native batch."""
import asyncio
import json
from copy import deepcopy
import httpx
import pytest
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry
from app.v3.application.banking.fixtures import MockBankingReader
from app.v3.infrastructure.llm.provider import Reply, OllamaProvider, ProviderError
from test_m04_tools_graph import SETTINGS, DAY, banking_context, native, project
from test_m05_semantic_queries import bind_table, last_observation


class RecoveringProvider:
    def __init__(self, *steps):
        self.steps=list(steps); self.requests=[]; self.repairs=0

    async def infer(self, messages, tools):
        self.requests.append((deepcopy(messages),deepcopy(tools)))
        step=self.steps.pop(0)
        return step(messages) if callable(step) else step

    async def repair_tools(self, messages, tools):
        self.repairs+=1
        return await self.infer(messages, tools)


def run_case(provider, events, **updates):
    async def scenario():
        run,ctx=banking_context()
        settings=SETTINGS.model_copy(update={'capture':True,**updates})
        async def record(k,p): events.append((k,p))
        return await execute(provider,settings,run,[],record,ctx,banking_registry(MockBankingReader(DAY)))
    return asyncio.run(scenario())


def final(messages):
    return bind_table(last_observation(messages)['observation_id'],['alias','balance_toman'])


BAD=native('query_banking',{'entity':'accounts','limit':0})
GOOD=native('query_banking',{'entity':'accounts','fields':['alias','balance_toman']})


@pytest.mark.parametrize('bad',[BAD,native('query_banking',{'entity':'account'}),native('query_banking',{'entity':'accounts','fields':['not_a_field']}),{'function':{'name':'query_banking','arguments':'{}'}}])
def test_invalid_query_repaired_once_and_batch_is_atomic(bad):
    events=[]
    p=RecoveringProvider(Reply('',(native('list_loans'),bad)),Reply('',(GOOD,)),final)
    answer=run_case(p,events)
    assert '۸۰٬۰۰۰٬۰۰۰ تومان' in answer
    assert p.repairs==1
    assert len([e for e in events if e[0]=='TOOL_COMPLETED'])==1
    assert next(e[1]['name'] for e in events if e[0]=='TOOL_STARTED')=='query_banking'
    assert 'NO calls in that batch ran' in p.requests[1][0][0]['content']
    assert 'NO calls in that batch ran' not in p.requests[2][0][0]['content']
    assert [m['role'] for m in p.requests[1][0]]==['system','user']
    assert any(e[1].get('phase')=='TOOL_CALL_REPAIR' for e in events if e[0]=='INFERENCE_STARTED')
    assert project(events)['nodes'][-1]['status']=='SUCCESS'


def test_diagnostics_safe_and_precise():
    events=[]; secret='untrusted-secret-value-1234567890123456'
    p=RecoveringProvider(Reply('',(native('query_banking',{'entity':'accounts',secret:secret,'limit':0}),)),Reply('',(GOOD,)),final)
    run_case(p,events)
    d=next(x['tool_diagnostics'] for k,x in events if k=='TOOL_REJECTED')
    assert d['stage']=='PROPOSED_ARGUMENTS'
    assert {'path':['limit'],'type':'greater_than_equal'} in d['issues']
    assert {'path':['[unknown]'],'type':'extra_forbidden'} in d['issues']
    assert secret not in json.dumps(events) and secret not in json.dumps(p.requests)


def test_second_invalid_attempt_fails_without_execution():
    events=[]; p=RecoveringProvider(Reply('',(BAD,)),Reply('',(BAD,)))
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'): run_case(p,events)
    assert p.repairs==1 and not any(k=='TOOL_STARTED' for k,_ in events)
    assert [v['repair_scheduled'] for k,v in events if k=='TOOL_REJECTED']==[True,False]
    project(events,'RUN_FAILED')


@pytest.mark.parametrize('updates',[{'max_iterations':1},{'max_tool_calls':1}])
def test_no_repair_when_budget_exhausted(updates):
    events=[];p=RecoveringProvider(Reply('',(BAD,)))
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):run_case(p,events,**updates)
    assert p.repairs==0


def test_unknown_capability_never_repaired():
    events=[];p=RecoveringProvider(Reply('',(native('transfer'),)))
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):run_case(p,events)
    assert p.repairs==0 and not any(k=='TOOL_STARTED' for k,_ in events)


def test_invalid_reference_never_repaired():
    events=[];p=RecoveringProvider(Reply('',(native('list_transactions',{'account_id':{'observation_id':'foreign','path':['items',0,'account_id']}}),)))
    with pytest.raises(ProviderError,match='INVALID_REFERENCE'):run_case(p,events)
    assert p.repairs==0


def test_ollama_native_wire_recovery():
    requests=[];events=[]
    def transport(request):
        body=json.loads(request.content)
        if request.url.path=='/api/show':return httpx.Response(200,json={'capabilities':['tools']})
        requests.append(body)
        if len(requests)==1:reply=Reply('',(BAD,))
        elif len(requests)==2:reply=Reply('',(GOOD,))
        else:reply=final(body['messages'])
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'role':'assistant','content':reply.content,'tool_calls':list(reply.calls)}})
    provider=OllamaProvider(SETTINGS,httpx.MockTransport(transport))
    assert '۸۰٬۰۰۰٬۰۰۰ تومان' in run_case(provider,events)
    assert len(requests)==3 and requests[1]['tools'] and 'format' not in requests[1]
    assert 'NO calls in that batch ran' in requests[1]['messages'][0]['content']


def test_catalog_model_validator_error_reports_allowlisted_reason():
    events=[]
    p=RecoveringProvider(Reply('',(native('query_banking',{'entity':'accounts','fields':['unknown_field']}),)),Reply('',(GOOD,)),final)
    run_case(p,events)
    issues=next(x['tool_diagnostics']['issues'] for k,x in events if k=='TOOL_REJECTED')
    assert {'path':[],'type':'value_error','reason':'UNKNOWN_QUERY_FIELD'} in issues
    assert 'unknown_field' not in json.dumps(events)
