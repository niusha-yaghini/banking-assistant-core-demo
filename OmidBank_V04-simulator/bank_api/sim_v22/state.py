"""Additive simulator-only migration. Never overwrite earlier balances/sessions.

All funds, returns, holdings, plates and grants here are explicitly synthetic.
Service IDs 91001/91002 and the payment grants are NOT bank contract values.
"""
from __future__ import annotations
import copy
import time
from ..contracts import OPERATIONS,default_value
from ..store import digest

INVESTMENT_SERVICE=91001
TOLL_SERVICE=91002

def blank(op):return default_value(OPERATIONS[op]['data_schema'])
def make_fund(index):
    fund=blank('get_investment_fund_details')
    fund.update(id=f'SIM-FUND-{index}',fundRegisterCode=f'SIM-REG-{index}',fundName=f'صندوق مصنوعی {index} — فاقد ارزش واقعی',
        fundTypeTitle='Synthetic fund',minimumCapitalUnit=1,maximumCapitalUnit=100000,
        liquidityGurantor1='SIMULATED',liquidityGurantor2='SIMULATED',profitGurantor='SIMULATED',
        managerName='SIMULATED',investmentManager='SIMULATED',auditor='SIMULATED',custodian='SIMULATED',registrationManager='SIMULATED',
        profitPeriod=30,profitDay=1,publishDate='2026-01-01T00:00:00+03:30',startDate='2026-01-01T00:00:00+03:30',
        remainedUnit=100000,redemption=10000*index,issuance=10000*index,
        fileAddressStatute='https://funds.example.invalid/statute',fileAddressOmid='https://funds.example.invalid/prospectus',
        descriptionIssuance='Synthetic request only; no issuance/settlement',descriptionRedemption='Synthetic request only; no payout',
        contactUs='SIMULATED',iconUrl='https://funds.example.invalid/icon.png')
    fund['nav'].update(date='2026-01-01T00:00:00+03:30',cancelNav=10000*index,subscriptionNav=10000*index,
        statisticNav=10000*index,totalNetAssetValue=100000000,totalUnit=10000,totalInvestor=2,
        totalCancelUnit=0,totalSubscriptionUnit=10000,groupId=index)
    fund['setting'].update(startTimeIssuance='00:00:00',endTimeIssuance='23:59:59',startTimeRedemption='00:00:00',endTimeRedemption='23:59:59',
        activeDaysOfWeek=list(range(7)),minIssuanceAsset=1,maxIssuanceAsset=100000,minRedemptionAsset=1,maxRedemptionAsset=100000,
        maxPayPerIssuanceRequest=1000000000,updateTime='00:00:00',minimumAssets=0,annualReturn=None,checkMinimumAssets=False)
    fund['wageSettings']=[{'name':'SIM_ZERO_FEE','value':'0','description':'Synthetic zero fee only, not bank tariff'}]
    return fund

def plate_string(p):
    """Explicit DEMO representation; the bank's compact serialization is unknown."""
    return f'{p["left"]:02d}-{p["alphabet"]}-{p["mid"]:03d}-{p["right"]:02d}'

def migrate(state):
    if 'v22' in state:return False
    now=int(time.time())
    ext={'schema':1,'funds':{f'SIM-FUND-{i}':make_fund(i) for i in (1,2)},
        'positions':{},'sejam':{},'validations':{},'appeals':{},'turnover':{},
        'plates':{},'toll_fixtures':{},'toll_inquiries':{},'payment_grants':{},'payment_links':{}}
    for national,u in state['users'].items():
        ext['positions'][national]={f'SIM-FUND-{i}':{'totalUnits':1000,'guaranteedUnits':100,'pendingUnits':0} for i in (1,2)}
        ext['sejam'][national]=[];ext['plates'][national]={};ext['turnover'][national]={}
        for i in (1,2):
            ext['turnover'][national][f'SIM-FUND-{i}']=[{'voucherDate':'2026-01-01','description':'SYNTHETIC opening investment balance; no bank debit',
                'debitor':0,'creditor':10000000*i,'accountBalance':10000000*i,'basketId':0,'basketName':'SIMULATED'}]
        for service,pay_id,label,amount in ((INVESTMENT_SERVICE,'SIM-FUND-1','INVESTMENT',100000),):
            raw=f'SIM-PART4-{label}-{u["id"]}'
            ext['payment_grants'][digest(raw)]={'owner':national,'serviceType':service,'payId':pay_id,'amount':amount,
                'expires':now+3600,'group':None,'result':None,'fixtureOnly':True}
        # Synthetic provider fixture, not an automatically registered real vehicle.
        fixture_plate={'left':12,'alphabet':'ب','mid':340+u['id'],'right':67}
        ext['toll_fixtures'][national]={plate_string(fixture_plate):{'TotalBill':150000,'LockedByPolice':False,'Date':now}}
        raw=f'SIM-PART4-TOLL-{u["id"]}'
        ext['payment_grants'][digest(raw)]={'owner':national,'serviceType':TOLL_SERVICE,'payId':None,'amount':150000,
            'plateNumber':plate_string(fixture_plate),'expires':now+3600,'group':None,'result':None,'fixtureOnly':True}
    state['v22']=ext
    return True
