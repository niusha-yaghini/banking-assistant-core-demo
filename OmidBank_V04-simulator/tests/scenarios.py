"""Protocol-agnostic, assertion-bearing end-to-end scenario for every documented operation.
Used through encrypted HTTP in isolated simulator tests.
All identifiers and credentials below are deliberately synthetic.
"""
import json
from pathlib import Path

def demo_password(username):
    fixture = Path(__file__).resolve().parents[1] / 'fixtures/customers.json'
    users = json.loads(fixture.read_text(encoding='utf-8'))['users']
    return next(u['password'] for u in users if u['userName'] == username)


N='0000000001';M='09000000001';PAN='0000000000001001';DEST='0000000000002001'
IBAN2='IR'+str(2001).zfill(24)
OTP='123456'

def login(call):
    call('get_token',{'nationalCode':N,'mobileNumber':M})
    return call('login_um',{'userName':'demo1','password':demo_password('demo1')})

def statement_args(**updates):
    return {'depositNumber':'D1001','payId':'','description':'','pageSize':20,'pageNumber':0,'fromDate':0,'toDate':0,'actionType':None,'preDefinedDateSearch':None,**updates}

def external_args(kind='paya',**updates):
    p={'destinationDepNum':IBAN2,'sourceDepNum':'D1001','description':'demo external','detailType':'1','transactionBillNumber':'DEMO-BILL','amount':111}
    p.update({'receiverName':'Demo','receiverLastName':'User 2'} if kind=='pol' else {'recieverName':'Demo','recieverlastName':'User 2'})
    p.update(updates);return p

def own_args(**updates):
    return {'sourceAccount':'D1001','sourceComment':'demo own','destinationAccount':'D1002','destinationComment':'demo credit','reasonCode':'1','amount':111,**updates}

def card_args(call,smart=False,**updates):
    if smart:
        v=call('validate_smart_transfer',{'sourceDepositNumber':'D1001','destinationNumber':DEST,'amount':111})
        ref=next(x['referenceNumber'] for x in v['items'] if x['transferType']==6)
    else:ref=call('inquiry_destination_card',{'nationalCode':N,'pan':PAN,'destinationPan':DEST})['referenceNumber']
    pay=call('get_withdraw_payment_token',{'nationalCode':N,'code':ref,'serviceId':7,'amount':111})
    otp={'pan':PAN,'destinationPan':DEST,'amount':111,'otpActionType':46,'cardAcceptorName':'LOCAL DEMO'}
    if not smart:otp['nationalCode']=N
    call('send_smart_harim_otp' if smart else 'send_harim_otp',otp)
    p={'pin':OTP,'cvv2':'123','expireYear':'09','expireMonth':'12','transactionToken':pay['transactionToken'],
       'referenceNumber':ref,'serviceId':7,'saveDestinationCard':True,'amount':111,'destinationCardName':'Demo 2','description':'demo card'}
    if smart:p.update(sourceCardNumber=PAN,destinationCardNumber=DEST,serviceCategoryId=0)
    else:p.update(nationalCode=N,pan=PAN,destinationPan=DEST)
    p.update(updates);return p

def run_all(call,*,password_profile=True,extra_workflows=None):
    """call automatically retains accessToken securely in its caller-side session, not in tool arguments."""
    login(call)
    ds=call('get_customer_deposits',{})['items'];start=ds[0]['balance']
    assert len(ds)==2 and ds[0]['depositNumber']=='D1001'
    cards=call('get_my_cards',{'nationalCode':N})['items'];assert cards[0]['cardNumber']==PAN
    assert not any(k.startswith('_') for c in cards for k in c)
    assert call('get_customer_info',{'nationalCode':N})['nationalCode']==N
    assert call('convert_card_number_to_iban',{'cardNumber':DEST})['iban']==IBAN2
    assert len(call('get_transfer_deposit_and_card_list',{'pan':PAN,'serviceType':1})['depositItems'])==2
    assert len(call('get_transfer_limits',{'sourceDepositNumber':'D1001'})['items'])==6
    assert call('get_categorized_transaction_report',statement_args())['items']==[]
    # Classic + smart card flows. Each retry must have exactly one debit.
    for smart in (False,True):
        p=card_args(call,smart);op='smart_card_transfer' if smart else 'card_transfer'
        paid=call(op,p);assert paid['transactionId']>0
        assert call(op,p)==paid
        assert call('get_transaction_detail',{'transactionId':paid['transactionId']})['items']
    # Internal transfer: inquiry -> confirmation/OTP -> application.
    p={'destinationDescription':'demo incoming','destinationDepositNumber':'D2001','sourceDescription':'demo internal','sourceDepositNumber':'D1001','amount':111}
    inquiry=call('transfer_to_other_step1',p)
    tracker=call('transfer_to_other_step2',{'transactionTransferId':inquiry['transactionTransferId']})['tracker']
    args={'tracker':tracker,'otp':OTP,'reasonCode':'1'}
    paid=call('transfer_to_other_step3',args);assert paid==call('transfer_to_other_step3',args)
    assert call('get_transfer_transaction',{'id':paid['transactionTransferId']})['amount']==111
    for kind in ('satna','paya','pol'):
        p=call(kind,external_args(kind));args={'tracker':p['tracker'],'otp':OTP,'reasonCode':'1'}
        result=call('approve_'+kind,args);assert result['transactionId']>0 and result['inquiry'] is False
        assert result==call('approve_'+kind,args)
    own=call('transfer_to_own',own_args());assert own['transactionId']
    assert call('get_transfer_transaction',{'id':own['transactionTransferId']})['destinationIban']=='IR'+str(1002).zfill(24)
    # Loan list, details, selection, automatic payment and saved-loan CRUD.
    loans=call('get_loan_list',{'pageNumber':0,'pageSize':20,'loanStateTypes':1});assert loans['totalRecord']==1
    assert loans['loanListBeans'][0]['LoanTypeTitle']
    rows=call('get_installments',{'loanNumber':'L1001','pageNumber':0,'pageSize':20,'installmentType':1});assert rows['totalUnpaidAmount']==9000
    assert call('get_loan_owner_info',{'loanNumber':'L2001'})['ssn']=='0000000002'
    assert call('get_loan_detail',{'loanNumber':'L1001','hasDetail':True})['depositNumber']=='D1001'
    assert call('set_loan_auto_payment',{'loanNumber':'L1001','depositNumber':'D1001'})['loanNumber']=='L1001'
    saved=call('add_installment_payment_other',{'title':'Demo family','loanNumber':'L2001'})
    assert len(call('get_installments_others',{})['items'])==1
    changed=call('update_installments_other',{'installmentsOtherId':saved['installmentsOtherId'],'title':'Renamed'})
    assert changed['title']=='Renamed'
    assert call('get_installments',{'loanNumber':'L2001','pageNumber':0,'pageSize':20,'installmentType':3})['totalRecord']==3
    call('delete_installments_other',{'installmentsOtherId':saved['installmentsOtherId']})
    assert call('get_installments_others',{})['items']==[]
    assert call('pay_installment',{'additionalDescription':'demo installment','loanNumber':'L1001','depositNumber':'D1001','amount':3000,'isOtherInstallment':False,'saveLoanNumber':False})['transactionId']>0
    rows=call('get_installments',{'loanNumber':'L1001','pageNumber':0,'pageSize':20,'installmentType':1})
    assert rows['totalUnpaidAmount']==6000 and rows['countOfPaid']==1
    final=call('get_customer_deposits',{})['items']
    assert final[0]['balance']==start-7*111-3000,final
    assert final[1]['balance']==start+111
    report=call('get_categorized_transaction_report',statement_args(actionType=1,pageSize=2))
    assert len(report['items'])==2 and report['hasMoreItem'] is True
    assert all(int(r['bed'])>0 and int(r['bes'])==0 for r in report['items'])
    if extra_workflows is not None:extra_workflows(call)
    # Credential changes are at end, and use scoped verified OTP tokens.
    call('send_username_change_otp',{})
    verified=call('verify_username_change_otp',{'otpCode':OTP})
    assert call('change_username',{'currentUsername':'demo1','newUsername':'demo1-renamed','token':verified['token']})['success']
    call('send_password_change_otp',{})
    verified=call('verify_password_change_otp',{'otpCode':OTP})
    if password_profile:
        assert call('change_password',{'currentUsername':demo_password('demo1'),'newUsername':'Demo-only-replaced-password!','token':verified['token']})['success']
    assert 'شبیه' in call('get_deactivation_agreements',{})
    call('send_deactivation_otp',{'mobileNumber':M})
    call('verify_deactivation_otp',{'otpCode':OTP})
