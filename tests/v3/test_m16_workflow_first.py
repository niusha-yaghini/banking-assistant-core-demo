"""M16 execution-path tests, not a natural-language model benchmark."""
import asyncio
import json
import pytest
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry
from app.v3.application.banking.fixtures import MockBankingReader, PERMISSION
from app.v3.infrastructure.llm.provider import Reply, ProviderError
from app.v3.infrastructure.settings import V3Settings
from test_m04_tools_graph import SETTINGS, DAY, banking_context, native, project
from test_m08_hybrid_context import Scenario, names, last_result
from test_m04_response_binding import bound, ref

CFG=SETTINGS.model_copy(update={'tool_catalog_mode':'hybrid','workflow_first_enabled':True,'capture':True})

def call(name,args=None): return Reply('',(native(name,args),))

async def run(provider, *, config=CFG, events=None, ctx=None, request='اطلاعات بانکی را نمایش بده'):
    base,default=banking_context(); ctx=ctx or default
    base=base.model_copy(update={'original_request':request})
    events=[] if events is None else events
    async def record(k,p): events.append((k,p))
    result=await execute(provider,config,base,[],record,ctx,banking_registry(MockBankingReader(DAY),settings=config),return_rendered=True)
    return result,events

@pytest.mark.parametrize('args,expected',[
    ({'entity':'accounts','fields':['alias','balance_toman','status']},'۸۰٬۰۰۰٬۰۰۰ تومان'),
    ({'entity':'accounts','fields':['alias','balance_toman'],'filter':{'field':'balance_toman','op':'GT','value':50_000_000}},'۸۰٬۰۰۰٬۰۰۰ تومان'),
    ({'entity':'accounts','fields':['alias'],'filter':{'field':'balance_toman','op':'GT','value':90_000_000}},'رکوردی مطابق شرایط'),
    ({'entity':'loans','fields':['alias','remaining_debt_toman']},'تومان'),
    ({'entity':'cards'},'عنوان'),
    ({'entity':'transactions','limit':1,'fields':['date','amount_toman']},'این صفحه شامل'),
])
def test_terminal_query_one_inference(args,expected):
    p=Scenario(call('query_and_present',args)); result,events=asyncio.run(run(p))
    assert expected in result.content and result.terminal_workflow=='query_and_present'
    assert len(p.requests)==1 and sum(k=='TOOL_STARTED' for k,_ in events)==1
    assert 'query_and_present' in names(p.requests[0][1]) and 'query_banking' not in names(p.requests[0][1])
    assert 'account_id' not in result.content and result.binding_refs
    assert project(events)['nodes'][-1]['status']=='SUCCESS'
    assert events[-1][1]['stop_reason']=='WORKFLOW_FINAL_RESPONSE'
    if args['entity']=='transactions': assert 'نمونه محدود' in result.content
    if args.get('filter',{}).get('value')==50_000_000: assert '۲۵٬۰۰۰٬۰۰۰' not in result.content

@pytest.mark.parametrize('operation,field,expected', [('SUM','balance_toman','۱۱۷٬۰۰۰٬۰۰۰ تومان'),('AVG','balance_rial','۳۹۰٬۰۰۰٬۰۰۰ ریال'),('COUNT',None,'۳'),('MAX','balance_toman','۸۰٬۰۰۰٬۰۰۰ تومان')])
def test_terminal_aggregate_one_inference(operation,field,expected):
    args={'query':{'entity':'accounts'},'operation':operation}
    if field:args['field']=field
    p=Scenario(call('aggregate_and_present',args));result,events=asyncio.run(run(p))
    assert expected in result.content and result.terminal_workflow=='aggregate_and_present'
    assert len(p.requests)==1 and sum(k=='TOOL_STARTED' for k,_ in events)==1
    assert any(b.type=='metric' for b in result.blocks)

def test_chart_and_sort():
    p=Scenario(call('query_and_present',{'entity':'accounts','fields':['alias','balance_toman'],'sort':[{'field':'balance_toman','direction':'DESC'}],'presentation':'bar'}))
    result,_=asyncio.run(run(p)); chart=next(b for b in result.blocks if b.type=='chart')
    assert [p.number for p in chart.points]==['80000000','25000000','12000000']

@pytest.mark.parametrize('bad',[{'entity':'accounts','fields':['invented']},{'entity':'accounts','customer_id':'other'},{'entity':'accounts','presentation':'html'}])
def test_invalid_terminal_arguments_fail_before_dispatch(bad):
    events=[]
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'): asyncio.run(run(Scenario(call('query_and_present',bad)),events=events))
    assert not any(k=='TOOL_STARTED' for k,_ in events)

def test_terminal_sibling_and_no_permission_fail_closed():
    events=[]
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(run(Scenario(Reply('',(native('query_and_present',{'entity':'accounts'}),native('available_capabilities')))),events=events))
    assert not any(k=='TOOL_STARTED' for k,_ in events)
    _,ctx=banking_context();ctx=ctx.model_copy(update={'permissions':ctx.permissions-PERMISSION})
    def step(messages,tools):
        assert 'query_and_present' not in names(tools)
        return call('query_and_present',{'entity':'accounts'})
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):asyncio.run(run(Scenario(step),ctx=ctx))

def test_handoff_from_invalid_presentation_preserves_observation():
    def finish(messages,tools):
        o=last_result(messages); assert o['data']['count']==3
        return Reply(bound({'ref':{'observation_id':o['observation_id'],'path':['items']},'display':'table','select':{'fields':['alias']}}))
    p=Scenario(call('query_and_present',{'entity':'accounts','fields':['alias','status'],'presentation':'bar'}),finish)
    result,events=asyncio.run(run(p));assert result.terminal_workflow is None and len(p.requests)==2
    assert sum(k=='TOOL_STARTED' for k,_ in events)==1

def test_complex_agent_can_discover_primitives_and_finish_with_workflow():
    def first(messages,tools):return call('discover_capabilities',{'names':['query_banking','calculate_and_present']})
    def second(messages,tools):return call('query_banking',{'entity':'accounts','fields':['alias','balance_rial'],'sort':[{'field':'balance_rial','direction':'DESC'}],'limit':1})
    def third(messages,tools):
        o=last_result(messages)
        return call('calculate_and_present',{'operation':'MULTIPLY','left':{'observation_id':o['observation_id'],'path':['items',0,'balance_rial']},'right':{'phrase':'ده درصد','unit':'PERCENT'}})
    p=Scenario(first,second,third);result,events=asyncio.run(run(p,request='ده درصد بیشترین موجودی را محاسبه کن'))
    assert '۸٬۰۰۰٬۰۰۰ تومان' in result.content and result.terminal_workflow=='calculate_and_present'
    assert len(p.requests)==3 and len([e for k,e in events if k=='OBSERVATION_CREATED'])==3

def test_disabled_legacy_and_social():
    def first(messages,tools):
        assert 'query_and_present' not in names(tools) and 'query_banking' in names(tools)
        return Reply('سلام!')
    result,_=asyncio.run(run(Scenario(first),config=CFG.model_copy(update={'workflow_first_enabled':False})))
    assert result.content=='سلام!'
    result,events=asyncio.run(run(Scenario(Reply('سلام!'))))
    assert result.content=='سلام!' and not any(k=='TOOL_STARTED' for k,_ in events)


def test_continue_parallel_then_terminal_reuses_observation():
    args={'entity':'accounts','fields':['alias','balance_toman'],'completion':'continue'}
    p=Scenario(Reply('',(native('query_and_present',args),native('query_and_present',{'entity':'loans','completion':'continue'}))),
               call('query_and_present',{**args,'completion':'final'}))
    result,events=asyncio.run(run(p))
    assert result.terminal_workflow=='query_and_present' and len(p.requests)==2
    assert sum(k=='TOOL_STARTED' for k,_ in events)==2 and sum(k=='TOOL_REUSED' for k,_ in events)==1


def test_no_progress_batch_switches_to_tool_free_finalization():
    args={'entity':'accounts','fields':['alias','balance_toman'],'completion':'continue'}
    class Provider(Scenario):
        async def finalize(self,messages,schema):
            self.finalizations=getattr(self,'finalizations',0)+1
            o=last_result(messages)
            return Reply(bound({'ref':{'observation_id':o['observation_id'],'path':['items']},'display':'table','select':{'fields':['alias','balance_toman']}}))
    p=Provider(call('query_and_present',args),call('query_and_present',args))
    result,events=asyncio.run(run(p))
    assert p.finalizations==1 and len(p.requests)==2 and result.binding_refs
    assert sum(k=='TOOL_STARTED' for k,_ in events)==1 and sum(k=='TOOL_REUSED' for k,_ in events)==1
    assert any(e.get('progress')=='NO_NEW_EVIDENCE' for k,e in events)


def test_collection_literal_fallback_discards_prose_and_preserves_scope():
    class Provider(Scenario):
        async def finalize(self,messages,schema):
            o=last_result(messages)
            return Reply(bound({'text':'مبلغ به تومان'}, {'ref':{'observation_id':o['observation_id'],'path':['items']},'display':'table','select':{'fields':['alias','balance_toman']}}))
    p=Provider(call('query_and_present',{'entity':'accounts','fields':['alias','balance_toman'],'filter':{'field':'balance_toman','op':'GT','value':50_000_000},'completion':'continue'}),Reply('پاسخ نامعتبر'))
    result,events=asyncio.run(run(p))
    assert result.fallback and '۸۰٬۰۰۰٬۰۰۰ تومان' in result.content and '۲۵٬۰۰۰٬۰۰۰' not in result.content
    assert 'مبلغ به تومان' not in json.dumps(events,ensure_ascii=False)
    assert 'پاسخ کامل تولیدشده تأیید نشد' in result.content


@pytest.mark.parametrize('bad',['unknown','internal_field','sensitive'])
def test_collection_fallback_does_not_bypass_invalid_binding(bad):
    class Provider(Scenario):
        async def finalize(self,messages,schema):
            o=last_result(messages)
            return Reply(bound({'text':'OTP: ۱۲۳۴' if bad=='sensitive' else 'مبلغ به تومان'},
                {'ref':{'observation_id':'unknown' if bad=='unknown' else o['observation_id'],'path':['items']},
                 'display':'table','select':{'fields':['account_id' if bad=='internal_field' else 'alias']}}))
    p=Provider(call('query_and_present',{'entity':'accounts','completion':'continue'}),Reply('پاسخ نامعتبر'))
    events=[]
    with pytest.raises(ProviderError): asyncio.run(run(p,events=events))
    assert not any(k=='RESPONSE_VALIDATED' for k,_ in events)


def test_runtime_snapshot_and_metrics():
    from app.v3.composition.agent_runtime import AgentRuntime
    from app.v3.application.contracts import RunStatus
    from app.v3.domain.security.context import Session
    from app.v3.application.observability.evaluation import summarize, compare
    from test_m03_agent import AgentRepository
    from test_m02_postgres_integration import make_chat
    from test_m07_state_memory import run_turn
    async def scenario():
        repo=AgentRepository();_,base=banking_context();owner=Session(**base.model_dump(exclude={'conversation_id'}));_,ctx=await make_chat(repo,owner)
        p=Scenario(call('query_and_present',{'entity':'accounts','fields':['alias','balance_toman']}))
        rt=AgentRuntime(CFG,repo,p,bank=MockBankingReader(DAY));await rt.start()
        try:r=await run_turn(rt,repo,ctx,'چه حساب‌هایی دارم؟')
        finally:await rt.close()
        assert r.status==RunStatus.COMPLETED and r.termination_reason=='WORKFLOW_FINAL_RESPONSE'
        msg=next(m for m in await repo.messages(ctx,100) if m.role=='assistant')
        assert msg.response.origin=='BACKEND' and msg.response.binding_refs
        assert len((await repo.state(ctx)).memory.presentations)==1
        events=await repo.events(ctx,run_id=r.run_id)
        terminal=next(e for e in events if e.type=='RUN_COMPLETED')
        assert terminal.payload['response']==msg.response.model_dump(mode='json')
        stats=summarize([e.model_dump(mode='json') for e in events]);assert stats['workflow_terminal_count']==stats['inference_count']==1
        assert compare([stats])['one_inference_count']==1
    asyncio.run(scenario())


def test_config_activation_requires_hybrid():
    from pydantic import ValidationError
    with pytest.raises(ValidationError): V3Settings.model_validate({**CFG.model_dump(),'tool_catalog_mode':'full'})
    assert V3Settings.model_validate({**CFG.model_dump(),'workflow_first_enabled':'true'}).workflow_first_enabled


def test_native_ollama_read_review_before_dispatch_without_finalize_http():
    import httpx
    from app.v3.infrastructure.llm.provider import OllamaProvider
    requests=[]
    def transport(request):
        body=json.loads(request.content);requests.append((request.url.path,body))
        if request.url.path=='/api/show': return httpx.Response(200,json={'capabilities':['tools']})
        if 'format' in body:
            assert body['tools'] == [] and 'outputs' in body['format']['properties']
            assert [m['role'] for m in body['messages']] == ['system', 'user']
            goal = dict(clause=body['messages'][-1]['content'], entity='accounts', operation='SUM',
                        field='balance_toman', categories=[], sort=[], limit=None)
            return httpx.Response(200, json={'done': True, 'done_reason': 'stop', 'message': {
                'role': 'assistant', 'content': json.dumps({'outputs': [goal]})},
                'prompt_eval_count': 300, 'eval_count': 55})
        assert 'aggregate_and_present' in names(body['tools'])
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'role':'assistant','content':'',
            'tool_calls':[native('aggregate_and_present',{'query':{'entity':'accounts'},'operation':'SUM','field':'balance_toman'})]},
            'prompt_eval_count':2500,'eval_count':70})
    result,events=asyncio.run(run(OllamaProvider(CFG,httpx.MockTransport(transport)),
                                  request='مجموع موجودی حساب‌ها به تومان'))
    assert '۱۱۷٬۰۰۰٬۰۰۰ تومان' in result.content
    assert [x[0] for x in requests]==['/api/show','/api/chat','/api/chat']
    assert [k for k, _ in events if k in ('INFERENCE_COMPLETED', 'TOOL_STARTED')] == [
        'INFERENCE_COMPLETED', 'INFERENCE_COMPLETED', 'TOOL_STARTED']


def test_workflow_first_coexists_with_financial_prompt_without_execution_authority():
    from app.v3.domain.financial.rules import PERMISSION as PREPARE_PERMISSION
    from app.v3.application.state.memory import MemorySession
    from app.v3.application.contracts import ConversationState
    async def scenario():
        base,ctx=banking_context();ctx=ctx.model_copy(update={'permissions':ctx.permissions|PREPARE_PERMISSION})
        base=base.model_copy(update={'original_request':'مجموع موجودی حساب‌هایم را نشان بده'})
        cfg=CFG.model_copy(update={'financial_workflows_enabled':True})
        state=ConversationState(**base.scope.model_dump(),active_run_ref=base.run_id)
        mem=MemorySession(ctx,base,state)
        events=[]
        async def record(k,p):events.append((k,p))
        def first(messages,tools):
            assert 'aggregate_and_present' in names(tools)
            assert not any('confirm' in n or 'execute' in n for n in names(tools))
            return call('aggregate_and_present',{'query':{'entity':'accounts'},'operation':'SUM','field':'balance_toman'})
        p=Scenario(first)
        result=await execute(p,cfg,base,[],record,ctx,banking_registry(MockBankingReader(DAY),settings=cfg),memory=mem,return_rendered=True,allow_interactions=True,allow_financial=True)
        assert result.terminal_workflow and result.financial_plan is None and len(p.requests)==1
    asyncio.run(scenario())
