"""Deployed rich fixture integration over isolated encrypted HTTP."""
from contextlib import contextmanager
from pathlib import Path
import json
from fastapi.testclient import TestClient
from bank_api.config import Settings
from bank_api.crypto import seal,decode_response
from bank_api.store import StateStore,password_matches
from bank_api.rich_demo import EXPIRY
from bank_api.contracts import OPERATIONS
from standalone.server import application
from tests.test_operations import ScenarioCaller
from scenarios import statement_args
from scenarios_v21 import login_as
from scenarios_v22 import appeals_args,turnover_args,payment_args
from scripts.demo_payment_grant import issue
ROOT=Path(__file__).resolve().parents[1]
FIXTURE=ROOT/'fixtures/customers.json'
N='0000000001';N2='0000000002'

@contextmanager
def rich(tmp, *, seed='rich-v1', **kw):
    cfg=Settings(mode='simulator',api_key='rich-test-key-'+'x'*32,private_key_file=str(ROOT/'keys/simulator-private.pem'),database=str(tmp/'bank.sqlite3'),fixture_file=str(FIXTURE),allowed_hosts=('testserver',),crypto_layout='nonce-tag-ciphertext',transfer_profile='sepah-demo-v2',demo_seed_profile=seed,**kw)
    app=application(cfg)
    with TestClient(app) as http:
        a,b=[ScenarioCaller(http,cfg,'rich') for _ in range(2)]
        login_as(a,1);login_as(b,2)
        yield a,b,app.state.simulator.store

def balances(c):return {d['depositNumber']:d['balance'] for d in c('get_customer_deposits')['items']}

def proof(c,op,p,ref):
    tr={'operation_ref':ref,'phase_ref':'FINAL:0','payload_digest':'a'*64}
    h={'x-sophia-'+k.replace('_','-'):v for k,v in tr.items()}
    r,e=c.request(op,p,extra_headers=h);assert r.status_code==200 and e['isSuccess'],e
    r2,_=c.request(op,p,extra_headers=h);assert r2.status_code==409
    wire,key=seal({**tr,'request_nonce':'b'*32},c.public,c.cfg.crypto_layout)
    r=c.http.post('/__simulator/v1/operations/status',json=wire,headers={'X-Api-Key':c.cfg.api_key,'Authorization':'Bearer '+c.token,'X-Bank-National-Code':c.national})
    assert r.status_code==200,r.text
    result=decode_response(r.json(),key,c.cfg.crypto_layout,'encryptedData')
    assert result['outcome']=='SUCCEEDED' and result['effect_committed'] is True,result
    return e['data']

def test_all_four_cards_classic_and_smart(tmp_path):
    with rich(tmp_path) as (a,b,store):
        for c,d in ((a,b),(b,a)):
            cards=c('get_my_cards',{'nationalCode':c.national})['items']
            target=d('get_my_cards',{'nationalCode':d.national})['items'][0]
            for card in cards:
                assert card['expireDate']==EXPIRY
                source=card['cardNumber'];dest=target['cardNumber'];dep=card['depositNumber'];value=100000
                listing=c('get_transfer_deposit_and_card_list',{'pan':source,'serviceType':1})['depositItems']
                assert all(x['cardExpireYear']==x['cardExpireMonth']=='12' for x in listing)
                for smart in (False,True):
                    if smart:
                        q=c('validate_smart_transfer',{'sourceDepositNumber':dep,'destinationNumber':dest,'amount':value})
                        ref=next(x['referenceNumber'] for x in q['items'] if x['transferType']==6)
                    else:ref=c('inquiry_destination_card',{'nationalCode':c.national,'pan':source,'destinationPan':dest})['referenceNumber']
                    pay=c('get_withdraw_payment_token',{'nationalCode':c.national,'code':ref,'serviceId':7,'amount':value})
                    otp={'pan':source,'destinationPan':dest,'amount':value,'otpActionType':46,'cardAcceptorName':'LOCAL DEMO'}
                    if not smart:otp['nationalCode']=c.national
                    c('send_smart_harim_otp' if smart else 'send_harim_otp',otp)
                    p={'pin':'123456','cvv2':'1234','expireYear':'12','expireMonth':'12','transactionToken':pay['transactionToken'],'referenceNumber':ref,'serviceId':7,'saveDestinationCard':False,'amount':value,'destinationCardName':'Demo','description':'rich test'}
                    p.update({'sourceCardNumber':source,'destinationCardNumber':dest,'serviceCategoryId':0} if smart else {'nationalCode':c.national,'pan':source,'destinationPan':dest})
                    op='smart_card_transfer' if smart else 'card_transfer';before=balances(c);other=balances(d)
                    for bad in ({'cvv2':'123'},{'expireYear':'09'},{'expireMonth':'11'},{'pin':'654321'}):
                        r,e=c.request(op,{**p,**bad});assert r.status_code==400 and not e['isSuccess'],(bad,e)
                        assert balances(c)==before
                    result=c(op,p);assert c(op,p)==result
                    assert balances(c)[dep]==before[dep]-value-2600
                    assert balances(d)[target['depositNumber']]==other[target['depositNumber']]+value
                    assert c('get_transaction_detail',{'transactionId':result['transactionId']})['items']

def test_rich_seed_reads_and_reconciliation(tmp_path):
    with rich(tmp_path) as (a,b,store):
        s=store.snapshot();assert len(s['transactions'])==122 and len(s['ledger'])==218
        for c in (a,b):
            assert c('get_customer_info',{'nationalCode':c.national})['cityName']
            accounts=c('get_customer_deposits')['items'];loans=c('get_loan_list',{'pageNumber':0,'pageSize':100,'loanStateTypes':1})
            assert len(loans['loanListBeans'])>=4
            assert any('نگین امید' in x['LoanTypeTitle'] for x in loans['loanListBeans'])
            for d in accounts:
                rows=[];page=0
                while True:
                    r=c('get_categorized_transaction_report',statement_args(depositNumber=d['depositNumber'],pageSize=20,pageNumber=page));rows+=r['items']
                    if not r['hasMoreItem']:break
                    page+=1
                assert rows and int(rows[0]['balanceAmount'])==d['balance']
                for newer,older in zip(rows,rows[1:]):assert int(newer['balanceAmount'])==int(older['balanceAmount'])+int(newer['bes'])-int(newer['bed'])
            fs=c('get_active_investment_funds');assert len(fs)==3
            c('get_sejam_token',{'nationalCode':c.national});c('check_sejam_token',{'sejamToken':'123456','fundSeoRegisterNumbers':[f['id'] for f in fs]})
            for f in fs:assert c('get_investment_fund_details',{'fundRegisterCode':f['fundRegisterCode']})==f
            positions=c('get_investment_profile',{'fundSeoRegisterNoList':[f['id'] for f in fs]});assert len(positions)==3
            assert c('get_investment_appeals',appeals_args(fundSeoRegisterNoList=['SIM-FUND-2']))['totalItemCount']==1
            assert c('get_investment_turnover',turnover_args())['totalItemCount']==3
            plates=c('get_car_plates');assert len(plates)==3
            details=[c('get_car_plate_detail',{'id':p['id']}) for p in plates]
            assert sorted(len(d['items']) for d in details)==[0,0,4]
            assert len(c('get_gift_card_tags')['items'])==8
            assert len(c('get_gift_cards',{'step':2,'donated':True,'pageSize':20,'pageNumber':0})['items'])==2
            books=c('inquiry_cheque_book_list',{'depositNumber':accounts[0]['depositNumber']})['items'];assert books
            leaves=c('inquiry_cheque',{'depositNumber':accounts[0]['depositNumber'],'chequeBookNumber':str(books[0]['number'])})['items'];assert len(leaves)>=10
        src=a('get_customer_deposits')['items'][0]['depositNumber'];dst=b('get_customer_deposits')['items'][0]['depositNumber']
        before=a('get_facility_score_summary')['totalScore'];beforeb=b('get_facility_score_summary')['totalScore']
        score=a('get_facility_score')['items'][0]['mainScore']
        ref=a('inquiry_facility_score',{'sourceAccountNumber':src,'destinationNationalCode':N2,'destinationAccountNumber':dst,'mainScore':score,'transferScore':100})['refrenceCode']
        a('send_facility_score_otp',{'refrenceCode':ref});money=balances(a)
        proof(a,'verify_facility_score_otp',{'refrenceCode':ref,'otpCode':'123456'},'rich-score-test')
        assert a('get_facility_score_summary')['totalScore']==before-100 and b('get_facility_score_summary')['totalScore']==beforeb+100 and balances(a)==money
        order=next(x for x in store.snapshot()['v21']['gift_orders'].values() if x['owner']==N and x['step']==1)
        op='issue_gift_card';schema=OPERATIONS[op]['request_schema']
        card={k:v for k,v in order['card'].items() if k in schema['properties']['cardInformation']['properties'] and v is not None};card['requestId']=order['requestId']
        rec={k:v for k,v in order['receiver'].items() if k in schema['properties']['receiver']['properties'] and v is not None}
        p=a(op,{'cardInformation':card,'receiver':rec});assert p['requestId']==order['requestId']
        proof(a,'verify_gift_card_payment_otp',{'requestId':order['requestId'],'id':order['id'],'tracker':p['tracker'],'otp':'123456'},'rich-gift-test')
        assert balances(a)[src]==money[src]-order['card']['totalPayment']
        after=store.snapshot();reopened=StateStore(store.path,str(FIXTURE),'rich-v1').snapshot();assert reopened['transactions']==after['transactions'] and reopened['ledger']==after['ledger']

def test_fresh_payment_grants(tmp_path):
    import pytest
    with rich(tmp_path,payment_profile='demo-explicit-service-map') as (a,b,store):
        before=balances(a)
        a('get_sejam_token',{'nationalCode':N});a('check_sejam_token',{'sejamToken':'123456','fundSeoRegisterNumbers':['SIM-FUND-1']})
        for _ in range(2):
            g=issue(store,N,'investment_issuance',fund='SIM-FUND-1',amount=100000)
            a('validate_investment_request',{'fundSeoRegisterNo':'SIM-FUND-1','requestAmount':100000,'investmentRequestType':1})
            p=payment_args(paymentToken=g['paymentToken']);r,e=b.request('generate_payment_url',p);assert r.status_code==401
            url=a('generate_payment_url',p);assert url==a('generate_payment_url',p) and '.invalid/' in url['url']
        g=issue(store,N,'freeway_toll',plate='12-ب-341-67');toll=a('inquiry_freeway_tolls',{'plateNumber':'12-ب-341-67'})
        assert a('generate_payment_url',payment_args(paymentToken=g['paymentToken'],serviceType=g['serviceType'],payId=toll['InqueryId'],amount=toll['TotalBill']))['url']
        with pytest.raises(ValueError):issue(store,N,'freeway_toll',plate='31-د-601-22')
        assert balances(a)==before

def test_existing_db_upgrade_no_reseed(tmp_path):
    raw=json.loads(FIXTURE.read_text(encoding='utf-8'));raw.pop('richDemoSeed')
    for u in raw['users']:
        for c in u['cards']:c.update(_cvv2='123',_expireYear='09',_expireMonth='08')
    old=tmp_path/'old.json';old.write_text(json.dumps(raw));db=tmp_path/'old.sqlite3'
    s=StateStore(str(db),str(old),'baseline');before=s.snapshot()
    after=StateStore(str(db),str(FIXTURE),'rich-v1').snapshot()
    assert after['_omidbank_rich_seed_v1']['applied'] is False
    for k in ('transactions','ledger','v21','v22','next_id'):assert before[k]==after[k]
    for n,u in after['users'].items():
        assert u['deposits']==before['users'][n]['deposits'] and u['loans']==before['users'][n]['loans']
        assert all(password_matches('1234',c['_cvv_hash']) and c['_expireYear']==c['_expireMonth']=='12' for c in u['cards'])


def test_showcase_migrates_retained_balances_and_supports_both_customers(tmp_path):
    from bank_api.installment_schedule import project
    from bank_api.demo_v2 import MARKER

    with rich(tmp_path) as (_, _, store):
        before = store.snapshot()
    with rich(tmp_path, seed="rich-v2") as (one, two, store):
        saved = store.snapshot()
        assert saved[MARKER]["transactions"] > 0
        assert all(saved["transactions"][key] == value for key, value in before["transactions"].items())
        assert before["v21"]["gift_orders"] == saved["v21"]["gift_orders"]
        for caller in one, two:
            owner = caller.national
            family = next(p for p in caller("get_car_plates") if p["name"] == "خودروی خانواده")
            history = caller("get_car_plate_detail", {"id": family["id"]})
            assert history["ownerNationalCode"] == owner
            assert sum(x["amount"] for x in history["items"]) == history["totalAmount"]
            assert caller("inquiry_freeway_tolls", {"plateNumber": f'46-س-{family["mid"]}-44'})["TotalBill"] == 385_000
            caller("delete_car_plate", {"id": family["id"]})
            current = saved["users"][owner]
            for key, loan in before["users"][owner]["loans"].items():
                assert loan == current["loans"][key]
            assert all(project(saved, owner, key)["availability"] == "AVAILABLE" for key in current["loans"])
            assert caller("get_customer_info", {"nationalCode": owner})["cityName"]
            events = set()
            for account in caller("get_customer_deposits")["items"]:
                rows, page = [], 0
                while True:
                    data = caller("get_categorized_transaction_report", statement_args(
                        depositNumber=account["depositNumber"], pageSize=50, pageNumber=page))
                    rows.extend(data["items"])
                    if not data["hasMoreItem"]:
                        break
                    page += 1
                events.update(r["eventTypeName"] for r in rows)
                assert int(rows[0]["balanceAmount"]) == account["balance"]
                assert account["availableBalance"] > 20_000_000_000
                for new, old in zip(rows, rows[1:]):
                    assert int(new["balanceAmount"]) == int(old["balanceAmount"]) + int(new["bes"]) - int(new["bed"])
            assert {"salary", "purchase", "installment", "own", "bill"} <= events
        again = StateStore(store.path, str(FIXTURE), "rich-v2").snapshot()
        assert family["id"] not in again["v22"]["plates"][owner]
        for key in ("ledger", "transactions", "users", MARKER):
            assert saved[key] == again[key]
        assert one("inquiry_gift_card_postal_code", {"postalCode": "1000000002"})["city"] == "کرج"
        receiver = dict(nationalCode="0000100001", phoneNumber="09000010001",
                        fullName="علی رضایی", donated=True)
        request = {"orderPreview": {"card": None, "receiver": receiver}}
        assert one("update_gift_card_order_preview", request) == {}
        receiver["phoneNumber"] = "09000010002"
        response, _ = one.request("update_gift_card_order_preview", request)
        assert response.status_code != 200
