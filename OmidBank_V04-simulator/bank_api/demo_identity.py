"""Public aliases for the four explicitly seeded local Sepah accounts.

Durable identities stay in the simulator ledger and in-flight payment bindings.
Only identifier fields crossing the simulator boundary are translated. An alias
never allocates an account or changes ownership.
"""
from __future__ import annotations

STATE_KEY = '_omidbank_seed_identity_v4'
IDENTIFIER_FIELDS = frozenset((
    'accountNumber', 'automaticPaymentAccountNumber', 'cardNumber', 'commissionDepositNumber',
    'depositIban', 'depositNumber', 'destDepositNumber', 'destinationAccount', 'destinationAccountNumber',
    'destinationCardNumber', 'destinationDepNum', 'destinationDepositNumber', 'destinationIban',
    'destinationNumber', 'destinationPan', 'iban', 'pan', 'receiverCardNumber',
    'receiverDepositNumber', 'receiverIbanNumber', 'sideAccountNumber', 'sideCardNumber', 'sourceAccount',
    'sourceAccountNumber', 'sourceCardNumber', 'sourceDepNum', 'sourceDepositNumber', 'sourceIban',
    'srcCardNumber', 'transactionSideDestDepositNum', 'transactionSideSrcDepositNum',
))


def install(state, fixture):
    if (STATE_KEY in state or not fixture or fixture.get('simulationOnly') is not True
            or fixture.get('fixtureVersion') != 4 or not isinstance(fixture.get('sepahDemoAliases'), dict)):
        return False
    from .store import password_hash, password_matches
    incoming, outgoing = {}, {}
    bank_names = {'SIMCONTACT-' + recipient['id'].rsplit('-', 1)[-1]: recipient['bank_name']
                  for recipient in fixture.get('seededBeneficiaries', [])}
    for seed in fixture['users']:
        owner = seed['nationalCode']
        data = fixture['sepahDemoAliases'].get(owner)
        user = state['users'].get(owner)
        if (owner not in ('0000000001', '0000000002') or not user or not data or
                seed['userName'] != 'demo' + owner[-1] or user.get('userName') != seed['userName']):
            continue
        credentials = {c['cardNumber']: c for c in seed['cards']}
        matches = []
        for aliases in data:
            account = next((a for a in user['deposits'] if a['depositNumber'] in aliases['account']
                            and a['depositIban'] in aliases['iban']), None)
            card = next((c for c in user['cards'] if c['cardNumber'] in aliases['card']
                         and account and c['depositNumber'] == account['depositNumber']), None)
            if account and card:
                matches.append((aliases, account, card))
        if len(matches) != 2:
            continue
        for aliases, account, card in matches:
            for field, stable in (('account', account['depositNumber']), ('iban', account['depositIban']),
                                  ('card', card['cardNumber'])):
                current = aliases[field][-1]
                incoming.update({alias: stable for alias in aliases[field] if alias != stable})
                if stable != current:
                    outgoing[stable] = current
            bank_names[account['depositNumber']] = 'بانک سپه'
            target = credentials[aliases['card'][-1]]
            if card['expireDate'] != target['expireDate']:
                if not password_matches(target['_cvv2'], card['_cvv_hash']):
                    card['_cvv_hash'] = password_hash(target['_cvv2'])
                card.update(_expireYear=target['_expireYear'], _expireMonth=target['_expireMonth'],
                            expireDate=target['expireDate'])
            account['fullName'] = seed['customerInfo']['customerFullName']
            display_account = next(a for a in seed['deposits'] if a['depositNumber'] == aliases['account'][-1])
            account.update(depositTitle=display_account['depositTitle'], depositTypeTitle=display_account['depositTypeTitle'])
        user['customerInfo'].update(seed['customerInfo'])
    state[STATE_KEY] = {'incoming': incoming, 'outgoing': outgoing, 'bankNames': bank_names}
    return True


def translate(value, aliases, field=None):
    if not aliases:
        return value
    if isinstance(value, dict):
        return {k: translate(v, aliases, k) for k, v in value.items()}
    if isinstance(value, list):
        return [translate(item, aliases, field) for item in value]
    if isinstance(value, str) and field in IDENTIFIER_FIELDS:
        return aliases.get(value, value)
    return value
