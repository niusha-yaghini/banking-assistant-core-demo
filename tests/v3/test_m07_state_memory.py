"""M07 scope, presentation provenance, tasks, checkpoints, persistence and runtime tests."""
import asyncio
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import uuid4
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from app.v3.application.contracts import (ConversationState, MemorySnapshot, RunStatus, Observation, TaskStatus,
                             ExecutionOwner, ConversationScope)
from app.v3.application.state.memory import (MemorySession, TaskChange, NoteChange, RecallArguments, MEMORY_SOURCE,
                                 DisplayedRows, historical_row)
from app.v3.application.state.persistence import validate_commit, validate_evidence
from app.v3.application.ports.storage import VersionConflict
from app.v3.domain.security.context import AccessDenied, Session
from app.v3.application.responses.binding import render_response, RenderedResponse
from app.v3.application.data_access.service import SemanticBankingService
from app.v3.domain.queries.contracts import QueryArguments
from app.v3.application.context.semantic import model_data
from app.v3.application.agent.executor import resolve
from app.v3.application.agent.registry import banking_registry
from app.v3.application.banking.fixtures import MockBankingReader, PERMISSION
from app.v3.infrastructure.llm.provider import Reply, ProviderError
from app.v3.composition.agent_runtime import AgentRuntime
from test_m04_tools_graph import banking_context, DAY, SETTINGS, native
from test_m04_response_binding import bound, ref
from test_m03_agent import AgentRepository, agent_repo
from test_m02_conversations import app_for, client, establish, create, ENV
from test_m02_postgres_integration import settings, principal, make_chat, run as run_real


def fresh(text='حساب‌ها را نشان بده', memory=None, context=None):
    run,ctx=banking_context()
    if context is not None: ctx=context
    run=run.model_copy(update={**ctx.scope.model_dump(),'run_id':uuid4().hex,'message_id':uuid4().hex,'original_request':text,'created_at':datetime.now(timezone.utc)})
    mem=memory or MemorySnapshot()
    state=ConversationState(**ctx.scope.model_dump(),active_run_ref=run.run_id,execution_owner=ExecutionOwner.AGENT,
                            memory=mem,open_task_refs=mem.open_refs)
    return run,ctx,state,MemorySession(ctx,run,state)


def obs(run,data,source=None):
    now=datetime.now(timezone.utc)
    return Observation(**run.scope.model_dump(),observation_id=uuid4().hex,run_id=run.run_id,
        producer_node_id=uuid4().hex,source=source or data['source'],tool_name='synthetic-read',data=data,
        created_at=now,valid_until=now+timedelta(seconds=30),tool_version=1)


def collection(observation,fields,**select):
    return {**ref(observation.observation_id,'items'),'display':'table','select':{'fields':fields,**select}}


def render(run,ctx,observation,*parts):
    return render_response(bound(*parts),{observation.observation_id:observation},ctx,run,banking_enabled=True)


def commit(session,rendered=None,observations=None):
    session.accept(rendered or RenderedResponse('پاسخ معتبر'), observations or {})
    assert session.accepted is not None
    return session.accepted


def presented(*,sort=True):
    async def scenario():
        run,ctx,state,session=fresh()
        data=await MockBankingReader(DAY).read(ctx,'accounts');observation=obs(run,data)
        part=collection(observation,['alias','balance_toman'],**({'sort_by':'balance_toman','descending':True} if sort else {}))
        result=render(run,ctx,observation,part)
        memory=commit(session,result,{observation.observation_id:observation})
        validate_commit(state,run,memory)
        validate_evidence(state,run,memory,[observation.model_dump(mode='json',exclude={'customer_id','conversation_id'})])
        return memory,ctx,result,observation
    return asyncio.run(scenario())


def test_presentation_order_is_renderer_order_not_raw_order():
    memory,ctx,result,observation=presented()
    p=memory.presentations[0]
    assert [r.row_index for r in p.rows]==[2,0,1]
    assert [r.alias for r in p.rows]==['حساب پس انداز','حساب اصلی','حساب حقوق']
    assert [r.entity_id for r in p.rows]==[observation.data['items'][i]['account_id'] for i in (2,0,1)]
    assert result.content.index('حساب پس انداز')<result.content.index('حساب اصلی')<result.content.index('حساب حقوق')
    assert p.version==memory.version==1
    assert len(memory.facts)==3 and 'balance_toman' not in memory.facts[0].model_dump()


@pytest.mark.parametrize('ordinal,alias',[(1,'حساب پس انداز'),(2,'حساب اصلی'),(3,'حساب حقوق')])
def test_ordinal_uses_displayed_position(ordinal,alias):
    memory,ctx,_,_=presented()
    _,_,_,session=fresh(memory=memory,context=ctx)
    result=session.recall(ctx,RecallArguments(action='RESOLVE',entity='accounts',ordinal=ordinal))
    assert result.status=='SUCCESS' and result.entities[0].alias==alias and result.resolved_ordinal==ordinal
    assert result.historical_only and 'balance_toman' not in result.model_dump_json()


@pytest.mark.parametrize('relative,anchor,expected',[('FIRST',None,'حساب پس انداز'),('LAST',None,'حساب حقوق'),
    ('NEXT',1,'حساب اصلی'),('PREVIOUS',3,'حساب اصلی')])
def test_relative_explicit_anchor(relative,anchor,expected):
    memory,ctx,_,_=presented();_,_,_,session=fresh(memory=memory,context=ctx)
    result=session.recall(ctx,RecallArguments(action='RESOLVE',entity='accounts',relative=relative,anchor=anchor))
    assert result.entities[0].alias==expected


def test_last_selection_survives_accepted_run_and_same_next():
    memory,ctx,_,_=presented();run,_,state,session=fresh(memory=memory,context=ctx)
    result=session.recall(ctx,RecallArguments(action='RESOLVE',entity='accounts',ordinal=2))
    updated=commit(session)
    recalled=obs(run,result.model_dump(mode='json',exclude_none=True))
    validate_commit(state,run,updated);validate_evidence(state,run,updated,[recalled.model_dump(mode='json')])
    _,_,_,following=fresh(memory=updated,context=ctx)
    assert following.recall(ctx,RecallArguments(action='RESOLVE',relative='SAME')).entities[0].alias=='حساب اصلی'
    assert following.recall(ctx,RecallArguments(action='RESOLVE',relative='NEXT')).entities[0].alias=='حساب حقوق'
    assert following.recall(ctx,RecallArguments(action='RESOLVE',entity='cards',relative='NEXT')).status=='UNRESOLVED'


@pytest.mark.parametrize('kwargs',[{'ordinal':4},{'relative':'NEXT','anchor':3},{'relative':'PREVIOUS','anchor':1},
    {'relative':'SAME'},{'relative':'NEXT'}])
def test_unresolvable_ordinals_fail_closed(kwargs):
    memory,ctx,_,_=presented();_,_,_,session=fresh(memory=memory,context=ctx)
    result=session.recall(ctx,RecallArguments(action='RESOLVE',entity='accounts',**kwargs))
    assert result.status=='UNRESOLVED' and not result.entities


def test_multiple_collections_require_disambiguation():
    async def scenario():
        run,ctx,_,session=fresh();o=obs(run,await MockBankingReader(DAY).read(ctx,'accounts'))
        result=render(run,ctx,o,collection(o,['alias'],limit=1),collection(o,['alias'],sort_by='balance_toman',descending=True,limit=1))
        mem=commit(session,result,{o.observation_id:o});_,_,_,next_session=fresh(memory=mem,context=ctx)
        result=next_session.recall(ctx,RecallArguments(action='RESOLVE',ordinal=1,entity='accounts'))
        assert result.status=='AMBIGUOUS' and len(result.presentations)==2
        result=next_session.recall(ctx,RecallArguments(action='RESOLVE',presentation_id=mem.presentations[1].presentation_id,ordinal=1))
        assert result.entities[0].alias=='حساب پس انداز'
    asyncio.run(scenario())


def test_query_projection_preserves_backend_row_ids_without_changing_public_query():
    async def scenario():
        run,ctx,state,session=fresh();service=SemanticBankingService(MockBankingReader(DAY))
        args=QueryArguments.model_validate({'entity':'accounts','fields':['alias','balance_toman'],'sort':[{'field':'balance_toman','direction':'DESC'}]})
        direct=await service.query(ctx,args); data=await service.query_for_agent(ctx,args)
        assert 'row_identity_refs' not in direct and 'row_identity_refs' not in model_data(data,SETTINGS)
        assert data['items']==direct['items'] and all('account_id' not in row for row in data['items'])
        o=obs(run,data); result=render(run,ctx,o,collection(o,['alias','balance_toman'],limit=2));memory=commit(session,result,{o.observation_id:o})
        assert [r.entity_id for r in memory.presentations[0].rows]==data['row_identity_refs'][:2]
        validate_evidence(state,run,memory,[o.model_dump(mode='json')])
        assert all(i not in result.content for i in data['row_identity_refs'])
    asyncio.run(scenario())


def test_scalar_facts_not_fake_presentation_and_unshown_rows_not_retained():
    async def scenario():
        run,ctx,_,session=fresh();o=obs(run,await MockBankingReader(DAY).read(ctx,'accounts'))
        result=render(run,ctx,o,ref(o.observation_id,'items',1,'alias'))
        memory=commit(session,result,{o.observation_id:o})
        assert not memory.presentations and [r.alias for r in memory.facts]==['حساب حقوق']
    asyncio.run(scenario())


def test_memory_scope_and_permission_guards():
    memory,ctx,_,_=presented();run,_,state,session=fresh(memory=memory,context=ctx)
    wrong=ctx.model_copy(update={'conversation_id':'another-chat'})
    with pytest.raises(AccessDenied):session.recall(wrong,RecallArguments(action='FACTS'))
    with pytest.raises(AccessDenied):session.recall(ctx.model_copy(update={'permissions':ctx.permissions-PERMISSION}),RecallArguments(action='FACTS'))
    with pytest.raises(ValidationError):ConversationState(**wrong.scope.model_dump(),memory=memory)
    with pytest.raises(VersionConflict):MemorySession(ctx,run,state.model_copy(update={'active_run_ref':'another-run'}))
    _,_,_,other=fresh(context=wrong)
    assert other.recall(wrong,RecallArguments(action='RESOLVE',ordinal=1)).status=='EMPTY'


def test_historical_metadata_is_not_financial_evidence_or_operand():
    memory,ctx,_,_=presented();run,_,_,session=fresh(memory=memory,context=ctx)
    data=session.recall(ctx,RecallArguments(action='RESOLVE',entity='accounts',ordinal=1)).model_dump(mode='json',exclude_none=True)
    observation=obs(run,data);observations={observation.observation_id:observation};parents=set()
    entity_id=resolve(ref(observation.observation_id,'entities',0,'entity_id')['ref'],observations,ctx,run.run_id,parents)
    assert entity_id==memory.presentations[0].rows[0].entity_id
    with pytest.raises(ProviderError,match='INVALID_REFERENCE'):resolve(ref(observation.observation_id,'resolved_ordinal')['ref'],observations,ctx,run.run_id,set())
    with pytest.raises(ProviderError):render_response(bound(ref(observation.observation_id,'resolved_ordinal')),observations,ctx,run,banking_enabled=True)


def task_turn(memory,ctx,text,args):
    run,ctx,state,session=fresh(text,memory,ctx)
    proposal=session.propose(ctx,TaskChange.model_validate(args));new=commit(session)
    checkpoint,diff=validate_commit(state,run,new)
    assert checkpoint==new.task_records[-1].checkpoint.checkpoint_id
    return new,ctx,proposal.task


def create_task(memory=None,ctx=None,subject='حساب حقوق'):
    return task_turn(memory,ctx,f'پیگیری {subject} در ماه جاری',{'action':'CREATE','goal':f'پیگیری {subject}',
        'delta':[{'field':'subject','op':'SET','value':subject},{'field':'period','op':'SET','value':'ماه جاری'}]})


def test_task_revision_set_clear_keep_and_checkpoint():
    memory,ctx,info=create_task();old=memory.task_records[0]
    revised,_,new_info=task_turn(memory,ctx,'فقط هفته جاری را بررسی کن',{'action':'REVISE','task_id':info.task_id,'expected_version':0,
        'delta':[{'field':'period','op':'SET','value':'هفته جاری'},{'field':'subject','op':'KEEP'}]})
    new=revised.task_records[0];assert new.operation.canonical_parameters=={'subject':'حساب حقوق','period':'هفته جاری'}
    assert new.task.version==new.operation.revision==1 and new.checkpoint.checkpoint_id!=old.checkpoint.checkpoint_id
    cleared,_,_=task_turn(revised,ctx,'محدودیت زمانی رو بردار',{'action':'REVISE','task_id':info.task_id,'expected_version':1,
        'delta':[{'field':'period','op':'CLEAR'}]})
    assert cleared.task_records[0].operation.canonical_parameters=={'subject':'حساب حقوق'}
    assert cleared.task_records[0].operation.revision==2 and cleared.open_refs==(info.task_id,)


def test_independent_tasks_suspend_resume_and_terminal():
    memory,ctx,a=create_task();memory,_,b=create_task(memory,ctx,'حساب پس انداز')
    assert len(memory.open_refs)==2
    memory,_,s=task_turn(memory,ctx,'پیگیری اول را متوقف کن',{'action':'SUSPEND','task_id':a.task_id,'expected_version':0})
    assert s.status==TaskStatus.SUSPENDED and s.operation_revision==0
    _,_,_,session=fresh('ادامه بده',memory,ctx)
    with pytest.raises(ProviderError,match='INVALID_REFERENCE'):session.propose(ctx,TaskChange(action='RESUME',task_id=a.task_id,expected_version=1,checkpoint_id=a.checkpoint_id))
    memory,_,r=task_turn(memory,ctx,'همان کار را ادامه بده',{'action':'RESUME','task_id':a.task_id,'expected_version':1,'checkpoint_id':s.checkpoint_id})
    assert r.status==TaskStatus.OPEN and r.version==2 and r.operation_revision==0
    memory,_,closed=task_turn(memory,ctx,'کار اول را تمام کن',{'action':'COMPLETE','task_id':a.task_id,'expected_version':2})
    assert closed.status==TaskStatus.COMPLETED and memory.open_refs==(b.task_id,)
    assert next(t for t in memory.task_records if t.task.task_id==b.task_id).task.version==0


def test_task_dependencies_and_cycles():
    memory,ctx,a=create_task()
    memory,_,b=task_turn(memory,ctx,'بعد از پیگیری اول گزارش تهیه کن',{'action':'CREATE','goal':'گزارش تهیه کن','dependencies':[a.task_id]})
    assert not b.ready
    _,_,_,session=fresh('گزارش را تمام کن',memory,ctx)
    with pytest.raises(ProviderError):session.propose(ctx,TaskChange(action='COMPLETE',task_id=b.task_id,expected_version=0))
    _,_,_,session=fresh('وابستگی را تغییر بده',memory,ctx)
    with pytest.raises(ProviderError):session.propose(ctx,TaskChange(action='REVISE',task_id=a.task_id,expected_version=0,dependencies=[b.task_id]))
    memory,_,_=task_turn(memory,ctx,'پیگیری اول تمام شد',{'action':'COMPLETE','task_id':a.task_id,'expected_version':0})
    memory,_,b=task_turn(memory,ctx,'گزارش را تمام کن',{'action':'COMPLETE','task_id':b.task_id,'expected_version':0})
    assert b.status==TaskStatus.COMPLETED and not memory.open_refs


@pytest.mark.parametrize('args',[{'action':'CREATE','goal':'متن ساختگی'},{'action':'CREATE','goal':'پیگیری','delta':[{'field':'amount','op':'SET','value':'مبلغ ساختگی'}]},
    {'action':'REVISE','task_id':'unknown','expected_version':0,'delta':[{'field':'subject','op':'CLEAR'}]},
    {'action':'CREATE','goal':'پیگیری','dependencies':['unknown']}])
def test_invalid_task_proposal_does_not_mutate_state(args):
    _,ctx,_,session=fresh('پیگیری حساب حقوق')
    with pytest.raises(ProviderError):session.propose(ctx,TaskChange.model_validate(args))
    assert session.proposal is None and session.accepted is None and not session.records


def test_stale_version_and_second_state_proposal_rejected():
    memory,ctx,t=create_task();_,_,_,session=fresh('هفته جاری',memory,ctx)
    with pytest.raises(ProviderError):session.propose(ctx,TaskChange(action='REVISE',task_id=t.task_id,expected_version=3,delta=[{'field':'period','op':'SET','value':'هفته جاری'}]))
    session.propose(ctx,TaskChange(action='REVISE',task_id=t.task_id,expected_version=0,delta=[{'field':'period','op':'SET','value':'هفته جاری'}]))
    with pytest.raises(ProviderError):session.propose_note(ctx,NoteChange(action='ADD',kind='USER_NOTE',text='هفته جاری'))
    assert session.base==memory and session.accepted is None


def test_note_explicit_provenance_and_remove():
    run,ctx,state,session=fresh('یادآوری کن که جدول را ترجیح می‌دهم')
    note=session.propose_note(ctx,NoteChange(action='ADD',kind='PREFERENCE',text='جدول را ترجیح می‌دهم'))
    memory=commit(session);validate_commit(state,run,memory)
    assert memory.notes[0].source_message_id==run.message_id and note.note_id==memory.notes[0].note_id
    run,_,state,next_session=fresh('یادداشت قبلی را حذف کن',memory,ctx)
    result=next_session.recall(ctx,RecallArguments(action='NOTES'));assert result.notes[0].text=='جدول را ترجیح می‌دهم'
    next_session.propose_note(ctx,NoteChange(action='REMOVE',note_id=note.note_id))
    updated=commit(next_session);validate_commit(state,run,updated);assert not updated.notes


def test_storage_rejects_stale_or_forged_memory_commit():
    async def scenario():
        run,ctx,state,session=fresh();o=obs(run,await MockBankingReader(DAY).read(ctx,'accounts'))
        memory=commit(session,render(run,ctx,o,collection(o,['alias'])),{o.observation_id:o})
        with pytest.raises(VersionConflict):validate_commit(state,run,memory.model_copy(update={'version':2}))
        with pytest.raises(VersionConflict):validate_evidence(state,run,memory,[])
        changed=memory.facts[0].model_copy(update={'entity_id':'acct-forged-main'})
        forged=memory.model_copy(update={'facts':(changed,*memory.facts[1:])})
        with pytest.raises(VersionConflict):validate_evidence(state,run,forged,[o.model_dump(mode='json')])
    asyncio.run(scenario())


class PresentationProvider:
    """Scripted provider fixture exercises native tools, never production intent routing."""
    def __init__(self, *, repair=False): self.repair=repair; self.calls=0
    async def infer(self,messages,tools):
        self.calls+=1
        last=messages[-1]
        if last['role']!='tool':return Reply('',(native('list_accounts'),))
        o=json.loads(last['content'])
        if self.repair:return Reply('پاسخ نامعتبر ۹۹۹۹۹۹ تومان')
        return Reply(bound({'ref':{'observation_id':o['observation_id'],'path':['items']},'display':'table','select':{'fields':['alias','balance_toman'],'sort_by':'balance_toman','descending':True}}))
    async def finalize(self,messages,schema):
        o=json.loads(messages[-1]['content'])
        return Reply(bound({'ref':{'observation_id':o['observation_id'],'path':['items']},'display':'table','select':{'fields':['alias','balance_toman'],'sort_by':'balance_toman','descending':True}}))


class RelativeProvider:
    async def infer(self,messages,tools):
        last=messages[-1]
        if last['role']!='tool':
            assert 'recall_conversation' in {t['function']['name'] for t in tools}
            return Reply('',(native('recall_conversation',{'action':'RESOLVE','entity':'accounts','ordinal':2}),))
        envelope=json.loads(last['content'])
        if last['tool_name']=='recall_conversation':
            assert envelope['data']['entities'][0]['alias']=='حساب اصلی'
            return Reply('',(native('list_transactions',{'account_id':{'observation_id':envelope['observation_id'],'path':['entities',0,'entity_id']}}),))
        assert last['tool_name']=='list_transactions'
        return Reply(bound({'ref':{'observation_id':envelope['observation_id'],'path':['items']},'display':'table','select':{'fields':['date','amount_toman']}}))


class TaskProvider:
    def __init__(self,fail=False):self.fail=fail
    async def infer(self,messages,tools):
        if messages[-1]['role']!='tool':return Reply('',(native('propose_task_change',{'action':'CREATE','goal':'پیگیری حساب حقوق'}),))
        return Reply('' if self.fail else 'درخواست پیگیری ثبت شد.')


async def run_turn(runtime,repo,ctx,content):
    state=await repo.state(ctx);admitted=await runtime.submit(ctx,uuid4().hex,content,state.version)
    await asyncio.wait_for(asyncio.gather(*list(runtime.tasks.values())),20)
    return await repo.get_run(ctx,admitted.run_id)


@pytest.mark.parametrize('repair',[False,True])
def test_runtime_persists_presentations_without_capture_and_resolves_fresh_bank_read(repair):
    async def scenario():
        repo=AgentRepository();_,ctx=banking_context();owner=Session(**ctx.model_dump(exclude={'conversation_id'}));_,ctx=await make_chat(repo,owner)
        _,other=await make_chat(repo,owner)
        runtime=AgentRuntime(SETTINGS.model_copy(update={'capture':False}),repo,PresentationProvider(repair=repair),bank=MockBankingReader(DAY));await runtime.start()
        try:
            first=await run_turn(runtime,repo,ctx,'چه حساب‌هایی دارم؟');assert first.status==RunStatus.COMPLETED,first.termination_reason
            mem=(await repo.state(ctx)).memory;assert len(mem.presentations)==1 and len(mem.facts)==3
            assert (await repo.state(other)).memory.version==0
            runtime.provider=RelativeProvider();second=await run_turn(runtime,repo,ctx,'تراکنش‌های دومی را نشان بده')
            assert second.status==RunStatus.COMPLETED,second.termination_reason
            state=await repo.state(ctx);assert state.memory.selection.ordinal==2
            events=await repo.events(ctx,run_id=second.run_id)
            assert any(e.type=='RUN_COMPLETED' and 'memory_diff' in e.payload for e in events)
            assert not any(e.type=='LLM_INPUT_CAPTURED' for e in events)
            reads=[e.payload['tool_call'] for e in events if e.type=='TOOL_COMPLETED']
            assert reads[-1]['tool_name']=='list_transactions' and reads[-1]['resolved_arguments']['account_id']==mem.presentations[0].rows[1].entity_id
        finally:await runtime.close()
    asyncio.run(scenario())


@pytest.mark.parametrize('fail',[False,True])
def test_runtime_atomic_task_commit_or_rollback(fail):
    async def scenario():
        repo=AgentRepository();_,ctx=banking_context();owner=Session(**ctx.model_dump(exclude={'conversation_id'}));_,ctx=await make_chat(repo,owner)
        runtime=AgentRuntime(SETTINGS,repo,TaskProvider(fail),bank=MockBankingReader(DAY));await runtime.start()
        try:
            run=await run_turn(runtime,repo,ctx,'پیگیری حساب حقوق را ثبت کن');state=await repo.state(ctx)
            assert run.status==(RunStatus.FAILED if fail else RunStatus.COMPLETED),run.termination_reason
            assert len(state.memory.task_records)==int(not fail)
            assert bool(run.checkpoint_ref)==(not fail)
            assert not state.active_run_ref
        finally:await runtime.close()
    asyncio.run(scenario())


def test_memory_api_is_scoped_and_no_inference(monkeypatch,agent_repo):
    with client(app_for(monkeypatch,env={**ENV,'NIUSHA_V3_AGENT_ENABLED':'true','NIUSHA_V3_INTELLIGENCE_PROVIDER':'mock'})) as c:
        assert c.get('/api/v3/health').json()['memory_available']
        establish(c);a=create(c);path='/api/v3/conversations/'+a['conversation_id']
        assert c.get(path+'/memory').json()['version']==0
        assert 'memory' not in c.get(path+'/state').json() and not agent_repo.runs
        c.cookies.clear();assert c.get(path+'/memory').status_code==401
        establish(c);assert c.get(path+'/memory').status_code==404


def test_real_postgres_memory_survives_restart_and_scope(settings):
    from app.v3.composition.postgres import PostgresRepository
    from app.v3.storage.migrate import migrate
    async def scenario():
        enabled=settings.model_copy(update={'agent_enabled':True,'mock_banking_enabled':True,'intelligence_provider':'mock','capture':False})
        await migrate(enabled);repo=PostgresRepository(enabled);_,owner=await principal(repo);owner=owner.model_copy(update={'permissions':owner.permissions|PERMISSION})
        _,ctx=await make_chat(repo,owner);_,other=await make_chat(repo,owner)
        runtime=AgentRuntime(enabled,repo,PresentationProvider());await runtime.start()
        try:
            run=await run_turn(runtime,repo,ctx,'چه حساب‌هایی دارم؟');assert run.status==RunStatus.COMPLETED,run.termination_reason
            runtime.provider=TaskProvider();task_run=await run_turn(runtime,repo,ctx,'پیگیری حساب حقوق را ثبت کن');assert task_run.status==RunStatus.COMPLETED
        finally:await runtime.close()
        reopened=PostgresRepository(enabled);state=await reopened.state(ctx)
        assert len(state.memory.presentations)==1 and len(state.memory.task_records)==1 and len(state.open_task_refs)==1
        assert state.memory.task_records[0].checkpoint.checkpoint_id==task_run.checkpoint_ref
        assert (await reopened.state(other)).memory.version==0
    run_real(scenario())
