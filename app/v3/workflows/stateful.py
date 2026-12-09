"""Deterministic next interaction for a durable financial draft.

The existing financial operation row is the state machine. The only write path
is the trusted revision endpoint, with its scope/version/generation checks.
No model output can confirm an operation or grant execution authority.
"""
from .contracts import Plan, amount_in_rial
from .domain import directory
from ..calendar import jalali_display


def next_step(plan, snapshot, metadata, customer_id, *, error=None):
    plan = Plan.model_validate(plan)
    missing = set(plan.missing())
    if error=='INSUFFICIENT_FUNDS': missing.add('source_account_id')
    if error=='CARD_DESTINATION_REQUIRED': missing.add('destination_card_id')
    if not missing:
        return None
    rows = directory(snapshot, metadata, customer_id)
    def step(slot, prompt, choices=(), **extra):
        return {'slot': slot, 'prompt': prompt, 'options': list(choices), **extra}
    def money(rial):
        return f'{rial:,} ریال'
    if 'unit' in missing:
        return step('unit', 'منظورتان ریال است یا تومان؟', (
            {'label':'تومان','changes':{'unit':'TOMAN'}}, {'label':'ریال','changes':{'unit':'IRR'}}))
    if 'amount' in missing:
        return step('amount', 'چه مبلغی منتقل کنم؟', input_kind='amount')
    if 'transfer_method' in missing:
        return step('transfer_method','با کدام روش مبلغ را منتقل کنم؟', (
            {'label':'انتقال داخلی (حساب به حساب)','changes':{'transfer_method':'INTERNAL'}},
            {'label':'کارت به کارت','changes':{'transfer_method':'CARD_TO_CARD'}},
            {'label':'انتقال بین بانکی (در دسترس نیست)','changes':{'transfer_method':'INTERBANK'},'disabled':True}))
    if plan.kind=='TRANSFER' and plan.transfer_method=='CARD_TO_CARD':
        if 'source_card_id' in missing:
            return step('source_card_id','کدام کارت مبدأ؟', ({'label':r['alias']+' — '+r['masked_reference'], 'changes':{'source_card_id':r['card_id'],'source_account_id':r['account_id']}} for r in rows['cards'] if r['status']=='ACTIVE' and (not plan.source_account_id or r['account_id']==plan.source_account_id) and r['account_id']!=plan.destination_account_id))
        if 'destination_card_id' in missing or error=='CARD_DESTINATION_REQUIRED':
            cards=({'label':r['alias']+' — '+r['masked_reference'], 'changes':{'destination_card_id':r['card_id'],'destination_account_id':r['account_id'],'destination_id':None}} for r in rows['cards'] if r['status']=='ACTIVE' and (not plan.destination_account_id or r['account_id']==plan.destination_account_id) and r['account_id']!=plan.source_account_id)
            dests=({'label':r['alias'], 'changes':{'destination_id':r['destination_id'],'destination_account_id':None,'destination_card_id':None}} for r in rows['destinations'] if r['kind']=='SYNTHETIC_CARD' and not plan.destination_account_id)
            return step('destination_card_id','کدام کارت مقصد؟',(*cards,*dests))
    if 'installment_id' in missing:
        loans={r['loan_id']:r['alias'] for r in rows['loans']}
        label=loans.get(plan.loan_id)
        return step('installment_id',f'کدام قسط {label} را پرداخت کنم؟' if label else 'کدام قسط را پرداخت کنم؟', (
            {'label':loans[r['loan_id']]+' — '+jalali_display(r['due_date'])+' — '+money(r['amount_rial']),
             'changes':{'installment_id':r['installment_id'],'loan_id':r['loan_id']}}
            for r in rows['installments'] if r['status'] in ('UNPAID','OVERDUE') and (not plan.loan_id or r['loan_id']==plan.loan_id)))
    if 'source_account_id' in missing:
        prompt='از کدام حساب منتقل کنم؟' if plan.kind=='TRANSFER' else 'از کدام حساب پرداخت کنم؟'
        needed=None
        if plan.kind=='PAY_INSTALLMENT' and plan.installment_id:
            inst=next((r for r in rows['installments'] if r['installment_id']==plan.installment_id),None)
            if inst:
                loan=next(r for r in rows['loans'] if r['loan_id']==inst['loan_id'])
                if inst['status']=='PAID': return step('source_account_id','این قسط قبلاً پرداخت شده است. عملیات را لغو یا ویرایش کنید.')
                needed=inst['amount_rial']
                prompt=f"{loan['alias']}، سررسید {jalali_display(inst['due_date'])}، مبلغ {money(needed)}. از کدام حساب پرداخت کنم؟"
        elif plan.kind=='TRANSFER' and plan.amount and plan.unit:
            needed=amount_in_rial(plan.amount,plan.unit,plan.scale)
        choices=[]
        for r in rows['accounts']:
            if r['status']!='ACTIVE' or r['account_id']==plan.destination_account_id: continue
            enough=needed is None or r['balance_rial']>=needed
            choices.append({'label':r['alias']+' — '+money(r['balance_rial'])+('' if enough else ' (موجودی ناکافی)'),
                'changes':{'source_account_id':r['account_id'],**({'source_card_id':None} if plan.kind=='TRANSFER' else {})},'disabled':not enough})
        if choices and all(c['disabled'] for c in choices): prompt+=' موجودی هیچ حسابی برای این مبلغ کافی نیست.'
        return step('source_account_id',prompt,choices)
    if 'destination' in missing:
        accounts=({'label':r['alias'], 'changes':{'destination_account_id':r['account_id'],'destination_id':None,'destination_card_id':None}}
                  for r in rows['accounts'] if r['status']=='ACTIVE' and r['account_id']!=plan.source_account_id)
        destinations=({'label':r['alias'], 'changes':{'destination_id':r['destination_id'],'destination_account_id':None,'destination_card_id':None}}
                      for r in rows['destinations'])
        return step('destination','مبلغ را به کدام مقصد منتقل کنم؟',(*accounts,*destinations))
    return None


def transfer_context(row, bank, customer_id):
    """Minimal trusted draft context; never includes challenge, OTP or identifiers."""
    rows=directory(bank['data'],bank['workflow_data'],customer_id)
    p=Plan.model_validate(row['plan'])
    account={r['account_id']:r['alias'] for r in rows['accounts']}
    cards={r['card_id']:r['alias'] for r in rows['cards']}
    destinations={r['destination_id']:r['alias'] for r in rows['destinations']}
    if p.kind=='PAY_INSTALLMENT':
        inst=next((r for r in rows['installments'] if r['installment_id']==p.installment_id),None)
        loan=next((r for r in rows['loans'] if r['loan_id']==(inst['loan_id'] if inst else p.loan_id)),None)
        return {'kind':p.kind,'source_alias':account.get(p.source_account_id),'loan_alias':loan['alias'] if loan else None,
                'due_date':inst['due_date'] if inst else None,'missing':p.missing()}
    return {'kind':'TRANSFER','source_alias':cards.get(p.source_card_id) or account.get(p.source_account_id),
            'target_alias':cards.get(p.destination_card_id) or account.get(p.destination_account_id) or destinations.get(p.destination_id),
            'amount':p.amount,'unit':p.unit,'scale':p.scale,'transfer_method':p.transfer_method,'missing':p.missing()}


def transfer_changes(request, bank, customer_id):
    """Map only explicitly supplied changes. Omitted parameters stay unchanged."""
    from .service import resolve_transfer
    from .contracts import TransferRequest
    provided=request.model_dump(exclude_none=True,exclude={'operation_id','revision'})
    resolved=resolve_transfer(TransferRequest.model_validate(provided),bank,customer_id)
    changes={}
    if request.source_alias is not None:
        changes['source_account_id']=resolved.source_account_id
        changes['source_card_id']=resolved.source_card_id
    if request.target_alias is not None:
        changes.update(destination_account_id=resolved.destination_account_id,destination_id=resolved.destination_id,destination_card_id=resolved.destination_card_id)
    if request.amount is not None:
        changes['amount']=request.amount; changes['scale']=request.scale
    for k in ('unit','transfer_method'):
        if getattr(request,k) is not None: changes[k]=getattr(request,k)
    if not changes: raise ValueError('Empty transfer update')
    return changes


def installment_changes(request, current, bank, customer_id, memory):
    from .routing import resolve_installment, InstallmentRequest
    data=request.model_dump(exclude_none=True,exclude={'operation_id','revision'})
    # A new selector may omit the already chosen loan name.
    if request.selector and not request.loan_alias and current.loan_id:
        rows=directory(bank['data'],bank['workflow_data'],customer_id)
        loan=next((r for r in rows['loans'] if r['loan_id']==current.loan_id),None)
        if loan: data['loan_alias']=loan['alias']
    resolved=resolve_installment(InstallmentRequest.model_validate(data),bank,customer_id,memory=memory)
    changes={}
    if request.source_alias is not None: changes['source_account_id']=resolved.source_account_id
    if any(getattr(request,k) is not None for k in ('loan_alias','selector','row_number')):
        changes.update(installment_id=resolved.installment_id,loan_id=resolved.loan_id)
    if not changes: raise ValueError('Empty installment update')
    return changes
