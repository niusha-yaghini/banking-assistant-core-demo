"""Synthetic cross-layer regressions from the model and workflow audit."""
import asyncio
import json
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.v3.application.ports.llm import ProviderError
from app.v3.application.ports.storage import VersionConflict
from app.v3.application.workflows.routing import (
    InstallmentContinuation, InstallmentRequest, SequenceRequest, resolve_installment,
)
from app.v3.application.workflows.stateful import installment_changes, next_step, transfer_context
from app.v3.composition.agent_runtime import AgentRuntime
from app.v3.domain.financial.contracts import DraftRevision, Plan, Prepare, TransferRequest, amount_in_rial
from app.v3.domain.financial.transfer_slots import ground_transfer
from test_agent_settings import turn, AgentPreferences
from test_m02_postgres_integration import settings, run
from test_m08_hybrid_context import Scenario, names
from test_m11_financial_workflows import fixture
from test_m16_workflow_first import call
from test_omidbank_dispatch import setup


def test_encoded_steps_are_validated_before_reads_and_preserve_output_order():
    steps = [{'id': 'a', 'tool': 'query_and_present', 'arguments': {'entity': 'accounts'}},
             {'id': 'b', 'tool': 'aggregate_and_present', 'arguments': {
                 'entity': 'loans', 'field': 'remaining_debt_rial', 'operation': 'SUM'}}]
    provider = Scenario(call('execute_read_plan', {'steps': json.dumps(steps), 'outputs': '["b","a"]'}))
    result = turn(provider, AgentPreferences(), request='مجموع بدهی و فهرست حساب‌ها')
    assert result.content.index('مانده بدهی') < result.content.index('حساب اصلی')
    steps[1]['arguments']['field'] = 'unsupported'
    events = []
    with pytest.raises(ProviderError, match='INVALID_TOOL_CALL'):
        turn(Scenario(call('execute_read_plan', {'steps': json.dumps(steps), 'outputs': ['a']})),
             AgentPreferences(), events=events)
    assert not any(k == 'TOOL_STARTED' for k, _ in events)


def test_encoded_financial_steps_keep_selector_dependency_and_condition():
    steps = [{'kind': 'TRANSFER', 'amount_phrase': 'صد هزار تومان'},
             {'kind': 'PAY_INSTALLMENT', 'source_from_previous': 'DESTINATION',
              'selector': 'FIRST_UNPAID', 'require_sufficient_funds': True}]
    provider = Scenario(call('prepare_sequence', {'steps': json.dumps(steps)}))
    result = turn(provider, AgentPreferences())
    assert result.financial_plan == SequenceRequest(steps=steps)
    assert result.financial_plan.steps[1].request().require_sufficient_funds
    assert result.financial_plan.steps[1].source_from_previous == 'DESTINATION'
    for invalid in (json.dumps(json.dumps(steps)), '[{"kind":"TRANSFER","kind":"PAY_INSTALLMENT"}]',
                    json.dumps([steps[0], {**steps[1], 'source_alias': 'حساب اصلی'}]),
                    json.dumps([{**steps[0], 'row_number': 1}, steps[1]])):
        with pytest.raises(ProviderError, match='INVALID_TOOL_CALL'):
            turn(Scenario(call('prepare_sequence', {'steps': invalid})), AgentPreferences())


def test_comparison_cannot_masquerade_as_one_total():
    with pytest.raises(ProviderError, match='INVALID_TOOL_CALL'):
        turn(Scenario(call('compare_financial_totals', {
            'left': 'LOAN_DEBT', 'right': 'LOAN_DEBT', 'operation': 'COMPARE'})), AgentPreferences())


@pytest.mark.parametrize('coefficient,scale,phrase,expanded', [
    (100, 'THOUSAND', 'صد هزار تومان', 100000), (2, 'MILLION', 'دو میلیون تومان', 2000000)])
def test_expanded_amount_with_redundant_scale_needs_exact_phrase(coefficient, scale, phrase, expanded):
    proposed = TransferRequest(kind='financial_transfer_request', amount=expanded,
                               scale=scale, amount_phrase=phrase, unit='TOMAN')
    request = 'اول ' + phrase + ' و بعد بیست هزار تومان'
    result = ground_transfer(proposed, request, multiple_transfers=True)
    assert result.amount == coefficient and result.scale == scale
    assert amount_in_rial(result.amount, result.unit, result.scale) == 10 * expanded
    for patch in ({'amount': expanded + 1}, {'scale': 'BILLION'}):
        assert ground_transfer(proposed.model_copy(update=patch), request, multiple_transfers=True).amount is None


def test_installment_selection_constrains_dates_and_retains_identity_across_alias_collisions():
    _, ctx, seed = fixture()
    bank = {'data': seed, 'workflow_data': {}}
    current = resolve_installment(InstallmentRequest(loan_alias='وام ازدواج', selector='EXACT_DUE_DATE',
                                                     due_date='2000-01-01'), bank, ctx.customer_id)
    assert not current.installment_id and current.selection_due_date == '2000-01-01'
    assert not next_step(current, seed, {}, ctx.customer_id)['options']
    assert transfer_context({'plan': current.model_dump()}, bank, ctx.customer_id)['due_date'] == '2000-01-01'
    for row in seed['loans']['items']:
        row['alias'] = 'وام مشترک'
    selector = InstallmentContinuation(operation_id='pending', revision=0, selector='FIRST_UNPAID')
    changes = installment_changes(selector, current, bank, ctx.customer_id, None)
    assert changes['loan_id'] == current.loan_id and changes['installment_id']
    assert changes['selection_due_date'] is None
    with pytest.raises(VersionConflict):
        installment_changes(selector, current.model_copy(update={'loan_id':'missing'}), bank, ctx.customer_id, None)
    with pytest.raises(ValidationError):
        DraftRevision(kind='financial_revision', operation_id='pending', revision=0, changes=changes)


def test_remote_agent_revision_replaces_stale_due_date_without_dispatch(settings, monkeypatch):
    async def scenario():
        service, ctx, _, bank = await setup(settings, monkeypatch)
        snapshot = await service.bank.load(None, ctx)
        item = next(i for i in snapshot['data']['installments']['items'] if i['status'] == 'UNPAID')
        original = Plan(kind='PAY_INSTALLMENT', loan_id=item['loan_id'], selection_due_date='2000-01-01',
                        require_sufficient_funds=True)
        draft = await service.prepare(ctx, Prepare(expected_version=0, client_event_id='create', plan=original))

        def choose(messages, tools):
            assert 'continue_installment_payment' in names(tools)
            schema = next(t['function'] for t in tools if t['function']['name'] == 'continue_installment_payment')
            assert '2000-01-01' in schema['description'] and 'require_sufficient_funds' in schema['description']
            assert 'require_sufficient_funds' not in schema['parameters']['properties']
            assert draft['operation_id'] not in str(tools) and item['loan_id'] not in str(tools)
            return call('continue_installment_payment', {'selector':'EXACT_DUE_DATE', 'due_date':item['due_date']})

        cfg = service.repo.settings.model_copy(update={'num_ctx':32768, 'max_output_tokens':4096})
        agent = AgentRuntime(cfg, service.repo, Scenario(choose))
        await agent.start()
        try:
            job = await agent.submit(ctx, uuid4().hex, 'تاریخ قسط را تغییر بده', draft['expected_version'])
            await agent.tasks[job.run_id]
            updated, = (await service.list(ctx))['items']
            assert updated['operation_id'] == draft['operation_id'] and updated['revision'] == 1
            assert updated['plan']['selection_due_date'] == item['due_date']
            assert updated['plan']['installment_id'] == item['installment_id']
            assert updated['plan']['require_sufficient_funds'] and not bank.sent
        finally:
            await agent.close()
    run(scenario())


@pytest.mark.parametrize('tool, arguments', [
    ('prepare_installment_payment', {'row_number':1}),
    ('prepare_sequence', {'steps':json.dumps([{'kind':'TRANSFER'}, {'kind':'PAY_INSTALLMENT', 'row_number':1}])}),
])
def test_disabling_recall_also_blocks_indirect_history_selection(tool, arguments):
    provider = Scenario(call(tool, arguments))
    with pytest.raises(ProviderError, match='INVALID_TOOL_CALL'):
        turn(provider, AgentPreferences(disabled=('recall_conversation',)))
    assert 'row_number' not in str(provider.requests[0][1])


def test_compact_review_respects_budget_history_and_the_full_authorized_choice_set():
    from app.v3.application.agent.routing_review import review_request
    tools = [{'function':{'name':'one', 'description':'scoped lookup', 'parameters':{
        'properties':{'field':{'enum':['a','b'], 'description':'x'*2048}}, 'required':['field']}}},
        {'function':{'name':'two', 'parameters':{'properties':{}}}}]
    messages = [{'role':'system','content':'policy'}, {'role':'user','content':'پرسش قبلی'},
                {'role':'assistant','content':'پاسخ قبلی'}, {'role':'user','content':'ادامه بده'}]
    compact, schema, size = review_request(messages, tools, 1600)
    assert compact[1:] == messages[1:] and size <= 1600
    assert schema['properties']['tool']['enum'] == ['one', 'two', 'NO_TOOL']
    assert 'scoped lookup' in compact[0]['content'] and 'field' in compact[0]['content']
    assert review_request(messages, tools, size-1) is None


def test_card_detail_group_is_one_scoped_read_after_discovery_and_list():
    from app.v3.infrastructure.llm.provider import Reply
    from test_m04_tools_graph import native
    prefs = AgentPreferences(retrieval_mode='on_demand_retrieval')
    events = []
    group = ('کارت حقوق', 'کارت اصلی')
    provider = Scenario(call('discover_capabilities', {'names':['list_cards','card_details']}),
                        call('list_cards', {}),
                        Reply('', tuple(native('card_details', {'card_alias': name}) for name in group)))
    result = turn(provider, prefs, request='اطلاعات کارت‌ها', events=events)
    assert result.blocks[-1].card_aliases == group
    assert [e['name'] for k, e in events if k == 'TOOL_STARTED'].count('card_details') == 1
    assert events[-1][1]['tool_proposals_consumed'] == 4
    with pytest.raises(ProviderError, match='INVALID_TOOL_CALL'):
        turn(Scenario(Reply('', (native('card_details', {'card_alias':group[0]}),
                                 native('card_details', {'card_alias':group[1], 'owner':'other'})))),
             AgentPreferences())


def test_sequence_cannot_refer_to_an_installment_as_a_destination_account():
    with pytest.raises(ValidationError, match='no destination account'):
        SequenceRequest(steps=[{'kind':'PAY_INSTALLMENT'}, {'kind':'TRANSFER', 'source_from_previous':'DESTINATION'}])


def test_retrieval_indexes_localized_numeric_fields_without_executing_a_query():
    from app.v3.domain.queries.catalog import CATALOG
    query = CATALOG['loans'].fields['remaining_debt_rial'].label
    provider = Scenario(call('aggregate_and_present', {'entity':'loans','operation':'SUM','field':'remaining_debt_rial'}))
    turn(provider, AgentPreferences(retrieval_mode='pre_retrieval', top_k=8), request=query)
    assert 'aggregate_and_present' in names(provider.requests[0][1])


def test_read_only_recovery_can_discover_missing_calculation_before_finalization():
    from app.v3.infrastructure.llm.provider import Reply

    class Recover(Scenario):
        async def finalize(self, *args):
            raise AssertionError('A missing calculation needs an authorized tool')

    def choose(messages, tools):
        system = messages[0]['content']
        assert 'Financial preparation is available' not in system
        assert 'aggregate_and_present' in system and 'discover_capabilities' in names(tools)
        return call('discover_capabilities', {'names':['aggregate_and_present']})

    provider = Recover(call('list_loans', {}), Reply('جمع بدهی ۱۲۳ ریال است.'), choose,
                       call('aggregate_and_present', {'entity':'loans','operation':'SUM','field':'remaining_debt_rial'}))
    result = turn(provider, AgentPreferences(retrieval_mode='on_demand_retrieval', pinned=('list_loans',)),
                  request='جمع بدهی من چقدر است؟', denied=True)
    assert result.terminal_workflow == 'aggregate_and_present'
    assert '۱۲۳' not in result.content and len(provider.requests) == 4
