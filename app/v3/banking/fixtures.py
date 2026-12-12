"""Independent read-only bank seed adapted from V2 NORMAL fixture values.

No V2 imports, no real identifiers or credentials. Demo owners have identical
initial synthetic amounts but distinct, owner-bound opaque references.
"""
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from .ports import BankingReader
from ..security.context import AccessDenied, SecurityContext
from .contracts import validate_result

PERMISSION = frozenset({'mock_banking.read'})
ENTITIES = ('customer','accounts','cards','transactions','loans','installments')


def authorize(context):
    context.require_access(context.scope, permissions=PERMISSION)
    if context.environment!='MOCK':
        raise AccessDenied('ACCESS_DENIED')


def make_snapshot(context, as_of, *, version=1):
    authorize(context)
    if version not in (1,2,3,4,5): raise ValueError("Unknown fixture version")
    prefix=sha256(('m04:'+context.customer_id).encode()).hexdigest()[:16]
    def ref(kind,suffix): return f'{kind}-{prefix}-{suffix}'
    accounts=[{'account_id':ref('acct',suffix),'alias':alias,'balance_rial':balance,
               'balance_toman':balance//10,'status':'ACTIVE'}
              for suffix,alias,balance in [('main','حساب اصلی',250_000_000),('salary','حساب حقوق',120_000_000),('savings','حساب پس انداز',800_000_000)]]
    loans=[{'loan_id':ref('loan',suffix),'alias':alias,'remaining_debt_rial':debt,'remaining_debt_toman':debt//10}
           for suffix,alias,debt in [('marriage','وام ازدواج',1_200_000_000),('housing','وام مسکن',4_500_000_000)]]
    cards=[{'card_id':ref('card',suffix),'account_id':a['account_id'],'alias':alias,
            'masked_reference':f'SYN-****-{i+1:02d}','status':'ACTIVE'}
           for i,(a,suffix,alias) in enumerate(zip(accounts,['main','salary','savings'],['کارت اصلی','کارت حقوق','کارت پس انداز']))]
    transactions=[]
    for i in range(12):
        a=accounts[i%3];amount=100_000+i*83_790
        transactions.append({'transaction_id':ref('txn',chr(97+i)),'account_id':a['account_id'],
            'date':(as_of-timedelta(days=i*5)).isoformat(),'direction':'CREDIT' if i%2==0 else 'DEBIT',
            'amount_rial':amount,'amount_toman':amount//10})
    if version==5:
        # 90 rows, bounded by the existing 100-row ledger contract.
        transactions=[]
        for offset in range(30):
            for index,a in enumerate(accounts):
                direction='DEBIT' if offset%2==0 else 'CREDIT'
                category_index=(offset//2)%3 if offset else 2
                amount=(1+((offset*17+index*11)%23))*250_000
                transactions.append({'transaction_id':ref('txn',f'v5_{offset}_{index}_{category_index}'),
                    'account_id':a['account_id'],'date':(as_of-timedelta(days=offset)).isoformat(),
                    'direction':direction,'amount_rial':amount,'amount_toman':amount//10})
    installments=[]
    for loan,amounts in zip(loans,[(30_000_000,30_000_000,1_170_000_000),(70_000_000,4_430_000_000)]):
        for i,amount in enumerate(amounts):
            paid=loan is loans[0] and i==0;due=as_of+timedelta(days=(i-1)*30)
            installments.append({'installment_id':ref('inst',('m' if loan is loans[0] else 'h')+chr(97+i)),
                'loan_id':loan['loan_id'],'amount_rial':amount,'amount_toman':amount//10,'due_date':due.isoformat(),
                'status':'PAID' if paid else 'OVERDUE' if due<as_of else 'UNPAID'})
    if version==2:
        # New generation only: older customer snapshots remain valid and unchanged.
        installments=[]
        schedules=[(30,30,60,180,120,100,100,150,150,200,200),
                   (70,70,100,350,400,500,500,550,600,700,900)]
        for loan,amounts in zip(loans,schedules):
            for i,millions in enumerate(amounts):
                amount=millions*1_000_000; due=as_of+timedelta(days=(i-5)*30)
                installments.append({'installment_id':ref('inst',('m' if loan is loans[0] else 'h')+f'v2{i}'),
                    'loan_id':loan['loan_id'],'amount_rial':amount,'amount_toman':amount//10,'due_date':due.isoformat(),
                    'status':'PAID' if i<3 else 'OVERDUE' if due<as_of else 'UNPAID'})
            assert sum(r['amount_rial'] for r in installments if r['loan_id']==loan['loan_id'] and r['status']!='PAID')==loan['remaining_debt_rial']
    if version in (3,4,5):
        installments=[]
        # Keep v3 immutable; v4 adds affordable, borderline and unaffordable examples.
        schedules=([(30,30,100,200,300,600),(70,70,200,800,1500,2000)] if version==3 else
                   [(1,8,5,45,250,900),(3,20,15,85,650,3750)])
        for loan,amounts in zip(loans,schedules):
            for i,millions in enumerate(amounts):
                amount=millions*1_000_000; due=as_of+timedelta(days=(i-3)*30)
                installments.append({'installment_id':ref('inst',('m' if loan is loans[0] else 'h')+f'v{min(version,4)}{i}'),
                    'loan_id':loan['loan_id'],'amount_rial':amount,'amount_toman':amount//10,'due_date':due.isoformat(),
                    'status':'PAID' if i<2 else 'OVERDUE' if due<as_of else 'UNPAID'})
            assert sum(r['amount_rial'] for r in installments if r['loan_id']==loan['loan_id'] and r['status']!='PAID')==loan['remaining_debt_rial']
    data={'customer':[{'name':'مشتری نمونه یک','synthetic':True}],'accounts':accounts,'cards':cards,
          'transactions':transactions,'loans':loans,'installments':installments}
    snapshot={}
    for entity,rows in data.items():
        result={'status':'SUCCESS' if rows else 'EMPTY','source':'mock-banking-v1','entity':entity,
                'currency':'IRR','as_of':as_of.isoformat(),'items':rows,'count':len(rows)}
        if entity=='accounts':
            total=sum(a['balance_rial'] for a in rows)
            result['summary']={'total_balance_rial':total,'total_balance_toman':total//10}
        if entity=='transactions':
            result['coverage']={'from':(as_of-timedelta(days=29 if version==5 else 55)).isoformat(),'to':as_of.isoformat(),
                                'complete':False,'note':'Limited synthetic sample; not a full statement.'}
        snapshot[entity]=validate_result(entity,result)
    return snapshot


def select_entity(context,snapshot,entity,*,account_id=None,loan_id=None):
    authorize(context)
    if entity not in ENTITIES:
        raise AccessDenied('ACCESS_DENIED')
    if (account_id is not None and entity!='transactions') or (loan_id is not None and entity!='installments'):
        raise ValueError('INVALID_FILTER')
    if account_id is not None and account_id not in {a['account_id'] for a in snapshot['accounts']['items']}:
        raise AccessDenied('ACCESS_DENIED')
    if loan_id is not None and loan_id not in {a['loan_id'] for a in snapshot['loans']['items']}:
        raise AccessDenied('ACCESS_DENIED')
    result=snapshot[entity]
    rows=[r for r in result['items'] if (account_id is None or r.get('account_id')==account_id)
         and (loan_id is None or r.get('loan_id')==loan_id)]
    return validate_result(entity,{**result,'items':rows,'count':len(rows),'status':'SUCCESS' if rows else 'EMPTY'})


class MockBankingReader:
    """Explicit in-memory fixture for deterministic tests; not production fallback."""
    def __init__(self,as_of=None, *, version=1):
        self.as_of=as_of or datetime.now(timezone.utc).date()
        self.version=version

    async def snapshot(self,context):
        return make_snapshot(context,self.as_of,version=self.version)

    async def read(self,context,entity,*,account_id=None,loan_id=None):
        return select_entity(context,await self.snapshot(context),entity,account_id=account_id,loan_id=loan_id)
