"""Fund the exact shortfall of one scoped installment, then pay it.

Only trusted bank data produces the amount in IRR. This is a fixed sequential
workflow, not a financial execution tool and not a model arithmetic result.
"""
from typing import Literal
from pydantic import model_validator
from ..contracts import Contract
from app.v3.application.ports.llm import ProviderError
from app.v3.domain.security.synthetic_text import safe_text
from app.v3.domain.financial.contracts import Alias, Plan, TransferMethod
from app.v3.domain.financial.domain import directory, find, MAX_AMOUNT_RIAL
from app.v3.domain.financial.transfer_slots import matching_aliases


class FundingRequest(Contract):
    funding_source_alias: Alias
    payment_account_alias: Alias
    loan_alias: Alias
    selector: Literal['FIRST_UNPAID'] = 'FIRST_UNPAID'
    transfer_method: TransferMethod | None = None

    @model_validator(mode='after')
    def aliases(self):
        for value in (self.funding_source_alias, self.payment_account_alias, self.loan_alias):
            if not safe_text(value) or any(c in value for c in '<>\r\n\t|'):
                raise ValueError('Invalid synthetic alias')
        return self


def schema(_):
    return {'type':'object','additionalProperties':False,
            'required':['funding_source_alias','payment_account_alias','loan_alias'],
            'properties':{'funding_source_alias':{'type':'string'},'payment_account_alias':{'type':'string'},
                          'loan_alias':{'type':'string'},'selector':{'enum':['FIRST_UNPAID']},
                          'transfer_method':{'enum':['INTERNAL','CARD_TO_CARD','INTERBANK']}}}


def resolve(request, bank, owner, text):
    """Resolve the earliest unpaid installment once. Never substitute a later one."""
    rows=directory(bank['data'],bank['workflow_data'],owner)
    def unique(items, alias):
        matches=matching_aliases(items,alias)
        if len(matches)!=1: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
        return matches[0]
    source=unique(rows['accounts'],request.funding_source_alias)
    payer=unique(rows['accounts'],request.payment_account_alias)
    loan=unique(rows['loans'],request.loan_alias)
    if source['account_id']==payer['account_id'] or payer['status']!='ACTIVE':
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    pending=[r for r in rows['installments'] if r['loan_id']==loan['loan_id'] and r['status'] in ('UNPAID','OVERDUE')]
    if not pending: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    pending=[r for r in pending if r.get('due_date')]
    if not pending: raise ValueError('NO_DATED_INSTALLMENT')
    earliest=min(r['due_date'] for r in pending)
    candidates=[r for r in pending if r['due_date']==earliest]
    if len(candidates)!=1: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    inst=candidates[0]
    if inst['amount_rial']>loan['remaining_debt_rial'] or inst['amount_rial']>MAX_AMOUNT_RIAL or inst['amount_rial']%10:
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    payment=Plan(kind='PAY_INSTALLMENT',loan_id=loan['loan_id'],installment_id=inst['installment_id'],source_account_id=payer['account_id'])
    deficit=max(0,inst['amount_rial']-payer['balance_rial'])
    if not deficit:
        return payment, None
    if deficit>MAX_AMOUNT_RIAL or deficit%10:
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    # Method is a user choice, never inferred from the fact that both accounts
    # are owned. Computed monetary quantities deliberately bypass literal grounding.
    from app.v3.domain.financial.transfer_slots import ground_transfer
    from app.v3.domain.financial.contracts import TransferRequest
    method=ground_transfer(TransferRequest(kind='financial_transfer_request',transfer_method=request.transfer_method),text).transfer_method
    transfer=Plan(kind='TRANSFER',source_account_id=source['account_id'],destination_account_id=payer['account_id'],
                  amount=deficit,unit='IRR',transfer_method=method or 'UNSELECTED')
    return transfer,[{'plan':payment.model_dump(mode='json'),'funding_shortfall':True}]


def payment_for(tail):
    if tail and tail[0].get('funding_shortfall') is True:
        p=Plan.model_validate(tail[0]['plan'])
        if p.kind!='PAY_INSTALLMENT' or not p.source_account_id or not p.installment_id:
            raise ValueError('Invalid funding dependency')
        return p
    return None


def details(plan, payment, bank, owner):
    rows=directory(bank['data'],bank['workflow_data'],owner)
    source=find(rows['accounts'],'account_id',plan.source_account_id)
    payer=find(rows['accounts'],'account_id',payment.source_account_id)
    inst=find(rows['installments'],'installment_id',payment.installment_id)
    loan=find(rows['loans'],'loan_id',inst['loan_id'])
    deficit=max(0,inst['amount_rial']-payer['balance_rial'])
    result={'payment_account':payer['alias'],'payment_balance_rial':payer['balance_rial'],
            'loan':loan['alias'],'installment_amount_rial':inst['amount_rial'],'due_date':inst['due_date'],
            'shortfall_rial':deficit,'funding_source':source['alias'] if source else None,
            'funding_balance_rial':source['balance_rial'] if source else None,
            'remaining_shortfall_rial':max(0,deficit-(source['balance_rial'] if source and source['status']=='ACTIVE' else 0))}
    reason=None
    if inst['status'] not in ('UNPAID','OVERDUE') or loan['remaining_debt_rial']<inst['amount_rial']:
        reason='FUNDING_INSTALLMENT_CHANGED'
    elif payer['status']!='ACTIVE': reason='FUNDING_PAYMENT_ACCOUNT_INACTIVE'
    elif not deficit: reason='FUNDING_NO_LONGER_NEEDED'
    elif deficit>MAX_AMOUNT_RIAL or deficit%10: reason='INVALID_AMOUNT_OR_UNIT'
    elif not source or source['status']!='ACTIVE' or source['balance_rial']<deficit:
        reason='FUNDING_SHORTFALL'
    elif plan.destination_account_id!=payment.source_account_id or plan.source_account_id==payment.source_account_id or plan.destination_id:
        reason='FUNDING_DEPENDENCY_CHANGED'
    return result,reason


def recovery(plan,payment,bank,owner,reason):
    if reason=='FUNDING_SHORTFALL':
        rows=directory(bank['data'],bank['workflow_data'],owner)
        info,_=details(plan,payment,bank,owner)
        candidates=[{'label':r['alias']+' — '+f"{r['balance_rial']:,} ریال",'changes':{'source_account_id':r['account_id'],'source_card_id':None}}
                    for r in rows['accounts'] if r['status']=='ACTIVE' and r['account_id'] not in (payment.source_account_id,plan.source_account_id) and r['balance_rial']>=info['shortfall_rial']]
        text='موجودی حساب تأمین‌کننده برای جبران کسری کافی نیست.'
        text+= ' می‌خواهید حساب دیگری انتخاب کنید؟' if candidates else ' حساب دیگری با موجودی کافی در دسترس نیست.'
        return {'slot':'source_account_id','prompt':text,'options':candidates,'recovery':True,'can_stop':True}
    messages={'FUNDING_NO_LONGER_NEEDED':'حساب پرداخت‌کننده اکنون موجودی کافی دارد؛ انتقال دیگر لازم نیست. این پیش‌نویس را متوقف کنید و پرداخت قسط را از همان حساب شروع کنید.',
              'FUNDING_INSTALLMENT_CHANGED':'وضعیت قسط تغییر کرده است. این گردش‌کار را متوقف کنید و اطلاعات قسط را دوباره بررسی کنید.',
              'FUNDING_PAYMENT_ACCOUNT_INACTIVE':'حساب پرداخت‌کننده فعال نیست.',
              'FUNDING_DEPENDENCY_CHANGED':'مقصد انتقال باید همان حساب پرداخت‌کننده قسط باشد.',
              'INVALID_AMOUNT_OR_UNIT':'کسری با محدودیت مبلغ این محیط سازگار نیست.'}
    return {'slot':'funding','prompt':messages.get(reason,'امکان ادامه تأمین کسری وجود ندارد.'),'options':[],'recovery':True,'can_stop':True}
