"""One-time, auditable funding of *known* local simulator demo accounts.

This is not a banking operation, a transaction or a production migration.  It
never changes unrelated customers, identifiers, existing ledger entries or
bank API limits.  The StateStore calls it inside its BEGIN IMMEDIATE startup
transaction, so concurrent starts cannot fund an account twice.
"""
from __future__ import annotations

from datetime import datetime, timezone

MARKER = '_omidbank_local_demo_funding_20261122_v1'
MIN_AVAILABLE_IRR = 10_000_000_000  # 1,000,000,000 toman


def migrate(state: dict, fixture: dict | None) -> bool:
    if MARKER in state or not isinstance(fixture, dict) or fixture.get('simulationOnly') is not True:
        return False
    if not isinstance(state.get('users'), dict) or not isinstance(fixture.get('users'), list):
        return False

    # The demo identity and deposit references must BOTH match the generated
    # local fixture.  This cannot fund third-party destinations or a custom
    # account inserted into a retained local database.
    expected = {}
    for user in fixture['users']:
        if not isinstance(user, dict):
            return False
        national = user.get('nationalCode')
        username = user.get('userName')
        if national not in ('0000000001', '0000000002') or username != 'demo' + national[-1]:
            return False
        deposits = user.get('deposits')
        if not isinstance(deposits, list) or len(deposits) != 2:
            return False
        numbers = [row.get('depositNumber') for row in deposits if isinstance(row, dict)]
        if len(numbers) != 2 or len(set(numbers)) != 2 or not all(isinstance(n, str) and n for n in numbers):
            return False
        expected[national] = (username, numbers)
    if set(expected) != {'0000000001', '0000000002'}:
        return False

    modifications = []
    outcomes = {}
    for national, (username, numbers) in expected.items():
        user = state['users'].get(national)
        if not isinstance(user, dict) or user.get('userName') != username:
            outcomes[national] = 'USER_NOT_MATCHED'
            continue
        deposits = user.get('deposits')
        if not isinstance(deposits, list) or {d.get('depositNumber') for d in deposits if isinstance(d, dict)} != set(numbers):
            outcomes[national] = 'ACCOUNT_SET_NOT_MATCHED'
            continue
        pending = []
        for row in deposits:
            if (row.get('depositState') != 'OPEN' or type(row.get('balance')) is not int
                    or type(row.get('availableBalance')) is not int or row['balance'] < 0
                    or row['availableBalance'] < 0 or row['availableBalance'] > row['balance']):
                pending = None
                break
            delta = max(0, MIN_AVAILABLE_IRR - row['balance'], MIN_AVAILABLE_IRR - row['availableBalance'])
            pending.append((row, delta))
        if pending is None:
            outcomes[national] = 'ACCOUNT_NOT_ELIGIBLE'
            continue
        for row, delta in pending:
            modifications.append((row, delta))
        outcomes[national] = 'DEMO_FUNDING_APPLIED' if any(delta for _, delta in pending) else 'ALREADY_FUNDED'

    # No synthetic transaction/receipt is fabricated.  This records only a
    # clearly labelled one-off fixture adjustment, separate from bank history.
    for row, delta in modifications:
        row['balance'] += delta
        row['availableBalance'] += delta
    state[MARKER] = {
        'simulationOnly': True, 'at_utc': datetime.now(timezone.utc).isoformat(),
        'minimum_available_irr': MIN_AVAILABLE_IRR,
        'adjustments': [{'account': row['depositNumber'], 'added_irr': delta} for row, delta in modifications],
        'outcomes': outcomes,
    }
    return True
