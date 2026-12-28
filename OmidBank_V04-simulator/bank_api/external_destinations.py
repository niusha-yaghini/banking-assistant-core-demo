"""Persistent, destination-only endpoints for the LOCAL OFFLINE SIMULATOR.

No record is a bank customer or an authenticated funding source. A PAN never
implies a real IBAN/account/holder. Opaque SIMEXT references are settlement
accounts in this test double only; the public validation response does not
present them as a bank-provided conversion.
"""
from __future__ import annotations

import hashlib
import re

from .errors import BankError

KEY = '_external_destinations_v1'
VERSION = 1
DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')
RAILS = {'CARD': frozenset(('card',)),
         'IBAN': frozenset(('paya', 'satna', 'pol')),
         'ACCOUNT': frozenset(('internal',))}


def migrate(state):
    """Add an empty registry without changing customers, ledger or operations."""
    if KEY not in state:
        state[KEY] = {'schema_version': VERSION, 'entries': {}, 'account_index': {}, 'card_index': {}}
        return True
    registry = state[KEY]
    if (not isinstance(registry, dict) or registry.get('schema_version') != VERSION
            or any(not isinstance(registry.get(k), dict) for k in ('entries', 'account_index', 'card_index'))):
        raise ValueError('Unsupported or corrupt simulator external destination registry')
    return False


def normalize(value):
    if not isinstance(value, str):
        raise BankError('شناسهٔ مقصد باید رشتهٔ کامل باشد')
    value = value.translate(DIGITS).strip().upper()
    # Spaces/hyphens are presentation separators, never wildcard digits.
    return re.sub(r'[\s-]+', '', value)


def valid_card(value):
    if not re.fullmatch(r'[0-9]{16}', value) or len(set(value)) == 1:
        return False
    total = 0
    for index, digit in enumerate(value):
        term = int(digit) * (2 if index % 2 == 0 else 1)
        total += term - 9 if term > 9 else term
    return total % 10 == 0


def valid_iban(value):
    return bool(re.fullmatch(r'IR[0-9]{24}', value)) and int(value[4:] + '1827' + value[2:4]) % 97 == 1


def validated(value, kind=None):
    value = normalize(value)
    kind = kind or ('IBAN' if value.startswith('IR') else 'CARD' if len(value) == 16 else 'ACCOUNT')
    valid = (valid_card(value) if kind == 'CARD' else valid_iban(value) if kind == 'IBAN'
             else bool(re.fullmatch(r'[0-9]{8,20}', value)) and int(value) > 0 if kind == 'ACCOUNT' else False)
    if not valid:
        # Stable simulator reason codes, independent of the localized message.
        code = {'CARD': 461, 'IBAN': 462, 'ACCOUNT': 463}.get(kind, 400)
        raise BankError('شمارهٔ کارت، شبا یا حساب مقصد کامل و معتبر نیست؛ رقم پوشانده‌شده قابل حدس نیست',
                        status_code=code)
    return kind, value


def _view(entry):
    deposit = entry['settlement']
    card = entry.get('card')
    customer = {'customerInfo': entry['beneficiary'], 'deposits': [deposit],
                'cards': [card] if card else [], '_external_destination': True}
    return deposit, entry['id'], customer, card


def lookup_account(state, value):
    registry = state.get(KEY, {})
    ident = registry.get('account_index', {}).get(value)
    return _view(registry['entries'][ident])[:3] if ident else None


def lookup_card(state, value):
    registry = state.get(KEY, {})
    ident = registry.get('card_index', {}).get(value)
    if not ident:
        return None
    _, owner, customer, card = _view(registry['entries'][ident])
    return card, owner, customer


def materialize(state, value, kind=None):
    """Caller must explicitly be a simulator destination-resolution path."""
    kind, value = validated(value, kind)
    migrate(state)
    registry = state[KEY]
    ident = 'SIMEXT-' + hashlib.sha256(('sim-external-destination-v1\0' + kind + '\0' + value).encode()).hexdigest()
    if ident not in registry['entries']:
        # The account identifier explicitly supplied by a user is preserved.
        # Other rails receive an opaque test-ledger key, not a bank conversion.
        account = value if kind == 'ACCOUNT' else ident
        suffix = ident[-8:].upper()
        first, last = 'گیرندهٔ', 'آزمایشی ' + suffix
        deposit = {'depositNumber': account, 'depositIban': value if kind == 'IBAN' else '',
                   'depositTitle': first + ' ' + last, 'depositTypeTitle': 'تسویهٔ آزمایشی مقصد بیرونی',
                   'depositState': 'OPEN', 'balance': 0, 'availableBalance': 0,
                   '_external_kind': kind, '_external_id': ident}
        card = {'cardNumber': value, 'depositNumber': account, 'state': 1,
                '_external_id': ident} if kind == 'CARD' else None
        registry['entries'][ident] = {'id': ident, 'kind': kind, 'identifier': value,
            'simulationOnly': True, 'settlement': deposit, 'card': card,
            'beneficiary': {'firstName': first, 'lastName': last, 'customerFullName': first + ' ' + last}}
        registry['account_index'][account] = ident
        if kind == 'IBAN':
            registry['account_index'][value] = ident
        if card:
            registry['card_index'][value] = ident
    return _view(registry['entries'][ident])


def rail_allowed(deposit, rail):
    kind = deposit.get('_external_kind')
    return not kind or rail in RAILS[kind]


def public_account_number(deposit):
    return '' if deposit.get('_external_kind') in ('CARD', 'IBAN') else deposit['depositNumber']


def migrate_seeded_contacts(state, fixture):
    """Install fixture-authored destinations without changing historical ledger.

    The registry is deliberately destination-only. It does not create a login,
    owner funding account, bank-issued card/IBAN conversion, or public lookup.
    Existing entries are never silently overwritten on a restart.
    """
    if not isinstance(fixture, dict) or fixture.get('simulationOnly') is not True:
        return False
    supplied = fixture.get('seededBeneficiaries')
    if not isinstance(supplied, list):
        return False
    if len(supplied) != 20 and (len(supplied) != 21 or fixture.get('fixtureVersion') != 4):
        raise ValueError('Synthetic beneficiary directory size does not match the fixture version')
    migrate(state)
    registry = state[KEY]
    staged = []
    names, numbers, cards, ibans = set(), set(), set(), set()
    for row in supplied:
        if not isinstance(row, dict) or row.get('simulationOnly') is not True:
            raise ValueError('Invalid synthetic beneficiary declaration')
        ident = row.get('id')
        first, last, full = row.get('firstName'), row.get('lastName'), row.get('fullName')
        pan, iban = row.get('cardNumber'), row.get('depositIban')
        if (not isinstance(ident, str) or not re.fullmatch(r'sim-contact-[0-9]{2}', ident)
                or not all(isinstance(v, str) and v.strip() for v in (first, last, full))
                or full != first + ' ' + last
                or not isinstance(pan, str) or not valid_card(pan)
                or not isinstance(iban, str) or not valid_iban(iban)
                or not isinstance(row.get('bank_name'), str) or not row['bank_name'].startswith('بانک ')):
            raise ValueError('Invalid synthetic beneficiary record')
        if ident in names or pan in cards or iban in ibans:
            raise ValueError('Duplicate synthetic beneficiary')
        names.add(ident); cards.add(pan); ibans.add(iban)
        entry_id = 'SIMCONTACT-' + ident.rsplit('-', 1)[-1]
        if entry_id in numbers:
            raise ValueError('Duplicate synthetic settlement')
        numbers.add(entry_id)
        deposit = {
            'depositNumber': entry_id, 'depositIban': iban, 'depositTitle': full,
            'depositTypeTitle': 'مقصد خارجی مصنوعی · ' + row['bank_name'],
            'depositState': 'OPEN', 'balance': 0, 'availableBalance': 0,
            '_external_kind': 'IBAN', '_external_id': entry_id,
            '_seeded_contact': True,
        }
        card = {'cardNumber': pan, 'depositNumber': entry_id, 'state': 1,
                '_external_id': entry_id, '_seeded_contact': True}
        entry = {'id': entry_id, 'kind': 'IBAN', 'identifier': iban,
                 'simulationOnly': True, 'settlement': deposit, 'card': card,
                 'beneficiary': {'firstName': first, 'lastName': last, 'customerFullName': full}}
        existing = registry['entries'].get(entry_id)
        if existing is not None and existing != entry:
            # A prior financial effect may have increased the balance. The
            # fixture never owns that field after first creation.
            stable = dict(existing)
            stable_settlement = dict(stable.get('settlement', {}))
            if 'balance' in stable_settlement: stable_settlement['balance'] = 0
            if 'availableBalance' in stable_settlement: stable_settlement['availableBalance'] = 0
            stable['settlement'] = stable_settlement
            if stable != entry:
                raise ValueError('Synthetic beneficiary changed after seeding; preserve ledger')
        for field, lookup in ((entry_id, registry['account_index']), (iban, registry['account_index']),
                              (pan, registry['card_index'])):
            if field in lookup and lookup[field] != entry_id:
                raise ValueError('Synthetic beneficiary account/card identifier already used')
        staged.append((entry_id, iban, pan, entry))
    changed = False
    for entry_id, iban, pan, entry in staged:
        if entry_id not in registry['entries']:
            registry['entries'][entry_id] = entry
            changed = True
        for number, lookup in ((entry_id, registry['account_index']), (iban, registry['account_index']),
                               (pan, registry['card_index'])):
            if number not in lookup:
                lookup[number] = entry_id
                changed = True
    return changed
