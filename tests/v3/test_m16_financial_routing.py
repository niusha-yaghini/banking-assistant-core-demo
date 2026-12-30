"""M16-v5 native financial preparation; confirmation remains trusted and separate."""
import asyncio
from copy import deepcopy
import pytest
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry, CapabilityRegistry
from app.v3.application.banking.fixtures import MockBankingReader
from app.v3.application.contracts import ConversationState, RunStatus
from app.v3.infrastructure.llm.provider import Reply, ProviderError
from app.v3.application.state.memory import MemorySession
from app.v3.domain.financial.contracts import TransferRequest, BatchPlan, OtpRequest, Confirm, Revision
from app.v3.domain.financial.rules import PERMISSION, CONFIRM_PERMISSION, quote, apply
from app.v3.application.workflows.routing import InstallmentRequest, resolve_installment, POLICY
from app.v3.application.workflows.transfers import resolve_transfer
from test_m11_financial_workflows import fixture, DAY, transfer
from test_m16_workflow_first import CFG, call
from test_m08_hybrid_context import Scenario, names
from test_m02_postgres_integration import settings, principal, make_chat, run as run_real

CONFIG=CFG.model_copy(update={'financial_workflows_enabled':True,'num_ctx':16384,'max_output_tokens':2048})
TRANSFER={'source_alias':'حساب پس‌انداز','target_alias':'حساب اصلی','amount':5_000_000,'unit':'TOMAN'}
QUESTION='از حساب پس‌اندازم پنج میلیون تومان به حساب اصلی منتقل کن.'
QUERY={'entity':'accounts','fields':['alias','balance_toman','status'],'completion':'continue'}

async def run(provider, *, config=CONFIG, enabled=True, permission=True, events=None, question=QUESTION):
    r,ctx,seed=fixture();r=r.model_copy(update={'original_request':question})
    ctx=ctx.model_copy(update={'permissions':ctx.permissions-{'mock_banking.confirm','mock_banking.reset'}-(set() if permission else {'mock_banking.prepare'})})
    mem=MemorySession(ctx,r,ConversationState(**r.scope.model_dump(),active_run_ref=r.run_id))
    events=[] if events is None else events
    async def record(k,p): events.append((k,p))
    from app.v3.composition.banking import local_workflow
    registry=banking_registry(MockBankingReader(DAY),settings=config)
    if enabled and config.financial_workflows_enabled:
        registry=CapabilityRegistry([*registry.values(),local_workflow(None).directory_capability()])
    result=await execute(provider,config,r,[],record,ctx,registry,memory=mem,return_rendered=True,allow_interactions=True,allow_financial=enabled)
    return result,events


def test_native_transfer_one_inference_and_no_write_or_confirmation_authority():
    def choose(messages,tools):
        assert {'prepare_transfer','prepare_installment_payment'}<=names(tools)
        assert 'prepare_batch' not in names(tools)
        assert not any(n.startswith(('execute','confirm','issue_otp')) for n in names(tools))
        assert POLICY in messages[0]['content']
        return call('prepare_transfer',TRANSFER)
    provider=Scenario(choose); result,events=asyncio.run(run(provider))
    assert result.financial_plan==TransferRequest(kind='financial_transfer_request',**TRANSFER)
    assert result.terminal_workflow=='prepare_transfer' and not result.binding_refs
    assert len(provider.requests)==1
    assert [p['name'] for k,p in events if k=='TOOL_STARTED']==['prepare_transfer']
    assert next(p for k,p in events if k=='TOOL_STARTED')['node_type']=='WORKFLOW'
    assert events[-1][1]['stop_reason']=='FINANCIAL_PREPARATION'
    assert events[-1][1]['workflow_outcome']=='WAITING_USER'
    assert 'هنوز هیچ عملیات مالی انجام نشده' in result.content
    captured=next(p['capture'] for k,p in events if k=='LLM_OUTPUT_CAPTURED')
    assert captured['message']['tool_calls'][0]['function']['arguments']=={}
    _,ctx,seed=fixture();before=deepcopy(seed);bank={'data':seed,'workflow_data':{}}
    plan=resolve_transfer(result.financial_plan,bank,ctx.customer_id)
    q,status=quote(plan,seed,{},ctx.customer_id)
    assert status=='AWAITING_CONFIRMATION' and q['amount_rial']==50_000_000 and seed==before
    changed,metadata,receipt=apply(plan,q,seed,{},ctx.customer_id,'a'*32,DAY)
    assert changed['accounts']['items'][2]['balance_toman']==75_000_000
    assert changed['accounts']['items'][0]['balance_toman']==30_000_000
    assert [(t['direction'],t['amount_rial']) for t in changed['transactions']['items'][:2]]==[('DEBIT',50_000_000),('CREDIT',50_000_000)]


def test_continuation_retains_preparation_policy_at_real_budget():
    def second(messages,tools):
        assert 'Read-only MOCK' not in messages[0]['content']
        assert POLICY in messages[0]['content']
        assert 'prepare_transfer' in names(tools)
        return call('prepare_transfer',TRANSFER)
    result,events=asyncio.run(run(Scenario(call('query_and_present',QUERY),second)))
    assert result.financial_plan.amount==5_000_000
    assert sum(k=='INFERENCE_STARTED' for k,_ in events)==2
    assert all(p['financial_preparation'] and p['context_bytes']<=14336 for k,p in events if k=='INFERENCE_STARTED')


def test_read_workflow_still_terminal_when_financial_enabled():
    result,events=asyncio.run(run(Scenario(call('query_and_present',{'entity':'accounts'})),question='چه حساب‌هایی دارم؟'))
    assert result.financial_plan is None and result.terminal_workflow=='query_and_present'
    assert sum(k=='INFERENCE_STARTED' for k,_ in events)==1


@pytest.mark.parametrize('enabled,permission,flag',[(False,True,True),(True,False,True),(True,True,False)])
def test_preparation_hidden_and_denied_without_all_gates(enabled,permission,flag):
    def choose(messages,tools):
        assert not any(n.startswith('prepare_') for n in names(tools))
        assert 'financial_preparation=false' in messages[0]['content']
        return call('prepare_transfer',TRANSFER)
    events=[]
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(run(Scenario(choose),enabled=enabled,permission=permission,config=CONFIG.model_copy(update={'financial_workflows_enabled':flag}),events=events))
    assert not any(k=='TOOL_STARTED' for k,_ in events)


@pytest.mark.parametrize('bad',[{'otp':'123456'},{'customer_id':'other'},{'amount':-1},{'unit':'USD'},{'condition':{'op':'GT'}}])
def test_invalid_or_execution_parameters_rejected_before_dispatch(bad):
    events=[]
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(run(Scenario(call('prepare_transfer',{**TRANSFER,**bad})),events=events))
    assert not any(k=='TOOL_STARTED' for k,_ in events)


def test_financial_preparation_not_parallel_with_read_or_second_preparation():
    events=[]
    reply=Reply('',(call('prepare_transfer',TRANSFER).calls[0],call('query_and_present',QUERY).calls[0]))
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(run(Scenario(reply),events=events))
    assert not any(k=='TOOL_STARTED' for k,_ in events)


def test_payment_first_unpaid_named_loan_and_account_one_inference():
    result,events=asyncio.run(run(Scenario(call('prepare_installment_payment',{'source_alias':'حساب حقوق','loan_alias':'وام ازدواج','selector':'FIRST_UNPAID'})),question='اولین قسط پرداخت نشده وام ازدواج را از حساب حقوق پرداخت کن'))
    assert isinstance(result.financial_plan,InstallmentRequest)
    assert sum(k=='INFERENCE_STARTED' for k,_ in events)==1
    _,ctx,seed=fixture();bank={'data':seed,'workflow_data':{}}
    plan=resolve_installment(result.financial_plan,bank,ctx.customer_id)
    q,status=quote(plan,seed,{},ctx.customer_id)
    assert status=='AWAITING_CONFIRMATION' and q['amount_rial']==30_000_000
    assert plan.source_account_id==seed['accounts']['items'][1]['account_id']
    assert plan.installment_id==seed['installments']['items'][1]['installment_id']


def test_payment_missing_selector_or_unknown_alias_needs_input():
    _,ctx,seed=fixture();bank={'data':seed,'workflow_data':{}}
    request=InstallmentRequest(source_alias='حساب حقوق',loan_alias='وام ازدواج')
    plan=resolve_installment(request,bank,ctx.customer_id)
    assert plan.missing()==['installment_id']
    assert quote(plan,seed,{},ctx.customer_id)[1]=='WAITING_INPUT'
    assert resolve_installment(request.model_copy(update={'source_alias':'ناشناس'}),bank,ctx.customer_id).missing()==['source_account_id','installment_id']


def test_batch_discovery_preserves_order_and_conditions():
    _,ctx,seed=fixture()
    plan=transfer(seed).model_dump(mode='json',exclude_none=True)
    args={'members':[{'plan':plan,'condition':{'account_id':plan['source_account_id'],'op':'GT','amount_rial':1000}}]}
    def second(messages,tools):
        assert 'prepare_batch' in names(tools)
        return call('prepare_batch',args)
    # Batch schema is discovered on demand; no need to enlarge initial schema.
    result,events=asyncio.run(run(Scenario(call('discover_capabilities',{'names':['prepare_batch']}),second),config=CONFIG))
    assert isinstance(result.financial_plan,BatchPlan)
    assert result.financial_plan.members[0].condition.amount_rial==1000
    assert sum(k=='INFERENCE_STARTED' for k,_ in events)==2


def test_invalid_read_answer_can_replan_instead_of_forced_read_only_repair():
    class Recover(Scenario):
        async def finalize(self,*args):raise AssertionError('Should use tool-enabled recovery')
    def third(messages,tools):
        assert 'Re-evaluate the original goal' in messages[0]['content']
        assert 'prepare_transfer' in names(tools)
        return call('prepare_transfer',TRANSFER)
    provider=Recover(call('query_and_present',QUERY),Reply('امکان انتقال پنج میلیون تومان ندارم.'),third)
    result,events=asyncio.run(run(provider))
    assert result.financial_plan.amount==5_000_000
    assert len(provider.requests)==3
    assert any(p.get('phase')=='WORKFLOW_RESPONSE_RECOVERY' for k,p in events if k=='INFERENCE_STARTED')


def test_real_native_transfer_preview_otp_and_history(settings):
    from app.v3.composition.postgres import PostgresRepository
    from app.v3.storage.migrate import migrate
    from app.v3.composition.agent_runtime import AgentRuntime
    from app.v3.persistence.banking import PostgresBankingReader
    async def scenario():
        cfg=settings.model_copy(update={'agent_enabled':True,'mock_banking_enabled':True,'financial_workflows_enabled':True,'workflow_first_enabled':True,'intelligence_provider':'mock','tool_catalog_mode':'hybrid','num_ctx':16384,'max_output_tokens':2048})
        await migrate(cfg);repo=PostgresRepository(cfg);_,owner=await principal(repo)
        owner=owner.model_copy(update={'permissions':owner.permissions|CONFIRM_PERMISSION});_,ctx=await make_chat(repo,owner)
        bank=PostgresBankingReader(repo);seed=await bank.snapshot(ctx)
        provider=Scenario(call('prepare_transfer',TRANSFER));runtime=AgentRuntime(cfg,repo,provider=provider)
        await runtime.start()
        try:
            r=await runtime.submit(ctx,'native-transfer',QUESTION,0)
            await asyncio.gather(*list(runtime.tasks.values()))
            completed=await repo.get_run(ctx,r.run_id)
            assert completed.status==RunStatus.COMPLETED and completed.termination_reason=='FINANCIAL_PREPARATION'
            op=await runtime.financial.get(ctx,completed.checkpoint_ref)
            assert op['next_step']['slot']=='transfer_method' and not op['confirmable']
            op=await runtime.financial.change(ctx,op['operation_id'],Revision(client_event_id='select-method',expected_version=op['expected_version'],revision=op['revision'],changes={'transfer_method':'INTERNAL'}),'REVISE')
            assert op['confirmable'] and await bank.snapshot(ctx)==seed
            challenge={k:op[k] for k in ('expected_version','revision','digest','challenge')}
            issued=await runtime.financial.issue_otp(ctx,op['operation_id'],OtpRequest(**challenge))
            confirm=Confirm(**challenge,otp=issued['demo_code'],client_event_id='native-confirm',action='CONFIRM_MOCK')
            result=await runtime.financial.change(ctx,op['operation_id'],confirm,'CONFIRM')
            assert result['status']=='SUCCEEDED' and len(provider.requests)==1
            latest=await bank.snapshot(ctx)
            assert latest['accounts']['items'][2]['balance_toman']==75_000_000
            assert latest['accounts']['items'][0]['balance_toman']==30_000_000
            assert [(t['direction'],t['amount_rial']) for t in latest['transactions']['items'][:2]]==[('DEBIT',50_000_000),('CREDIT',50_000_000)]
            again=await runtime.financial.change(ctx,op['operation_id'],confirm,'CONFIRM')
            assert again['receipt']==result['receipt'] and await bank.snapshot(ctx)==latest
        finally:await runtime.close()
    run_real(scenario())
