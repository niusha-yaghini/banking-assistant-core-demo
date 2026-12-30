"""Map only observed API values; no generated banking records."""
from datetime import datetime, timezone, date
from hashlib import sha256
from .client import Client
from .identity import for_owner
from app.v3.domain.banking.access import authorize, select_entity
from app.v3.domain.banking.contracts import validate_result
from app.v3.domain.calendar import jalali_to_date
from app.v3.application.ports.storage import StorageUnavailable
from app.v3.domain.security.context import AccessDenied

class OmidBankReader:
    def __init__(self,settings): self.settings=settings
    async def snapshot_with_metadata(self,context, *, private=None):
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
        meta.update(payment_dates={},financial_enabled=self.settings.financial_workflows_enabled,limits={}, loan_accounts={}, card_expiry={}, positions={})
        if private is not None:
            private.update(accounts={}, cards={}, guards={}, transactions={})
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
                    money('available',a['availableBalance'])
                    meta['available_balances'][aid]=a['availableBalance']
                    if private is not None: private['accounts'][aid]=a
                    if a['depositState']=='OPEN':
                        limits=await bank.call('get_transfer_limits',{'sourceDepositNumber':a['depositNumber']})
                        meta['limits'][aid]=limits['items']
                for c in (await bank.call('get_my_cards',{'nationalCode':identity['national_code']}))['items']:
                    cid=ref('card',c['cardNumber'])
                    if private is not None: private['cards'][cid]=c
                    meta['card_expiry'][cid]=c['expireDate']
                    rows['cards'].append({'card_id':ref('card',c['cardNumber']),'account_id':accounts[c['depositNumber']], 'alias':'کارت '+next(a['depositTitle'] for a in deposits if a['depositNumber']==c['depositNumber']), 'masked_reference':'SYN-****-'+c['cardNumber'][-2:],'status':'ACTIVE' if c['state']==1 else 'INACTIVE'})
                for number,aid in accounts.items():
                    for page in range(20):
                        data=await bank.call('get_categorized_transaction_report',{'depositNumber':number,'payId':'','description':'','pageSize':50,'pageNumber':page,'fromDate':0,'toDate':0,'actionType':None,'preDefinedDateSearch':None})
                        if data['depositNumber']!=number or data['currency']!='IRR': raise ValueError()
                        for t in data['items']:
                            debit,credit=int(t['bed']),int(t['bes']); tid=ref('txn',number+':'+t['docNumber'])
                            if (debit>0)==(credit>0): raise ValueError()
                            rows['transactions'].append({'transaction_id':tid,'account_id':aid,'date':date.fromisoformat(t['transactionDate']).isoformat(),'direction':'DEBIT' if debit else 'CREDIT',**money('amount',debit or credit)})
                            if private is not None: private['transactions'][tid]=t['docNumber']
                            event=t.get('eventTypeName')
                            meta['transaction_categories'][tid]=('TRANSFER' if event in ('own','card','internal','paya','pol','satna')
                                else 'INSTALLMENT' if event=='installment' else 'UNKNOWN')
                        if not data['hasMoreItem']:break
                    else: raise ValueError('Statement pagination limit')
                rows['transactions'].sort(key=lambda t:t['date'],reverse=True)
                loans=[]
                for page in range(20):
                    result=await bank.call('get_loan_list',{'pageNumber':page,'pageSize':50,'loanStateTypes':1})
                    loans.extend(result['loanListBeans'])
                    if len(loans)==result['totalRecord']: break
                else: raise ValueError('Loan pagination limit')
                for l in loans:
                    number=l['loanNumber']; lid=ref('loan',number)
                    detail=await bank.call('get_loan_detail',{'loanNumber':number,'hasDetail':True})
                    if detail['loanNumber']!=number or l['currency']!='IRR': raise ValueError()
                    meta['loan_accounts'][lid]=accounts.get(detail['depositNumber'])
                    title=l['LoanTypeTitle']
                    if sum(x['LoanTypeTitle']==title for x in loans)>1: title+=' · '+lid[-5:]
                    rows['loans'].append({'loan_id':lid,'alias':title,**money('remaining_debt',l['loanRemainder'])})
                    summary=await bank.call('get_installments',{'loanNumber':number,'pageNumber':0,'pageSize':50,'installmentType':1})
                    meta['loan_summaries'].append({'loan_id':lid,**{k:summary[k] for k in ('countOfPaid','countOfUnpaid','countOfMaturedUnpaid','totalPaidAmount','totalUnpaidAmount','totalMaturedUnpaidAmount')}})
                    loan_rows=list(summary['loanRows'])
                    for page in range(1,20):
                        if len(loan_rows)>=summary['totalRecord']: break
                        part=await bank.call('get_installments',{'loanNumber':number,'pageNumber':page,'pageSize':50,'installmentType':1})
                        if part['cbLoanNumber']!=number or part['totalRecord']!=summary['totalRecord']:
                            raise ValueError('Inconsistent installment page')
                        loan_rows.extend(part['loanRows'])
                    if summary['cbLoanNumber']!=number or len(loan_rows)!=summary['totalRecord']:
                        raise ValueError('Incomplete installment report')
                    schedule=await bank.schedule(number)
                    dated=schedule['availability']=='AVAILABLE'
                    if not dated:
                        schedule=await bank.extension('installments/rows',{'loan_number':number})
                    if schedule['availability']!='AVAILABLE' or schedule['complete'] is not True:
                        meta['unavailable'].append('installments');meta['unavailable_loans'].append(lid);continue
                    if (len(schedule['items'])!=summary['totalRecord'] or summary['totalRecord']!=l['payNumber']
                            or sum(i['outstanding_amount_irr'] for i in schedule['items'])!=l['loanRemainder']):
                        raise ValueError('Inconsistent loan observation')
                    for item in schedule['items']:
                        due=None
                        if dated:
                            y,m,d=map(int,item['due_date'].split('-'))
                            if item['calendar'] not in ('JALALI','GREGORIAN'): raise ValueError()
                            due=jalali_to_date(y,m,d) if item['calendar']=='JALALI' else date(y,m,d)
                        position=item['sequence' if dated else 'row_position']
                        key=item['installment_id'] if dated else 'row-'+str(position)
                        iid=ref('inst',number+':'+key)
                        meta['positions'][iid]=position
                        outstanding=item['outstanding_amount_irr']
                        if type(position) is not int or not 1<=position<=len(loan_rows):
                            raise ValueError('Unexpected installment position')
                        reported=loan_rows[position-1]
                        if (reported['unpaidAmount']!=outstanding or reported['payedAmount']!=item['paid_amount_irr']):
                            raise ValueError('Installment report changed')
                        paid=outstanding==0
                        if paid and reported['payDate']:
                            stamp=datetime.fromisoformat(reported['payDate'])
                            if stamp.tzinfo is not None:
                                meta['payment_dates'][iid]=stamp.astimezone(timezone.utc).date().isoformat()
                        if private is not None and not paid:
                            target=({'mode':'EXACT_TARGET','installment_id':key,'schedule_revision':schedule['schedule_revision']}
                                if dated else {'mode':'EXACT_SNAPSHOT_ROW','row_position':position,'snapshot_revision':schedule['snapshot_revision']})
                            private['guards'][iid]={**target,'schema_version':'simulator-installment-guard-'+('1' if dated else '2'),
                                'target_revision':item['target_revision'],'loan_number':number,'expected_outstanding_irr':outstanding,
                                'amount_irr':outstanding,'currency':'IRR'}
                        rows['installments'].append({'installment_id':iid,'loan_id':lid,
                            **money('amount',item['paid_amount_irr'] if paid else outstanding),
                            'due_date':due.isoformat() if due else None,
                            'status':'PAID' if paid else 'OVERDUE' if due and due<today else 'UNPAID'})
            snapshot={}
            for e,items in rows.items():
                if e!='customer' and len({r[{'accounts':'account_id','cards':'card_id','transactions':'transaction_id','loans':'loan_id','installments':'installment_id'}[e]] for r in items})!=len(items):
                    raise ValueError('Repeated identity across pages')
                result={'source':'omidbank-simulator-v1','entity':e,'currency':'IRR','as_of':today.isoformat(),'items':items,'count':len(items),'status':'SUCCESS' if items else 'EMPTY'}
                if e=='accounts':result['summary']=money('total_balance',sum(a['balance_rial'] for a in items))
                if e=='transactions':result['coverage']={'from':min((r['date'] for r in items),default=today.isoformat()),'to':today.isoformat(),'complete':False,'note':'API statement; bounded pagination.'}
                snapshot[e]=validate_result(e,result)
            return snapshot,meta
        except (ValueError,KeyError,TypeError,AttributeError): raise StorageUnavailable('OMIDBANK_MAPPING_FAILED') from None
    async def transaction_details(self, context, transaction_id):
        private={}
        data,_=await self.snapshot_with_metadata(context,private=private)
        raw=private['transactions'].get(transaction_id)
        if not raw or not raw.isascii() or not raw.isdecimal(): raise AccessDenied('ACCESS_DENIED')
        async with Client(self.settings,for_owner(self.settings,context.customer_id)) as bank:
            detail=await bank.call('get_transaction_detail',{'transactionId':int(raw)})
        values={i['key']:i['value'] for i in detail['items']}
        if (values.get('transactionId')!=raw or type(values.get('amount')) is not int
                or type(values.get('success')) is not bool):
            raise StorageUnavailable('OMIDBANK_RECEIPT_MISMATCH')
        row=next(t for t in data['transactions']['items'] if t['transaction_id']==transaction_id)
        return {'date':row['date'],'direction':row['direction'],'posted_rial':row['amount_rial'],
                'principal_rial':values['amount'],'success':values['success']}

    async def card_details(self, context, alias):
        from app.v3.domain.calendar import jalali_display
        data,meta=await self.snapshot_with_metadata(context)
        matches=[c for c in data['cards']['items'] if c['alias']==alias]
        if len(matches)!=1: raise AccessDenied('ACCESS_DENIED')
        card=matches[0]
        account=next(a for a in data['accounts']['items'] if a['account_id']==card['account_id'])
        expiry=datetime.fromtimestamp(meta['card_expiry'][card['card_id']],timezone.utc).date()
        return {'synthetic':True,'provider':'omidbank','alias':alias,'account_alias':account['alias'],
                'card_number':card['masked_reference'],'status':card['status'],'expiry':jalali_display(expiry.isoformat())}

    async def snapshot(self,context):
        data,meta=await self.snapshot_with_metadata(context)
        if meta['unavailable']: raise StorageUnavailable('OMIDBANK_INCOMPLETE_SCHEDULE')
        return data
    async def read(self,context,entity,*,account_id=None,loan_id=None):
        data,meta=await self.snapshot_with_metadata(context)
        if entity in meta['unavailable'] and (loan_id is None or loan_id in meta['unavailable_loans']): raise StorageUnavailable('OMIDBANK_INCOMPLETE_SCHEDULE')
        return select_entity(context,data,entity,account_id=account_id,loan_id=loan_id)
