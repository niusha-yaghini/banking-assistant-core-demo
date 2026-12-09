"""Server-owned ranked payment selection; no model-supplied bank IDs."""
from .contracts import Plan
from .domain import directory, Rejected, quote
from .transfer_slots import matching_aliases
from ..calendar import jalali_display


def resolve(request, bank, owner):
    rows=directory(bank['data'],bank['workflow_data'],owner)
    ids={a['account_id'] for a in matching_aliases(rows['accounts'],request.source_alias)+matching_aliases([c for c in rows['cards'] if c['status']=='ACTIVE'],request.source_alias)}
    if len(ids)!=1: raise Rejected('AMBIGUOUS_SOURCE')
    source=next(iter(ids))
    candidates=sorted((i for i in rows['installments'] if i['status'] in ('UNPAID','OVERDUE')),key=lambda i:(i['amount_rial'],i['due_date'],i['installment_id']),reverse=request.order=='DESC')[:request.count]
    if not candidates: raise Rejected('NO_UNPAID_INSTALLMENTS')
    return Plan(kind='PAY_INSTALLMENT',source_account_id=source),[{'ranked_candidates':[i['installment_id'] for i in candidates]}]


def selection_view(row,bank,owner):
    tail=row.get('sequence_tail') or []
    if not tail or 'ranked_candidates' not in tail[0]: return None
    rows=directory(bank['data'],bank['workflow_data'],owner)
    source=next(a for a in rows['accounts'] if a['account_id']==row['plan']['source_account_id'])
    loans={l['loan_id']:l['alias'] for l in rows['loans']}
    items={i['installment_id']:i for i in rows['installments']}
    options=[]
    for identity in tail[0]['ranked_candidates']:
        i=items[identity]; amount=i['amount_rial']
        options.append({'id':identity,'amount_rial':amount,'disabled':i['status'] not in ('UNPAID','OVERDUE'),'label':f"{loans[i['loan_id']]} — {jalali_display(i['due_date'])} — {amount:,} ریال"})
    total=sum(o['amount_rial'] for o in options); balance=source['balance_rial']
    prompt=f"{source['alias']} — مجموع اقساط: {total:,} ریال. "
    prompt+= 'موجودی کافی نیست؛ کدام اقساط را پرداخت کنیم؟' if total>balance else 'اقساط را انتخاب کنید تا یکی‌یکی پرداخت کنیم.'
    return {'slot':'ranked_selection','prompt':prompt,'options':options,'balance_rial':balance,'can_stop':True}


def select(row,bank,owner,changes):
    view=selection_view(row,bank,owner); chosen=changes.get('ranked_selection')
    if set(changes)!={'ranked_selection'} or not isinstance(chosen,list) or not chosen or len(set(chosen))!=len(chosen): raise ValueError('Invalid ranked selection')
    options=[o for o in view['options'] if o['id'] in chosen and not o['disabled']]
    if len(options)!=len(chosen) or sum(o['amount_rial'] for o in options)>view['balance_rial']: raise ValueError('Invalid ranked selection or insufficient funds')
    plans=[Plan(kind='PAY_INSTALLMENT',source_account_id=row['plan']['source_account_id'],installment_id=o['id']) for o in options]
    # Full projected preflight also checks loan debt and other bank rules.
    from .batch import quote_batch
    from .contracts import BatchPlan,BatchMember
    if len(plans)>1: quote_batch(BatchPlan(kind='BATCH',members=[BatchMember(plan=p) for p in plans]),bank['data'],bank['workflow_data'],owner)
    else: quote(plans[0],bank['data'],bank['workflow_data'],owner)
    return {'installment_id':plans[0].installment_id},[{'plan':p.model_dump(mode='json')} for p in plans[1:]]
