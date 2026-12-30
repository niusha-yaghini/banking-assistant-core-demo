"""Stateful OFFLINE Sayad workflows; no clearing, SMS or real cheque registration.

Synthetic fixture identifiers and local policies are deliberately not bank contracts.
In particular TransferSayadCheque cannot invent its undocumented request-init step.
"""
from __future__ import annotations

import copy
import json

from ..errors import BankError, denied
from ..simulator import amount, now, require, token
from ..store import digest
from .state import receiver

INQUIRY_TTL = 300
STATE_CODE = {'unused': 5, 'pending': 8, 'accepted': 0, 'rejected': 2, 'returned': 3}


def cheque(s, sayad):
    item = s['v21']['cheques'].get(sayad)
    # Do not distinguish unknown from another customer's inaccessible record.
    if item is None:
        raise denied()
    return item


def participant(c, national):
    return national == c['issuer'] or national in c['holders'] or any(
        r['nationalId'] == national for r in c['receivers'])


def require_participant(c, national):
    if not participant(c, national):
        raise denied()


def current_or_recipient(c, national):
    if national not in c['holders'] and not any(r['nationalId'] == national for r in c['receivers']):
        raise denied()


def timestamp(value):
    require(not isinstance(value, bool) and value >= 0 and value < 2**63 and int(value) == value,
            'زمان آزمایشی باید عدد صحیح غیرمنفی باشد')
    return int(value)


def fingerprint(value):
    return digest(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False))


def changed(c, action, national):
    c['revision'] += 1
    c['lastActionDate'] = now()
    c['history'].append({'action': action, 'owner': national, 'at': c['lastActionDate']})


def mark_inquiry(user, c, purpose, session):
    user['_v21']['cheque_inquiries'][purpose + ':' + c['sayadId']] = {
        'revision': c['revision'], 'expires': now() + INQUIRY_TTL, 'group': session['group']}


def require_inquiry(user, c, purpose, session):
    record = user['_v21']['cheque_inquiries'].get(purpose + ':' + c['sayadId'])
    require(record and record['revision'] == c['revision'] and record['expires'] > now()
            and record['group'] == session['group'],
            'ابتدا استعلام متناظر را برای همین وضعیت چک و همین نشست انجام دهید')


def person_view(value):
    return {**value, 'personalityTypeTitle': 'شخص حقیقی آزمایشی', 'pervasiveId': None}


def inquiry_view(sim, op, c, s, national):
    data = sim.shape(op)
    values = {'amount': c['amount'], 'bankCode': 'SIM', 'bankTitle': 'بانک مصنوعی شبیه‌ساز',
              'blockStatus': 0, 'blockStatusTitle': 'بدون مسدودی - آزمایشی', 'branchCode': 'SIM',
              'chequeMedia': 0, 'chequeMediaTitle': 'کاغذی آزمایشی',
              # SayadChequeStatusWS meanings are NOT provided. Zero below is fixture-only.
              'chequeStatus': 0, 'chequeStatusTitle': 'وضعیت مصنوعی: ' + c['state'],
              'description': c['description'], 'dueDate': c['dueDate'], 'guaranteeStatus': 0,
              'guaranteeStatusTitle': 'آزمایشی', 'locked': 0, 'lockedTitle': 'بدون قفل - آزمایشی',
              'reasonCode': c['reasonCode'], 'reasonCodeTitle': 'دلیل آزمایشی', 'sayadId': c['sayadId'],
              'serialNumber': c['serialNumber'], 'seriesNumber': c['seriesNumber'], 'currency': 'IRR',
              'chequeType': 0, 'chequeTypeTitle': 'چک مصنوعی',
              'sourceIban': sim.account(s, c['depositNumber'])[0]['depositIban']}
    data.update({k: v for k, v in values.items() if k in data})
    if 'receivers' in data:
        data['receivers'] = [person_view(r) for r in c['receivers']]
    if 'holders' in data:
        if op.endswith('_by_holder'):
            data['holders'] = [person_view(receiver(s, n)) for n in c['holders']]
        else:
            data['holders'] = [{'acceptanceStatus': c['acceptances'].get(n, 2),
                               'acceptanceStatusTitle': 'پذیرش آزمایشی',
                               'lastActionDate': c['lastActionDate']} for n in c['holders']]
    if 'allowedAcceptActionType' in data:
        if op.endswith('_by_holder'):
            allowed = c['state'] == 'pending' and c['acceptances'].get(national) == 0
            data['allowedAcceptActionType'] = 0 if allowed else 1
        else:
            allowed = (c['state'] == 'accepted' and c['holders'] == [national])
            if op.endswith('_by_giveback'):
                allowed = allowed and bool(c['previous_holders'])
            data['allowedAcceptActionType'] = 0 if allowed else 2
        data['allowedAcceptActionTypeTitle'] = 'مجاز در شبیه‌ساز' if allowed else 'بدون اقدام'
    return data


def own_draft(s, p, national):
    draft = s['v21']['cheque_drafts'].get(p['requestId'])
    if not draft or draft['owner'] != national:
        raise denied()
    c = cheque(s, draft['sayadId'])
    require(draft['requestId'] == c['draftId'], 'شناسه پیش‌نویس با نسخه جدید جایگزین شده است')
    return draft, c


def draft_view(sim, op, draft, c):
    data = draft.get('payload') or {}
    return sim.shape(op, items=copy.deepcopy(data.get('receivers', [])),
                     serialNumber=c['serialNumber'], requestId=draft['requestId'],
                     depositNumber=c['depositNumber'], sayadId=c['sayadId'],
                     reasonCode=data.get('reasonCode'), reasonCodeTitle='دلیل آزمایشی',
                     dueDate=data.get('dueDate', 0), description=data.get('description'),
                     amount=data.get('amount', 0 if op.startswith('update_') else None))


def dispatch(sim, op, p, s, u, national, session):
    ext = s['v21']
    if op == 'get_cheque_menu':
        sim.account(s, p['depositNumber'], national)
        titles = ['دسته‌چک‌ها', 'صدور چک', 'انتقال چک', 'پذیرش یا رد چک', 'عودت چک', 'استعلام چک']
        return {'items': [{'title': title, 'icon': None, 'type': i} for i, title in enumerate(titles, 1)]}
    if op in ('inquiry_cheque_book_list', 'inquiry_cheque'):
        deposit, _, _ = sim.account(s, p['depositNumber'], national)
        items = [c for c in ext['cheques'].values() if c['issuer'] == national
                 and c['depositNumber'] == deposit['depositNumber']]
        if op == 'inquiry_cheque_book_list':
            result = []
            for book in sorted({c['bookNumber'] for c in items}):
                leaves = [c for c in items if c['bookNumber'] == book]
                result.append({'depositNumber': deposit['depositNumber'], 'issueDate': 0,
                               'number': int(book), 'numberOfPartialCashCheque': 0,
                               'numberOfPassCheque': 0, 'numberOfPermanentBlockedCheque': 0,
                               'numberOfRejectCheque': sum(c['state'] == 'rejected' for c in leaves),
                               'numberOfTemporaryBlockCheque': 0,
                               'numberOfUnusedCheque': sum(c['state'] == 'unused' for c in leaves),
                               'pageCount': len(leaves)})
            return {'items': result}
        result = []
        for c in items:
            if c['bookNumber'] != p['chequeBookNumber']:
                continue
            rem = c['reminders'].get(national, {})
            result.append({'depositNumber': deposit['depositNumber'],
                           'registerChequeDate': c['history'][0]['at'] if c['history'] else 0,
                           'number': c['serialNumber'], 'status': STATE_CODE[c['state']],
                           'statusTitle': 'وضعیت مصنوعی: ' + c['state'], 'description': c['description'],
                           'balance': c['amount'], 'changeStatusDate': c['lastActionDate'],
                           'sayadId': c['sayadId'], 'seriesNumber': c['seriesNumber'],
                           'reminder': {'reminderAt': rem.get('dueDate') if rem.get('enable') else None,
                                        'description': rem.get('description'), 'canReminder': True}})
        return {'items': result}
    if op.startswith('inquiry_sayad_cheque_by_'):
        c = cheque(s, p['sayadId'])
        purpose = op.removeprefix('inquiry_sayad_cheque_by_')
        if purpose.startswith('issuer'):
            if c['issuer'] != national:
                raise denied()
        else:
            current_or_recipient(c, national)
        mark_inquiry(u, c, purpose, session)
        return inquiry_view(sim, op, c, s, national)
    if op == 'inquiry_sayad_receiver_name':
        c = cheque(s, p['sayadId']); require_participant(c, national)
        require(p['nationalId'] in s['users'], 'گیرنده در داده‌های مصنوعی وجود ندارد')
        r = receiver(s, p['nationalId'])
        return {'items': [{**r, 'inquiryResult': 0, 'inquiryResultTitle': 'استعلام مصنوعی موفق',
                           'personalityTypeTitle': 'شخص حقیقی آزمایشی'}]}
    if op == 'get_selected_cheque_recipients':
        return {'simulationOnly': True, 'items': list(u['_v21']['selected_recipients'].values())}
    if op == 'remove_selected_cheque_recipient':
        u['_v21']['selected_recipients'].pop(p['nationalId'], None)
        return {}
    if op == 'init_issue_sayad_cheque':
        c = cheque(s, p['sayadId'])
        if c['issuer'] != national:
            raise denied()
        require(c['state'] == 'unused', 'چک قبلاً ثبت شده است')
        if not c['draftId'] or ext['cheque_drafts'][c['draftId']]['reviewed']:
            # A reviewed requestId is immutable: editing requires an explicit fresh Init.
            # This binds final approval (requestId) to one frozen business snapshot.
            rid = token(); c['draftId'] = rid
            ext['cheque_drafts'][rid] = {'requestId': rid, 'owner': national,
                                        'sayadId': c['sayadId'], 'payload': None,
                                        'reviewed': False, 'issued': False, 'signature': None}
        return {'requestId': c['draftId']}
    if op in ('update_issue_sayad_cheque', 'get_issue_sayad_cheque', 'issue_sayad_cheque'):
        draft, c = own_draft(s, p, national)
        if op == 'get_issue_sayad_cheque':
            draft['reviewed'] = bool(draft['payload'])
            return draft_view(sim, op, draft, c)
        if op == 'update_issue_sayad_cheque':
            require(not draft['issued'] and c['state'] == 'unused', 'پیش‌نویس قابل ویرایش نیست')
            if draft['reviewed']:
                raise BankError('پیش‌نویس بازبینی‌شده ثابت است؛ برای ویرایش Init جدید و تأیید جدید لازم است', 409, 409)
            dep, _, _ = sim.account(s, p['depositNumber'], national)
            require(dep['depositNumber'] == c['depositNumber'] and p['serialNumber'] == c['serialNumber'],
                    'سپرده یا سریال با برگ چک مطابقت ندارد')
            value = amount(p['amount']); due = timestamp(p['dueDate'])
            require(bool(p['receivers']), 'حداقل یک گیرنده لازم است')
            ids = [r['nationalId'] for r in p['receivers']]
            require(len(ids) == len(set(ids)) and national not in ids, 'گیرنده تکراری یا صادرکننده مجاز نیست')
            canonical = []
            for r in p['receivers']:
                require(r['nationalId'] in s['users'], 'گیرنده در داده‌های مصنوعی وجود ندارد')
                actual = receiver(s, r['nationalId'])
                require(r['personalityType'] == actual['personalityType'] and r['name'] == actual['name'],
                        'مشخصات گیرنده با استعلام مصنوعی مطابقت ندارد')
                canonical.append(actual)
            draft['payload'] = {**p, 'amount': value, 'dueDate': due,
                                'depositNumber': dep['depositNumber'], 'receivers': canonical}
            draft['reviewed'] = False
            for r in canonical:
                u['_v21']['selected_recipients'][r['nationalId']] = r
            return draft_view(sim, op, draft, c)
        signature = fingerprint(p)
        if draft['issued']:
            require(draft['signature'] == signature, 'درخواست ثبت نهایی تغییر کرده است')
            return {}
        require(draft['payload'] and draft['reviewed'] and c['state'] == 'unused',
                'ابتدا پیش‌نویس را کامل و نسخهٔ آخر را بازبینی کنید')
        payload = draft['payload']
        c.update({k: copy.deepcopy(payload[k]) for k in
                  ('amount', 'dueDate', 'description', 'reasonCode', 'receivers')})
        c.update(state='pending', previous_holders=[national],
                 acceptances={r['nationalId']: 0 for r in c['receivers']})
        if p['reminder']:
            c['reminders'][national] = {'enable': True, 'dueDate': c['dueDate'], 'description': c['description']}
        draft.update(issued=True, signature=signature)
        changed(c, 'issue', national)
        return {}
    if op == 'set_cheque_reminder':
        c = cheque(s, p['sayadId']); require_participant(c, national)
        c['reminders'][national] = {'enable': p['enable'], 'dueDate': timestamp(p['dueDate']),
                                    'description': p['description']}
        # Only a local persisted setting. No real notification or timer is claimed.
        return {}
    if op == 'accept_or_reject_sayad_cheque':
        c = cheque(s, p['sayadId'])
        if not any(r['nationalId'] == national for r in c['receivers']):
            raise denied()
        require(c['state'] == 'pending' and c['acceptances'].get(national) == 0,
                'برای این گیرنده تصمیم قابل ثبت وجود ندارد')
        require_inquiry(u, c, 'holder', session)
        c['acceptances'][national] = 2 if p['accept'] else 1
        if not p['accept']:
            c.update(state='rejected', holders=list(c['previous_holders']))
        elif all(v == 2 for v in c['acceptances'].values()):
            c.update(state='accepted', holders=[r['nationalId'] for r in c['receivers']])
        changed(c, 'accept' if p['accept'] else 'reject', national)
        return {}
    if op == 'transfer_sayad_cheque':
        context = ext['cheque_transfer_requests'].get(p['requestId'])
        if not context:
            raise BankError('مسیر ساخت requestId انتقال در مستند تعریف نشده؛ فقط زمینهٔ صریح fixture قابل آزمون است', 409, 409)
        if context['owner'] != national:
            raise denied()
        if context['result'] is not None:
            return context['result']
        c = cheque(s, context['sayadId'])
        require(c['holders'] == [national] and c['state'] == 'accepted', 'چک قابل انتقال نیست')
        require_inquiry(u, c, 'transfer', session)
        targets = context['receivers']
        require(targets and all(r['nationalId'] in s['users'] and r['nationalId'] != national for r in targets))
        c.update(previous_holders=list(c['holders']), receivers=copy.deepcopy(targets), state='pending',
                 acceptances={r['nationalId']: 0 for r in targets})
        changed(c, 'transfer', national)
        result = {'result': 1, 'resultTitle': 'انتقال مصنوعی ثبت شد؛ در انتظار پذیرش گیرنده'}
        context.update(state='submitted', result=result)
        return result
    if op == 'give_back_sayad_cheque':
        c = cheque(s, p['sayadId'])
        current_or_recipient(c, national)
        require(c['state'] == 'accepted' and c['holders'] == [national] and c['previous_holders'],
                'چک قابل عودت نیست')
        require_inquiry(u, c, 'giveback', session)
        previous = list(c['previous_holders'])
        c.update(state='returned', holders=previous, previous_holders=[national],
                 receivers=[receiver(s, n) for n in previous], description=p['description'])
        changed(c, 'giveback', national)
        return {'result': 0, 'resultTitle': 'عودت مصنوعی انجام شد'}
    raise RuntimeError('Unimplemented cheque operation: ' + op)
