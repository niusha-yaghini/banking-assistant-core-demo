"""Account-scoped analytics with zero-inference typed continuation and versioned seed."""
import asyncio
from collections import Counter
from datetime import datetime, timezone
from uuid import uuid4
import pytest
from pydantic import ValidationError
from app.v3.application.banking.fixtures import make_snapshot
from app.v3.domain.queries.fixture_view import semantic_view
from app.v3.application.interactions.service import EventBody, resolve, proposal, InvalidInteraction
from app.v3.application.workflows.analytical import (ALL_ACCOUNTS, SpendingArguments, spending_from_rows, account_choice)
from app.v3.application.contracts import InteractionBlock, ExecutionOwner, RunStatus
from app.v3.application.ports.storage import VersionConflict
from app.v3.domain.security.context import AccessDenied
from test_m11_financial_workflows import fixture, DAY
from test_m16_financial_routing import run, CONFIG
from test_m16_workflow_first import call
from test_m08_hybrid_context import Scenario, names
from test_m02_postgres_integration import settings, principal, make_chat, run as run_real

@pytest.mark.parametrize('args,question',[
    ({'last_n':3},'خرج و مخارجم توی سه ماه اخیر چه تفاوتی کرده؟'),
    ({'direction':'CREDIT','months':[{'month':8},{'month':9}]},'واریزی آبان و آذر رو مقایسه کن'),
    ({'direction':'CREDIT','period':{'kind':'LAST_N','amount':7,'unit':'DAY'}},'در یک هفته اخیر چقدر پول به حسابام اومده؟'),
    ({'direction':'CREDIT'},'مبالغ ورودی چقدره؟'),
    ({'period':{'from':'2026-11-01','to':'2026-11-30'}},'مخارج این بازه چقدر بوده؟'),
])
def test_first_ask_scope_and_continue_without_provider(args,question):
    provider=Scenario(call('compare_spending',args))
    rendered,events=asyncio.run(run(provider,question=question))
    assert len(provider.requests)==1 and 'compare_spending' in names(provider.requests[0][1])
    assert rendered.financial_plan is None and rendered.interaction_refs
    block=rendered.blocks[0]; assert isinstance(block,InteractionBlock)
    assert [o.label for o in block.options]==['حساب اصلی','حساب حقوق','حساب پس انداز',ALL_ACCOUNTS]
    saved=InteractionBlock.model_validate_json(block.model_dump_json())
    assert SpendingArguments.model_validate(saved.analysis_request)==SpendingArguments.model_validate(args)
    _,ctx,data=fixture();day,rows=semantic_view(data,ctx.customer_id)
    for option in (saved.options[1],saved.options[-1]):
        body=EventBody(client_event_id='choice',expected_version=1,revision=0,selected=(option.option_id,))
        continuation=resolve(saved,body,question,datetime.now(timezone.utc))
        assert continuation.owner==ExecutionOwner.BACKEND
        result=account_choice(saved,body,data,{},ctx,3)
        expected=spending_from_rows(day,rows,SpendingArguments.model_validate({**args,**({'all_accounts':True} if option.label==ALL_ACCOUNTS else {'account_alias':option.label})}),3)
        table=next(b for b in result.blocks if b.type=='table')
        from app.v3.application.workflows.analytical import money
        assert [r[1] for r in table.rows]==[money(m.amount_rial) if m.amount_rial is not None else 'داده کافی نیست' for m in expected.months]
        assert not result.interaction_refs and len(provider.requests)==1
        assert ('همه حساب‌ها' if option.label==ALL_ACCOUNTS else option.label) in result.content
    assert events[-1][1]['stop_reason']=='PENDING_INTERACTION'

@pytest.mark.parametrize('scope',[{'account_alias':'حساب حقوقم'},{'all_accounts':True}])
def test_explicit_scope_skips_question(scope):
    p=Scenario(call('compare_spending',{'last_n':3,**scope}))
    result,_=asyncio.run(run(p,question='مخارج حساب حقوقم در سه ماه اخیر' if 'account_alias' in scope else 'مخارج همه حسابام در سه ماه اخیر'))
    assert len(p.requests)==1 and not result.interaction_refs
    assert any(b.type=='chart' for b in result.blocks)


def test_exact_account_filter_and_seed_version():
    _,ctx,_=fixture(); data=make_snapshot(ctx,DAY,version=3)
    day,rows=semantic_view(data,ctx.customer_id,metadata={'financial_enabled':True})
    assert len(rows['installments'])==12
    assert Counter(i['status'] for i in rows['installments'])=={'PAID':4,'OVERDUE':2,'UNPAID':6}
    for loan in rows['loans']:
        installments=[i for i in rows['installments'] if i['loan_id']==loan['loan_id']]
        assert len(installments)==6 and sum(i['amount_rial'] for i in installments if i['status']!='PAID')==loan['remaining_debt_rial']
    assert len(rows['recipients'])==10
    assert any(m['execution_enabled'] for m in rows['transfer_methods'] if m['alias']=='انتقال بین بانکی')
    assert len(make_snapshot(ctx,DAY,version=2)['installments']['items'])==22
    assert len(make_snapshot(ctx,DAY,version=1)['installments']['items'])==5
    for direction in ('DEBIT','CREDIT'):
        full=spending_from_rows(day,rows,SpendingArguments(direction=direction,all_accounts=True),3)
        individual=[spending_from_rows(day,rows,SpendingArguments(direction=direction,account_alias=a['alias']),3) for a in rows['accounts']]
        assert full.months[0].amount_rial==sum(a.months[0].amount_rial or 0 for a in individual)
        for a,result in zip(rows['accounts'],individual):
            assert result.months[0].amount_rial==sum(t['amount_rial'] for t in rows['transactions'] if t['account_id']==a['account_id'] and t['direction']==direction)


def test_selection_and_model_cannot_forge_backend_plan():
    r,ctx,data=fixture();p=Scenario(call('compare_spending',{'last_n':3}))
    result,_=asyncio.run(run(p,question='مخارج سه ماه اخیر'))
    block=result.blocks[0];now=datetime.now(timezone.utc)
    with pytest.raises(InvalidInteraction):resolve(block,EventBody(client_event_id='bad',expected_version=1,revision=0,selected=('forged',)),'درخواست',now)
    with pytest.raises(VersionConflict):resolve(block,EventBody(client_event_id='bad',expected_version=1,revision=1,selected=(block.options[0].option_id,)),'درخواست',now)
    with pytest.raises(AccessDenied):account_choice(block,EventBody(client_event_id='bad',expected_version=1,revision=0,selected=(block.options[0].option_id,)),data,{},ctx.model_copy(update={'permissions':ctx.permissions-{'mock_banking.read'}}),3)
    from app.v3.application.interactions.service import InteractionProposal
    with pytest.raises(ValidationError):InteractionProposal.model_validate({'kind':'interaction','spec':{'kind':'action_buttons','prompt':'انتخاب حساب','options':['همه'],'continuation':'collect','analysis_request':{'last_n':3}}})


@pytest.mark.parametrize('transactions', [False, True])
def test_real_analytical_choice_persists_and_completes(settings, transactions):
    from app.v3.composition.postgres import PostgresRepository
    from app.v3.storage.migrate import migrate
    from app.v3.composition.agent_runtime import AgentRuntime
    async def scenario():
        cfg=settings.model_copy(update={'agent_enabled':True,'mock_banking_enabled':True,'workflow_first_enabled':True,'intelligence_provider':'mock','tool_catalog_mode':'hybrid'})
        await migrate(cfg);repo=PostgresRepository(cfg);_,owner=await principal(repo)
        owner=owner.model_copy(update={'permissions':owner.permissions|{'mock_banking.read'}})
        _,ctx=await make_chat(repo,owner);_,other=await make_chat(repo,owner)
        provider=Scenario(call('query_and_present', {'entity':'transactions', 'limit':3,
            'fields':['date','amount_rial']}) if transactions else call('compare_spending',{'last_n':3,'direction':'CREDIT'}))
        rt=AgentRuntime(cfg,repo,provider);await rt.start()
        try:
            admitted=await rt.submit(ctx,uuid4().hex,'واریزی سه ماه اخیر چقدر بوده؟',(await repo.state(ctx)).version)
            await rt.tasks[admitted.run_id]
            assert (await repo.get_run(ctx,admitted.run_id)).termination_reason=='PENDING_INTERACTION'
            b=next(b for m in await repo.messages(ctx,10) if m.response and m.run_id==admitted.run_id for b in m.response.blocks if b.type=='interaction')
        finally:await rt.close()
        reopened=PostgresRepository(cfg);state=await reopened.state(ctx)
        body=EventBody(client_event_id='scope-choice',expected_version=state.version,revision=0,selected=(b.options[-1].option_id,))
        with pytest.raises(VersionConflict):await reopened.accept_interaction(other,b.interaction_id,body)
        with pytest.raises(InvalidInteraction):await reopened.accept_interaction(ctx,b.interaction_id,body.model_copy(update={'selected':('forged',)}))
        result=await reopened.accept_interaction(ctx,b.interaction_id,body)
        assert result.status==RunStatus.COMPLETED and result.termination_reason=='WORKFLOW_FINAL_RESPONSE'
        assert result.execution_owner==ExecutionOwner.BACKEND
        assert (await reopened.accept_interaction(ctx,b.interaction_id,body)).run_id==result.run_id
        assert len(provider.requests)==1 and not (await reopened.state(ctx)).pending_interaction_refs
        msg=next(m for m in await reopened.messages(ctx,10) if m.response and m.run_id==result.run_id)
        assert any(b.type=='table' for b in msg.response.blocks) and 'همه حساب‌ها' in msg.content
        if transactions:
            saved = (await PostgresRepository(cfg).state(ctx)).memory
            assert saved.version == state.memory.version + 1
            assert len(saved.presentations) == 1
            table = saved.presentations[0]
            assert table.entity == 'transactions' and table.source_run_id == result.run_id
            assert [row.row_index for row in table.rows] == [0, 1, 2]
            assert all(row.entity_id for row in table.rows)
            assert not (await reopened.state(other)).memory.presentations
    run_real(scenario())


@pytest.mark.parametrize('guessed',[{'all_accounts':True},{'account_alias':'حساب حقوق'}])
def test_guessed_scope_requires_selection(guessed):
    p=Scenario(call('compare_spending',{'last_n':3,**guessed}))
    result,_=asyncio.run(run(p,question='خرج و مخارجم در سه ماه اخیر چقدر بوده؟'))
    assert result.interaction_refs and len(p.requests)==1


def test_browser_analytical_choice_sends_one_opaque_selection():
    import shutil
    from pathlib import Path
    from app.v3.application.contracts import Response
    pw=pytest.importorskip('playwright.sync_api');chromium=shutil.which('chromium')
    if not chromium:pytest.skip('Optional system Chromium not installed')
    r,_,_=fixture();p=Scenario(call('compare_spending',{'last_n':3}))
    result,_=asyncio.run(run(p,question='مخارج سه ماه اخیر'))
    block=result.blocks[0]
    payload=Response(**r.scope.model_dump(),response_id='r',run_id=r.run_id,origin='BACKEND',created_at=datetime.now(timezone.utc),blocks=(block,),interaction_refs=(block.interaction_id,)).model_dump(mode='json')
    source=(Path(__file__).resolve().parents[2]/'static/v3/playground.js').read_text('utf-8')
    js=source[source.index('function jalaliDate('):source.index('function renderList()')]+source[source.index('function renderInteraction('):source.index('async function submitInteraction(')]+source[source.index('function renderResponseSnapshot('):source.index('function renderMessages(')]
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page();page.set_content('<article id="root"></article>');page.add_script_tag(content='let active={},busy=false,runPending=false;let events=[];function clientId(){return "id"};async function submitInteraction(b,e){events.push(e)};'+js)
            assert page.evaluate('r=>renderResponseSnapshot(document.getElementById("root"),r)',payload)
            assert page.locator('.analytical-account-choice button').count()==4
            assert page.locator('fieldset button').first.is_disabled()
            page.locator('fieldset').evaluate('(e)=>e.disabled=false')
            page.get_by_role('button',name=ALL_ACCOUNTS).click()
            assert page.evaluate('events.length')==1
            assert page.evaluate('events[0].selected')==[block.options[-1].option_id]
            assert page.evaluate('events[0].values')=={}
        finally:browser.close()
