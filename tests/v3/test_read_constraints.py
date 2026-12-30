"""Read contract regression tests with synthetic data."""
import asyncio
import json

import pytest

from app.v3.application.agent.repair_constraints import constraints, enforce
from app.v3.application.agent.tool_validation import CallEnvelopeError
from app.v3.application.ports.llm import ProviderError, Reply
from test_m08_hybrid_context import names
from test_m16_workflow_first import call
from test_m17_v12_generalized_recovery import Recovering, run_case, Reader


def test_inactive_status_in_primitive_and_projected_rows(monkeypatch):
    original = Reader.snapshot

    async def mixed(self, ctx):
        data = await original(self, ctx)
        data['accounts']['items'][-1]['status'] = 'INACTIVE'
        return data

    monkeypatch.setattr(Reader, 'snapshot', mixed)
    for proposal in (call('account_overview', {}), call('query_and_present', {'entity': 'accounts'})):
        result, _, reader = asyncio.run(run_case(Recovering(proposal)))
        assert reader.reads == 1
        assert 'غیرفعال' in result.content and 'INACTIVE' not in result.content


@pytest.mark.parametrize('nested', [True, False])
def test_repair_keeps_sort_and_limit_even_with_a_malformed_filter(nested):
    def requests(args):
        if nested:
            return call('execute_read_plan', {'steps': [
                {'id': 'a', 'tool': 'query_and_present', 'arguments': args}], 'outputs': ['a']}).calls
        return call('query_and_present', args).calls

    ordered = {'entity': 'accounts', 'sort': [{'field': 'balance_rial', 'direction': 'DESC'}], 'limit': 1}
    old = constraints(requests({**ordered, 'filter': {'invalid': True}}))
    correct = {**ordered, 'filter': {'field': 'status', 'op': 'EQ', 'value': 'ACTIVE'}}
    enforce(old, requests(correct))
    for change in ({'sort': []}, {'sort': [{'field': 'balance_rial'}]}, {'limit': 2}, {'filter': None}):
        with pytest.raises(CallEnvelopeError):
            enforce(old, requests({**correct, **change}))


ACTIVE = {'field': 'status', 'op': 'EQ', 'value': 'ACTIVE'}
ORDER = [{'field': 'balance_rial', 'direction': 'DESC'}]
REQUIRED = {'clause': 'گزارش', 'entity': 'accounts', 'operation': 'ROWS', 'field': None,
            'categories': [{'field': 'status', 'values': ['ACTIVE']}], 'sort': ORDER, 'limit': 1}
ORDERED = {'entity': 'accounts', 'filter': ACTIVE, 'sort': ORDER, 'limit': 1}
DEBT = {'entity': 'loans', 'operation': 'SUM', 'field': 'remaining_debt_rial'}


class Reviewed(Recovering):
    def __init__(self, *steps, outputs=(REQUIRED,)):
        super().__init__(*steps)
        self.outputs = outputs
        self.reviews = []

    async def review_read(self, messages, response_schema):
        self.reviews.append(messages)
        return Reply(json.dumps({'outputs': self.outputs}, ensure_ascii=False), input_tokens=137, output_tokens=61)


@pytest.mark.parametrize('wrong', [
    call('account_overview', {}),
    call('query_and_present', {**ORDERED, 'filter': None}),
    call('query_and_present', {**ORDERED, 'sort': []}),
    call('query_and_present', {**ORDERED, 'sort': [{'field': 'balance_rial', 'direction': 'ASC'}]}),
    call('query_and_present', {**ORDERED, 'limit': 2}),
])
def test_preflight_rejects_missing_constraints_before_any_read(wrong):
    provider = Reviewed(wrong, call('query_and_present', ORDERED))
    result, events, reader = asyncio.run(run_case(provider, question='گزارش'))
    assert reader.reads == 1 and result.terminal_workflow == 'query_and_present'
    assert len(provider.reviews) == 1 and len(provider.requests) == 2
    assert [m['role'] for m in provider.reviews[0]] == ['system', 'user']
    assert provider.reviews[0][-1]['content'] == 'گزارش'
    assert 'account_overview' not in str(provider.reviews[0])
    assert not any(name.startswith('prepare_') for name in names(provider.requests[-1][1]))
    assert [v['name'] for k, v in events if k == 'TOOL_STARTED'] == ['query_and_present']
    runs = [v for k, v in events if k == 'INFERENCE_STARTED']
    assert len(runs) == 3 and runs[1]['native_tool_schema_count'] == 0
    assert runs[1]['selection_protocol'] == 'READ_COVERAGE'
    assert runs[2]['parents'] == [runs[1]['node_id']]
    assert next(v for k, v in events if k == 'TOOL_REJECTED')['repair_scheduled']


def test_equivalent_enum_and_multiple_sort_keys_need_no_replan():
    proposal = {**ORDERED, 'sort': [*ORDER, {'field': 'alias'}],
                'filter': {'op': 'AND', 'children': [
                    {'field': 'status', 'op': 'NE', 'value': 'INACTIVE'},
                    {'field': 'balance_rial', 'op': 'GT', 'value': 0}]}}
    provider = Reviewed(call('query_and_present', proposal))
    _, events, reader = asyncio.run(run_case(provider))
    assert reader.reads == len(provider.requests) == len(provider.reviews) == 1
    assert not any(k == 'TOOL_REJECTED' for k, _ in events)


def test_compound_output_must_be_presented_and_not_just_computed():
    steps = [{'id': 'tab', 'tool': 'query_and_present', 'arguments': ORDERED},
             {'id': 'total', 'tool': 'aggregate_and_present', 'arguments': DEBT}]
    goal = {**REQUIRED, **DEBT, 'categories': [], 'sort': [], 'limit': None}
    provider = Reviewed(call('execute_read_plan', {'steps': steps, 'outputs': ['tab']}),
                        call('execute_read_plan', {'steps': steps, 'outputs': ['tab', 'total']}),
                        outputs=(REQUIRED, goal))
    result, events, _ = asyncio.run(run_case(provider))
    assert '۵٬۷۰۰٬۰۰۰٬۰۰۰' in result.content
    assert len(provider.reviews) == 1 and len(provider.requests) == 2
    assert sum(k == 'TOOL_REJECTED' for k, _ in events) == 1


@pytest.mark.parametrize('second', [call('account_overview', {}), call('prepare_transfer', {}), Reply('انجام شد')])
def test_review_is_bounded_and_cannot_switch_to_an_action(second):
    provider = Reviewed(call('account_overview', {}), second)
    events = []
    with pytest.raises(ProviderError, match='INVALID_TOOL_CALL'):
        asyncio.run(run_case(provider, events=events))
    assert len(provider.reviews) == 1 and len(provider.requests) == 2
    assert not any(k == 'TOOL_STARTED' for k, _ in events)


def test_discovery_does_not_clear_required_count_or_enable_hidden_calls():
    from test_agent_settings import turn, AgentPreferences, DISCOVER
    goal = {**REQUIRED, 'operation': 'COUNT', 'sort': [], 'limit': None}
    provider = Reviewed(call(DISCOVER, {'names': ['list_accounts']}), call('list_accounts', {}),
                        call(DISCOVER, {'names': ['count_and_present']}),
                        call('count_and_present', {'entity': 'accounts', 'all_of': [ACTIVE]}), outputs=[goal])
    events = []
    result = turn(provider, AgentPreferences(retrieval_mode='on_demand_retrieval'),
                  request='گزارش', events=events)
    assert result.terminal_workflow == 'count_and_present'
    assert [v['name'] for k, v in events if k == 'TOOL_STARTED'] == [DISCOVER, DISCOVER, 'count_and_present']
    assert len(provider.reviews) == 1
    count = next(t['function'] for t in provider.requests[-1][1] if t['function']['name'] == 'count_and_present')
    assert 'all_of' in count['parameters']['properties'] and 'limit' not in count['description']


def test_invalid_review_cannot_supply_unknown_operands():
    events = []
    provider = Reviewed(call('account_overview', {}), outputs=[{**REQUIRED, 'categories': [
        {'field': 'account_id', 'values': ['other']}]}])
    with pytest.raises(ProviderError, match='INVALID_RESPONSE'):
        asyncio.run(run_case(provider, events=events))
    assert not any(k == 'TOOL_STARTED' for k, _ in events)


def test_financial_preparation_skips_read_review():
    provider = Reviewed(call('prepare_transfer', {}))
    result, _, _ = asyncio.run(run_case(provider, question='انتقال'))
    assert result.terminal_workflow == 'prepare_transfer' and not provider.reviews


@pytest.mark.parametrize('preserve', [True, False])
def test_or_branch_cannot_hide_missing_restriction_or_lose_amount_on_replan(preserve):
    either = {'op': 'OR', 'children': [ACTIVE, {'field': 'balance_rial', 'op': 'GT', 'value': 1}]}
    repaired = {'op': 'AND', 'children': [ACTIVE, either]} if preserve else ACTIVE
    provider = Reviewed(call('query_and_present', {**ORDERED, 'filter': either}),
                        call('query_and_present', {**ORDERED, 'filter': repaired}))
    events = []
    if preserve:
        _, _, reader = asyncio.run(run_case(provider, events=events))
        assert reader.reads == 1
    else:
        with pytest.raises(ProviderError, match='INVALID_TOOL_CALL'):
            asyncio.run(run_case(provider, events=events))
        assert not any(k == 'TOOL_STARTED' for k, _ in events)
    assert len(provider.requests) == 2


def test_current_turn_is_separate_and_clauses_never_enter_repair_feedback():
    from app.v3.application.agent.read_coverage import parse, review_request, feedback
    messages = [{'role': 'user', 'content': 'گزارش قبلی'}, {'role': 'assistant', 'content': 'پاسخ قبلی'},
                {'role': 'user', 'content': 'جهت معکوس'}]
    request, _, size, history_count = review_request(messages, 10000)
    assert history_count == 1
    assert size <= 10000 and len(request) == 2 and 'پاسخ قبلی' not in str(request)
    assert json.loads(request[-1]['content'])['current_request_to_extract'] == 'جهت معکوس'
    outputs = [{**REQUIRED, 'clause': 'گزارش قبلی'}, {**REQUIRED, 'clause': 'جهت معکوس'}]
    contract = parse(Reply(json.dumps({'outputs': outputs})), messages)
    assert len(contract.outputs) == 1
    assert 'جهت معکوس' not in feedback(contract, {'query_and_present'})
    with pytest.raises(ProviderError, match='CONTEXT_BUDGET'):
        review_request(messages, 100)


def test_review_can_preserve_an_explicit_aggregate_unit():
    goal = {**REQUIRED, 'operation': 'SUM', 'field': 'balance_toman', 'sort': [], 'limit': None}
    args = {'entity': 'accounts', 'operation': 'SUM', 'filter': ACTIVE}
    provider = Reviewed(call('aggregate_and_present', {**args, 'field': 'balance_rial'}),
                        call('aggregate_and_present', {**args, 'field': 'balance_toman'}), outputs=[goal])
    result, _, reader = asyncio.run(run_case(provider))
    assert 'تومان' in result.content and reader.reads == 1 and len(provider.requests) == 2


@pytest.mark.parametrize('source,target,edge', [('cards', 'accounts', 'account'), ('installments', 'loans', 'loan')])
def test_explicit_entity_join_has_one_canonical_name_and_never_rewrites_values(source, target, edge):
    from app.v3.application.data_access.tool_arguments import normalize_query_arguments
    from app.v3.domain.queries.contracts import QueryArguments
    label = target + '.alias'
    changes = []
    raw = {'entity': source, 'include': [target], 'fields': [label],
           'filter': {'field': label, 'op': 'EQ', 'value': label}, 'sort': [{'field': label}]}
    query = QueryArguments.model_validate(normalize_query_arguments(raw, changes))
    assert query.include == [edge] and query.fields == [edge + '.alias']
    assert query.sort[0].field == query.filter.field == edge + '.alias'
    assert query.filter.value == label and raw['include'] == [target]
    assert len(changes) == 4 and label not in str(changes)
    with pytest.raises(ValueError):
        QueryArguments.model_validate(normalize_query_arguments({**raw, 'include': []}, []))
    with pytest.raises(ValueError):
        QueryArguments.model_validate(normalize_query_arguments({**raw, 'include': [edge, target]}, []))


def test_discovery_retry_of_malformed_hidden_call_never_executes_it():
    from test_agent_settings import turn, AgentPreferences, DISCOVER

    class Recovery(Reviewed):
        async def review_workflow(self, messages, schema):
            assert schema['properties']['tool']['enum'] == [DISCOVER, 'NO_TOOL']
            return Reply(json.dumps({'tool': DISCOVER, 'arguments': {'names': ['query_and_present']}}))

    provider = Recovery(call('query_and_present', {'unknown': 'unused'}), call('query_and_present', ORDERED))
    events = []
    result = turn(provider, AgentPreferences(retrieval_mode='on_demand_retrieval'),
                  request='گزارش', events=events)
    assert [v['name'] for k, v in events if k == 'TOOL_STARTED'] == [DISCOVER, 'query_and_present']
    assert result.terminal_workflow == 'query_and_present'


def test_disabled_workflow_cannot_be_activated_by_review():
    from test_agent_settings import turn, AgentPreferences

    def attempt(messages, tools):
        assert 'query_and_present' not in names(tools)
        return call('query_and_present', ORDERED)

    events = []
    provider = Reviewed(call('account_overview', {}), attempt)
    with pytest.raises(ProviderError, match='INVALID_TOOL_CALL'):
        turn(provider, AgentPreferences(disabled=('query_and_present',)), request='گزارش', events=events)
    assert not any(k == 'TOOL_STARTED' for k, _ in events)


def test_unsolicited_filter_cannot_change_the_ranked_population():
    unrestricted = {**REQUIRED, 'categories': []}
    provider = Reviewed(call('query_and_present', ORDERED),
                        call('query_and_present', {k: v for k, v in ORDERED.items() if k != 'filter'}),
                        outputs=[unrestricted])
    _, events, reader = asyncio.run(run_case(provider))
    assert reader.reads == 1 and len(provider.requests) == 2
    assert 'filter' not in next(v for k, v in events if k == 'TOOL_COMPLETED')['tool_call']['resolved_arguments']


def test_repair_may_omit_empty_filter_without_losing_order():
    before = constraints(call('query_and_present', {**ORDERED, 'filter': {}}).calls)
    correct = {key: value for key, value in ORDERED.items() if key != 'filter'}
    enforce(before, call('query_and_present', correct).calls)
    with pytest.raises(CallEnvelopeError):
        enforce(before, call('query_and_present', {**correct, 'sort': []}).calls)
