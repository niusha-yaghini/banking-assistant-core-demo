"""Additive simulator-state migration. All seeds below are synthetic, never bank data."""
from __future__ import annotations



def migrate(state: dict) -> bool:
    """Idempotently extend a v2.0 simulator DB without resetting money, sessions or OTPs."""
    changed = False
    if 'v21' not in state:
        state['v21'] = {'version': 1, 'facility_transfers': {}, 'gift_orders': {},
                        'cheques': {}, 'cheque_drafts': {}, 'cheque_transfer_requests': {}}
        changed = True
    ext = state['v21']
    if ext.get('version') != 1:
        raise ValueError('Unsupported simulator extension state version; explicit migration required')
    for national, user in state['users'].items():
        if '_v21' in user:
            continue
        user['_v21'] = {'mobile_transfer': None, 'facility_scores': {
            d['depositNumber']: 10_000 for d in user['deposits']},
            'gift_draft': {'card': {}, 'receiver': {}}, 'selected_recipients': {},
            'cheque_inquiries': {}}
        changed = True
        for index in (1, 2, 3):
            if not user.get('deposits'):
                break
            sayad = f'SIM-{user["id"]}-{index:04d}'
            ext['cheques'][sayad] = new_cheque(
                sayad, national, user['deposits'][0]['depositNumber'], str(10_000 + user['id']), str(index))
    # Optional, explicit fixture contexts cover a transfer-init contract absent from the bank docs.
    # Migrating an old fixture does NOT silently enable these pre-bound transfer contexts.
    for national, user in state['users'].items():
        if not user.get('v21DemoTransferContext') or not user.get('deposits'):
            continue
        key = f'SIM-XFER-{user["id"]}'
        if key in ext['cheque_transfer_requests']:
            continue
        target = next((n for n, other in state['users'].items() if n != national and other.get('deposits')), None)
        if target is None:
            continue
        other = state['users'][target]
        sayad = f'SIM-TRANSFERABLE-{user["id"]}'
        cheque = new_cheque(sayad, target, other['deposits'][0]['depositNumber'],
                            str(10_000 + other['id']), f'9{user["id"]}')
        cheque.update(state='accepted', amount=100_000, dueDate=2_000_000_000,
                      receivers=[receiver(state, national)], holders=[national], previous_holders=[target])
        ext['cheques'][sayad] = cheque
        ext['cheque_transfer_requests'][key] = {'owner': national, 'sayadId': sayad,
            'receivers': [receiver(state, target)], 'state': 'ready', 'result': None,
            'fixtureOnly': True}
        changed = True
    return changed


def receiver(state: dict, national: str) -> dict:
    user = state['users'][national]
    return {'name': user['customerInfo']['customerFullName'], 'nationalId': national, 'personalityType': 0}


def new_cheque(sayad: str, issuer: str, deposit: str, book: str, serial: str) -> dict:
    return {'sayadId': sayad, 'issuer': issuer, 'depositNumber': deposit, 'bookNumber': book,
            'serialNumber': serial, 'seriesNumber': 'SIM', 'state': 'unused', 'amount': 0,
            'dueDate': 0, 'description': '', 'reasonCode': '', 'receivers': [],
            'holders': [issuer], 'previous_holders': [], 'acceptances': {}, 'reminders': {},
            'revision': 0, 'lastActionDate': 0, 'draftId': None, 'history': []}
