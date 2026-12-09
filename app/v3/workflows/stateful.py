"""Deterministic next interaction for a durable financial draft.

The existing financial operation row is the state machine. The only write path
is the trusted revision endpoint, with its scope/version/generation checks.
No model output can confirm an operation or grant execution authority.
"""
from .contracts import Plan
from .domain import directory
from ..calendar import jalali_display


def next_step(plan, snapshot, metadata, customer_id):
    plan = Plan.model_validate(plan)
    missing = set(plan.missing())
    if not missing:
        return None
    rows = directory(snapshot, metadata, customer_id)
    def step(slot, prompt, choices=(), **extra):
        return {'slot': slot, 'prompt': prompt, 'options': list(choices), **extra}
    def money(rial):
        return f'{rial//10:,} تومان' if rial%10==0 else f'{rial:,} ریال'
    if 'amount' in missing:
        return step('amount', 'چه مبلغی منتقل کنم؟', input_kind='amount')
    if 'unit' in missing:
        return step('unit', 'واحد مبلغ را انتخاب کنید.', (
            {'label':'تومان','changes':{'unit':'TOMAN'}}, {'label':'ریال','changes':{'unit':'IRR'}}))
    if 'source_account_id' in missing:
        return step('source_account_id', 'از کدام حساب پرداخت کنم؟', (
            {'label':r['alias']+' — '+money(r['balance_rial']), 'changes':{'source_account_id':r['account_id']}}
            for r in rows['accounts'] if r['status']=='ACTIVE' and r['account_id']!=plan.destination_account_id))
    if 'destination' in missing:
        accounts=({'label':r['alias'], 'changes':{'destination_account_id':r['account_id'],'destination_id':None}}
                  for r in rows['accounts'] if r['status']=='ACTIVE' and r['account_id']!=plan.source_account_id)
        destinations=({'label':r['alias'], 'changes':{'destination_id':r['destination_id'],'destination_account_id':None}}
                      for r in rows['destinations'])
        return step('destination','مبلغ را به کدام مقصد منتقل کنم؟',(*accounts,*destinations))
    if 'installment_id' in missing:
        loans={r['loan_id']:r['alias'] for r in rows['loans']}
        return step('installment_id','کدام قسط را پرداخت کنم؟',(
            {'label':loans[r['loan_id']]+' — '+jalali_display(r['due_date'])+' — '+money(r['amount_rial']),
             'changes':{'installment_id':r['installment_id']}}
            for r in rows['installments'] if r['status'] in ('UNPAID','OVERDUE')))
    return None


def transfer_context(row, bank, customer_id):
    """Minimal trusted draft context; never includes challenge, OTP or identifiers."""
    rows=directory(bank['data'],bank['workflow_data'],customer_id)
    p=Plan.model_validate(row['plan'])
    account={r['account_id']:r['alias'] for r in rows['accounts']}
    destinations={r['destination_id']:r['alias'] for r in rows['destinations']}
    return {'kind':'TRANSFER','source_alias':account.get(p.source_account_id),
            'target_alias':account.get(p.destination_account_id) or destinations.get(p.destination_id),
            'amount':p.amount,'unit':p.unit,'missing':p.missing()}


def transfer_changes(request, bank, customer_id):
    """Map only explicitly supplied changes. Omitted parameters stay unchanged."""
    from .service import resolve_transfer
    from .contracts import TransferRequest
    provided=request.model_dump(exclude_none=True,exclude={'operation_id','revision'})
    resolved=resolve_transfer(TransferRequest.model_validate(provided),bank,customer_id)
    changes={}
    if request.source_alias is not None:
        changes['source_account_id']=resolved.source_account_id
    if request.target_alias is not None:
        changes.update(destination_account_id=resolved.destination_account_id,destination_id=resolved.destination_id)
    for k in ('amount','unit'):
        if getattr(request,k) is not None: changes[k]=getattr(request,k)
    if not changes: raise ValueError('Empty transfer update')
    return changes
