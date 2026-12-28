"""Synthetic, contract-shaped fixtures. Never replay opening postings on an existing DB."""
from datetime import datetime, timezone
from time import time
import json
from .store import password_hash, password_matches, digest
from .contracts import OPERATIONS, default_value, validate

MARKER = '_omidbank_rich_seed_v1'
# End of Esfand 1412; public expireDate is an epoch, not the two-digit year.
EXPIRY = int(datetime(2034, 3, 20, 20, 29, 59, tzinfo=timezone.utc).timestamp())

def credentials(state, fixture):
    if not fixture or fixture.get('simulationOnly') is not True or fixture.get('richDemoSeed') != 1:
        return False
    changed = False
    for u in state['users'].values():
        for c in u['cards']:
            if not password_matches('1234', c['_cvv_hash']):
                c['_cvv_hash'] = password_hash('1234'); changed = True
            for key, value in (('_expireYear','12'),('_expireMonth','12'),('expireDate',EXPIRY)):
                if c[key] != value: c[key] = value; changed = True
    return changed

def install(state, fixture, fresh, *, include_postings=True):
    if not fixture or fixture.get('simulationOnly') is not True or fixture.get('richDemoSeed') != 1 or MARKER in state:
        return False
    # Existing customer state is never re-seeded. A separate fresh volume gives a full demo.
    state[MARKER] = {'profile':'omid-rich-v1','applied':bool(fresh)}
    if not fresh: return True
    if len(state['users']) != 2 or any(len(u['deposits']) != 2 for u in state['users'].values()):
        raise ValueError('Rich seed requires the two declared synthetic customers and accounts')
    from .sim_v21.state import new_cheque, receiver
    from .sim_v21 import gift
    from .sim_v22.state import make_fund, plate_string
    from .sim_v22.vehicles import empty_detail
    from .sim_v22.investment import brief
    from .simulator import Simulator
    now = int(time()); v21=state['v21']; v22=state['v22']
    def allocate():
        ident=state['next_id'];state['next_id']+=1;return ident
    def posting(owner, src, dest, dest_owner, value, kind, description, days, fee=0):
        tid=allocate(); stamp=now-days*86400
        src['balance']-=value+fee;src['availableBalance']-=value+fee
        if dest:dest['balance']+=value;dest['availableBalance']+=value
        record=dict(id=tid,owner=owner,source=src['depositNumber'],destination=dest['depositNumber'] if dest else '',
            sourceIban=src['depositIban'],destinationIban=dest['depositIban'] if dest else '',amount=value,fee=fee,
            debitAmount=value+fee,kind=kind,sourceCard='',tracker=f'SIM-RICH-{tid}',timestamp=stamp,
            created=datetime.fromtimestamp(stamp,timezone.utc).isoformat(),description=description,payId='',transfer_id=tid)
        state['transactions'][str(tid)]=record
        Simulator._append_ledger(state,record,src,dest,dest_owner)
        return tid
    # Names are product-inspired; fund numbers, prices, returns and all holdings are synthetic.
    v22['funds']['SIM-FUND-3']=make_fund(3)
    for i,name,kind in ((1,'گنجینه امید ایرانیان','درآمد ثابت'),(2,'زر افشان امید ایرانیان','طلا'),(3,'بازر','صندوق آزمایشی')):
        f=v22['funds'][f'SIM-FUND-{i}'];f.update(fundName=name+' — آزمایشی',fundTypeTitle=kind+' — آزمایشی',
            dailyReturn=0.1*i,weeklyReturn=0.5*i,monthlyReturn=1.2*i,annualReturn=12.0*i,quarterReturn=3.0*i,
            semiYearly=6.0*i,overallReturn=15.0*i)
        f['nav']['date']=datetime.fromtimestamp(now,timezone.utc).isoformat()
        f['nav']['totalNetAssetValue']=f['nav']['totalUnit']*f['nav']['statisticNav']
        validate(OPERATIONS['get_investment_fund_details']['data_schema'],f)
    users=list(state['users'].items())
    for n,u in users:
        i=u['id']; a,b=u['deposits'][:2]; other_n,other=next((x for x in users if x[0]!=n))
        u['customerInfo'].update(cityName='تهران' if i==1 else 'کرج',address='نشانی مصنوعی برای آزمون',
            postCode=f'000000000{i}',email=f'demo{i}@example.invalid',customerNumber=f'C{i}')
        u['_v21']['facility_scores']={a['depositNumber']:25000*i,b['depositNumber']:8500*i}
        u['_v21']['selected_recipients'][other_n]=receiver(state,other_n)
        # Do not silently grant Sejam. The user must verify before viewing holdings.
        for j in (1,2,3):
            ident=f'SIM-FUND-{j}';f=v22['funds'][ident];units=(400+350*j)*i if not (i==2 and j==3) else 0
            v22['positions'][n][ident]={'totalUnits':units,'guaranteedUnits':50*j if units else 0,'pendingUnits':0}
            # Three coherent opening-period postings, unrelated to current bank account balances.
            v22['turnover'][n][ident]=[]; running=0
            for days,count in ((95,units//2),(62,units//4),(30,units-units//2-units//4)):
                if not count:continue
                value=int(f['redemption'])*count;running+=value
                v22['turnover'][n][ident].append(dict(voucherDate=datetime.fromtimestamp(now-days*86400,timezone.utc).date().isoformat(),
                    description='صدور تاریخی مصنوعی؛ بدون برداشت بانکی',debitor=0,creditor=value,accountBalance=running,basketId=0,basketName='سبد آزمایشی'))
        # Pending redemption is a reserved quantity, not a credit or a bank debit.
        ident='SIM-FUND-2';f=v22['funds'][ident];rid=allocate();count=20*i
        record=default_value(OPERATIONS['get_investment_appeals']['data_schema']['properties']['items']['items'])
        record.update(id=rid,nationalCode=n,typeName='ابطال — مصنوعی',typeCode=2,typeKey='Redemption',
            stateName='در انتظار تأیید — مصنوعی',stateKey='Pending',stateCode=0,amount=0,count=count,
            formSerial=f'SIM-REDEMPTION-{rid}',requestDate=datetime.fromtimestamp(now-86400,timezone.utc).isoformat(),
            confirmDate='',navDate='',navValue=0,fundSeoRegisterNumber=None,receivingBranchId=0,branchId=0,userName=u['userName'],fund=brief(f))
        validate(OPERATIONS['get_investment_appeals']['data_schema']['properties']['items']['items'],record)
        v22['appeals'][str(rid)]={'owner':n,'fundId':ident,'data':record,'fixtureOnly':True,'estimatedAmount':count*f['redemption']}
        v22['positions'][n][ident]['pendingUnits']=count
        # Diverse cheques, with genuine local participants and no clearing effect.
        for j,st,days in ((4,'pending',14),(5,'accepted',-10),(6,'rejected',-30),(7,'returned',7),(8,'accepted',0),(9,'unused',0),(10,'accepted',32)):
            sayad=f'SIM-{i}-{j:04d}';c=new_cheque(sayad,n,a['depositNumber'],str(10000+i),str(j))
            if st!='unused':
                holder=other_n if st=='accepted' else n
                c.update(state=st,amount=10_000_000*j,dueDate=now+days*86400,description=f'چک آزمایشی {j}',reasonCode='1',
                    receivers=[receiver(state,n if st=='returned' else other_n)],holders=[holder],previous_holders=[n] if st!='returned' else [other_n],
                    acceptances={other_n:0 if st=='pending' else 1 if st=='rejected' else 2},revision=1,lastActionDate=now-86400,
                    history=[{'action':'seed','owner':n,'at':now-86400}])
                if st=='accepted':c['reminders'][n]={'enable':True,'dueDate':max(now,c['dueDate']-86400),'description':'یادآور آزمایشی'}
            v21['cheques'][sayad]=c
        # Three saved vehicles: mixed fine state, zero fines, never queried.
        for j, (left,letter,mid,right,label) in enumerate(((12,'ب',340+i,67,'خودروی شخصی'),(21,'ج',500+i,11,'خودروی دوم'),(31,'د',600+i,22,'خودروی بدون سابقه')),1):
            p=dict(left=left,alphabet=letter,mid=mid,right=right,name=label,ownerNationalCode=n,ownerPhoneNumber=u['mobileNumber'])
            detail=empty_detail(p);ident=f'SIM-SEED-PLATE-{i}-{j}'
            if j==1:
                for k, (city,typ,paid) in enumerate((('تهران','سرعت غیرمجاز',False),('کرج','توقف ممنوع',True),('قزوین','عبور از چراغ قرمز',None),('تهران','سرعت غیرمجاز',False)),1):
                    item=default_value(OPERATIONS['get_car_plate_detail']['data_schema']['properties']['items']['items'])
                    item.update(amount=k*500000,billID=f'SIM-BILL-{i}-{k}',paymentID=f'SIM-PAY-{i}-{k}',city=city,
                        dateTime=datetime.fromtimestamp(now-(k+1)*86400,timezone.utc).isoformat(),delivery='ثبت آزمایشی',hasImage=k%2==0,
                        location='موقعیت مصنوعی',officerIdentificationCode='',serialNumber=f'SIM-{i}-{k}',type=typ,typeCode=str(k),uniqueID=f'SIM-FINE-{i}-{k}',isPaid=paid)
                    detail['items'].append(item)
                detail.update(isPaid=False,lastDateInquiry=now-86400,totalAmount=sum(x['amount'] for x in detail['items']),billID=f'SIM-BILL-{i}',paymentID=f'SIM-PAY-{i}')
            elif j==2:detail.update(isPaid=True,lastDateInquiry=now-2*86400,totalAmount=0)
            validate(OPERATIONS['get_car_plate_detail']['data_schema'],detail)
            v22['plates'][n][ident]={'id':ident,**p,'detail':detail}
            v22['toll_fixtures'][n].setdefault(plate_string(p),{'TotalBill':0 if j==2 else 250000*i,'LockedByPolice':j==3,'Date':now})
    if not include_postings:
        return True
    # Six months of chronological local postings, including cross-user and known external recipients.
    # All debits include the exact fee, and matching recipient credits/ledger rows are generated together.
    from .external_destinations import KEY as EXTERNAL_KEY
    external = list(state[EXTERNAL_KEY]['entries'].values())
    for days in range(175, 0, -3):
        for n,u in users:
            other_n,other=next(x for x in users if x[0]!=n)
            a,b=u['deposits'][:2]; i=u['id']; j=(175-days)//3
            if j%5==0:
                posting(n,a,b,n,(j+2)*200000,'own','پس‌انداز آزمایشی',days)
            elif j%5==1:
                posting(n,b,a,n,(j+1)*100000,'own','برداشت از اندوخته آزمایشی',days)
            elif j%5==2:
                posting(n,a,other['deposits'][0],other_n,(j+1)*150000,'internal','انتقال داخلی آزمایشی',days,1700)
            elif j%5==3 and external:
                entry=external[(j+i)%len(external)]
                posting(n,a,entry['settlement'],entry['id'],(j+1)*100000,'paya','انتقال پایا آزمایشی',days,5000)
            else:
                posting(n,a,None,None,(j+1)*75000,'purchase','خرید روزمره آزمایشی',days)

    # Gift purchases are real local booked rows; no fabricated payment status disconnected from ledger.
    for n,u in users:
        other_n,other=next(x for x in users if x[0]!=n);a=u['deposits'][0]
        for j,(target,paid,value) in enumerate(((n,True,500000),(other_n,True,1000000),(other_n,False,2000000)),1):
            rid,ident=allocate(),allocate();card=gift.preview(dict(sourceDepositNumber=a['depositNumber'],amount=value,designId=j,packagingId=j,textId=j),{})['card']
            target_user=state['users'][target];rec=gift.preview({},dict(nationalCode=target,fullName=target_user['customerInfo']['customerFullName'],phoneNumber=target_user['mobileNumber'],donated=target!=n,city='تهران',province='تهران',address='نشانی مصنوعی',postalCode='0000000001',houseNumber='1',floor='1'))['receiver']
            sig=digest(json.dumps({'card':card,'receiver':rec},sort_keys=True,separators=(',',':')))
            row=dict(owner=n,requestId=rid,id=ident,tracker=f'SIM-GIFT-{rid}',card=card,receiver=rec,business_signature=sig,step=2 if paid else 1,result=None,verify_signature=None,created=now,pan=None)
            if paid:
                row['pan']=str(9000000000000000+ident);row['transactionId']=posting(n,a,None,None,card['totalPayment'],'gift_card','خرید کارت هدیه آزمایشی',0)
                row['result']=dict(pan=row['pan'],maxDeliveryDate=now+7*86400,fullAddress=gift.address(rec),currentStatus=2)
                # No valid OTP replay on a historical fixture.
                row['verify_signature']='seeded-no-replay'
            v21['gift_orders'][str(rid)]=row
    # Product labels only. Existing loan amounts and schedules are authoritative.
    for n,u in users:
        metadata=u.setdefault('_fixture',{}).setdefault('loans',{})
        for suffix,name in (('004','نگین امید — آزمایشی'),('005','نگین امید زرین — آزمایشی')):
            key=f'L{u["id"]}{suffix}'
            if key in metadata:
                metadata[key]['productName']=name
                metadata[key]['contractType']='قرض‌الحسنه'
    return True
