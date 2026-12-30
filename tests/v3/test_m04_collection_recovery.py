"""M04 v5: actual failure shapes from the 2026-12-08 MOCK traces.

The rejected provider text was redacted in the exports. Reproduce the observed
requests, read data and call sequences, with explicitly synthetic proposals for
those rejected turns. No live model or real customer data are required.
"""
import asyncio
import json
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry
from app.v3.application.banking.fixtures import MockBankingReader, PERMISSION
from app.v3.infrastructure.llm.provider import OllamaProvider, ProviderError, Reply
from app.v3.application.responses.finalization import diagnostics, response_schema
from app.v3.application.responses.operands import monetary_operand
from app.v3.domain.security.synthetic_text import safe_stored_assistant
from test_m04_response_binding import bound, ref, text, evidence, render
from test_m04_tools_graph import SETTINGS, DAY, banking_context, native, project


TRANSACTIONS = 'آخرین تراکنش‌هام رو نشون بده.'
MAX_BALANCE = 'بیشترین پولم تو کدوم حسابمه؟'
ABOVE = 'حسابی دارم که بیشتر از پنجاه میلیون توش باشه؟'


def collection(obs, fields, *, display='list', **selection):
    return {**ref(obs, 'items'), 'display':display, 'select':{'fields':fields, **selection}}


def with_request(evidence, query):
    run,ctx,observations=evidence
    return run.model_copy(update={'original_request':query}),ctx,observations


def test_all_transaction_rows_are_rendered_from_one_reference(evidence):
    result=render(bound(collection('transactions-obs',['date','direction','amount_toman'],display='table',sort_by='date',descending=True)),evidence)
    assert result.binding_count==1 and result.observation_nodes==('transactions-node',)
    rows=[line for line in result.content.splitlines() if line.startswith('|')]
    assert len(rows)==14  # header, rule, 12 actual records
    assert rows[2]=='| ۱۴۰۵/۰۹/۱۷ | واریز | ۱۰٬۰۰۰ تومان |'
    assert rows[-1]=='| ۱۴۰۵/۰۷/۲۲ | برداشت | ۱۰۲٬۱۶۹ تومان |'
    assert 'صورت‌حساب کامل نیست' in result.content
    assert 'txn-' not in result.content and 'acct-' not in result.content
    assert safe_stored_assistant(result.content)


@pytest.mark.parametrize('descending,expected,not_expected',[(True,'۸۰٬۰۰۰٬۰۰۰','۱۲٬۰۰۰٬۰۰۰'),(False,'۱۲٬۰۰۰٬۰۰۰','۸۰٬۰۰۰٬۰۰۰')])
def test_max_min_use_same_sorted_row_for_name_and_balance(evidence,descending,expected,not_expected):
    result=render(bound(collection('accounts-obs',['alias','balance_toman'],sort_by='balance_toman',descending=descending,limit=1)),evidence)
    assert expected in result.content and not_expected not in result.content
    assert ('حساب پس انداز' if descending else 'حساب حقوق') in result.content


@pytest.mark.parametrize('query,operand,field,expected',[
    (ABOVE,'پنجاه میلیون','balance_toman',50_000_000),
    ('بیش از ۵۰ میلیون تومان','۵۰ میلیون تومان','balance_toman',50_000_000),
    ('بیش از پنجاه میلیون ریال','پنجاه میلیون ریال','balance_rial',50_000_000),
    ('یک میلیارد و صد و هفتاد میلیون ریال','یک میلیارد و صد و هفتاد میلیون ریال','balance_rial',1_170_000_000),
    ('حداقل ۱٫۵ میلیون تومان','۱٫۵ میلیون تومان','balance_toman',1_500_000),
])
def test_operand_is_parsed_from_user_phrase(query,operand,field,expected):
    assert monetary_operand(operand,query,field)==expected


@pytest.mark.parametrize('query,operand,field',[
    (ABOVE,'شصت میلیون','balance_toman'),
    (ABOVE,'پنجاه','balance_toman'),
    ('بیشتر از پنجاه میلیون، لطفا','پنجاه','balance_toman'),
    ('بیشتر از ۵۰ میلیون ریال','۵۰ میلیون','balance_toman'),
    ('یک میلیارد و صد میلیون','صد میلیون','balance_toman'),
    ('پنجاه میلیون ریال یا تومان','پنجاه میلیون','balance_toman'),
    ('foo 50','50','account_id'),
])
def test_wrong_or_partial_operands_fail_closed(query,operand,field):
    with pytest.raises(ProviderError,match='^INVALID_RESPONSE_BINDING$'):
        monetary_operand(operand,query,field)


def test_filter_is_executed_by_backend_not_model(evidence):
    where={'field':'balance_toman','op':'gt','operand':'پنجاه میلیون'}
    result=render(bound(collection('accounts-obs',['alias','balance_toman'],where=where)),with_request(evidence,ABOVE))
    assert '۵۰٬۰۰۰٬۰۰۰ تومان' in result.content and '۸۰٬۰۰۰٬۰۰۰ تومان' in result.content
    assert 'حساب پس انداز' in result.content and 'حساب اصلی' not in result.content and 'حساب حقوق' not in result.content
    assert safe_stored_assistant(result.content)
    where['operand']='نود میلیون'
    empty=render(bound(collection('accounts-obs',['alias','balance_toman'],where=where)),with_request(evidence,'بیشتر از نود میلیون'))
    assert 'در داده‌های موجود یافت نشد' in empty.content and 'حساب پس انداز' not in empty.content


@pytest.mark.parametrize('part',[
    collection('accounts-obs',['account_id']),
    collection('accounts-obs',['alias'],sort_by='account_id'),
    collection('accounts-obs',['alias'],where={'field':'account_id','op':'eq','operand':'پنجاه میلیون'}),
    collection('accounts-obs',['alias'],where={'field':'balance_toman','op':'gt','value':50000000}),
    collection('accounts-obs',['alias'],where={'field':'balance_toman','op':'gt','operand':'پنجاه میلیون','value':50000000}),
    collection('accounts-obs',['alias'],limit=101),
    collection('accounts-obs',['alias'],limit=True),
    collection('accounts-obs',['alias'],descending='true'),
    collection('accounts-obs',['alias','alias']),
    collection('other-run',['alias']),
    {**collection('accounts-obs',['alias']),'ref':{'observation_id':'accounts-obs','path':['summary']}},
])
def test_collection_cannot_access_internal_paths_or_arbitrary_expressions(part,evidence):
    with pytest.raises(ProviderError,match='^INVALID_RESPONSE_BINDING$'):
        render(bound(part),with_request(evidence,ABOVE))


@pytest.mark.parametrize('changes',[{'customer_id':'foreign'},{'conversation_id':'other'},{'run_id':'other'},{'source':'unapproved'}])
def test_collection_scope_is_not_relaxed(evidence,changes):
    _,_,observations=evidence
    observations['accounts-obs']=observations['accounts-obs'].model_copy(update=changes)
    with pytest.raises(ProviderError,match='^INVALID_RESPONSE_BINDING$'):
        render(bound(collection('accounts-obs',['alias'])),evidence)


def test_numbered_rows_are_normalized_without_allowing_amount_literals(evidence):
    result=render(bound(text('حساب‌ها:\n۱. '),ref('accounts-obs','items',0,'alias'),text('\n2) '),ref('accounts-obs','items',1,'alias')),evidence)
    assert result.content=='حساب‌ها:\n- حساب اصلی\n- حساب حقوق'
    for invalid in ['مبلغ ۱. ', '۱. ۲۵۰۰۰۰۰۰', '۱. تومان', 'شماره کارت ۱۲۳۴', '۱. <think>bad</think>']:
        with pytest.raises(ProviderError):
            render(bound(text(invalid),ref('accounts-obs','items',0,'balance_toman')),evidence)


class Replay:
    """Native call sequence plus a bounded, schema-constrained final turn."""
    def __init__(self, tool_turns, final_builder, rejected=None):
        self.turns=list(tool_turns);self.final_builder=final_builder;self.rejected=rejected
        self.infers=[];self.finalizations=[]
    async def infer(self,messages,tools):
        self.infers.append((json.loads(json.dumps(messages)),tools))
        if self.turns:
            return Reply('',tuple(native(name) if isinstance(name,str) else name for name in self.turns.pop(0)))
        return Reply(self.rejected or 'مقدار ۹۹ میلیون تومان است.')
    async def finalize(self,messages,schema):
        self.finalizations.append((messages,schema))
        data=[json.loads(m['content']) for m in messages if m['role']=='tool']
        return Reply(self.final_builder(data))


def select_for_request(data,query):
    entity='transactions' if query==TRANSACTIONS else 'accounts'
    obs=next(o['observation_id'] for o in data if o['data'].get('entity')==entity)
    if entity=='transactions':
        return bound(collection(obs,['date','direction','amount_toman'],display='table',sort_by='date',descending=True))
    if query==MAX_BALANCE:
        return bound(collection(obs,['alias','balance_toman'],sort_by='balance_toman',descending=True,limit=1))
    return bound(collection(obs,['alias','balance_toman'],where={'field':'balance_toman','op':'gt','operand':'پنجاه میلیون'}))


async def perform(provider,query,events,*,iterations=8,history=()):
    run,ctx=banking_context();run=run.model_copy(update={'original_request':query})
    settings=SETTINGS.model_copy(update={'capture':True,'max_iterations':iterations})
    async def record(k,p):events.append((k,p))
    return await execute(provider,settings,run,history,record,ctx,banking_registry(MockBankingReader(DAY)))


@pytest.mark.parametrize('query,tool,expected',[(TRANSACTIONS,'list_transactions','۱۰۲٬۱۶۹ تومان'),(MAX_BALANCE,'list_accounts','۸۰٬۰۰۰٬۰۰۰ تومان'),(ABOVE,'list_accounts','۵۰٬۰۰۰٬۰۰۰ تومان')])
def test_real_trace_shapes_recover_before_redundant_metadata_dispatch(query,tool,expected):
    # All three traces first obtained bank evidence, then asked for capability metadata.
    provider=Replay([(tool,),('available_capabilities',),('available_capabilities',)],lambda data:select_for_request(data,query))
    events=[]
    answer=asyncio.run(perform(provider,query,events))
    assert expected in answer and len(provider.infers)==2 and len(provider.finalizations)==1
    assert len([p for k,p in events if k=='TOOL_STARTED'])==1
    assert any(k=='TOOL_REJECTED' and p['error_code']=='REDUNDANT_CAPABILITY_CALL' for k,p in events)
    messages,schema=provider.finalizations[0]
    assert all(t['function']['name']!='available_capabilities' for t in provider.infers[1][1])
    assert len(schema['$defs']['ValueReference']['properties']['observation_id']['enum'])==1
    assert not any(m.get('tool_name')=='available_capabilities' for m in messages)
    assert any(k=='RESPONSE_VALIDATED' and p['response_mode']=='DATA_BINDING' for k,p in events)
    assert project(events)['nodes'][-1]['status']=='SUCCESS'


def test_literal_failure_is_repaired_to_single_collection():
    # Rejected transaction JSON was schema-valid but had literal digits. Its
    # exact text was redacted. A representative invalid literal date is used.
    class LiteralReplay(Replay):
        async def infer(self,messages,tools):
            if self.turns:
                return await super().infer(messages,tools)
            obs=json.loads(messages[-1]['content'])['observation_id']
            return Reply(bound(text('2026-12-08: '),ref(obs,'items',0,'amount_toman')))
    provider=LiteralReplay([('list_transactions',)],lambda d:select_for_request(d,TRANSACTIONS));events=[]
    answer=asyncio.run(perform(provider,TRANSACTIONS,events))
    assert '۱۰٬۰۰۰ تومان' in answer and len(provider.finalizations)==1
    rejected=next(p['capture'] for k,p in events if k=='LLM_OUTPUT_CAPTURED' and p['capture']['validation']['status']=='REJECTED')
    assert rejected['response_diagnostics']['schema_valid'] is True
    assert rejected['response_diagnostics']['validation_stage']=='LITERAL_POLICY'
    assert rejected['message']['content']=='[REDACTED_REJECTED_RESPONSE]'
    assert len([p for k,p in events if k=='TOOL_STARTED'])==1


def test_sensitive_response_is_never_forwarded_or_persisted_but_safe_repair_is_allowed():
    rejected='OTP: ۱۲۳۴'
    p=Replay([('list_accounts',)],lambda d:select_for_request(d,MAX_BALANCE),rejected=rejected);events=[]
    answer=asyncio.run(perform(p,MAX_BALANCE,events))
    assert '۸۰٬۰۰۰٬۰۰۰ تومان' in answer and rejected not in answer
    assert len(p.finalizations)==1 and rejected not in json.dumps(p.finalizations,ensure_ascii=False)
    assert rejected not in json.dumps(events,ensure_ascii=False)
    assert any(k=='RESPONSE_REJECTED' and v['error_code']=='SENSITIVE_CONTENT_DETECTED' for k,v in events)
    assert sum(k=='TOOL_STARTED' for k,v in events)==1


def test_sensitive_second_response_still_fails_closed():
    p=Replay([('list_accounts',)],lambda d:'OTP: ۱۲۳۴',rejected='OTP: ۵۶۷۸');events=[]
    with pytest.raises(ProviderError):
        asyncio.run(perform(p,MAX_BALANCE,events))
    assert len(p.finalizations)==1 and not any(k=='RESPONSE_VALIDATED' for k,v in events)
    assert 'OTP: ۱۲۳۴' not in json.dumps(events,ensure_ascii=False)
    assert 'OTP: ۵۶۷۸' not in json.dumps(events,ensure_ascii=False)


def test_repeated_metadata_after_preexisting_capability_observation_recovers():
    p=Replay([('available_capabilities',),('list_accounts',),('available_capabilities',)],lambda d:select_for_request(d,ABOVE));events=[]
    answer=asyncio.run(perform(p,ABOVE,events))
    assert '۸۰٬۰۰۰٬۰۰۰ تومان' in answer
    assert len(p.finalizations)==1 and sum(k=='TOOL_STARTED' for k,v in events)==2
    assert any(k=='TOOL_REJECTED' and v['error_code']=='REPEATED_TOOL_CALL' for k,v in events)
    assert project(events)['nodes'][-1]['status']=='SUCCESS'


def test_repeated_banking_read_uses_cache_once_then_bounded_finalization():
    p=Replay([('list_accounts',),('list_accounts',),('list_accounts',)],lambda d:select_for_request(d,MAX_BALANCE));events=[]
    assert '۸۰٬۰۰۰٬۰۰۰ تومان' in asyncio.run(perform(p,MAX_BALANCE,events))
    assert len(p.finalizations)==1 and sum(k=='TOOL_STARTED' for k,v in events)==1
    assert sum(k=='TOOL_REUSED' for k,v in events)==1
    assert any(k=='TOOL_REJECTED' and v['error_code']=='REPEATED_TOOL_CALL' for k,v in events)


def test_repeated_call_with_unknown_sibling_never_dispatches_or_repairs():
    p=Replay([('available_capabilities',),('list_accounts',),('available_capabilities','transfer')],lambda d:select_for_request(d,ABOVE));events=[]
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(perform(p,ABOVE,events))
    assert len(p.finalizations)==0 and sum(k=='TOOL_STARTED' for k,v in events)==2


def test_valid_dependent_read_not_blocked_by_first_metadata_in_mixed_batch():
    p=Replay([('list_loans',),('available_capabilities','list_installments')],lambda d:bound(collection(next(o['observation_id'] for o in d if o['data'].get('entity')=='installments'),['due_date','amount_toman'])))
    events=[]
    assert 'تومان' in asyncio.run(perform(p,'اقساط وام‌هام رو نشون بده.',events))
    assert sum(k=='TOOL_STARTED' for k,v in events)==3


def test_redundancy_recovery_respects_iteration_budget():
    p=Replay([('list_accounts',),('available_capabilities',)],lambda d:select_for_request(d,ABOVE));events=[]
    with pytest.raises(ProviderError,match='REDUNDANT_CAPABILITY_CALL'):
        asyncio.run(perform(p,ABOVE,events,iterations=2))
    assert not p.finalizations and sum(k=='TOOL_STARTED' for k,v in events)==1


def test_insufficient_evidence_has_backend_owned_safe_response():
    p=Replay([('list_accounts',),('available_capabilities',)],lambda d:json.dumps({'kind':'insufficient_data','parts':[]}));events=[]
    result=asyncio.run(perform(p,ABOVE,events))
    assert 'اطلاعات کافی' in result and len(p.finalizations)==1
    assert any(k=='RESPONSE_VALIDATED' and v['response_mode']=='INSUFFICIENT_DATA' for k,v in events)


def test_real_ollama_wire_uses_collection_schema_and_no_tools_on_recovery():
    config=SETTINGS.model_copy(update={'capture':True,'intelligence_provider':'ollama'});requests=[];events=[]
    def transport(query):
        if query.url.path=='/api/show':return httpx.Response(200,json={'capabilities':['tools']})
        body=json.loads(query.content);requests.append(body)
        if len(requests)==1:reply=Reply('',(native('list_transactions'),))
        elif len(requests)==2:reply=Reply('',(native('available_capabilities'),))
        else:
            assert body['tools']==[] and body['options']['temperature']==0.0
            assert 'CollectionPart' in body['format']['$defs']
            data=[json.loads(m['content']) for m in body['messages'] if m['role']=='tool']
            reply=Reply(select_for_request(data,TRANSACTIONS))
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{'role':'assistant','content':reply.content,'tool_calls':list(reply.calls)}})
    async def scenario():
        run,ctx=banking_context();run=run.model_copy(update={'original_request':TRANSACTIONS})
        async def record(k,p):events.append((k,p))
        return await execute(OllamaProvider(config,httpx.MockTransport(transport)),config,run,[],record,ctx,banking_registry(MockBankingReader(DAY)))
    assert '۱۰۲٬۱۶۹ تومان' in asyncio.run(scenario())
    assert len(requests)==3
    assert [p['capture']['request'] for k,p in events if k=='LLM_INPUT_CAPTURED']==requests


def test_non_numeric_collection_schema_is_valid_and_narrow(evidence):
    run,ctx,observations=evidence
    schema=response_schema({'cards-obs':observations['cards-obs']},ctx,run)
    props=schema['$defs']['RowSelection']['properties']
    assert props['sort_by']['type']=='null' and props['where']['type']=='null'
    assert set(props['fields']['items']['enum'])=={'alias','masked_reference','status'}


def test_table_ui_uses_dom_text_not_html():
    root=Path(__file__).resolve().parents[2]
    source=(root/'static/v3/playground.js').read_text('utf-8')
    assert 'renderAssistantContent(el,item.content)' in source
    assert 'td.textContent=displayRial(value)' in source and 'innerHTML' not in source
