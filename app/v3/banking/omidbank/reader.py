"""Map only observed API values; no generated banking records."""
from datetime import datetime, timezone, date
from hashlib import sha256
from .client import Client
from .identity import for_owner
from ..fixtures import authorize, select_entity
from ..contracts import validate_result
from ...calendar import jalali_to_date
from ...storage.ports import StorageUnavailable
from ...security.context import AccessDenied

class OmidBankReader:
    def __init__(self,settings): self.settings=settings
    async def snapshot_with_metadata(self,context):
        authorize(context)
        identity=for_owner(self.settings,context.customer_id)
        today=datetime.now(timezone.utc).date()
        prefix=sha256(('m04:'+context.customer_id).encode()).hexdigest()[:16]
        def ref(kind,value): return f'{kind}-{prefix}-'+sha256(str(value).encode()).hexdigest()[:24]
        def money(base,n):
            if type(n)!=int or n<0 or n%10: raise ValueError('Unsupported money precision')
            return {base+'_rial':n,base+'_toman':n//10}
        rows={k:[] for k in ('customer','accounts','cards','transactions','loans','installments')}
        meta={'remote':True,'unavailable':[],'unavailable_loans':[], 'loan_summaries':[],'available_balances':{},'transaction_categories':{}}
        try:
            async with Client(self.settings,identity) as bank:
                profile=await bank.call('get_customer_info',{'nationalCode':identity['national_code']})
                if profile['nationalCode']!=identity['national_code']: raise ValueError()
                rows['customer'].append({'name':profile['customerFullName'],'synthetic':True})
                deposits=(await bank.call('get_customer_deposits'))['items']
                accounts={a['depositNumber']:ref('acct',a['depositNumber']) for a in deposits}
                for a in deposits:
                    aid=accounts[a['depositNumber']]
                    rows['accounts'].append({'account_id':aid,'alias':a['depositTitle'],**money('balance',a['balance']),'status':'ACTIVE' if a['depositState']=='OPEN' else 'INACTIVE'})
                    meta['available_balances'][aid]=a['availableBalance']
                for c in (await bank.call('get_my_cards',{'nationalCode':identity['national_code']}))['items']:
                    rows['cards'].append({'card_id':ref('card',c['cardNumber']),'account_id':accounts[c['depositNumber']], 'alias':'کارت '+next(a['depositTitle'] for a in deposits if a['depositNumber']==c['depositNumber']), 'masked_reference':'SYN-****-'+c['cardNumber'][-2:],'status':'ACTIVE' if c['state']==1 else 'INACTIVE'})
                for number,aid in accounts.items():
                    for page in range(20):
                        data=await bank.call('get_categorized_transaction_report',{'depositNumber':number,'payId':'','description':'','pageSize':50,'pageNumber':page,'fromDate':0,'toDate':0,'actionType':None,'preDefinedDateSearch':None})
                        for t in data['items']:
                            debit,credit=int(t['bed']),int(t['bes']); tid=ref('txn',number+':'+t['docNumber'])
                            if (debit>0)==(credit>0): raise ValueError()
                            rows['transactions'].append({'transaction_id':tid,'account_id':aid,'date':date.fromisoformat(t['transactionDate']).isoformat(),'direction':'DEBIT' if debit else 'CREDIT',**money('amount',debit or credit)})
                            meta['transaction_categories'][tid]='TRANSFER' if t.get('eventTypeName') in ('own','card','other','smart') else 'UNKNOWN'
                        if not data['hasMoreItem']:break
                    else: raise ValueError('Statement pagination limit')
                loans=await bank.call('get_loan_list',{'pageNumber':0,'pageSize':50,'loanStateTypes':1})
                if loans['totalRecord']!=len(loans['loanListBeans']): raise ValueError('Loan pagination limit')
                for l in loans['loanListBeans']:
                    number=l['loanNumber']; lid=ref('loan',number)
                    rows['loans'].append({'loan_id':lid,'alias':l['LoanTypeTitle']+' '+number,**money('remaining_debt',l['loanRemainder'])})
                    summary=await bank.call('get_installments',{'loanNumber':number,'pageNumber':0,'pageSize':50,'installmentType':1})
                    meta['loan_summaries'].append({'loan_id':lid,**{k:summary[k] for k in ('countOfPaid','countOfUnpaid','countOfMaturedUnpaid','totalPaidAmount','totalUnpaidAmount','totalMaturedUnpaidAmount')}})
                    schedule=await bank.schedule(number)
                    if schedule['availability']!='AVAILABLE' or not schedule['complete']:
                        meta['unavailable'].append('installments');meta['unavailable_loans'].append(lid);continue
                    for item in schedule['items']:
                        y,m,d=map(int,item['due_date'].split('-')); due=jalali_to_date(y,m,d) if item['calendar']=='JALALI' else date(y,m,d)
                        outstanding=item['outstanding_amount_irr']; paid=outstanding==0
                        rows['installments'].append({'installment_id':ref('inst',number+':'+item['installment_id']),'loan_id':lid,**money('amount',item['original_amount_irr'] if paid else outstanding),'due_date':due.isoformat(),'status':'PAID' if paid else 'OVERDUE' if due<=today else 'UNPAID'})
            snapshot={}
            for e,items in rows.items():
                result={'source':'omidbank-simulator-v1','entity':e,'currency':'IRR','as_of':today.isoformat(),'items':items,'count':len(items),'status':'SUCCESS' if items else 'EMPTY'}
                if e=='accounts':result['summary']=money('total_balance',sum(a['balance_rial'] for a in items))
                if e=='transactions':result['coverage']={'from':min((r['date'] for r in items),default=today.isoformat()),'to':today.isoformat(),'complete':False,'note':'API statement; bounded pagination.'}
                snapshot[e]=validate_result(e,result)
            return snapshot,meta
        except (ValueError,KeyError,TypeError,AttributeError): raise StorageUnavailable('OMIDBANK_MAPPING_FAILED') from None
    async def snapshot(self,context):
        data,meta=await self.snapshot_with_metadata(context)
        if meta['unavailable']: raise StorageUnavailable('OMIDBANK_INCOMPLETE_SCHEDULE')
        return data
    async def read(self,context,entity,*,account_id=None,loan_id=None):
        data,meta=await self.snapshot_with_metadata(context)
        if entity in meta['unavailable'] and (loan_id is None or loan_id in meta['unavailable_loans']): raise StorageUnavailable('OMIDBANK_INCOMPLETE_SCHEDULE')
        return select_entity(context,data,entity,account_id=account_id,loan_id=loan_id)
