"""User-scoped saved plates and explicit synthetic toll-provider fixtures.

Fines and tolls are distinct. No undocumented police/wallet operation is invented.
"""
from __future__ import annotations
import copy
from datetime import datetime,timezone
from ..errors import BankError
from ..simulator import now,require,token
from .state import plate_string

FIELDS=('left','alphabet','mid','right','name','ownerNationalCode','ownerPhoneNumber')

def plate(ext,national,ident):
    result=ext['plates'][national].get(ident)
    require(result is not None,'پلاک با این شناسه برای کاربر وجود ندارد')
    return result

def plate_key(p):return (p['left'],p['alphabet'],p['mid'],p['right'])

def validate_plate(p,plates,excluded=None):
    require(0<=p['left']<=99 and 0<=p['mid']<=999 and 0<=p['right']<=99,'تعداد ارقام بخش‌های پلاک معتبر نیست')
    require(all(isinstance(p[k],str) and p[k].strip() for k in ('alphabet','name','ownerNationalCode','ownerPhoneNumber')),'فیلد متنی پلاک نباید خالی باشد')
    require(not any(k!=excluded and plate_key(v)==plate_key(p) for k,v in plates.items()),'پلاک تکراری است')

def empty_detail(p):
    return {**{k:copy.deepcopy(p[k]) for k in FIELDS},'items':[],'isPaid':None,'lastDateInquiry':None,'totalAmount':None,'billID':'','paymentID':''}

def dispatch(sim,op,p,s,u,national,session):
    ext=s['v22'];plates=ext['plates'][national]
    if op=='add_car_plate':
        validate_plate(p,plates);ident='SIM-PLATE-'+str(sim.new_id(s))
        plates[ident]={'id':ident,**copy.deepcopy(p),'detail':empty_detail(p)}
        return True
    if op=='update_car_plate':
        old=plate(ext,national,p['id']);validate_plate(p,plates,p['id'])
        # A saved ID must never carry old fines after changing the actual plate/owner.
        reset=plate_key(old)!=plate_key(p) or old['ownerNationalCode']!=p['ownerNationalCode'] or old['ownerPhoneNumber']!=p['ownerPhoneNumber']
        detail=empty_detail(p) if reset else {**copy.deepcopy(old['detail']),**{k:p[k] for k in FIELDS}}
        plates[p['id']]={'id':p['id'],**{k:p[k] for k in FIELDS},'detail':detail}
        return True
    if op=='delete_car_plate':
        plate(ext,national,p['id']);del plates[p['id']];return {}
    if op=='get_car_plates':
        result=[]
        for ident,v in plates.items():
            detail=v['detail'];stamp=detail['lastDateInquiry']
            result.append({'id':ident,**{k:v[k] for k in FIELDS},'isPaid':detail['isPaid'],
                'lastDateInquiry':datetime.fromtimestamp(stamp,timezone.utc).isoformat() if stamp is not None else None,
                'dayLastInquiry':max(0,(now()-stamp)//86400) if stamp is not None else None,'totalAmount':detail['totalAmount']})
        return result
    if op=='get_car_plate_detail':return copy.deepcopy(plate(ext,national,p['id'])['detail'])
    if op=='inquiry_freeway_tolls':
        fixture=ext['toll_fixtures'].get(national,{}).get(p['plateNumber'])
        if fixture is None:raise BankError('برای این رشته پلاک، دادهٔ مصنوعی عوارض تعریف نشده است؛ قالب بانک حدس زده نمی‌شود',409,409)
        # Provider fixtures are explicitly owner-scoped; never expose another user's fixture.
        inquiry_id='SIM-TOLL-'+token()
        data={**copy.deepcopy(fixture),'InqueryId':inquiry_id}
        ext['toll_inquiries'][inquiry_id]={'owner':national,'group':session['group'],'plateNumber':p['plateNumber'],'data':data,'expires':now()+300}
        return data
    raise RuntimeError('Missing vehicle operation')
