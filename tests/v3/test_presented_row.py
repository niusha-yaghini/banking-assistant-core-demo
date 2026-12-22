"""A table position identifies a scoped record, never a cached amount."""
import asyncio
from uuid import uuid4

import pytest

from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry
from app.v3.application.banking.fixtures import MockBankingReader
from app.v3.application.ports.llm import ProviderError
from app.v3.application.preferences import AgentPreferences, PreferenceSnapshot
from app.v3.application.state.persistence import validate_commit, validate_evidence
from app.v3.application.workflows.presented_row import NAME
from test_agent_settings import CFG
from test_m07_state_memory import DAY, fresh, presented
from test_m08_hybrid_context import Scenario, names
from test_m16_workflow_first import call


class FreshReader(MockBankingReader):
    reads = 0

    async def snapshot(self, context):
        self.reads += 1
        data = await super().snapshot(context)
        data['accounts']['items'][0].update(balance_toman=123456, balance_rial=1234560)
        total = sum(row['balance_rial'] for row in data['accounts']['items'])
        data['accounts']['summary'].update(total_balance_rial=total, total_balance_toman=total // 10)
        return data


def detail(memory, ctx, reader, *, disabled=(), **selector):
    run, ctx, state, session = fresh(memory=memory, context=ctx)
    provider = Scenario(call(NAME, {'entity': 'accounts', **selector}))
    events = []

    async def record(kind, payload):
        events.append((kind, payload))

    response = asyncio.run(execute(provider, CFG, run, [], record, ctx,
        banking_registry(reader, settings=CFG), memory=session, return_rendered=True,
        snapshot=PreferenceSnapshot(preferences=AgentPreferences(disabled=disabled))))
    assert len(provider.requests) == 1
    assert NAME in names(provider.requests[0][1])
    assert 'recall_conversation' not in names(provider.requests[0][1])
    observations = [data['observation'] for kind, data in events if kind == 'OBSERVATION_CREATED']
    if session.accepted:
        validate_commit(state, run, session.accepted)
        validate_evidence(state, run, session.accepted, observations)
    return response, session.accepted, observations


def test_displayed_order_then_relative_selection_reads_fresh_and_preserves_order():
    memory, ctx, _, _ = presented()
    reader = FreshReader(DAY)
    response, after, observations = detail(memory, ctx, reader, ordinal=2)
    assert response.terminal_workflow == NAME
    assert 'حساب اصلی' in response.content and 'حساب حقوق' not in response.content
    assert len(observations) == 2 and observations[1]['data']['items'][0]['balance_toman'] == 123456
    assert observations[1]['parent_observations'] == [observations[0]['observation_id']]
    assert after.presentations == memory.presentations and after.selection.ordinal == 2
    response, following, _ = detail(after, ctx, reader, relative='NEXT')
    assert 'حساب حقوق' in response.content and following.selection.ordinal == 3
    assert following.presentations == memory.presentations and reader.reads == 2


@pytest.mark.parametrize('ambiguous', [True, False])
def test_ambiguous_or_missing_row_does_not_fall_back_to_all_accounts(ambiguous):
    memory, ctx, _, _ = presented()
    if ambiguous:
        table = memory.presentations[0]
        duplicate = table.model_copy(update={'presentation_id': uuid4().hex})
        memory = memory.model_copy(update={'presentations': (table, duplicate)})
    reader = FreshReader(DAY)
    response, after, observations = detail(memory, ctx, reader, ordinal=1 if ambiguous else 99)
    assert len(observations) == 1 and reader.reads == 0 and after is None
    assert 'ردیف' in response.content and 'حساب اصلی' not in response.content


@pytest.mark.parametrize('dependency', [NAME, 'recall_conversation', 'query_and_present', 'query_banking'])
def test_disabled_dependency_blocks_detail(dependency):
    memory, ctx, _, _ = presented()
    reader = FreshReader(DAY)
    with pytest.raises(ProviderError, match='INVALID_TOOL_CALL'):
        detail(memory, ctx, reader, disabled=(dependency,), ordinal=1)
    assert reader.reads == 0
