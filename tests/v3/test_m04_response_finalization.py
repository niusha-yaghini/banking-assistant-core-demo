"""Regression for rejected banking replies and isolated, bounded finalization."""
import asyncio
import json
from uuid import uuid4

import httpx
import pytest

from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry
from app.v3.application.banking.fixtures import MockBankingReader, PERMISSION
from app.v3.application.contracts import RunStatus
from app.v3.infrastructure.llm.provider import OllamaProvider, ProviderError, Reply
from app.v3.application.responses.binding import BoundResponse
from app.v3.application.responses.finalization import diagnostics
from test_m04_tools_graph import SETTINGS, DAY, banking_context, native, project
from test_m04_response_binding import bound, ref, text
from test_m02_postgres_integration import settings, principal, make_chat, run as run_real


class RepairProvider:
    def __init__(self, rejected='مجموع موجودی ۹۹ میلیون تومان است.', repair_result=None):
        self.rejected = rejected
        self.repair_result = repair_result
        self.calls = 0
        self.finalizations = 0
        self.schema = None
        self.final_messages = None

    async def infer(self, messages, tools):
        self.calls += 1
        return Reply('', (native('list_accounts'),)) if self.calls == 1 else Reply(self.rejected)

    async def finalize(self, messages, schema):
        self.finalizations += 1
        self.final_messages = messages
        self.schema = schema
        if self.repair_result is not None:
            if isinstance(self.repair_result, Exception):
                raise self.repair_result
            return self.repair_result
        obs = json.loads(messages[-1]['content'])
        return Reply(bound(text('مجموع موجودی شما '), ref(obs['observation_id'], 'summary', 'total_balance_toman'), text(' است.')))


async def scenario(provider, events, *, capture=True, iterations=8, request='مجموع موجودی حساب‌هام چقدره؟'):
    run, ctx = banking_context()
    run = run.model_copy(update={'original_request':request})
    config = SETTINGS.model_copy(update={'capture':capture, 'max_iterations':iterations})
    async def record(kind, payload):
        events.append((kind,payload))
    return await execute(provider,config,run,[],record,ctx,banking_registry(MockBankingReader(DAY)))


def test_repair_uses_same_observation_without_rerunning_tools():
    provider=RepairProvider();events=[]
    answer=asyncio.run(scenario(provider,events))
    assert answer=='مجموع موجودی شما ۱۱۷٬۰۰۰٬۰۰۰ تومان است.'
    assert (provider.calls,provider.finalizations)==(2,1)
    observed=json.loads(provider.final_messages[-1]['content'])['observation_id']
    ref_schema=provider.schema['$defs']['ValueReference']
    assert ref_schema['properties']['observation_id']['enum']==[observed]
    assert ref_schema['required']==['observation_id','path']
    assert provider.final_messages[1]['content']=='مجموع موجودی حساب‌هام چقدره؟'
    assert provider.rejected not in json.dumps(provider.final_messages,ensure_ascii=False)
    assert sum(kind=='TOOL_STARTED' for kind,_ in events)==1
    assert sum(kind=='OBSERVATION_CREATED' for kind,_ in events)==1
    graph=project(events)
    nodes={n['node_id']:n for n in graph['nodes']}
    assert nodes['response-attempt-2']['status']=='FAILED'
    assert nodes['inference-3']['details']['phase']=='RESPONSE_REPAIR'
    assert nodes['response']['status']=='SUCCESS'
    assert nodes['response']['details']['repair_attempt']==1
    assert len(nodes['response']['data_parents'])==1
    captures=[p for k,p in events if k=='LLM_OUTPUT_CAPTURED']
    assert captures[-2]['capture']['response_diagnostics']['repair_attempt']==0
    assert captures[-1]['capture']['response_binding']['rendered_content']==answer
    assert captures[-1]['capture']['response_diagnostics']['repair_attempt']==1


@pytest.mark.parametrize('failure,code',[
    (Reply('متن ساده بدون ارجاع'),'INVALID_RESPONSE_BINDING'),
    (Reply('',(native('list_accounts'),)),'INVALID_RESPONSE_BINDING'),
    (Reply(bound(ref('other-run-observation','count'))),'INVALID_RESPONSE_BINDING'),
    (Reply(bound(text('مبلغ ۹۹ میلیون تومان'),ref('unknown','count'))),'UNVERIFIED_NUMERIC_VALUE'),
    (ProviderError('private backend diagnostic'),'RESPONSE_REPAIR_FAILED'),
])
def test_second_failure_is_terminal_and_never_dispatches_tools(failure,code):
    p=RepairProvider(repair_result=failure);events=[]
    with pytest.raises(ProviderError,match='^'+code+'$'):
        asyncio.run(scenario(p,events))
    assert p.finalizations==1
    assert sum(k=='TOOL_STARTED' for k,_ in events)==1
    assert 'private backend diagnostic' not in json.dumps(events)
    assert not any(k=='RESPONSE_VALIDATED' for k,_ in events)
    graph=project(events,terminal='RUN_FAILED')
    assert not any(n['status']=='RUNNING' for n in graph['nodes'])


@pytest.mark.parametrize('rejected,iterations,code',[
    ('موجودی ۹۹ میلیون تومان',2,'UNVERIFIED_NUMERIC_VALUE'),
])
def test_exhausted_budget_does_not_repair(rejected,iterations,code):
    p=RepairProvider(rejected);events=[]
    with pytest.raises(ProviderError,match='^'+code+'$'):
        asyncio.run(scenario(p,events,iterations=iterations))
    assert p.finalizations==0
    assert events[-1][0]=='RESPONSE_REJECTED'
    assert not events[-1][1]['repair_scheduled']


def test_capture_disabled_remains_disabled_during_repair():
    events=[];p=RepairProvider()
    assert '۱۱۷٬۰۰۰٬۰۰۰' in asyncio.run(scenario(p,events,capture=False))
    assert not any(k.startswith('LLM_') for k,_ in events)


def test_matching_plain_numeric_reply_requires_verified_binding():
    events=[];p=RepairProvider('مجموع موجودی شما ۱۱۷ میلیون تومان است.')
    assert asyncio.run(scenario(p,events))=='مجموع موجودی شما ۱۱۷٬۰۰۰٬۰۰۰ تومان است.'
    assert p.finalizations==1


def test_diagnostics_distinguish_schema_and_literal_failures_without_raw_payload():
    bad=diagnostics('{"kind": "wrong", "secret-marker": "private"}', 'INVALID_RESPONSE_BINDING')
    assert bad['schema_valid'] is False and bad['validation_stage']=='SCHEMA'
    valid=diagnostics(bound(text('private marker'),ref('other-run','count')), 'INVALID_RESPONSE_BINDING')
    assert valid['schema_valid'] is True and valid['binding_count']==1
    assert valid['validation_stage']=='BINDING_OR_LITERAL_POLICY'
    literal=diagnostics(bound(text('۱۲ میلیون تومان'),ref('other-run','count')),'UNVERIFIED_NUMERIC_VALUE')
    assert literal['validation_stage']=='LITERAL_POLICY' and literal['literal_digits_present'] and literal['literal_currency_present']
    for marker in ('secret-marker','private','other-run'):
        assert marker not in json.dumps([bad,valid])


def test_ollama_transport_sends_schema_only_on_repair_and_capture_matches():
    requests=[];events=[]
    config=SETTINGS.model_copy(update={'capture':True,'intelligence_provider':'ollama'})
    def transport(request):
        if request.url.path=='/api/show':
            return httpx.Response(200,json={'capabilities':['tools']})
        body=json.loads(request.content);requests.append(body)
        if len(requests)==1:
            result=Reply('',(native('list_accounts'),))
        elif len(requests)==2:
            result=Reply('مجموع موجودی ۹۹ میلیون تومان است.')
        else:
            assert body['tools']==[]
            obs=json.loads(body['messages'][-1]['content'])
            assert body['format']['$defs']['ValueReference']['properties']['observation_id']['enum']==[obs['observation_id']]
            result=Reply(bound(ref(obs['observation_id'],'summary','total_balance_toman')))
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'role':'assistant','content':result.content,'tool_calls':list(result.calls),'thinking':'PRIVATE-REASONING'},'eval_count':10})
    async def perform():
        run,ctx=banking_context()
        async def record(k,p):events.append((k,p))
        return await execute(OllamaProvider(config,httpx.MockTransport(transport)),config,run,[],record,ctx,banking_registry(MockBankingReader(DAY)))
    assert asyncio.run(perform())=='۱۱۷٬۰۰۰٬۰۰۰ تومان'
    assert len(requests)==3
    assert all('format' not in r and r['tools'] for r in requests[:2])
    inputs=[p['capture']['request'] for k,p in events if k=='LLM_INPUT_CAPTURED']
    assert inputs==requests
    assert 'PRIVATE-REASONING' not in json.dumps(events)


def test_real_postgres_repair_persistence(settings):
    from app.v3.composition.postgres import PostgresRepository
    from app.v3.storage.migrate import migrate
    from app.v3.composition.agent_runtime import AgentRuntime
    from app.v3.application.agent.graph import project_graph
    async def perform():
        config=settings.model_copy(update={'agent_enabled':True,'mock_banking_enabled':True,'intelligence_provider':'mock','capture':True})
        await migrate(config);repo=PostgresRepository(config);_,owner=await principal(repo)
        owner=owner.model_copy(update={'permissions':owner.permissions|PERMISSION})
        _,ctx=await make_chat(repo,owner)
        provider=RepairProvider();runtime=AgentRuntime(config,repo,provider=provider)
        await runtime.start();assert runtime.ready
        try:
            admission=await runtime.submit(ctx,'repair-'+uuid4().hex,'مجموع موجودی حساب‌هام چقدره؟',0)
            await asyncio.wait_for(asyncio.gather(*list(runtime.tasks.values())),30)
        finally:
            await runtime.close()
        reopened=PostgresRepository(config)
        assert (await reopened.get_run(ctx,admission.run_id)).status==RunStatus.COMPLETED
        rows=await reopened.messages(ctx,100)
        assert any(m.role=='assistant' and m.content=='مجموع موجودی شما ۱۱۷٬۰۰۰٬۰۰۰ تومان است.' for m in rows)
        events=await reopened.events(ctx,run_id=admission.run_id)
        assert len([e for e in events if e.type=='TOOL_STARTED'])==1
        assert project_graph(events)['nodes'][-1]['status']=='SUCCESS'
        assert provider.finalizations==1
    run_real(perform())
