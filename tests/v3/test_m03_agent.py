"""Deterministic M03 provider, loop, and HTTP/SSE tests; no real Ollama needed."""
import asyncio
import json
from contextlib import asynccontextmanager
from datetime import timedelta
from uuid import uuid4
import httpx
import pytest
from pydantic import ValidationError
from app.v3.infrastructure.settings import V3Settings
from app.v3.application.contracts import Run, RunStatus, ExecutionEvent, ExecutionOwner, Message, ConversationScope
from app.v3.domain.security.context import Session, AccessDenied
from app.v3.domain.security.synthetic_text import safe_text
from app.v3.infrastructure.llm.provider import Reply, MockProvider, OllamaProvider, ProviderError, token_counts
from app.v3.application.agent.loop import execute
from app.v3.application.context.initial import context_messages
from app.v3.application.agent.capabilities import initial_capabilities
from app.v3.application.ports.storage import NotFound, VersionConflict
from app.v3.composition import runtime as storage_runtime
from test_m02_conversations import FakeRepository, NOW, ENV, app_for, client, establish, create

SETTINGS = V3Settings()
CALL = {'function': {'name':'available_capabilities','arguments':{}}}


def make_run():
    owner=Session(session_id='session',customer_id='owner',environment='MOCK',authenticated=True,
                  permissions=frozenset({'conversation.read','conversation.write'}),expires_at=NOW()+timedelta(days=1))
    scope=ConversationScope(customer_id='owner',conversation_id='chat')
    return Run(**scope.model_dump(),run_id='run',message_id='message',original_request='سلام نیوشا',created_at=NOW()),owner.bind_conversation(scope)


class Scripted:
    def __init__(self,*replies):
        self.replies=list(replies);self.requests=[]
    async def infer(self,messages,tools):
        self.requests.append(json.loads(json.dumps(messages)))
        return self.replies.pop(0)


async def perform(provider,settings=SETTINGS,history=()):
    run,ctx=make_run();events=[]
    async def record(kind,payload):events.append((kind,payload))
    result=await execute(provider,settings,run,history,record,ctx)
    return result,events


def test_multistep_native_roles_and_metadata():
    provider=Scripted(Reply('',(CALL,),10,4),Reply('سلام، خوش آمدید.',(),20,6))
    result,events=asyncio.run(perform(provider))
    assert result=='سلام، خوش آمدید.'
    assert [m['role'] for m in provider.requests[1]]==['system','user','assistant','tool']
    assert provider.requests[1][-1]['tool_name']=='available_capabilities'
    assert [k for k,_ in events]==['GRAPH_STARTED','INFERENCE_STARTED','INFERENCE_COMPLETED','TOOL_STARTED','TOOL_COMPLETED','OBSERVATION_CREATED','INFERENCE_STARTED','INFERENCE_COMPLETED','RESPONSE_VALIDATED']
    assert events[-2][1]['output_tokens']==6
    assert 'سلام نیوشا' not in str(events)


@pytest.mark.parametrize('reply,code',[(Reply('',({'function':{'name':'transfer','arguments':{}}},)),'INVALID_TOOL_CALL'),
    (Reply('',({'function':{'name':'available_capabilities'}},)),'INVALID_TOOL_CALL'),
    (Reply('',({'function':{'name':'available_capabilities','arguments':{'customer_id':'other'}}},)),'INVALID_TOOL_CALL'),
    (Reply('',(CALL,CALL)),'REPEATED_TOOL_CALL'),(Reply(''),'EMPTY_RESPONSE'),
    (Reply('OTP: ۱۲۳۴'),'SENSITIVE_CONTENT_DETECTED')])
def test_reject_invalid_model_results(reply,code):
    with pytest.raises(ProviderError,match=code):asyncio.run(perform(Scripted(reply)))


def test_validate_whole_batch_before_dispatch():
    async def scenario():
        run,ctx=make_run();events=[]
        async def record(kind,payload):events.append(kind)
        with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
            await execute(Scripted(Reply('',(CALL,{'function':{'name':'invalid','arguments':{}}}))),SETTINGS,run,[],record,ctx)
        assert 'TOOL_COMPLETED' not in events
    asyncio.run(scenario())


def test_repeat_iteration_and_tool_budgets():
    for provider,settings,reason in [
        (Scripted(Reply('',(CALL,)),Reply('',(CALL,))),SETTINGS,'REPEATED_TOOL_CALL'),
        (Scripted(Reply('',(CALL,))),SETTINGS.model_copy(update={'max_iterations':1}),'ITERATION_BUDGET'),
        (Scripted(Reply('',(CALL,CALL))),SETTINGS.model_copy(update={'max_tool_calls':1}),'TOOL_BUDGET')]:
        with pytest.raises(ProviderError,match=reason):asyncio.run(perform(provider,settings))


def test_context_original_order_scope_budget():
    run,ctx=make_run();tools=[cap.native_schema() for cap in initial_capabilities().values()]
    def row(id,role,text,scope=run.scope):
        return Message(**scope.model_dump(),message_id=id,role=role,content=text,created_at=NOW())
    history=[row('message','user',run.original_request),row('b','assistant','پاسخ قبلی'),row('a','user','درخواست قبلی')]
    result=context_messages(history,run,SETTINGS,tools)
    assert [m['content'] for m in result[1:]]==['درخواست قبلی','پاسخ قبلی',run.original_request]
    with pytest.raises(ProviderError,match='CONTEXT_SCOPE_MISMATCH'):
        context_messages([row('foreign','user','نباید دیده شود',ConversationScope(customer_id='owner',conversation_id='other'))],run,SETTINGS,tools)
    with pytest.raises(ProviderError,match='CONTEXT_BUDGET'):
        context_messages([],run,SETTINGS.model_copy(update={'num_ctx':1024,'max_output_tokens':1023}),tools)
    with pytest.raises(AccessDenied):
        asyncio.run(execute(MockProvider(),SETTINGS,run,[],None,ctx.model_copy(update={'conversation_id':'other'})))


@pytest.mark.parametrize('text',['۱۲۳۴','1234 5678','password: sample','postgresql://u:p@localhost/db','a'*32,'۱۲\u200c۳۴',''])
def test_synthetic_guard(text):assert not safe_text(text)


@pytest.mark.parametrize('sent,received', [('prompt_eval_count','eval_count'), ('prompt_tokens','completion_tokens')])
def test_provider_usage_distinguishes_missing_from_zero(sent, received):
    assert token_counts({}, sent, received) == (None, None)
    assert token_counts({sent: 32}, sent, received) == (32, None)
    assert token_counts({sent: 32, received: 0}, sent, received) == (32, 0)
    for invalid in (-1, True, '1', None):
        with pytest.raises(ProviderError, match='INVALID_METRICS'):
            token_counts({received: invalid}, sent, received)


def test_ollama_transport_and_reuse():
    requests=[]
    def transport(request):
        requests.append((request.url.path,json.loads(request.content)))
        if request.url.path=='/api/show':return httpx.Response(200,json={'capabilities':['tools']})
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'role':'assistant','content':'سلام','thinking':'must not retain'},'eval_count':3,'prompt_eval_count':5})
    async def scenario():
        provider=OllamaProvider(SETTINGS,httpx.MockTransport(transport))
        for _ in range(2):
            reply=await provider.infer([{'role':'user','content':'سلام'}],[])
            assert reply==Reply('سلام',(),5,3)
            assert reply.finish_reason=='stop' and reply.reasoning_present is True
            assert 'must not retain' not in repr(reply)
    asyncio.run(scenario())
    assert [path for path,_ in requests]==['/api/show','/api/chat','/api/chat']
    assert requests[1][1]['stream'] is True and requests[1][1]['options']['num_predict']==SETTINGS.max_output_tokens
    assert requests[1][1]['think'] is False


@pytest.mark.parametrize('metadata,reply,reason',[
    ({'remote_host':'example.invalid','capabilities':['tools']},None,'REMOTE_MODEL_DENIED'),
    ({'capabilities':['completion']},None,'NATIVE_TOOLS_UNAVAILABLE'),
    ({'capabilities':['tools']},{'done':False},'INCOMPLETE_RESPONSE'),
    ({'capabilities':['tools']},{'done':True,'done_reason':'length'},'INCOMPLETE_RESPONSE'),
    ({'capabilities':['tools']},{'done':True,'message':{'role':'assistant','content':'','tool_calls':{}}},'INVALID_TOOL_CALL')])
def test_ollama_rejects_bad_metadata_and_output(metadata,reply,reason):
    def transport(request):return httpx.Response(200,json=metadata if request.url.path=='/api/show' else reply)
    with pytest.raises(ProviderError,match=reason):asyncio.run(OllamaProvider(SETTINGS.model_copy(update={'llm_streaming':False}),httpx.MockTransport(transport)).infer([],[]))


@pytest.mark.parametrize('url',['https://example.com','http://user:pass@127.0.0.1:11434','http://8.8.8.8','http://127.0.0.1:11434/api'])
def test_provider_origin_restricted(url):
    with pytest.raises(ValidationError):V3Settings(ollama_url=url)


class AgentRepository(FakeRepository):
    """Explicit in-memory fake for HTTP routing and scheduler tests, not DB proof."""
    def __init__(self):super().__init__();self.runs={};self.ids={};self.audit={};self.interaction_ids={}
    @asynccontextmanager
    async def agent_ownership(self):
        yield None
    async def recover_interrupted_runs(self):pass
    def key(self,ctx):
        ctx.require_access(ctx.scope,permissions=frozenset({'conversation.read'}))
        k=(ctx.customer_id,ctx.conversation_id)
        if k not in self.convs or self.convs[k].status!='ACTIVE':raise NotFound()
        return k
    async def get_run(self,ctx,run_id):
        value=self.runs.get((*self.key(ctx),run_id))
        if value is None:raise NotFound()
        return value
    async def events(self,ctx,*,after=0,limit=100,run_id=None):
        return [e for e in self.audit.get(self.key(ctx),[]) if e.sequence>after and (run_id is None or e.run_id==run_id)][:limit]
    async def update_state(self,ctx,version,state,event):
        k=self.key(ctx)
        if self.states[k].version!=version:raise VersionConflict()
        self.states[k]=state;self.audit.setdefault(k,[]).append(event)
        self.convs[k]=self.convs[k].model_copy(update={'state_version':state.version,'updated_at':self.tick(),'message_count':len(self.rows[k])})
        return state
    async def advance(self,ctx,run,kind,terminal=False,memory=None,memory_diff=None,assistant_response=None):
        state=await self.state(ctx)
        new=state.model_copy(update={'version':state.version+1,'last_event_sequence':state.last_event_sequence+1,'active_run_ref':None if terminal else run.run_id,'execution_owner':None if terminal else ExecutionOwner.AGENT,'pending_interaction_refs':assistant_response.interaction_refs if assistant_response else () if kind=='RUN_QUEUED' or terminal else state.pending_interaction_refs, **({'memory':memory,'open_task_refs':memory.open_refs} if memory is not None else {})})
        await self.update_state(ctx,state.version,new,ExecutionEvent(**ctx.scope.model_dump(),event_id=uuid4().hex,sequence=new.last_event_sequence,type=kind,run_id=run.run_id,timestamp=self.tick(),payload={**({'memory_diff':memory_diff} if memory_diff else {}),**({'response':assistant_response.model_dump(mode='json')} if assistant_response else {})}))
    async def accept_message(self,ctx,client_id,content,version):
        k=self.key(ctx);prior=self.ids.get((*k,client_id))
        if prior:
            run=await self.get_run(ctx,prior)
            if run.original_request!=content:raise VersionConflict()
            return run
        state=await self.state(ctx)
        if state.version!=version or state.active_run_ref:raise VersionConflict()
        run=Run(**ctx.scope.model_dump(),run_id=uuid4().hex,message_id=uuid4().hex,original_request=content,created_at=self.tick())
        self.runs[(*k,run.run_id)]=run;self.ids[(*k,client_id)]=run.run_id
        self.rows[k].append(Message(**ctx.scope.model_dump(),message_id=run.message_id,role='user',content=content,created_at=self.tick(),run_id=run.run_id))
        await self.advance(ctx,run,'RUN_QUEUED');return run
    async def transition_run(self,ctx,run_id,*,expected_run_version,expected_state_version,status,assistant_content=None,termination_reason=None,memory=None,assistant_response=None,failure_diagnostics=None):
        k=self.key(ctx);run=await self.get_run(ctx,run_id);state=await self.state(ctx)
        if state.version!=expected_state_version or run.version!=expected_run_version or state.active_run_ref!=run_id:raise VersionConflict()
        checkpoint=None; memory_diff=None
        if memory is not None:
            from app.v3.application.state.persistence import validate_commit,validate_evidence
            assert status==RunStatus.COMPLETED
            checkpoint,memory_diff=validate_commit(state,run,memory)
            validate_evidence(state,run,memory,[e.payload['observation'] for e in self.audit.get(k,[]) if e.run_id==run_id and e.type=='OBSERVATION_CREATED'])
        if assistant_response and assistant_response.interaction_refs:
            checkpoint=assistant_response.interaction_refs[0]
        run=run.model_copy(update={'status':status,'version':run.version+1,'termination_reason':termination_reason,'checkpoint_ref':checkpoint});self.runs[(*k,run_id)]=run
        if assistant_content:self.rows[k].append(Message(**ctx.scope.model_dump(),message_id=uuid4().hex,role='assistant',content=assistant_content,created_at=self.tick(),run_id=run_id,response_id=assistant_response.response_id if assistant_response else None,response=assistant_response))
        await self.advance(ctx,run,'RUN_'+status.value,status in (RunStatus.COMPLETED,RunStatus.FAILED,RunStatus.CANCELLED),memory=memory,memory_diff=memory_diff,assistant_response=assistant_response);return run

    async def accept_interaction(self,ctx,interaction_id,body):
        # Fake for API/runtime tests only. Real transaction exercised separately.
        from app.v3.application.interactions.service import fingerprint,resolve
        from app.v3.application.contracts import Response,TextBlock
        ctx.require_access(ctx.scope,permissions=frozenset({'conversation.write'}))
        k=self.key(ctx);digest=fingerprint(interaction_id,body);key=(*k,body.client_event_id)
        if key in self.interaction_ids:
            old_digest,run_id=self.interaction_ids[key]
            if old_digest!=digest:raise VersionConflict()
            return await self.get_run(ctx,run_id)
        state=await self.state(ctx)
        if state.version!=body.expected_version or state.active_run_ref or state.pending_interaction_refs!=(interaction_id,):raise VersionConflict()
        snapshot=next(m.response for m in self.rows[k] if m.response and m.response.interaction_refs==(interaction_id,))
        source=await self.get_run(ctx,snapshot.run_id)
        block=next(b for b in snapshot.blocks if b.type=='interaction')
        continuation=resolve(block,body,source.original_request,NOW())
        deterministic=continuation.owner==ExecutionOwner.BACKEND
        reason='INTERACTION_REVISED' if continuation.next_block else 'INTERACTION_CANCELLED' if body.action=='cancel' else 'INTERACTION_COLLECTED'
        run=Run(**ctx.scope.model_dump(),run_id=uuid4().hex,message_id=uuid4().hex,original_request=continuation.request,created_at=self.tick(),
            execution_owner=continuation.owner,interaction_ref=interaction_id,checkpoint_ref=continuation.next_block.interaction_id if continuation.next_block else None,status=RunStatus.COMPLETED if deterministic else RunStatus.QUEUED,
            version=int(deterministic),termination_reason=reason if deterministic else None)
        self.runs[(*k,run.run_id)]=run;self.interaction_ids[key]=(digest,run.run_id)
        self.rows[k].append(Message(**ctx.scope.model_dump(),message_id=run.message_id,role='user',content=continuation.display,created_at=self.tick(),run_id=run.run_id))
        state=state.model_copy(update={'pending_interaction_refs':(continuation.next_block.interaction_id,) if continuation.next_block else (),'active_run_ref':None if deterministic else run.run_id,
            'execution_owner':None if deterministic else ExecutionOwner.AGENT,'version':state.version+1,'last_event_sequence':state.last_event_sequence+1})
        payload={'interaction_id':interaction_id,'source_run_id':source.run_id,'revision':block.revision,'action':body.action,
            'owner':continuation.owner.value,'client_event_id':body.client_event_id,'event_fingerprint':digest}
        if deterministic:payload.update(node_id='request',node_type='USER_INTERACTION',name='structured_event',parents=[],status='SUCCESS')
        await self.update_state(ctx,state.version-1,state,ExecutionEvent(**ctx.scope.model_dump(),event_id=uuid4().hex,sequence=state.last_event_sequence,
            type='INTERACTION_ACCEPTED',run_id=run.run_id,timestamp=self.tick(),payload=payload))
        if deterministic:
            blocks=(TextBlock(content=continuation.acknowledgement),)
            if continuation.next_block: blocks=(*blocks,continuation.next_block)
            response=Response(**ctx.scope.model_dump(),response_id=uuid4().hex,run_id=run.run_id,origin='BACKEND',created_at=self.tick(),blocks=blocks,interaction_refs=(continuation.next_block.interaction_id,) if continuation.next_block else ())
            self.rows[k].append(Message(**ctx.scope.model_dump(),message_id=uuid4().hex,role='assistant',content=continuation.acknowledgement,created_at=self.tick(),run_id=run.run_id,response_id=response.response_id,response=response))
            state=state.model_copy(update={'version':state.version+1,'last_event_sequence':state.last_event_sequence+1})
            await self.update_state(ctx,state.version-1,state,ExecutionEvent(**ctx.scope.model_dump(),event_id=uuid4().hex,sequence=state.last_event_sequence,type='RESPONSE_VALIDATED',run_id=run.run_id,timestamp=self.tick(),payload={'node_id':'response','node_type':'RESPONSE','name':'response','parents':['request'],'status':'PENDING','inference_count':0}))
            await self.advance(ctx,run,'RUN_COMPLETED',True,assistant_response=response)
        return run


@pytest.fixture
def agent_repo(monkeypatch):
    repo=AgentRepository();monkeypatch.setattr(storage_runtime,'PostgresRepository',lambda settings:repo);return repo


def agent_app(monkeypatch):return app_for(monkeypatch,env={**ENV,'NIUSHA_V3_AGENT_ENABLED':'true','NIUSHA_V3_INTELLIGENCE_PROVIDER':'mock'})


def test_http_run_sse_history_and_idempotency(monkeypatch,agent_repo):
    with client(agent_app(monkeypatch)) as c:
        h=c.get('/api/v3/health').json();assert h['milestone']=='M15' and h['memory_available'] and h['agent_available'] and h['provider']=='mock'
        establish(c);a,b=create(c),create(c);path='/api/v3/conversations/'+a['conversation_id'];other='/api/v3/conversations/'+b['conversation_id']
        body={'content':'سلام نیوشا','client_message_id':'client-a','expected_version':0}
        r=c.post(path+'/messages',json=body);assert r.status_code==202,r.text
        run_id=r.json()['run_id'];run_path=path+'/runs/'+run_id
        stream=c.get(run_path+'/events');assert stream.status_code==200
        assert 'RUN_COMPLETED' in stream.text and 'TOOL_COMPLETED' in stream.text and 'event: end' in stream.text
        assert 'سلام نیوشا' not in stream.text
        assert c.get(run_path).json()['status']=='COMPLETED'
        msgs=c.get(path+'/messages').json()['items'];assert [m['role'] for m in msgs]==['user','assistant']
        assert c.get(other+'/messages').json()['items']==[]
        assert c.get(other+'/runs/'+run_id).status_code==404
        assert c.get(other+'/runs/'+run_id+'/events').status_code==404
        duplicate=c.post(path+'/messages',json=body);assert duplicate.status_code==202 and duplicate.json()['run_id']==run_id
        assert len(c.get(path+'/messages').json()['items'])==2
        assert c.post(path+'/messages',json={**body,'content':'متن دیگر'}).status_code==409
        last=max(int(line[4:]) for line in stream.text.splitlines() if line.startswith('id: '))
        resumed=c.get(run_path+'/events',headers={'Last-Event-ID':str(last)});assert 'event: progress' not in resumed.text and 'event: end' in resumed.text
        c.cookies.clear();assert c.get(run_path).status_code==401;establish(c);assert c.get(run_path).status_code==404


def test_http_sensitive_text_rejected_before_write(monkeypatch,agent_repo):
    with client(agent_app(monkeypatch)) as c:
        establish(c);a=create(c);path='/api/v3/conversations/'+a['conversation_id']
        r=c.post(path+'/messages',json={'content':'password: synthetic-secret','client_message_id':'s','expected_version':0})
        assert r.status_code==422 and 'synthetic-secret' not in r.text and not agent_repo.runs
        assert c.post(path+'/messages',json={'content':'سلام','client_message_id':'s','expected_version':0,'customer_id':'other'}).status_code==422
        assert c.get(path+'/messages').json()['items']==[]


def test_runtime_timeout_releases_conversation_and_preserves_input():
    from app.v3.composition.agent_runtime import AgentRuntime
    class Slow:
        async def infer(self,messages,tools):await asyncio.sleep(10)
    async def scenario():
        repo=AgentRepository();_,ctx=make_run()
        session=Session(session_id=ctx.session_id,customer_id=ctx.customer_id,authenticated=True,environment='MOCK',permissions=ctx.permissions,expires_at=ctx.expires_at)
        chat=await repo.create(session);ctx=session.bind_conversation(chat.scope)
        runtime=AgentRuntime(SETTINGS.model_copy(update={'inference_timeout_seconds':1}),repo,Slow())
        await runtime.start()
        try:
            run=await runtime.submit(ctx,'one','سلام',0)
            await asyncio.wait_for(asyncio.gather(*list(runtime.tasks.values())),3)
            failed=await repo.get_run(ctx,run.run_id)
            assert failed.status==RunStatus.FAILED and failed.termination_reason=='INFERENCE_OR_RUN_TIMEOUT'
            assert (await repo.state(ctx)).active_run_ref is None
            assert [m.role for m in await repo.messages(ctx,100)]==['user']
            assert 'INFERENCE_FAILED' in [e.type for e in await repo.events(ctx)]
        finally:await runtime.close()
    asyncio.run(scenario())


def test_runtime_queued_job_and_conversation_conflict():
    from app.v3.composition.agent_runtime import AgentRuntime
    class HeldProvider:
        def __init__(self):self.entered=asyncio.Event();self.release=asyncio.Event();self.calls=0
        async def infer(self,messages,tools):
            self.calls+=1;self.entered.set();await self.release.wait();return Reply('پاسخ آزمایشی')
    async def scenario():
        repo=AgentRepository();_,ctx=make_run();session=Session(session_id=ctx.session_id,customer_id=ctx.customer_id,authenticated=True,environment='MOCK',permissions=ctx.permissions,expires_at=ctx.expires_at)
        a,b=await repo.create(session),await repo.create(session);ca,cb=session.bind_conversation(a.scope),session.bind_conversation(b.scope)
        provider=HeldProvider();runtime=AgentRuntime(SETTINGS,repo,provider);await runtime.start()
        try:
            ra=await runtime.submit(ca,'a','سلام',0);await asyncio.wait_for(provider.entered.wait(),2)
            assert (await runtime.submit(ca,'a','سلام',0)).run_id==ra.run_id
            with pytest.raises(VersionConflict):await runtime.submit(ca,'b','سلام دوم',1)
            rb=await runtime.submit(cb,'b','سلام',0)
            await asyncio.sleep(.01)
            assert provider.calls==1 and (await repo.get_run(cb,rb.run_id)).status==RunStatus.QUEUED
            provider.release.set();await asyncio.wait_for(asyncio.gather(*list(runtime.tasks.values())),3)
            assert provider.calls==2 and (await repo.get_run(cb,rb.run_id)).status==RunStatus.COMPLETED
        finally:await runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize('streaming', [True, False])
def test_ollama_performance_flags(streaming):
    settings = V3Settings.from_environment({'NIUSHA_V3_LLM_STREAMING':str(streaming).lower(),
                                            'NIUSHA_V3_LLM_THINKING':'false'})
    assert settings.llm_streaming is streaming and settings.llm_thinking is False
    from app.v3.infrastructure.llm.provider import chat_body
    assert chat_body(settings, [], [])['stream'] is streaming
    assert chat_body(settings, [], [])['think'] is False


def _stream_provider(chunks, settings=SETTINGS):
    def transport(request):
        if request.url.path == '/api/show':
            return httpx.Response(200, json={'capabilities':['tools']})
        return httpx.Response(200, content='\n'.join(json.dumps(c) for c in chunks),
                              headers={'content-type':'application/x-ndjson'})
    return OllamaProvider(settings, httpx.MockTransport(transport))


def test_ollama_stream_aggregates_text_calls_and_metrics():
    second = {'function':{'name':'other','arguments':{'x':1}}}
    chunks = [
        {'message':{'role':'assistant','content':'سلام ','thinking':'private'},'done':False},
        {'message':{'role':'assistant','content':'دنیا','tool_calls':[CALL]},'done':False},
        {'message':{'role':'assistant','content':'','tool_calls':[second]},'done':False},
        {'message':{'role':'assistant','content':''},'done':True,'done_reason':'stop',
         'prompt_eval_count':10,'eval_count':5,'total_duration':12000000}]
    reply = asyncio.run(_stream_provider(chunks).infer([], []))
    assert reply == Reply('سلام دنیا',(CALL,second),10,5)
    assert reply.reasoning_present and 'private' not in repr(reply)
    assert reply.provider_metrics['provider_total_ms'] == 12
    assert reply.provider_metrics['provider_ttft_ms'] >= 0
    from app.v3.application.observability.llm_capture import output_capture
    assert output_capture(reply)['provider_metrics']['provider_ttft_ms'] >= 0


@pytest.mark.parametrize('chunks,reason', [
    ([{'message':{'role':'assistant','content':'partial'},'done':False}], 'INCOMPLETE_RESPONSE'),
    ([{'done':True,'done_reason':'length'}], 'INCOMPLETE_RESPONSE'),
    ([{'remote_host':'example.invalid','done':False}], 'REMOTE_MODEL_DENIED'),
    ([{'message':{'role':'assistant','tool_calls':{}},'done':True}], 'INVALID_TOOL_CALL'),
    ([{'error':'private error'}], 'PROVIDER_UNAVAILABLE_OR_INVALID'),
])
def test_ollama_stream_rejects_bad_chunks(chunks, reason):
    with pytest.raises(ProviderError, match=reason):
        asyncio.run(_stream_provider(chunks).infer([], []))


def test_ollama_stream_structured_finalization():
    chunks = [{'message':{'role':'assistant','content':'{"ok":'},'done':False},
              {'message':{'role':'assistant','content':'true}'},'done':True,'done_reason':'stop'}]
    reply = asyncio.run(_stream_provider(chunks).finalize([], {'type':'object'}))
    assert json.loads(reply.content) == {'ok':True}
