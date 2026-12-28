"""Read contract regression tests with synthetic data."""
import asyncio

import pytest

from app.v3.application.agent.repair_constraints import constraints, enforce
from app.v3.application.agent.tool_validation import CallEnvelopeError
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
