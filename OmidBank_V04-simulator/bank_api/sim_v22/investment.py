"""Deterministic synthetic fund workflows; no money movement or real NAV settlement."""
from __future__ import annotations
import copy
import json
from datetime import datetime,time as day_time,timedelta,timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
from ..contracts import OPERATIONS,default_value
from ..errors import BankError,denied
from ..simulator import now,require,amount
from ..store import digest

TEHRAN=ZoneInfo('Asia/Tehran')
VALIDATION_TTL=120

def fund(ext,ident):
    result=ext['funds'].get(ident)
    require(result is not None,'صندوق در داده‌های مصنوعی شبیه‌ساز وجود ندارد')
    return result

def fund_list(ext,identifiers,national,*,verified=True):
    require(0<len(identifiers)<=20 and len(identifiers)==len(set(identifiers)),'فهرست صندوق‌ها باید غیرخالی و بدون تکرار باشد')
    selected=[fund(ext,i) for i in identifiers]
    if verified:require(set(identifiers)<=set(ext['sejam'][national]),'ابتدا تأیید سجام را برای صندوق‌های درخواستی انجام دهید')
    return selected

def position(ext,national,ident):return ext['positions'][national][ident]
def free_units(pos):return pos['totalUnits']-pos['guaranteedUnits']-pos['pendingUnits']

def current_fingerprint(f):
    return digest(json.dumps({'setting':f['setting'],'issuance':f['issuance'],'redemption':f['redemption'],'remainedUnit':f['remainedUnit']},sort_keys=True,separators=(',',':')))

def validation_key(session,ident,kind):return f'{session["group"]}:{ident}:{kind}'

def open_window(f,kind):
    current=datetime.fromtimestamp(now(),TEHRAN)
    settings=f['setting'];day=(current.weekday()+1)%7 # document: Sunday=0, Saturday=6
    require(day in settings['activeDaysOfWeek'],'درخواست خارج از روز فعال صندوق است')
    tail='Issuance' if kind==1 else 'Redemption'
    try:start=day_time.fromisoformat(settings['startTime'+tail]);end=day_time.fromisoformat(settings['endTime'+tail])
    except ValueError:raise BankError('تنظیم ساعت داده‌های مصنوعی نامعتبر است',409,409) from None
    current_time=current.time().replace(tzinfo=None)
    # Inclusive within-day windows; no invented overnight-window semantics.
    require(start<=end and start<=current_time<=end,'درخواست خارج از ساعت فعال صندوق است')

def indicative_amount(count,price):
    value=Decimal(str(price))*Decimal(count)
    require(value>0 and value==value.to_integral_value() and value<2**63,'مبلغ تخمینی شبیه‌ساز باید عدد صحیح مثبت ریال باشد')
    return int(value)

def business_check(ext,national,ident,kind,request_amount,*,count=None):
    f=fund_list(ext,[ident],national)[0];open_window(f,kind)
    value=amount(request_amount);price=Decimal(str(f['issuance' if kind==1 else 'redemption']))
    require(price.is_finite() and price>0,'قیمت مصنوعی صندوق نامعتبر است')
    units=Decimal(value)/price if count is None else Decimal(count)
    setting=f['setting'];pos=position(ext,national,ident)
    if kind==1:
        require(units>=setting['minIssuanceAsset'] and units<=setting['maxIssuanceAsset'],'تعداد واحد صدور خارج از محدوده مجاز است')
        require(units<=f['remainedUnit'],'تعداد واحد قابل صدور کافی نیست')
        require(value<=setting['maxPayPerIssuanceRequest'],'مبلغ بیش از سقف درخواست صدور است')
    else:
        require(units>=setting['minRedemptionAsset'],'تعداد واحد ابطال کمتر از حداقل است')
        maximum=setting['maxRedemptionAsset']
        require(maximum is None or units<=maximum,'تعداد واحد ابطال بیش از حداکثر است')
        require(units<=free_units(pos),'واحد قابل ابطال کافی نیست؛ وثیقه و درخواست‌های باز محاسبه شده‌اند')
        if setting['checkMinimumAssets'] and setting['minimumAssets'] is not None:
            require(Decimal(free_units(pos))-units>=setting['minimumAssets'],'حداقل دارایی باید حفظ شود')
    return f,value

def prior_validation(ext,national,session,ident,kind,value):
    record=ext['validations'].get(validation_key(session,ident,kind))
    if not record or record['owner']!=national or record['used'] or record['expires']<=now():
        raise BankError('اعتبارسنجی تازه و استفاده‌نشده برای همین صندوق و درخواست لازم است',409,409)
    if record['amount']!=value or record['fingerprint']!=current_fingerprint(fund(ext,ident)):
        raise BankError('مبلغ یا تنظیمات صندوق با اعتبارسنجی قبلی مطابقت ندارد؛ دوباره اعتبارسنجی کنید',409,409)
    return record

def profile(ext,national,f):
    result=default_value(OPERATIONS['get_investment_profile']['data_schema']['items']);pos=position(ext,national,f['id'])
    appeals=[v for v in ext['appeals'].values() if v['owner']==national and v['fundId']==f['id']]
    for key in result:
        if key in f:result[key]=copy.deepcopy(f[key])
    result.update(remainingUnit=free_units(pos),guaranteeCount=pos['guaranteedUnits'],
        remainingWithGuaranteeAndRequest=indicative_amount(pos['totalUnits'],f['redemption']) if pos['totalUnits'] else 0,
        requestForCancellationCount=len(appeals),cancelRequestInWaitCount=pos['pendingUnits'],
        fundSeoRegisterNo=f['id'],fundRegisterCode=f['fundRegisterCode'],fundSeoRegisterTitle=f['fundName'])
    return result

def investor(ext,national,u,f):
    result=default_value(OPERATIONS['get_investor_info']['data_schema']['items']);pos=position(ext,national,f['id'])
    total_requests=sum(v['owner']==national and v['fundId']==f['id'] for v in ext['appeals'].values())
    deposit=next(iter(u['deposits']),None)
    result.update(firstName=u['customerInfo']['firstName'],lastName=u['customerInfo']['lastName'],address='SYNTHETIC ADDRESS',
        remainingUnit=free_units(pos),guaranteeCount=pos['guaranteedUnits'],remainingWithGuarantee=pos['totalUnits']-pos['pendingUnits'],
        remainingWithGuaranteeAndRequest=pos['totalUnits'],remainingAmount=float(Decimal(free_units(pos))*Decimal(str(f['redemption']))),
        totalRequestCount=total_requests,requestForCancellationCount=total_requests,cancelRequestInWaitCount=pos['pendingUnits'],
        userName=u['userName'],fatherName='SIMULATED',sex='SIMULATED',idCardNo='SIMULATED',cardPlace='SIMULATED',
        nationalCode=national,birthDay='1990-01-01T00:00:00+03:30',tel='SIMULATED',mobile=u['mobileNumber'],
        rmail='demo@example.invalid',postalCode='SIMULATED',internetRequestPermission=True,
        fundSeoRegisterNo=f['id'],isFromSejam=True,bankAccountType=1,
        accountNumber=deposit['depositNumber'] if deposit else '',iban=deposit['depositIban'] if deposit else '',
        bankName='Synthetic Bank',bankCode='SIM',bankBranchName='Synthetic branch',bankBranchCode='SIM',bankLocation='SIMULATED',bankAccounts=[])
    return result

def brief(f):
    # Source schema is shared through the catalog; all unknown objects remain null.
    schema=OPERATIONS['get_investment_appeals']['data_schema']['properties']['items']['items']['properties']['fund']
    out=default_value(schema)
    out.update(id=f['id'],title=f['fundName'],abstract='SYNTHETIC ONLY',baseAddress='https://funds.example.invalid',
        websiteUrl='https://funds.example.invalid',priority=1,isVisible=True,seoRegisterNo=f['id'],apiVersion='SIM')
    for key in ('logoImage','logoImageThumbnail'):
        out[key].update(alternativeText='Synthetic fund',url=f['iconUrl'],fileName='icon',fileExtension='png',fileFullName='icon.png')
    return out

def page(items,p):
    number=p['pageNumber'];size=p['pageSize']
    require(number>=1 and 1<=size<=100,'شماره صفحه از ۱ و اندازه صفحه بین ۱ تا ۱۰۰ است؛ سیاست شبیه‌ساز')
    number=int(number);size=int(size);total=len(items);count=(total+size-1)//size;start=(number-1)*size
    selected=items[start:start+size]
    return {'items':copy.deepcopy(selected),'pageNumber':number,'pageSize':size,'totalPageCount':count,'totalItemCount':total,
        'hasNextPage':number<count,'hasPreviousPage':number>1,'isFirstPage':number==1,'isLastPage':number>=max(count,1),
        'firstItemOnPage':start+1 if selected else 0,'lastItemOnPage':start+len(selected) if selected else 0}

def date_value(value):
    try:
        value=datetime.fromisoformat(value)
        # ISO Gregorian only in this explicit local policy, not an undocumented Jalali conversion.
        require(1900<=value.year<=9998,'تاریخ شبیه‌ساز باید ISO میلادی باشد')
        return value.replace(tzinfo=TEHRAN) if value.tzinfo is None else value
    except (TypeError,ValueError):raise BankError('قالب تاریخ شبیه‌ساز ISO میلادی است') from None

def date_filter(items,field,start,end):
    lo=date_value(start) if start else None;hi=date_value(end) if end else None
    if lo and hi:require(lo<=hi,'ابتدای بازه تاریخ باید قبل از انتهای آن باشد')
    if hi and len(end)==10:hi=hi+timedelta(days=1)-timedelta(microseconds=1)
    if lo is None and hi is None:return items
    return [v for v in items if v[field] and (lo is None or date_value(v[field])>=lo) and (hi is None or date_value(v[field])<=hi)]

def dispatch(sim,op,p,s,u,national,session):
    ext=s['v22']
    if op=='get_sejam_token':
        sim.issue_otp(s,session,'part4:sejam');return {}
    if op=='check_sejam_token':
        identifiers=p['fundSeoRegisterNumbers'];fund_list(ext,identifiers,national,verified=False)
        sim.verify_otp(s,session,'part4:sejam',p['sejamToken'])
        ext['sejam'][national]=sorted(set(ext['sejam'][national])|set(identifiers));return {}
    if op=='get_active_investment_funds':return copy.deepcopy(list(ext['funds'].values()))
    if op=='get_investment_fund_details':
        found=next((f for f in ext['funds'].values() if f['fundRegisterCode']==p['fundRegisterCode']),None)
        require(found is not None,'کد ثبت صندوق مصنوعی یافت نشد؛ id جایگزین fundRegisterCode نیست')
        return copy.deepcopy(found)
    if op in ('get_investment_profile','get_investor_info'):
        funds=fund_list(ext,p['fundSeoRegisterNoList'],national)
        return [profile(ext,national,f) if op=='get_investment_profile' else investor(ext,national,u,f) for f in funds]
    if op=='validate_investment_request':
        ident=p['fundSeoRegisterNo'];kind=p['investmentRequestType']
        f,value=business_check(ext,national,ident,kind,p['requestAmount'])
        ext['validations'][validation_key(session,ident,kind)]={'owner':national,'amount':value,'fingerprint':current_fingerprint(f),'expires':now()+VALIDATION_TTL,'used':False}
        return {}
    if op=='register_investment_redemption':
        ident=p['fundSeoRegisterNo'];count=int(p['count']);require(count>0,'تعداد واحد باید مثبت باشد')
        f=fund(ext,ident);value=indicative_amount(count,f['redemption'])
        business_check(ext,national,ident,2,value,count=count)
        previous=prior_validation(ext,national,session,ident,2,value)
        request_id=sim.new_id(s);record=default_value(OPERATIONS['get_investment_appeals']['data_schema']['properties']['items']['items'])
        record.update(id=request_id,nationalCode=national,typeName='ابطال — مصنوعی',typeCode=2,typeKey='Redemption',
            stateName='در انتظار تأیید — مصنوعی',stateKey='Pending',stateCode=0,amount=0,count=count,
            formSerial=f'SIM-REDEMPTION-{request_id}',requestDate=datetime.fromtimestamp(now(),TEHRAN).isoformat(),
            confirmDate='',navDate='',navValue=0,fundSeoRegisterNumber=None,receivingBranchId=0,branchId=0,userName=u['userName'],fund=brief(f))
        ext['appeals'][str(request_id)]={'owner':national,'fundId':ident,'data':record,'fixtureOnly':True,'estimatedAmount':value}
        position(ext,national,ident)['pendingUnits']+=count;previous['used']=True
        return {'requestId':str(request_id)}
    if op=='get_investment_appeals':
        identifiers=p['fundSeoRegisterNoList'];fund_list(ext,identifiers,national)
        require(set(p['type'])<={'Issuance','Redemption'} and set(p['status'])<={'Pending'},'کلید فیلتر در پروفایل مصنوعی تعریف نشده است')
        items=[copy.deepcopy(v['data']) for v in ext['appeals'].values() if v['owner']==national and v['fundId'] in identifiers]
        items=[v for v in items if (not p['type'] or v['typeKey'] in p['type']) and (not p['status'] or v['stateKey'] in p['status'])]
        items=date_filter(items,'requestDate',p['fromDate'],p['toDate']);items=date_filter(items,'confirmDate',p['fromConfirmDate'],p['toConfirmDate'])
        scalar_fields={'id','nationalCode','typeName','typeCode','typeKey','stateName','stateKey','stateCode','amount','count','fixedWage','variableWage','formSerial','requestDate','confirmDate','navDate','navValue','receivingBranchId','branchId','userName'}
        sorting=p['sortFields'] or {'id':'asc'}
        for field,direction in reversed(list(sorting.items())):
            require(field in scalar_fields and isinstance(direction,str) and direction.lower() in ('asc','desc'),'فیلد یا جهت مرتب‌سازی مصنوعی نامعتبر است')
            items.sort(key=lambda row:row[field],reverse=direction.lower()=='desc')
        return page(items,p)
    if op=='get_investment_turnover':
        ident=p['fundSeoRegisterNo'];fund_list(ext,[ident],national)
        items=copy.deepcopy(ext['turnover'][national].get(ident,[]))
        if p.get('basketId') is not None:items=[i for i in items if i['basketId']==p['basketId']]
        items=date_filter(items,'voucherDate',p['fromDate'],p['toDate'])
        return page(items,p)
    raise RuntimeError('Missing investment operation')
