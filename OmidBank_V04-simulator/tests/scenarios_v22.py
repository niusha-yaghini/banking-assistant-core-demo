"""All 17 Part-4 operations over the same encrypted HTTP caller.

All identifiers/service IDs/payment grants below are EXPLICIT SYNTHETIC fixtures,
not values inferred from the bank contract. No real payment or fund settlement.
"""
from bank_api.contracts import OPERATIONS
from scenarios import N, OTP
from scenarios_v21 import login_as, balance
NEW = {n for n,o in OPERATIONS.items() if o.get('introduced_in')=='2.2.0'}
FUND='SIM-FUND-1'

def sejam(call, funds=None):
    call('get_sejam_token',{'nationalCode':N})
    call('check_sejam_token',{'sejamToken':OTP,'fundSeoRegisterNumbers':funds or [FUND]})

def validate_request(call,kind=2,value=100000,fund=FUND):
    return call('validate_investment_request',{'fundSeoRegisterNo':fund,'requestAmount':value,'investmentRequestType':kind})

def appeals_args(**updates):
    return {'pageNumber':1,'pageSize':10,'fromDate':'','toDate':'','fromConfirmDate':'','toConfirmDate':'',
        'fundSeoRegisterNoList':[FUND],'type':[],'status':[],'sortFields':{},**updates}

def turnover_args(**updates):
    return {'fundSeoRegisterNo':FUND,'fromDate':'','toDate':'','pageNumber':1,'pageSize':10,**updates}

def plate_args(**updates):
    return {'left':12,'alphabet':'ب','mid':341,'right':67,'name':'خودروی مصنوعی','ownerNationalCode':N,
        'ownerPhoneNumber':'09000000001',**updates}

def payment_args(**updates):
    return {'paymentToken':'SIM-PART4-INVESTMENT-1','serviceType':91001,'payId':FUND,'amount':100000,
        'extraData':'',**updates}

def run_part4(call):
    login_as(call)
    before=balance(call)
    active=call('get_active_investment_funds',{})
    assert len(active)==2 and active[0]['id']==FUND
    assert call('get_investment_fund_details',{'fundRegisterCode':active[0]['fundRegisterCode']})==active[0]
    sejam(call,[f['id'] for f in active])
    profile=call('get_investment_profile',{'fundSeoRegisterNoList':[FUND]})[0]
    assert profile['remainingUnit']==900 and profile['guaranteeCount']==100
    investor=call('get_investor_info',{'fundSeoRegisterNoList':[FUND]})[0]
    assert investor['nationalCode']==N and investor['remainingWithGuaranteeAndRequest']==1000
    assert profile['remainingWithGuaranteeAndRequest']==10000000  # value != units
    assert call('get_investment_appeals',appeals_args())['totalItemCount']==0
    turnover=call('get_investment_turnover',turnover_args())
    assert turnover['totalItemCount']==1 and turnover['items'][0]['basketId']==0
    assert call('get_investment_turnover',turnover_args(basketId=None))==turnover
    assert call('get_investment_turnover',turnover_args(basketId=99))['totalItemCount']==0
    validate_request(call)
    redemption=call('register_investment_redemption',{'fundSeoRegisterNo':FUND,'count':10})
    appeals=call('get_investment_appeals',appeals_args(type=['Redemption'],status=['Pending']))
    assert appeals['totalItemCount']==1 and str(appeals['items'][0]['id'])==redemption['requestId']
    assert appeals['items'][0]['amount']==0 and appeals['items'][0]['count']==10
    assert call('get_investment_profile',{'fundSeoRegisterNoList':[FUND]})[0]['remainingUnit']==890
    assert call('get_investment_turnover',turnover_args())==turnover  # still no settled redemption
    validate_request(call,kind=1)
    link=call('generate_payment_url',payment_args())
    assert link['url'].startswith('https://payments.example.invalid/simulator/')
    assert call('generate_payment_url',payment_args())==link
    assert call('add_car_plate',plate_args()) is True
    plates=call('get_car_plates',{})
    assert len(plates)==1 and plates[0]['lastDateInquiry'] is None
    ident=plates[0]['id']
    assert call('update_car_plate',plate_args(id=ident,name='نام ویرایش‌شده')) is True
    detail=call('get_car_plate_detail',{'id':ident})
    assert detail['name']=='نام ویرایش‌شده' and detail['items']==[]
    toll=call('inquiry_freeway_tolls',{'plateNumber':'12-ب-341-67'})
    assert set(toll)=={'TotalBill','LockedByPolice','Date','InqueryId'} and toll['TotalBill']==150000
    toll_link=call('generate_payment_url',payment_args(paymentToken='SIM-PART4-TOLL-1',serviceType=91002,
        payId=toll['InqueryId'],amount=toll['TotalBill']))
    assert toll_link['url'].startswith('https://payments.example.invalid/simulator/') and toll_link!=link
    assert call('delete_car_plate',{'id':ident})=={}
    assert call('get_car_plates',{})==[]
    assert balance(call)==before  # no bank debit, redemption payout or assumed settlement
