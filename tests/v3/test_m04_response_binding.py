"""Response binding uses approved scalars from same-run observations, not model amounts."""
import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry
from app.v3.application.banking.fixtures import MockBankingReader, PERMISSION
from app.v3.application.contracts import Observation, RunStatus
from app.v3.infrastructure.llm.provider import Reply, ProviderError
from app.v3.application.responses.binding import render_response
from app.v3.domain.security.synthetic_text import safe_stored_assistant
from app.v3.application.observability.llm_capture import CAPTURE_EVENTS
from test_m04_tools_graph import SETTINGS, DAY, banking_context, native, project, perform
from test_m02_postgres_integration import settings, principal, make_chat, run as run_real


def ref(obs_id, *path):
    return {'ref': {'observation_id': obs_id, 'path': list(path)}}


def text(value):
    return {'text': value}


def bound(*parts):
    return json.dumps({'kind':'bound_response', 'parts':parts}, ensure_ascii=False)


@pytest.fixture
def evidence():
    async def build():
        run, ctx = banking_context()
        snapshot = await MockBankingReader(DAY).snapshot(ctx)
        observations = {}
        for entity, data in snapshot.items():
            now = datetime.now(timezone.utc)
            obs = Observation(**run.scope.model_dump(), observation_id=entity+'-obs', run_id=run.run_id,
                producer_node_id=entity+'-node', source='mock-banking-v1', tool_name='read-'+entity,
                tool_version=1, data=data, created_at=now, valid_until=now+timedelta(seconds=30))
            observations[obs.observation_id] = obs
        return run,ctx,observations
    return asyncio.run(build())


def render(raw, evidence, *, banking_enabled=True):
    run,ctx,observations=evidence
    return render_response(raw,observations,ctx,run,banking_enabled=banking_enabled)


@pytest.mark.parametrize('path,expected', [
    (('summary','total_balance_toman'),'۱۱۷٬۰۰۰٬۰۰۰ تومان'),
    (('summary','total_balance_rial'),'۱٬۱۷۰٬۰۰۰٬۰۰۰ ریال'),
    (('items',0,'balance_toman'),'۲۵٬۰۰۰٬۰۰۰ تومان'),
    (('items',1,'balance_rial'),'۱۲۰٬۰۰۰٬۰۰۰ ریال'),
    (('items',2,'alias'),'حساب پس انداز'),
    (('count',),'۳'), (('as_of',),'۱۴۰۵/۰۹/۱۷'),
])
def test_bound_accounts_value_and_units(path,expected,evidence):
    result=render(bound(ref('accounts-obs',*path)),evidence)
    assert result.content==expected
    assert result.binding_count==1 and result.observation_nodes==('accounts-node',)
    assert safe_stored_assistant(result.content)


@pytest.mark.parametrize('entity,path,expected',[
    ('customer',('items',0,'name'),'مشتری نمونه یک'),
    ('cards',('items',0,'masked_reference'),'SYN-****-01'),
    ('cards',('items',0,'status'),'فعال'),
    ('transactions',('items',0,'date'),'۱۴۰۵/۰۹/۱۷'),
    ('transactions',('items',0,'direction'),'واریز'),
    ('transactions',('items',0,'amount_toman'),'۱۰٬۰۰۰ تومان'),
    ('transactions',('coverage','complete'),'خیر'),
    ('loans',('items',1,'remaining_debt_toman'),'۴۵۰٬۰۰۰٬۰۰۰ تومان'),
    ('installments',('items',0,'status'),'پرداخت‌شده'),
    ('installments',('items',0,'amount_toman'),'۳٬۰۰۰٬۰۰۰ تومان'),
])
def test_generic_approved_bank_fields(entity,path,expected,evidence):
    content=render(bound(ref(entity+'-obs',*path)),evidence).content
    if entity=='transactions':
        assert content.startswith(expected+'\n\n') and 'صورت‌حساب کامل نیست' in content
    else: assert content==expected


def test_multiple_observations_and_markdown_wrapped_json(evidence):
    raw=bound(text('**موجودی:** '),ref('accounts-obs','summary','total_balance_toman'),
        text('\n**وام:** '),ref('loans-obs','items',1,'alias'),text('؛ بدهی '),
        ref('loans-obs','items',1,'remaining_debt_toman'))
    result=render('```json\n'+raw+'\n```',evidence)
    assert result.content=='**موجودی:** ۱۱۷٬۰۰۰٬۰۰۰ تومان\n**وام:** وام مسکن؛ بدهی ۴۵۰٬۰۰۰٬۰۰۰ تومان'
    assert result.observation_nodes==('accounts-node','loans-node') and result.binding_count==3
    assert 'accounts-obs' not in result.content


@pytest.mark.parametrize('raw',[
    '{', '[]','```json\n{}\n```', '{"kind":"bound_response","kind":"bound_response","parts":[]}',
    bound(text('پاسخ بدون ارجاع')), bound(ref('not-known','count')), bound(ref('accounts-obs')),
    bound(ref('accounts-obs','items',-1,'alias')), bound(ref('accounts-obs','items',True,'alias')),
    bound(ref('accounts-obs','items','0','alias')), bound(ref('accounts-obs','items',3,'alias')),
    bound(ref('accounts-obs','items',0,'account_id')), bound(ref('cards-obs','items',0,'card_id')),
    bound(ref('accounts-obs','items',0,'__class__')), bound(ref('accounts-obs','summary','total_balance_toman','extra')),
    bound({'ref':{'observation_id':'accounts-obs','path':['count'],'value':999}}),
    bound({'text':'a','ref':{'observation_id':'accounts-obs','path':['count']}}),
    bound({'ref':{'observation_id':'accounts-obs','path':['count']},'unit':'ریال'}),
])
def test_malformed_or_disallowed_binding_is_not_downgraded_to_prose(raw,evidence):
    with pytest.raises(ProviderError,match='^INVALID_RESPONSE_BINDING$'):
        render(raw,evidence)


@pytest.mark.parametrize('literal', ['999', '۹۹ میلیون', '۲۵٬۰۰۰٬۰۰۰', 'ریال', 'تومان', 'IRR', '12'])
def test_model_cannot_supply_literal_numbers_or_override_currency(literal,evidence):
    with pytest.raises(ProviderError,match='^UNVERIFIED_NUMERIC_VALUE$'):
        render(bound(text(literal),ref('accounts-obs','summary','total_balance_toman')),evidence)


@pytest.mark.parametrize('changes', [
    {'customer_id':'foreign'}, {'conversation_id':'other-chat'}, {'run_id':'other-run'},
    {'source':'unapproved-source'},
])
def test_reference_owner_conversation_run_and_source_checks(changes,evidence):
    _,_,observations=evidence
    observations['accounts-obs']=observations['accounts-obs'].model_copy(update=changes)
    with pytest.raises(ProviderError,match='^INVALID_RESPONSE_BINDING$'):
        render(bound(ref('accounts-obs','count')),evidence)


def test_no_permission_old_or_invalid_data_rejected(evidence):
    run,ctx,observations=evidence
    raw=bound(ref('accounts-obs','summary','total_balance_toman'))
    with pytest.raises(ProviderError,match='^INVALID_RESPONSE_BINDING$'):
        render(raw,(run,ctx.model_copy(update={'permissions':ctx.permissions-PERMISSION}),observations))
    obs=observations['accounts-obs']
    observations['accounts-obs']=obs.model_copy(update={'created_at':run.created_at-timedelta(seconds=1)})
    with pytest.raises(ProviderError,match='^INVALID_RESPONSE_BINDING$'):render(raw,evidence)
    bad_data={**obs.data,'summary':{'total_balance_rial':1000,'total_balance_toman':100}}
    observations['accounts-obs']=obs.model_copy(update={'data':bad_data})
    with pytest.raises(ProviderError,match='^INVALID_RESPONSE_BINDING$'):render(raw,evidence)


def test_same_run_snapshot_presentation_after_reuse_ttl(evidence):
    run,ctx,observations=evidence
    earlier=datetime.now(timezone.utc)-timedelta(seconds=60)
    run=run.model_copy(update={'created_at':earlier-timedelta(seconds=1)})
    obs=observations['accounts-obs']
    observations['accounts-obs']=obs.model_copy(update={'created_at':earlier,'valid_until':earlier+timedelta(seconds=30)})
    result=render(bound(ref('accounts-obs','summary','total_balance_toman')),(run,ctx,observations))
    assert result.content=='۱۱۷٬۰۰۰٬۰۰۰ تومان'
    # This change does not relax expiry in the tool-reference resolver.
    from app.v3.application.agent.executor import resolve
    with pytest.raises(ProviderError,match='^INVALID_REFERENCE$'):
        resolve({'observation_id':'accounts-obs','path':['count']},observations,ctx,run.run_id,set())


def test_secrets_and_split_sensitive_labels_rejected(evidence):
    for parts in [(text('رمز:'),ref('accounts-obs','items',0,'balance_toman')),
                  (text('شماره '),text('کارت '),ref('accounts-obs','items',0,'balance_toman')),
                  (text('<think>private</think>'),ref('accounts-obs','count'))]:
        with pytest.raises(ProviderError):render(bound(*parts),evidence)


def test_plain_text_without_evidence_and_disabled_banking(evidence):
    run,ctx,_=evidence
    assert render('سلام، خوش آمدید.',(run,ctx,{})).content=='سلام، خوش آمدید.'
    for content in ('سلام، خوش آمدید.','مجموع موجودی ۱۱۷ میلیون تومان است.'):
        with pytest.raises(ProviderError,match='^INVALID_RESPONSE_BINDING$'):
            render(content,evidence)
    with pytest.raises(ProviderError,match='^UNVERIFIED_NUMERIC_VALUE$'):
        render('مجموع موجودی ۹۹ میلیون تومان است.',evidence)
    with pytest.raises(ProviderError):render(bound(ref('accounts-obs','count')),evidence,banking_enabled=False)


class BoundProvider:
    """Uses the actual observation ID passed by the agent, not a canned ID."""
    async def infer(self,messages,tools):
        if messages[-1]['role']!='tool':return Reply('',(native('list_accounts'),))
        data=json.loads(messages[-1]['content'])
        return Reply(bound(text('مجموع موجودی حساب‌های شما '),ref(data['observation_id'],'summary','total_balance_toman'),text(' است.')))


@pytest.mark.parametrize('capture',[False,True])
def test_actual_agent_loop_renders_and_graph_links_evidence(capture):
    settings=SETTINGS.model_copy(update={'capture':capture})
    answer,events=asyncio.run(perform(BoundProvider(),settings,banking_registry(MockBankingReader(DAY))))
    assert answer=='مجموع موجودی حساب‌های شما ۱۱۷٬۰۰۰٬۰۰۰ تومان است.'
    graph=project(events)
    node=graph['nodes'][-1]
    assert node['status']=='SUCCESS' and node['details']['response_mode']=='DATA_BINDING'
    assert node['details']['binding_count']==1
    obs_node=next(n['node_id'] for n in graph['nodes'] if n['node_type']=='OBSERVATION')
    assert {'from':obs_node,'to':'response','kind':'DATA'} in graph['edges']
    captures=[p['capture'] for k,p in events if k=='LLM_OUTPUT_CAPTURED']
    if capture:
        assert len(captures)==2
        assert json.loads(captures[-1]['message']['content'])['kind']=='bound_response'
        assert captures[-1]['response_binding']['rendered_content']==answer
        assert captures[-1]['validation']['status']=='ACCEPTED'
    else:
        assert not any(k in CAPTURE_EVENTS for k,_ in events)


def test_bound_response_rejection_captures_no_unvalidated_payload():
    class Bad(BoundProvider):
        async def infer(self,messages,tools):
            if messages[-1]['role']!='tool':return await super().infer(messages,tools)
            return Reply(bound(text('private-rejected-marker'),ref('unknown-observation','count')))
    async def scenario():
        run,ctx=banking_context();events=[]
        async def record(k,p):events.append((k,p))
        with pytest.raises(ProviderError,match='^INVALID_RESPONSE_BINDING$'):
            await execute(Bad(),SETTINGS.model_copy(update={'capture':True}),run,[],record,ctx,banking_registry(MockBankingReader(DAY)))
        assert 'private-rejected-marker' not in json.dumps(events)
        assert events[-1][0]=='RESPONSE_REJECTED' and events[-1][1]['error_code']=='INVALID_RESPONSE_BINDING'
    asyncio.run(scenario())


def test_ui_rendered_tab_uses_validated_capture():
    root=Path(__file__).resolve().parents[2]
    html=(root/'app/v3/api/playground.html').read_text('utf-8')
    js=(root/'static/v3/execution-graph.js').read_text('utf-8')
    assert 'data-llm-tab="rendered"' in html and "llmTab==='rendered'" in js
    assert 'response_binding.rendered_content' in js and 'innerHTML' not in js


def test_real_postgres_bound_response_persistence_and_capture(settings):
    from app.v3.composition.postgres import PostgresRepository
    from app.v3.storage.migrate import migrate
    from app.v3.composition.agent_runtime import AgentRuntime
    async def scenario():
        enabled=settings.model_copy(update={'agent_enabled':True,'mock_banking_enabled':True,'intelligence_provider':'mock','capture':True})
        await migrate(enabled);repo=PostgresRepository(enabled);_,owner=await principal(repo)
        owner=owner.model_copy(update={'permissions':owner.permissions|PERMISSION})
        _,ctx=await make_chat(repo,owner)
        runtime=AgentRuntime(enabled,repo,provider=BoundProvider());await runtime.start();assert runtime.ready
        try:
            admitted=await runtime.submit(ctx,'bound-'+uuid4().hex,'مجموع موجودی حساب‌هام چقدره؟',0)
            await asyncio.wait_for(asyncio.gather(*list(runtime.tasks.values())),30)
        finally:await runtime.close()
        reopened=PostgresRepository(enabled)
        assert (await reopened.get_run(ctx,admitted.run_id)).status==RunStatus.COMPLETED
        messages=await reopened.messages(ctx,100)
        assert any(m.role=='assistant' and m.content=='مجموع موجودی حساب‌های شما ۱۱۷٬۰۰۰٬۰۰۰ تومان است.' for m in messages)
        events=await reopened.events(ctx,run_id=admitted.run_id)
        assert any(e.type=='LLM_OUTPUT_CAPTURED' and 'response_binding' in e.payload['capture'] for e in events)
        assert any(e.type=='RESPONSE_VALIDATED' and e.payload['response_mode']=='DATA_BINDING' for e in events)
    run_real(scenario())
