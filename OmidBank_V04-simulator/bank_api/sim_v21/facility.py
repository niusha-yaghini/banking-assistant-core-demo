"""Synthetic score bookkeeping. There is no credit decision or real score transfer."""
from __future__ import annotations

import json
from ..errors import denied
from ..simulator import amount, now, require
from ..store import digest


def dispatch(sim, op, p, s, u, national, session):
    scores = u['_v21']['facility_scores']
    if op == 'get_facility_score_summary':
        return {'simulationOnly': True, 'totalScore': sum(scores.values())}
    if op == 'get_facility_score':
        return {'simulationOnly': True, 'items': [
            {'depositNumber': account, 'mainScore': value, 'transferableScore': value}
            for account, value in scores.items()]}
    if op == 'get_facility_relation_types':
        return {'simulationOnly': True, 'items': [{'code': 'DEMO', 'title': 'رابطه مصنوعی؛ نه کد بانک'}]}
    records = s['v21']['facility_transfers']
    if op == 'inquiry_facility_score':
        src, _, _ = sim.account(s, p['sourceAccountNumber'], national)
        dst, target, _ = sim.account(s, p['destinationAccountNumber'])
        if target != p['destinationNationalCode']:
            raise denied()
        require(src['depositNumber'] != dst['depositNumber'], 'مبدأ و مقصد یکسان است')
        value = amount(p['transferScore'])
        require(p['mainScore'] == scores[src['depositNumber']] and value <= p['mainScore'],
                'امتیاز فعلی یا امتیاز انتقال نامعتبر است')
        require(p.get('relationTypeCode') in (None, '', 'DEMO'), 'کد نسبت در داده مصنوعی تعریف نشده است')
        reference = sim.new_id(s)
        record = {'owner': national, 'group': session['group'], 'target': target,
                  'source': src['depositNumber'], 'destination': dst['depositNumber'],
                  'mainScore': p['mainScore'], 'amount': value, 'expires': now() + 300,
                  'result': None, 'signature': None}
        records[str(reference)] = record
        return {'simulationOnly': True, 'refrenceCode': reference, 'transferScore': value,
                'expiresAt': record['expires']}
    reference = str(int(p['refrenceCode']))
    record = records.get(reference)
    if record is None or record['owner'] != national or record['group'] != session['group']:
        raise denied()
    purpose = 'facility-score:' + reference
    if op == 'send_facility_score_otp':
        require(record['expires'] > now() and record['result'] is None, 'درخواست امتیاز منقضی یا نهایی شده است')
        sim.issue_otp(s, session, purpose)
        return {'simulationOnly': True, 'refrenceCode': p['refrenceCode'], 'sent': True}
    if op == 'verify_facility_score_otp':
        signature = digest(json.dumps(p, sort_keys=True, separators=(',', ':')))
        if record['result'] is not None:
            require(record['signature'] == signature, 'مرجع قبلاً با ورودی دیگری نهایی شده است')
            return record['result']
        require(record['expires'] > now(), 'مرجع امتیاز منقضی شده است')
        require(scores[record['source']] == record['mainScore'] and scores[record['source']] >= record['amount'],
                'امتیاز تغییر کرده است؛ استعلام جدید لازم است')
        sim.verify_otp(s, session, purpose, p['otpCode'])
        scores[record['source']] -= record['amount']
        s['users'][record['target']]['_v21']['facility_scores'][record['destination']] += record['amount']
        record['result'] = {'simulationOnly': True, 'refrenceCode': p['refrenceCode'],
                            'transferredScore': record['amount']}
        record['signature'] = signature
        return record['result']
    raise RuntimeError('Missing facility-score operation')
