"""M05 agent transport normalization: preserve constraints, strict API and scope."""
import asyncio
import json
from copy import deepcopy

import httpx
import pytest
from pydantic import ValidationError

from app.v3.application.agent.argument_normalization import (
    MAX_ARGUMENT_BYTES, ArgumentNormalizationError, normalize_envelope,
)
from app.v3.application.agent.executor import ReadExecutor
from app.v3.application.agent.registry import banking_registry
from app.v3.application.banking.fixtures import MockBankingReader
from app.v3.domain.queries.contracts import QueryArguments
from app.v3.application.data_access.tool_arguments import normalize_query_arguments
from app.v3.infrastructure.llm.provider import OllamaProvider, ProviderError, Reply
from app.v3.domain.security.context import AccessDenied
from test_m04_tools_graph import SETTINGS, DAY, banking_context, native, project
from test_m05_semantic_queries import bind_table, last_observation
from test_m05_tool_recovery import RecoveringProvider, run_case, final


PRED = {'field': 'balance_toman', 'op': 'GT', 'value': 50_000_000}
BASE = {'entity': 'accounts', 'fields': ['alias', 'balance_toman']}
QUERY = {**BASE, 'filter': PRED}


def wire(arguments, name='query_banking'):
    return {'function': {'name': name, 'arguments': arguments}}


def validated(raw):
    data, changes = normalize_envelope(raw)
    normalized = normalize_query_arguments(data, changes)
    return QueryArguments.model_validate(normalized), changes


@pytest.mark.parametrize('arguments', [
    QUERY,
    json.dumps(QUERY),
    {**BASE, 'filter': json.dumps(PRED)},
    {**BASE, 'filter': [PRED]},
    {**BASE, 'filter': json.dumps([PRED])},
    json.dumps({**BASE, 'filter': json.dumps(PRED)}),
    {**BASE, 'filter': {**PRED, 'op': 'gt', 'value': '50000000'}},
    {**BASE, 'fields': json.dumps(BASE['fields']), 'filter': json.dumps({**PRED, 'value': '50000000'})},
])
def test_equivalent_forms_return_only_matching_account_and_no_repair(arguments):
    # Use the same execution sequence as the failed live trace: a successful
    # initial account read, followed by the proposed semantic filter.
    raw = deepcopy(arguments)
    events = []
    provider = RecoveringProvider(Reply('', (native('list_accounts'),)),
                                  Reply('', (wire(arguments),)), final)
    answer = run_case(provider, events)
    assert arguments == raw
    assert provider.repairs == 0 and not any(k == 'TOOL_REJECTED' for k, _ in events)
    obs = [p['observation'] for k, p in events if k == 'OBSERVATION_CREATED']
    assert len(obs) == 2
    assert obs[-1]['data']['items'] == [{'alias': 'حساب پس انداز', 'balance_toman': 80_000_000}]
    assert obs[-1]['data']['page']['total_matches'] == 1
    assert '۸۰٬۰۰۰٬۰۰۰ تومان' in answer and '۲۵٬۰۰۰٬۰۰۰' not in answer and '۱۲٬۰۰۰٬۰۰۰' not in answer
    tool = next(p for k, p in events if k == 'TOOL_COMPLETED' and p['tool_call']['tool_name'] == 'query_banking')
    assert tool['tool_call']['resolved_arguments']['filter'] == PRED
    started = next(p for k, p in events if k == 'TOOL_STARTED' and p['name'] == 'query_banking')
    if arguments != QUERY:
        assert started['argument_normalization']
    else:
        assert 'argument_normalization' not in started
    assert project(events)['nodes'][-1]['status'] == 'SUCCESS'


def test_explicit_group_and_related_fields_preserve_every_constraint():
    predicate = {'field': 'account.balance_toman', 'op': 'gt', 'value': '50000000'}
    group = {'op': 'and', 'children': json.dumps([
        predicate,
        {'op': 'OR', 'children': [{'field': 'direction', 'op': 'EQ', 'value': 'CREDIT'},
                                  {'field': 'direction', 'op': 'EQ', 'value': 'DEBIT'}]},
    ])}
    q, changes = validated({'entity': 'transactions', 'include': '["account"]',
        'fields': ['date', 'account.alias', 'amount_toman'], 'filter': json.dumps(group),
        'sort': '{"field":"date","direction":"desc"}',
        'period': '{"from":"2026-11-01","to":"2026-12-08"}', 'limit': 5})
    expected = q.model_dump(mode='json', by_alias=True, exclude_none=True)
    assert expected['filter']['op'] == 'AND'
    assert expected['filter']['children'][0] == {'field': 'account.balance_toman', 'op': 'GT', 'value': 50_000_000}
    assert expected['filter']['children'][1]['op'] == 'OR'
    assert len(expected['filter']['children'][1]['children']) == 2
    assert expected['period'] == {'from': '2026-11-01', 'to': '2026-12-08'}
    assert expected['sort'] == [{'field': 'date', 'direction': 'DESC'}]
    assert changes


@pytest.mark.parametrize('raw,expected', [
    ({'field': 'balance_toman', 'op': 'BETWEEN', 'value': '["12000000", "80000000"]'}, [12_000_000, 80_000_000]),
    ({'field': 'alias', 'op': 'IN', 'value': '["حساب حقوق", "حساب اصلی"]'}, ['حساب حقوق', 'حساب اصلی']),
    ({'field': 'alias', 'op': 'EQ', 'value': '123'}, '123'),
    ({'field': 'alias', 'op': 'EQ', 'value': '["abc"]'}, '["abc"]'),
    ({'field': 'balance_toman', 'op': 'IS_NULL'}, None),
])
def test_list_operand_and_literal_text_are_not_confused(raw, expected):
    q, _ = validated({**BASE, 'filter': raw})
    assert q.filter.value == expected


@pytest.mark.parametrize('bad', [
    [], [PRED, PRED], '[{"field":"balance_toman","op":"GT","value":50000000}, {}]',
    'null', 'true', '50', 'not JSON', '"{\\"field\\":\\"balance_toman\\"}"',
    '{"field":"balance_toman","op":"GT","value":1,"value":50000000}',
    '{"field":"balance_toman","op":"GT","value":NaN}',
    {'op': 'AND', 'children': []}, {'op': 'AND', 'children': [PRED] * 9},
    {'op': 'AND', 'children': [PRED], 'field': 'balance_toman'},
    {'field': 'balance_toman', 'op': 'GT', 'value': 1, 'children': [PRED]},
    {**PRED, 'value': '50 million'}, {**PRED, 'value': '50,000,000'},
    {**PRED, 'value': '5e7'}, {**PRED, 'value': '050000000'},
    {**PRED, 'value': True}, {**PRED, 'value': 50_000_000.0},
    {**PRED, 'value': '9223372036854775808'},
    {**PRED, 'op': '>'}, {**PRED, 'field': 'not_a_field'},
    {**PRED, 'value': {'observation_id': 'foreign', 'path': ['items', -1, 'balance_toman']}},
])
def test_bad_filter_never_broadens_query_or_executes_sibling(bad):
    events = []
    wrong = wire({**BASE, 'filter': bad})
    provider = RecoveringProvider(Reply('', (native('list_loans'), wrong)), Reply('', (wrong,)))
    with pytest.raises(ProviderError, match='INVALID_TOOL_CALL'):
        run_case(provider, events)
    assert provider.repairs == 1
    assert not any(k in ('TOOL_STARTED', 'TOOL_COMPLETED', 'OBSERVATION_CREATED') for k, _ in events)
    assert [p['repair_scheduled'] for k,p in events if k == 'TOOL_REJECTED'] == [True, False]


@pytest.mark.parametrize('bad', [None, [], 'null', '[]', 'not JSON', '{"entity":"accounts","entity":"loans"}',
                                    '{"entity":"accounts","limit":Infinity}', ' ' * (MAX_ARGUMENT_BYTES+1),
                                    {'entity':'accounts', 'filter': {'op':'AND','children': [[[]]]}},
                                    {'entity':'accounts', 'fields':'[]'},
                                    {'entity':'accounts','filter': {**PRED, 'customer_id':'another-customer'}}])
def test_envelope_and_structural_limits_are_fail_closed(bad):
    events = []
    provider = RecoveringProvider(Reply('', (wire(bad),)), Reply('', (wire(bad),)))
    with pytest.raises(ProviderError, match='INVALID_TOOL_CALL'):
        run_case(provider, events)
    assert not any(k == 'TOOL_STARTED' for k,_ in events)


def test_deep_encoded_group_is_bounded_even_before_pydantic():
    node = PRED
    for _ in range(5):
        node = {'op':'AND', 'children':[node]}
    with pytest.raises(ArgumentNormalizationError) as err:
        validated({**BASE,'filter':json.dumps(node)})
    assert err.value.details['issues'][0]['type'] == 'filter_depth_exceeded'


def test_diagnostics_show_actual_type_without_raw_data_and_repair_hint():
    secret = 'raw-rejected-private-value-1234567890123456'
    events = []
    provider = RecoveringProvider(Reply('', (wire({**BASE, 'filter': secret}),)),
                                  Reply('', (wire(QUERY),)), final)
    assert '۸۰٬۰۰۰٬۰۰۰ تومان' in run_case(provider,events)
    d = next(p['tool_diagnostics'] for k,p in events if k=='TOOL_REJECTED')
    assert d['stage']=='ARGUMENT_NORMALIZATION'
    assert d['issues'][0] == {'path':['filter'], 'type':'invalid_encoded_json',
                               'received_type':'string', 'expected_type':'object|array'}
    feedback = provider.requests[1][0][0]['content']
    assert 'use filter as an object' in feedback and 'Do not quote the object' in feedback
    assert secret not in json.dumps(events) and secret not in json.dumps(provider.requests)


def test_encoded_null_reports_transport_and_decoded_shape():
    with pytest.raises(ArgumentNormalizationError) as err:
        validated({**BASE, 'filter':'null'})
    issue=err.value.details['issues'][0]
    assert issue['received_type']=='string' and issue['decoded_type']=='null'


def test_semantic_rejection_after_normalization_keeps_only_shape_metadata():
    events=[]
    invalid={**BASE,'filter':json.dumps({**PRED, 'field':'unknown_field'})}
    provider=RecoveringProvider(Reply('',(wire(invalid),)),Reply('',(wire(QUERY),)),final)
    run_case(provider,events)
    d=next(p['tool_diagnostics'] for k,p in events if k=='TOOL_REJECTED')
    assert d['stage']=='PROPOSED_ARGUMENTS'
    assert d['argument_normalization'][0]['received_type']=='string'
    assert any(i.get('reason')=='UNKNOWN_QUERY_FIELD' for i in d['issues'])
    assert 'unknown_field' not in json.dumps(events) and 'unknown_field' not in json.dumps(provider.requests)


def test_strict_internal_and_http_contract_not_relaxed():
    for query in ({**BASE,'filter':json.dumps(PRED)}, {**BASE,'filter':[PRED]},
                  {**BASE,'filter':{**PRED,'value':'50000000'}}):
        with pytest.raises(ValidationError): QueryArguments.model_validate(query)
    assert QueryArguments.model_validate(QUERY).filter.value==50_000_000


def test_schema_exposes_filter_and_sort_without_mutating_internal_schema():
    original=QueryArguments.model_json_schema()
    cap=banking_registry(MockBankingReader(DAY))['query_banking']
    schema=cap.native_schema()['function']['parameters']
    node=schema['properties']['filter']
    assert schema['required']==['entity'] and node['type']=='object'
    assert set(node['properties'])=={'field','op','value','children'}
    assert 'GT' in node['properties']['op']['enum'] and 'OR' in node['properties']['op']['enum']
    assert node['properties']['children']['items']=={'$ref':'#/properties/filter'}
    assert schema['properties']['sort']['items']['type']=='object'
    assert QueryArguments.model_json_schema()==original
    assert 'anyOf' in original['properties']['filter']
    assert 'customer_id' not in json.dumps(schema)
    # All local references, including the recursive node, resolve correctly.
    def walk(v):
        if isinstance(v,dict):
            if '$ref' in v:
                target=schema
                for part in v['$ref'].split('/')[1:]: target=target[part]
                assert isinstance(target,dict)
            for x in v.values(): walk(x)
        elif isinstance(v,list):
            for x in v: walk(x)
    walk(schema)


def test_normalized_calls_have_same_fingerprint_and_permissions():
    run,ctx=banking_context();cap=banking_registry(MockBankingReader(DAY))['query_banking']
    executor=ReadExecutor(ctx,run,SETTINGS,None)
    direct=executor.validate(cap,QUERY)
    encoded=executor.validate(cap,json.dumps({**BASE,'filter':json.dumps(PRED)}))
    assert direct.fingerprint==encoded.fingerprint and direct.normalized==encoded.normalized
    denied=ReadExecutor(ctx.model_copy(update={'permissions':frozenset({'conversation.read'})}),run,SETTINGS,None)
    with pytest.raises(AccessDenied): denied.validate(cap,json.dumps(QUERY))
    with pytest.raises(ProviderError,match='INVALID_REFERENCE'):
        executor.validate(cap,json.dumps({**BASE,'filter': {**PRED,'value':{'observation_id':'foreign','path':['items',0,'balance_toman']}}}))


def test_same_batch_equivalent_arguments_are_not_dispatched_twice():
    events=[]
    provider=RecoveringProvider(Reply('',(wire(QUERY),wire(json.dumps(QUERY)))))
    with pytest.raises(ProviderError,match='REPEATED_TOOL_CALL'):
        run_case(provider,events)
    assert not any(k=='TOOL_STARTED' for k,_ in events)


def test_ollama_http_transport_accepts_nested_string_shape():
    requests=[];events=[]
    def transport(request):
        body=json.loads(request.content)
        if request.url.path=='/api/show': return httpx.Response(200,json={'capabilities':['tools']})
        requests.append(body)
        if len(requests)==1:
            reply=Reply('',(wire(json.dumps({**BASE,'filter':json.dumps({**PRED,'op':'gt','value':'50000000'})})),))
        else: reply=bind_table(last_observation(body['messages'])['observation_id'],BASE['fields'])
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{
            'role':'assistant','content':reply.content,'tool_calls':list(reply.calls)}})
    p=OllamaProvider(SETTINGS,httpx.MockTransport(transport))
    assert '۸۰٬۰۰۰٬۰۰۰ تومان' in run_case(p,events)
    assert len(requests)==2
    assert requests[1]['messages'][-2]['tool_calls'][0]['function']['arguments']['filter']==PRED
    assert not any(k=='TOOL_REJECTED' for k,_ in events)
