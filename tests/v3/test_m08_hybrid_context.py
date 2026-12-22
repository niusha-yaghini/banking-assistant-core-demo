"""M08: adaptive profiles, scope-safe discovery, reuse and native role integrity."""
import asyncio
from copy import deepcopy
import json
from datetime import datetime, timedelta, timezone
import pytest
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry, CapabilityRegistry
from app.v3.application.agent.capabilities import Capability, EmptyArguments, CapabilityMetadata
from app.v3.application.agent.executor import ReadExecutor
from app.v3.application.agent.graph import ExecutionTrace
from app.v3.application.banking.fixtures import MockBankingReader, PERMISSION
from app.v3.application.context.adaptive import memory_hint, fit_context, compact_duplicate_previews
from app.v3.application.context.discovery import DISCOVERY_NAME
from app.v3.application.context.initial import context_messages, context_bytes
from app.v3.application.computation.tools import analysis_fingerprint
from app.v3.application.data_access.tools import query_fingerprint
from app.v3.domain.queries.catalog import CATALOG
from app.v3.application.contracts import Message, ConversationScope
from app.v3.infrastructure.llm.provider import Reply, ProviderError, MockProvider
from app.v3.domain.security.context import AccessDenied
from app.v3.application.state.memory import TaskChange
from test_m04_tools_graph import SETTINGS, DAY, banking_context, native, project
from test_m07_state_memory import fresh
from test_m04_response_binding import bound, ref

HYBRID=SETTINGS.model_copy(update={'tool_catalog_mode':'hybrid'})
REQUEST='مجموع موجودی حساب‌هایم چقدر است؟'
SUM={'query':{'entity':'accounts'},'operation':'SUM','field':'balance_rial'}


def names(tools):
    return {t['function']['name'] for t in tools}


class Scenario:
    def __init__(self,*steps):
        self.steps=list(steps);self.requests=[]
    async def infer(self,messages,tools):
        self.requests.append((deepcopy(messages),deepcopy(tools)))
        step=self.steps.pop(0)
        return step(messages,tools) if callable(step) else step


def reply_call(name,args=None):return Reply('',(native(name,args),))
def last_result(messages):return json.loads(messages[-1]['content'])
def final_sum(messages,tools):
    o=last_result(messages)
    return Reply(bound({'text':'مجموع موجودی شما '},ref(o['observation_id'],'items',0,'result_toman'),{'text':' است.'}))


async def scenario(provider, *, config=HYBRID, run=None, ctx=None, history=(), memory=None, events=None, registry=None):
    default_run,default_ctx=banking_context()
    run=run or default_run.model_copy(update={'original_request':REQUEST})
    ctx=ctx or default_ctx
    events=[] if events is None else events
    async def record(k,p):events.append((k,p))
    result=await execute(provider,config,run,history,record,ctx,registry or banking_registry(MockBankingReader(DAY),settings=config),memory=memory)
    return result,events


def started(events):return [p for k,p in events if k=='INFERENCE_STARTED']


def test_hybrid_sum_same_answer_smaller_initial_context():
    out={}
    for mode in ('full','hybrid'):
        p=Scenario(reply_call('compute_banking',SUM),final_sum)
        answer,events=asyncio.run(scenario(p,config=SETTINGS.model_copy(update={'tool_catalog_mode':mode})))
        assert answer.startswith('مجموع موجودی شما ۱۱۷٬۰۰۰٬۰۰۰ تومان است.')
        assert len(p.requests)==2
        assert p.requests[0][0][-1]['content']==REQUEST
        out[mode]=started(events)[0]
    assert out['hybrid']['native_tool_schema_count']<out['full']['native_tool_schema_count']
    assert out['hybrid']['context_bytes']<out['full']['context_bytes']
    assert out['hybrid']['context_budget_unit']=='UTF8_BYTES_PROXY'
    assert out['hybrid']['output_reserved_tokens']==HYBRID.max_output_tokens


def test_discovery_progressive_and_dependent_read():
    def discover(messages,tools):
        assert DISCOVERY_NAME in names(tools) and 'list_loans' not in names(tools)
        assert 'list_loans (v1)' in messages[0]['content']
        return reply_call(DISCOVERY_NAME,{'names':['list_loans','list_installments']})
    def loans(messages,tools):
        assert {'list_loans','list_installments'}<=names(tools)
        assert last_result(messages)['data']['names']==['list_loans','list_installments']
        return reply_call('list_loans')
    def installments(messages,tools):
        return reply_call('list_installments',{'loan_id':{'observation_id':last_result(messages)['observation_id'],'path':['items',0,'loan_id']}})
    def final(messages,tools):
        return Reply(bound({'ref':{'observation_id':last_result(messages)['observation_id'],'path':['items']},'display':'table','select':{'fields':['amount_toman','status']}}))
    p=Scenario(discover,loans,installments,final)
    answer,events=asyncio.run(scenario(p))
    assert answer
    assert [m['role'] for m in p.requests[-1][0]]==['system','user','assistant','tool','assistant','tool','assistant','tool']
    assert started(events)[1]['discovered_tool_names']==['list_installments','list_loans']
    graph=project(events)
    assert all(n['status']=='SUCCESS' for n in graph['nodes'])
    assert len([e for e in graph['edges'] if e['kind']=='DATA'])>=3


@pytest.mark.parametrize('requested',[['unknown_tool'],['list_accounts'],['list_loans','list_loans'],['transfer'],['list_loans','unknown_tool']])
def test_invalid_discovery_does_not_execute_sibling(requested):
    events=[]
    p=Scenario(Reply('',(native(DISCOVERY_NAME,{'names':requested}),native('list_accounts'))))
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(scenario(p,events=events))
    assert not any(k=='TOOL_STARTED' for k,_ in events)
    assert all('unknown_tool' not in json.dumps(p) and 'transfer' not in json.dumps(p) for k,p in events if k=='TOOL_REJECTED')


def test_no_banking_permission_no_banking_metadata_or_discovery():
    run,ctx=banking_context();ctx=ctx.model_copy(update={'permissions':ctx.permissions-PERMISSION})
    events=[]
    def step(messages,tools):
        assert names(tools)=={'available_capabilities'}
        assert 'list_loans (v1)' not in messages[0]['content']
        return reply_call('list_loans')
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(scenario(Scenario(step),run=run,ctx=ctx,events=events))
    assert not any(k=='TOOL_STARTED' for k,_ in events)


def test_hidden_tool_recovery_does_not_dispatch_any_sibling():
    def second(messages,tools):
        assert 'list_cards' in names(tools)
        assert 'Previously proposed calls were not executed' in messages[0]['content']
        assert [m['role'] for m in messages]==['system','user']
        return reply_call('list_cards')
    def final(messages,tools):
        return Reply(bound({'ref':{'observation_id':last_result(messages)['observation_id'],'path':['items']},'display':'table','select':{'fields':['alias']}}))
    p=Scenario(Reply('',(native('list_cards'),native('list_accounts'))),second,final)
    _,events=asyncio.run(scenario(p))
    assert [v['name'] for k,v in events if k=='TOOL_STARTED']==['list_cards']
    assert started(events)[1]['phase']=='SCHEMA_DISCOVERY_RECOVERY'
    assert started(events)[1]['discovery_fallback_used']


def test_hidden_fallback_is_bounded():
    events=[]
    p=Scenario(reply_call('list_cards'),reply_call('list_loans'))
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(scenario(p,events=events))
    assert not any(k=='TOOL_STARTED' for k,_ in events)
    assert len(started(events))==2


def test_unknown_sibling_blocks_hidden_expansion():
    events=[]
    p=Scenario(Reply('',(native('list_cards'),native('unknown'))))
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(scenario(p,events=events))
    assert not any(k=='TOOL_STARTED' for k,_ in events)
    assert len(started(events))==1


def test_discovery_consumes_iteration_and_tool_budgets():
    events=[]
    config=HYBRID.model_copy(update={'max_tool_calls':1})
    with pytest.raises(ProviderError,match='TOOL_BUDGET'):
        asyncio.run(scenario(Scenario(reply_call(DISCOVERY_NAME,{'names':['list_loans']}),reply_call('list_loans')),config=config,events=events))
    assert [p['name'] for k,p in events if k=='TOOL_STARTED']==[DISCOVERY_NAME]


@pytest.mark.parametrize('profile',['chronological_adaptive','state_first','goal_first','minimal'])
def test_profiles_preserve_current_request_and_scope(profile):
    run,ctx=banking_context(); run=run.model_copy(update={'original_request':'   حساب پس انداز را بررسی کن  '})
    history=[]
    for i in range(12):
        history.extend([Message(**run.scope.model_dump(),message_id=f'a{i}',role='assistant',content='پاسخ پیشین',created_at=run.created_at),
                        Message(**run.scope.model_dump(),message_id=f'u{i}',role='user',content='حساب پس انداز' if i==10 else 'موضوع دیگر',created_at=run.created_at)])
    cfg=HYBRID.model_copy(update={'context_profile':profile})
    messages=context_messages(history,run,cfg,[])
    assert messages[-1]['content']==run.original_request
    assert all(messages[i]['role']=='user' and messages[i+1]['role']=='assistant' for i in range(1,len(messages)-1,2))
    if profile=='minimal':assert len(messages)==4
    if profile=='goal_first':assert any(m['content']=='حساب پس انداز' for m in messages)
    foreign=history[-1].model_copy(update={'conversation_id':'another-chat'})
    with pytest.raises(ProviderError,match='CONTEXT_SCOPE_MISMATCH'):
        context_messages(history+[foreign],run,cfg,[])


def test_budget_fails_closed_without_truncating_request():
    run,ctx=banking_context()
    req=run.original_request
    cfg=HYBRID.model_copy(update={'num_ctx':1024,'max_output_tokens':1023})
    with pytest.raises(ProviderError,match='CONTEXT_BUDGET'):
        context_messages([],run,cfg,[])
    assert run.original_request==req


def test_memory_index_no_raw_notes_or_banking_amounts_and_scope():
    run,ctx,state,memory=fresh('پیگیری حساب حقوق')
    hint=memory_hint(memory,ctx,run)
    assert 'not live evidence' in hint and 'open_tasks' in hint
    assert run.original_request not in hint
    with pytest.raises(AccessDenied):memory_hint(memory,ctx.model_copy(update={'conversation_id':'other'}),run)
    with pytest.raises(ProviderError,match='CONTEXT_SCOPE_MISMATCH'):
        memory_hint(memory,ctx,run.model_copy(update={'run_id':'other-run'}))


def test_memory_task_tool_discovery_commits_only_on_success():
    run,ctx,state,memory=fresh('پیگیری حساب حقوق')
    def proposal(messages,tools):
        assert 'propose_task_change' in names(tools)
        return reply_call('propose_task_change',{'action':'CREATE','goal':'پیگیری حساب حقوق'})
    p=Scenario(reply_call(DISCOVERY_NAME,{'names':['propose_task_change']}),proposal,Reply('درخواست پیگیری ثبت شد.'))
    _,events=asyncio.run(scenario(p,run=run,ctx=ctx,memory=memory))
    assert memory.accepted and len(memory.accepted.task_records)==1
    assert started(events)[0]['memory_index_included']
    assert state.memory.version==0  # original durable state not mutated in place


def test_canonical_scalar_aggregate_reuse_stops_repeat_and_preserves_filter():
    sorted_sum={**SUM,'query':{'entity':'accounts','sort':[{'field':'balance_rial','direction':'DESC'}]}}
    def final(messages,tools):
        assert any('preview_omitted' in m.get('content','') for m in messages if m['role']=='tool')
        assert 'reused an unchanged observation' in messages[0]['content']
        return final_sum(messages,tools)
    p=Scenario(reply_call('compute_banking',SUM),reply_call('compute_banking',sorted_sum),final)
    answer,events=asyncio.run(scenario(p))
    assert '۱۱۷٬۰۰۰٬۰۰۰ تومان' in answer
    assert sum(k=='TOOL_STARTED' for k,_ in events)==1
    assert sum(k=='TOOL_REUSED' for k,_ in events)==1
    assert started(events)[-1]['reuse_count']==1
    assert started(events)[-1]['duplicate_previews_compacted']==1
    assert next(p for k,p in events if k=='TOOL_REUSED')['fingerprint_policy']=='CANONICAL'
    assert analysis_fingerprint(deepcopy(SUM))!=analysis_fingerprint({**deepcopy(SUM),'query':{'entity':'accounts','filter':{'field':'balance_rial','op':'GT','value':500000000}}})


@pytest.mark.parametrize('operation,grouped',[('SUM',False),('SUM',True),('CUMSUM',False),('ALLOCATE',False),('COUNT',False),('AVG',False),('RATIO',False)])
def test_analysis_fingerprint_order_only_when_provably_irrelevant(operation,grouped):
    a={'operation':operation,'query':{'entity':'accounts','sort':[]},'group_by':['status'] if grouped else []}
    b=deepcopy(a);b['query']['sort']=[{'field':'balance_rial','direction':'DESC'}]
    assert (analysis_fingerprint(a)==analysis_fingerprint(b))==(operation not in ('CUMSUM','ALLOCATE') and not grouped)


def test_query_effective_defaults_same_fingerprint_cursor_and_filter_retained():
    a={'entity':'transactions','sort':[]}
    b={'entity':'transactions','fields':list(CATALOG['transactions'].fields),'limit':20,
       'sort':[{'field':f,'direction':d} for f,d in CATALOG['transactions'].default_sort]}
    assert query_fingerprint(deepcopy(a),20)==query_fingerprint(deepcopy(b),20)
    assert query_fingerprint({**a,'limit':3},20)!=query_fingerprint(deepcopy(b),20)
    assert query_fingerprint({**a,'filter':{'field':'direction','op':'EQ','value':'DEBIT'}},20)!=query_fingerprint(deepcopy(b),20)
    assert query_fingerprint({**a,'cursor':'opaque'},20)!=query_fingerprint(deepcopy(b),20)


def test_query_equivalent_defaults_reuse_one_actual_read():
    q={'entity':'accounts','fields':list(CATALOG['accounts'].fields),'limit':20}
    def final(messages,tools):
        return Reply(bound({'ref':{'observation_id':last_result(messages)['observation_id'],'path':['items']},'display':'table','select':{'fields':['alias','balance_toman']}}))
    p=Scenario(reply_call('query_banking',{'entity':'accounts'}),reply_call('query_banking',q),final)
    _,events=asyncio.run(scenario(p))
    assert sum(k=='TOOL_STARTED' for k,_ in events)==1 and sum(k=='TOOL_REUSED' for k,_ in events)==1


def test_expired_cached_observation_is_read_fresh_even_after_reuse():
    async def go():
        run,ctx=banking_context()
        async def record(k,p):pass
        trace=ExecutionTrace(record)
        await trace.emit('GRAPH_STARTED',{'node_id':'request','node_type':'USER_INTERACTION','name':'user_request','status':'SUCCESS','parents':[]})
        ex=ReadExecutor(ctx,run,HYBRID,trace);cap=banking_registry(MockBankingReader(DAY))['list_accounts']
        item=ex.validate(cap,{})
        old,_=await ex.invoke(item,'request')
        reused,_=await ex.invoke(ex.validate(cap,{}),'request')
        assert reused.observation_id==old.observation_id
        ex.cache[item.fingerprint]=old.model_copy(update={'valid_until':datetime.now(timezone.utc)-timedelta(seconds=1)})
        new,_=await ex.invoke(ex.validate(cap,{}),'request')
        assert new.observation_id!=old.observation_id
    asyncio.run(go())


def test_compaction_preserves_native_roles_and_latest_preview():
    e={'observation_id':'obs','data':{'items':[{'value':1}]}}
    def tool():return {'role':'tool','tool_name':'x','content':json.dumps(e)}
    msgs=[{'role':'system','content':'system'},{'role':'user','content':'original'},
          {'role':'assistant','content':'','tool_calls':[native('x')]},tool(),
          {'role':'assistant','content':'','tool_calls':[native('x')]},tool()]
    assert compact_duplicate_previews(msgs)==1
    assert [m['role'] for m in msgs]==['system','user','assistant','tool','assistant','tool']
    assert json.loads(msgs[3]['content'])['observation_id']=='obs' and json.loads(msgs[5]['content'])==e


def test_mock_provider_hybrid_supports_dependent_flow():
    result,events=asyncio.run(scenario(MockProvider()))
    assert '۱۱۷٬۰۰۰٬۰۰۰ تومان' in result
    assert any(p.get('name')==DISCOVERY_NAME for k,p in events if k=='TOOL_STARTED')


def test_environment_accepts_hybrid_profiles():
    data=SETTINGS.model_dump();data.update(tool_catalog_mode='hybrid',context_profile='goal_first')
    assert type(SETTINGS).model_validate(data).context_profile=='goal_first'


def test_hybrid_filtered_query_keeps_requested_filter():
    q={'entity':'accounts','fields':['alias','balance_toman'],'filter':{'field':'balance_toman','op':'GT','value':50000000}}
    def final(messages,tools):
        result=last_result(messages)
        assert result['data']['count']==1
        assert result['data']['items']==[{'alias':'حساب پس انداز','balance_toman':80000000}]
        return Reply(bound({'ref':{'observation_id':result['observation_id'],'path':['items']},'display':'table','select':{'fields':['alias','balance_toman']}}))
    answer,events=asyncio.run(scenario(Scenario(reply_call('query_banking',q),final)))
    assert 'حساب پس انداز' in answer and 'حساب حقوق' not in answer
    trace=next(p['tool_call'] for k,p in events if k=='TOOL_COMPLETED')
    assert trace['resolved_arguments']['filter']==q['filter']


def test_hybrid_composes_independent_aggregates_and_discovered_arithmetic():
    other={'query':{'entity':'loans'},'operation':'SUM','field':'remaining_debt_rial'}
    def discovery(messages,tools):
        assert 'compute_values' not in names(tools)
        return reply_call(DISCOVERY_NAME,{'names':['compute_values']})
    def compose(messages,tools):
        assert 'compute_values' in names(tools)
        observed=[json.loads(m['content']) for m in messages if m['role']=='tool' and m['tool_name']=='compute_banking']
        return reply_call('compute_values',{'operation':'SUBTRACT','left':{'observation_id':observed[1]['observation_id'],'path':['items',0,'result_rial']},'right':{'observation_id':observed[0]['observation_id'],'path':['items',0,'result_rial']}})
    p=Scenario(Reply('',(native('compute_banking',SUM),native('compute_banking',other))),discovery,compose,final_sum)
    answer,events=asyncio.run(scenario(p))
    assert '۴۵۳٬۰۰۰٬۰۰۰ تومان' in answer
    graph=project(events); comp=next(n for n in graph['nodes'] if n['name']=='compute_values' and n['node_type']=='COMPUTATION')
    assert len(comp['data_parents'])==2


def test_hybrid_ordinal_recall_and_fresh_read():
    from test_m07_state_memory import presented
    previous,ctx,_,_=presented()
    run,ctx,state,memory=fresh('تراکنش‌های دومی را نشان بده',memory=previous,context=ctx)
    def recall(messages,tools):
        assert 'recall_conversation' in names(tools)
        assert 'recent_presentations' in messages[0]['content']
        return reply_call('recall_conversation',{'action':'RESOLVE','entity':'accounts','ordinal':2})
    def discover(messages,tools):
        assert last_result(messages)['data']['entities'][0]['alias']=='حساب اصلی'
        return reply_call(DISCOVERY_NAME,{'names':['list_transactions']})
    def read(messages,tools):
        obs=next(json.loads(m['content']) for m in messages if m.get('tool_name')=='recall_conversation')
        return reply_call('list_transactions',{'account_id':{'observation_id':obs['observation_id'],'path':['entities',0,'entity_id']}})
    def final(messages,tools):
        return Reply(bound({'ref':{'observation_id':last_result(messages)['observation_id'],'path':['items']},'display':'table','select':{'fields':['date','amount_toman']}}))
    _,events=asyncio.run(scenario(Scenario(recall,discover,read,final),run=run,ctx=ctx,memory=memory))
    assert memory.accepted.selection.ordinal==2
    assert next(p['tool_call']['resolved_arguments']['account_id'] for k,p in events if k=='TOOL_COMPLETED' and p['tool_call']['tool_name']=='list_transactions')==previous.presentations[0].rows[1].entity_id


def test_hybrid_failed_task_does_not_accept_memory():
    run,ctx,state,memory=fresh('پیگیری حساب حقوق')
    p=Scenario(reply_call(DISCOVERY_NAME,{'names':['propose_task_change']}),reply_call('propose_task_change',{'action':'CREATE','goal':'پیگیری حساب حقوق'}),Reply(''))
    with pytest.raises(ProviderError,match='EMPTY_RESPONSE'):
        asyncio.run(scenario(p,run=run,ctx=ctx,memory=memory))
    assert memory.accepted is None and state.memory.version==0


def test_hybrid_context_with_large_history_preserves_native_roles_and_budget():
    run,ctx=banking_context(); run=run.model_copy(update={'original_request':REQUEST})
    history=[]
    for i in range(40):
        history.extend([Message(**run.scope.model_dump(),message_id=f'a{i}',role='assistant',content='پاسخ پیشین '*50,created_at=run.created_at),Message(**run.scope.model_dump(),message_id=f'u{i}',role='user',content='درخواست پیشین '*50,created_at=run.created_at)])
    p=Scenario(reply_call('compute_banking',SUM),final_sum)
    answer,events=asyncio.run(scenario(p,run=run,ctx=ctx,history=history))
    assert all(m['context_bytes']<=HYBRID.num_ctx-HYBRID.max_output_tokens for m in started(events))
    assert all(m['history_selected']<80 for m in started(events))
    assert all(next(x for x in reversed(msgs) if x['role']=='user')['content']==REQUEST for msgs,_ in p.requests)
    assert [m['role'] for m in p.requests[-1][0][-3:]]==['user','assistant','tool']


def test_ollama_mock_transport_progressive_schema_and_metrics():
    import httpx
    from app.v3.infrastructure.llm.provider import OllamaProvider
    cfg=HYBRID.model_copy(update={'intelligence_provider':'ollama'})
    requests=[]
    def handle(req):
        if req.url.path=='/api/show':return httpx.Response(200,json={'capabilities':['tools']})
        body=json.loads(req.content);requests.append(body)
        tool_names=names(body['tools']);messages=body['messages']
        if len(requests)==1:
            assert 'list_cards' not in tool_names
            reply=reply_call(DISCOVERY_NAME,{'names':['list_cards']})
        elif len(requests)==2:
            assert 'list_cards' in tool_names
            assert [m['role'] for m in messages]==['system','user','assistant','tool']
            reply=reply_call('list_cards')
        else:
            reply=Reply(bound({'ref':{'observation_id':last_result(messages)['observation_id'],'path':['items']},'display':'table','select':{'fields':['alias']}}))
        return httpx.Response(200,json={'done':True,'done_reason':'stop','prompt_eval_count':123,'eval_count':45,'message':{'role':'assistant','content':reply.content,'tool_calls':list(reply.calls)}})
    result,events=asyncio.run(scenario(OllamaProvider(cfg,transport=httpx.MockTransport(handle)),config=cfg))
    assert result and len(requests)==3
    assert all(p['input_tokens']==123 and p['output_tokens']==45 for k,p in events if k=='INFERENCE_COMPLETED')


def test_discovery_handler_checks_actual_context_permissions():
    from app.v3.application.context.discovery import DiscoverySession, DiscoveryArguments
    run,ctx=banking_context()
    discovery=DiscoverySession(banking_registry(MockBankingReader(DAY)),ctx,run,'hybrid')
    low=ctx.model_copy(update={'permissions':ctx.permissions-PERMISSION})
    with pytest.raises(AccessDenied):discovery.capability().execute(low,DiscoveryArguments(names=['list_cards']))


def test_repeated_sum_regression_finalizes_with_authoritative_evidence():
    sorted_sum={**SUM,'query':{'entity':'accounts','sort':[{'field':'balance_rial','direction':'DESC'}]}}
    class Repeated(Scenario):
        async def finalize(self,messages,schema):
            assert 'Authorized capability directory' not in messages[0]['content']
            assert last_result(messages)['observation_id'] in schema['$defs']['ValueReference']['properties']['observation_id']['enum']
            return final_sum(messages,[])
    provider=Repeated(reply_call('list_accounts'),reply_call('compute_banking',SUM),reply_call('compute_banking',SUM),reply_call('compute_banking',sorted_sum))
    answer,events=asyncio.run(scenario(provider))
    assert '۱۱۷٬۰۰۰٬۰۰۰ تومان' in answer
    assert len(started(events))==5
    assert sum(p.get('name')=='compute_banking' for k,p in events if k=='TOOL_STARTED')==1
    assert sum(k=='TOOL_REUSED' for k,_ in events)==1
    assert started(events)[-1]['phase']=='RESPONSE_REPAIR'
    assert started(events)[-1]['native_tool_schema_count']==0
    assert any(k=='TOOL_REJECTED' and p['error_code']=='REPEATED_TOOL_CALL' for k,p in events)


def test_hybrid_legacy_preview_never_changes_authoritative_rows():
    from app.v3.application.context.semantic import model_data
    async def go():
        _,ctx=banking_context();original=await MockBankingReader(DAY).read(ctx,'transactions')
        preview=model_data(original,HYBRID.model_copy(update={'query_inline_rows':2}))
        assert len(preview['items'])==2 and preview['count']==12 and preview['page_rows_omitted']==10
        assert preview['coverage']==original['coverage'] and len(original['items'])==12
    asyncio.run(go())
