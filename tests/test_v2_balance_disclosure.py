"""Regression tests for aggregate balance presentation in the V2 Playground."""
from types import SimpleNamespace

import pytest

from app.v2.banking_fixtures import MAIN_CARD, PRIMARY_CUSTOMER, make_bank_seed
from app.v2.banking_simulator import BankingSimulator
from app.v2.banking_store import BankingDataStore
from app.v2.contracts import RequestContext
from app.v2.playground import Playground, _BrowserSession
from app.v2.response_generator import render_response
from app.v2.state import SessionState
from app.v2.storage import ChatRecord
from app.v2.tool_composition import build_tool_registry
from app.v2.tools import ToolResultStatus


@pytest.mark.parametrize('query', ['TOTAL', 'LIST'])
@pytest.mark.parametrize('scope,total,unique', [('account', 1170000000, 3), ('card', 1170000000, 3), ('combined', 1170000000, 3)])
def test_aggregate_balance_disclosure(query, scope, total, unique):
    seed = make_bank_seed()
    seed.cards['SYN-CARD-MAIN-ALT'] = seed.cards[MAIN_CARD].model_copy(update={
        'card_id': 'SYN-CARD-MAIN-ALT', 'alias': 'کارت دوم',
    })
    store = BankingDataStore(seed)
    before = store.snapshot()
    browser = _BrowserSession()
    context = browser.scope('request')
    tool = build_tool_registry(BankingSimulator(store)).get('balance')
    outcome = tool.invoke({'query_type': query, 'source_type': scope}, context, call_id='call', new_task_id='task')
    result = outcome.result
    assert result.status == ToolResultStatus.COMPLETED
    assert result.data.balance_rial == total
    assert len(result.data.items) == unique
    assert sum(row.balance_rial for row in result.data.items) == total
    assert result.confirmation is None
    response = render_response('request', 'assistant', [outcome], [])
    assert response.message.startswith('مجموع موجودی')
    assert all(row.label + ':' not in response.message for row in result.data.items)
    state = SessionState(session_id=browser.session_id, customer_id=PRIMARY_CUSTOMER)
    chat = [ChatRecord(message_id=role, session_id=browser.session_id, request_id='request', role=role,
                       origin='user' if role == 'user' else 'runtime', content='درخواست' if role == 'user' else response.message)
            for role in ('user', 'assistant')]
    history = [SimpleNamespace(request_id='request', result=result)]
    playground = object.__new__(Playground)
    playground.runtime = SimpleNamespace(stores=SimpleNamespace(load=lambda _: state, history=lambda _: (chat, history)))
    snapshot = playground.snapshot(browser)
    assert 'balance_inquiries' not in snapshot['chat'][0]
    assert snapshot['chat'][1]['balance_inquiries'] == [result.data.model_dump(mode='json')]
    assert store.snapshot() == before


def test_single_balance_remains_plain_text():
    bank = BankingSimulator(BankingDataStore(make_bank_seed()))
    context = RequestContext(request_id='request', session_id='session', customer_id=PRIMARY_CUSTOMER)
    result = build_tool_registry(bank).get('balance').invoke({'source_type': 'account', 'source_reference': 'حساب اصلی'}, context, call_id='call', new_task_id='task')
    assert result.result.status == ToolResultStatus.COMPLETED
    assert not result.result.data.items
    assert render_response('request', 'assistant', [result], []).message == 'موجودی حساب اصلی: 250,000,000 ریال.'
