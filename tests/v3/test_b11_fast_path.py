import pytest
from app.v3.application.interactions.fast_path import resolve
from app.v3.application.workflows.fast_path import choice_token, match
from app.v3.infrastructure.settings import V3Settings

OPTIONS=[{'label':'حساب روزمره','changes':{'source_account_id':'a'}}, {'label':'حساب اندوخته','changes':{'source_account_id':'b'},'aliases':['اندوخته']}, {'label':'حساب سوم','changes':{'source_account_id':'c'}}]
ROW={'operation_id':'op','revision':1}
STEP={'slot':'source_account_id','options':OPTIONS}

@pytest.mark.parametrize('text,index',[('اولی',0),('دومی',1),('گزینه دوم',1),('۲',1),('٢',1),('وسطی',1),('آخری',2),('یکی مونده به آخر',1),('حساب اندوخته',1),('اندوخته',1)])
def test_selection(text,index):
    result=resolve(text,OPTIONS)
    assert result.status=='RESOLVED' and result.indices==(index,)

@pytest.mark.parametrize('text',['اولی رو نمیخوام','دومی ولی موجودیشو بگو','اونی که پول بیشتری داره','۲ میلیون','اولی و دومی','همه'])
def test_fallback(text):
    assert resolve(text,OPTIONS).status=='NO_MATCH'

def test_ambiguous_invalid_and_multiple():
    assert resolve('وسطی',OPTIONS[:2]).status=='AMBIGUOUS'
    assert resolve('پنجمی',OPTIONS).status=='INVALID_SELECTION'
    assert resolve('دومی',[OPTIONS[0],{**OPTIONS[1],'disabled':True}]).status=='INVALID_SELECTION'
    assert resolve('حساب روزمره',[OPTIONS[0],OPTIONS[0]]).status=='AMBIGUOUS'
    assert resolve('اولی و دومی',OPTIONS,multiple=True).indices==(0,1)
    assert resolve('همه',OPTIONS,multiple=True).indices==(0,1,2)

def test_token_and_changes():
    token=choice_token(ROW,STEP)
    status,choice=match(ROW,STEP,token,'دومی')
    assert status=='RESOLVED' and choice.changes==OPTIONS[1]['changes']
    assert match(ROW,{**STEP,'options':list(reversed(OPTIONS))},token,'دومی')==('STALE',None)
    assert match({**ROW,'revision':2},STEP,token,'دومی')==('STALE',None)
    assert match(ROW,STEP,token,'دومی ولی موجودیشو بگو')==('NO_MATCH',None)
    assert choice_token(ROW,{**STEP,'input_kind':'amount'}) is None
    assert choice_token(ROW,{**STEP,'slot':'ranked_selection'}) is None

def test_flag_opt_in():
    assert not V3Settings().interaction_fast_path_enabled
    assert V3Settings.from_environment({'NIUSHA_V3_INTERACTION_FAST_PATH_ENABLED':'true'}).interaction_fast_path_enabled

@pytest.mark.parametrize('status,expected_calls',[('RESOLVED',0),('AMBIGUOUS',0),('NO_MATCH',1)])
def test_runtime_bypasses_inference_and_narration(status,expected_calls):
    import asyncio
    from test_m03_agent import AgentRepository, make_run, SETTINGS
    from app.v3.domain.security.context import Session
    from app.v3.composition.agent_runtime import AgentRuntime
    from app.v3.infrastructure.llm.provider import Reply
    from app.v3.application.contracts import RunStatus
    from app.v3.application.agent.graph import project_graph
    class Repo(AgentRepository):
        async def accept_message(self,ctx,client_id,content,version,*,selection_token=None):
            run=await super().accept_message(ctx,client_id,content,version)
            run=run.model_copy(update={'selection_token':selection_token})
            self.runs[(*self.key(ctx),run.run_id)]=run
            return run
        async def transition_run(self,*args,financial_plan=None,**kwargs):
            if financial_plan is not None: self.prepared=financial_plan
            return await super().transition_run(*args,**kwargs)
    class Provider:
        calls=0
        async def infer(self,*args):
            self.calls+=1
            return Reply('پاسخ آزمایشی')
        async def narrate(self,*args):
            raise AssertionError('Unexpected narration')
    class Financial:
        async def resolve_text_choice(self,context,run):
            return (status,match(ROW,STEP,choice_token(ROW,STEP),'دومی')[1] if status=='RESOLVED' else None)
    async def scenario():
        repo=Repo(); _,ctx=make_run()
        session=Session(session_id=ctx.session_id,customer_id=ctx.customer_id,authenticated=True,environment='MOCK',permissions=ctx.permissions,expires_at=ctx.expires_at)
        chat=await repo.create(session);ctx=session.bind_conversation(chat.scope)
        provider=Provider();runtime=AgentRuntime(SETTINGS.model_copy(update={'interaction_fast_path_enabled':True}),repo,provider)
        runtime.financial=Financial()
        await runtime.start()
        try:
            run=await runtime.submit(ctx,'one','دومی',0,selection_token=choice_token(ROW,STEP))
            await asyncio.gather(*list(runtime.tasks.values()))
            assert (await repo.get_run(ctx,run.run_id)).status==RunStatus.COMPLETED
            assert provider.calls==expected_calls
            events=await repo.events(ctx,run_id=run.run_id)
            graph=project_graph(events)
            assert any(n['name']=='deterministic_selection' for n in graph['nodes'])==(status!='NO_MATCH')
            if status=='RESOLVED': assert repo.prepared.changes==OPTIONS[1]['changes']
        finally: await runtime.close()
    asyncio.run(scenario())
