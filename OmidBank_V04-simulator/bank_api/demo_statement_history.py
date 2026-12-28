"""One-time, balanced sample postings for an unused local demonstration ledger."""
from datetime import datetime, timezone
from time import time

from .demo_identity import STATE_KEY

MARKER = '_omidbank_demo_statement_history_v1'
# A closed cycle of transfers between two accounts owned by the same customer.
# Positive moves money from everyday to savings. Days are relative to the first
# initialization only. No background process creates new transactions.
POSTINGS = (
    (16, 25_000_000), (12, -3_200_000), (8, -7_500_000), (5, 4_200_000),
    (3, -8_400_000), (2, -10_100_000), (1, 1_800_000), (0, -1_800_000),
)


def install(state, fixture):
    if (MARKER in state or not fixture or fixture.get('simulationOnly') is not True or
            fixture.get('fixtureVersion') != 4 or fixture.get('demoStatementHistory') != 1):
        return False
    state[MARKER] = {'count': 0}
    if (state['ledger'] or state['transactions'] or state['references'] or state['payments'] or
            state['pending'] or state.get('_sophia_operations_v1') or state['next_id'] != 1):
        return True
    from .simulator import Simulator

    accounts = {}
    incoming = state.get(STATE_KEY, {}).get('incoming', {})
    for user in fixture['users']:
        national = user['nationalCode']
        actual = state['users'].get(national, {})
        expected = [incoming.get(d['depositNumber'], d['depositNumber']) for d in user['deposits']]
        indexed = {d['depositNumber']: d for d in actual.get('deposits', [])}
        if (actual.get('userName') != user['userName'] or len(expected) != 2 or set(expected) != set(indexed) or
                any(indexed[n]['balance'] < 25_000_000 for n in expected)):
            return True
        accounts[national] = tuple(indexed[n] for n in expected)

    timestamp = int(time()) - 1
    for days_ago, delta in POSTINGS:
        for national, pair in accounts.items():
            source, dest = pair if delta > 0 else reversed(pair)
            value = abs(delta)
            # Opening and closing balances are equal over the complete cycle.
            source['balance'] -= value
            dest['balance'] += value
            txn_id = state['next_id']
            state['next_id'] += 1
            stamp = timestamp - 86_400 * days_ago
            record = {
                'id': txn_id, 'owner': national, 'source': source['depositNumber'],
                'destination': dest['depositNumber'], 'sourceIban': source['depositIban'],
                'destinationIban': dest['depositIban'], 'amount': value, 'fee': 0,
                'debitAmount': value, 'kind': 'own', 'sourceCard': '',
                'tracker': f'SIM-HIST-{txn_id:08d}', 'timestamp': stamp,
                'created': datetime.fromtimestamp(stamp, timezone.utc).isoformat(),
                'description': 'انتقال به حساب اندوخته' if delta > 0 else 'برداشت از حساب اندوخته',
                'payId': '', 'transfer_id': txn_id,
            }
            state['transactions'][str(txn_id)] = record
            Simulator._append_ledger(state, record, source, dest, national)
            state[MARKER]['count'] += 1
    return True
