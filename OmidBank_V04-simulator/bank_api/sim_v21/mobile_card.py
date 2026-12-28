from __future__ import annotations

from ..errors import BankError, denied
from ..simulator import require


def dispatch(sim, op, p, s, u, national, session):
    ext = u['_v21']
    if op == 'get_mobile_transfer_agreements':
        return 'SYNTHETIC ONLY: مقررات نمونه انتقال موبایلی؛ این متن مقررات بانک نیست.'
    if op == 'get_mobile_transfer':
        if p['mobileNumber'] != u['mobileNumber']:
            raise denied()
        binding = ext['mobile_transfer']
        if binding is None:
            return None
        d, _, _ = sim.account(s, binding['depositNumber'], national)
        c = next((c for c in u['cards'] if c['depositNumber'] == d['depositNumber']), None)
        result = sim.shape(op)
        result.update(mobileNumber=u['mobileNumber'], depositNumber=d['depositNumber'],
                      isActive=binding['active'], description='Synthetic mobile-transfer binding')
        info = result['depostInfo']
        for key in info:
            if key in d:
                info[key] = d[key]
        info.update(currency='IRR', openingDateSecond=0, openingDateMiladi='1970-01-01T00:00:00Z',
                    cardNumber=c['cardNumber'] if c else None,
                    cardExpireYear=c['_expireYear'] if c else None,
                    cardExpireMonth=c['_expireMonth'] if c else None,
                    cardTypeResponse=0, mobileTransfer=binding['active'], depositStatus=0,
                    cardStatus=c['state'] if c else 0, depositGroup=0,
                    depositStatusPersian='سپرده مصنوعی', cardStatusPersian='وضعیت آزمایشی',
                    depositGroupPersian='گروه آزمایشی')
        return result
    if op == 'change_mobile_transfer_active_state':
        d, _, _ = sim.account(s, p['depositNumber'], national)
        ext['mobile_transfer'] = {'depositNumber': d['depositNumber'], 'active': p['active']}
        return {'mobileNumber': u['mobileNumber'], 'depositNumber': d['depositNumber']}
    if op == 'change_mobile_transfer_deposit_number':
        d, _, _ = sim.account(s, p['depositNumber'], national)
        if ext['mobile_transfer'] is None:
            raise BankError('ابتدا انتقال موبایلی را تعریف کنید', 409, 409)
        ext['mobile_transfer']['depositNumber'] = d['depositNumber']
        return {}
    if op == 'send_card_status_otp':
        if p['mobileNumber'] != u['mobileNumber']:
            raise denied()
        sim.issue_otp(s, session, 'card-status')
        return {}
    if op == 'verify_card_status_otp':
        c, _, _ = sim.card(s, p['pan'], national)
        status = p['status']
        require(status in (0, 1), 'در شبیه‌ساز فقط false/0 و true/1 تعریف شده است')
        require(c['state'] in (0, 1), 'شبیه‌ساز وضعیت دائمی/نامشخص کارت را فعال نمی‌کند')
        sim.verify_otp(s, session, 'card-status', p['otp'])
        c['_temporary_blocked'] = not bool(status)
        c['state'] = 1 if status else 0  # Local convention, NOT a bank CardStatus enum assertion.
        return {'message': 'کارت آزمایشی فعال شد' if status else 'کارت آزمایشی موقتاً مسدود شد'}
    raise RuntimeError('Missing mobile/card operation')
