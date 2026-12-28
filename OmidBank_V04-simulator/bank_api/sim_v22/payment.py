"""Generate a NON-LIVE URL only with an explicitly enabled synthetic profile.

No paymentToken issuer/serviceType mapping/callback is specified in Part 4.
No existing transactionToken is automatically treated as a paymentToken.
"""
from __future__ import annotations
import json
from ..errors import BankError,denied
from ..simulator import now,token,amount,require
from ..store import digest
from .state import INVESTMENT_SERVICE,TOLL_SERVICE
from .investment import business_check,prior_validation

def dispatch(sim,op,p,s,u,national,session):
    if sim.settings.payment_profile!='demo-explicit-service-map':
        raise BankError('قرارداد serviceType و دریافت paymentToken تأیید نشده است؛ پروفایل مثبت فقط برای شبیه‌ساز صریح است',409,409)
    ext=s['v22'];grant=ext['payment_grants'].get(digest(p['paymentToken']))
    if not grant or grant['owner']!=national or not grant['fixtureOnly']:raise denied()
    if grant['group'] is not None and grant['group']!=session['group']:raise denied()
    require(grant['expires']>now(),'توکن پرداخت مصنوعی منقضی شده است')
    value=amount(p['amount'])
    require(value==grant['amount'] and p['serviceType']==grant['serviceType'],'مبلغ یا نوع خدمت با توکن پرداخت مصنوعی مطابقت ندارد')
    request_hash=digest(json.dumps({k:v for k,v in p.items() if k!='paymentToken'},sort_keys=True,separators=(',',':')))
    if grant['result'] is not None:
        if grant['requestHash']!=request_hash:raise BankError('توکن قبلاً برای درخواست دیگری استفاده شده است',409,409)
        return dict(grant['result'])
    previous=None
    if p['serviceType']==INVESTMENT_SERVICE:
        require(p['payId']==grant['payId'],'شناسه صندوق با توکن مصنوعی مطابقت ندارد')
        business_check(ext,national,p['payId'],1,value)
        previous=prior_validation(ext,national,session,p['payId'],1,value)
    elif p['serviceType']==TOLL_SERVICE:
        inquiry=ext['toll_inquiries'].get(p['payId'])
        if not inquiry or inquiry['owner']!=national or inquiry['group']!=session['group']:raise denied()
        require(inquiry['expires']>now(),'استعلام مصنوعی عوارض منقضی شده است')
        require(inquiry['plateNumber']==grant['plateNumber'],'پلاک با توکن مصنوعی مطابقت ندارد')
        require(not inquiry['data']['LockedByPolice'],'دادهٔ مصنوعی پلاک قفل‌شده است')
        require(inquiry['data']['TotalBill']==value,'مبلغ با دادهٔ صریح مصنوعی عوارض مطابقت ندارد')
    else:raise BankError('شناسه خدمت در پروفایل مصنوعی تعریف نشده است',409,409)
    ticket=token();result={'url':'https://payments.example.invalid/simulator/'+ticket}
    ext['payment_links'][digest(ticket)]={'owner':national,'group':session['group'],'serviceType':p['serviceType'],
        'payId':p['payId'],'amount':value,'created':now(),'status':'URL_ONLY_NOT_PAID','requestHash':request_hash,'fixtureOnly':True}
    grant.update(group=session['group'],result=result,requestHash=request_hash)
    if previous is not None:previous['used']=True
    # No balance changes, appeal issuance, fine settlement or wallet debits here.
    return dict(result)
