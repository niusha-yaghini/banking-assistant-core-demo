"""Server-owned ranked payment selection; no model-supplied bank IDs."""
from app.v3.domain.financial.contracts import Plan
from app.v3.domain.financial.domain import directory, Rejected, quote
from app.v3.domain.financial.transfer_slots import matching_aliases
from app.v3.domain.calendar import jalali_display


def resolve(request, bank, owner):
    rows=directory(bank['data'],bank['workflow_data'],owner)
    ids={a['account_id'] for a in matching_aliases(rows['accounts'],request.source_alias)+matching_aliases([c for c in rows['cards'] if c['status']=='ACTIVE'],request.source_alias)}
    active={a['account_id'] for a in rows['accounts'] if a['status']=='ACTIVE'}
    ids &= active
    source=next(iter(ids)) if len(ids)==1 else None
    candidates=[i for i in rows['installments'] if i['status'] in ('UNPAID','OVERDUE')
                and (not request.overdue_only or i['status']=='OVERDUE')
                and (request.rank_by!='DUE_DATE' or i.get('due_date'))]
    candidates.sort(key=lambda i:((i['amount_rial'] if request.rank_by=='AMOUNT' else i['due_date']),
                                  i['due_date'] or '',i['installment_id']),reverse=request.order=='DESC')
    if not request.affordable_only:
        candidates=candidates[:request.count]
    if not candidates: raise Rejected('NO_UNPAID_INSTALLMENTS')
    return Plan(kind='PAY_INSTALLMENT',source_account_id=source),[{
        'ranked_candidates':[i['installment_id'] for i in candidates],
        'affordable_only':request.affordable_only,'count':request.count}]


def source_options(rows):
    active={a['account_id']:a for a in rows['accounts'] if a['status']=='ACTIVE'}
    options=[{'label':f"{a['alias']} — {a['balance_rial']:,} ریال",'changes':{'source_account_id':identity}} for identity,a in active.items()]
    options.extend({'label':f"{c['alias']} — {active[c['account_id']]['balance_rial']:,} ریال",'changes':{'source_account_id':c['account_id']}} for c in rows['cards'] if c['status']=='ACTIVE' and c['account_id'] in active)
    return options


def selection_view(row,bank,owner):
    tail=row.get('sequence_tail') or []
    if not tail or 'ranked_candidates' not in tail[0]: return None
    rows=directory(bank['data'],bank['workflow_data'],owner)
    source=next((a for a in rows['accounts'] if a['account_id']==row['plan']['source_account_id'] and a['status']=='ACTIVE'),None)
    if source is None:
        return {'slot':'source_account_id','prompt':'منبع پرداخت اقساط انتخاب‌شده را مشخص کنید.',
                'options':source_options(rows),'can_stop':True}
    loans={l['loan_id']:l['alias'] for l in rows['loans']}
    items={i['installment_id']:i for i in rows['installments']}
    options=[]
    for identity in tail[0]['ranked_candidates']:
        if identity not in items: raise Rejected('INSTALLMENT_CHANGED')
        i=items[identity]; amount=i['amount_rial']
        position=bank['workflow_data'].get('positions',{}).get(identity)
        label=loans[i['loan_id']]+(f'، ردیف {position}' if position else '')
        options.append({'id':identity,'amount_rial':amount,'disabled':i['status'] not in ('UNPAID','OVERDUE'),'label':f"{label} — {jalali_display(i['due_date'])} — {amount:,} ریال"})
    balance=bank['workflow_data'].get('available_balances',{}).get(source['account_id'],source['balance_rial'])
    if tail[0].get('affordable_only'):
        remaining=balance
        selected=[]
        for opt in options:
            if not opt['disabled'] and opt['amount_rial']<=remaining:
                selected.append(opt)
                remaining-=opt['amount_rial']
                if len(selected)==tail[0].get('count',5): break
        options=selected
        if not options:
            return {'slot':'source_account_id','prompt':'هیچ قسطی در این محدوده با این موجودی قابل پرداخت نیست. حساب دیگری انتخاب کنید.',
                    'options':[o for o in source_options(rows) if o['changes']['source_account_id']!=source['account_id']],
                    'can_stop':True}
    total=sum(o['amount_rial'] for o in options)
    prompt=f"{source['alias']} — مجموع اقساط: {total:,} ریال. "
    prompt+= 'موجودی کافی نیست؛ کدام اقساط را پرداخت کنیم؟' if total>balance else 'اقساط را انتخاب کنید تا یکی‌یکی پرداخت کنیم.'
    return {'slot':'ranked_selection','prompt':prompt,'options':options,'balance_rial':balance,'can_stop':True}


def select(row,bank,owner,changes):
    view=selection_view(row,bank,owner); chosen=changes.get('ranked_selection')
    if view is None or view['slot']!='ranked_selection': raise ValueError('Select source first')
    if set(changes)!={'ranked_selection'} or not isinstance(chosen,list) or not chosen or len(set(chosen))!=len(chosen): raise ValueError('Invalid ranked selection')
    options=[o for o in view['options'] if o['id'] in chosen and not o['disabled']]
    if len(options)!=len(chosen) or sum(o['amount_rial'] for o in options)>view['balance_rial']: raise ValueError('Invalid ranked selection or insufficient funds')
    plans=[Plan(kind='PAY_INSTALLMENT',source_account_id=row['plan']['source_account_id'],installment_id=o['id']) for o in options]
    # Full projected preflight also checks loan debt and other bank rules.
    from app.v3.domain.financial.batch import quote_batch
    from app.v3.domain.financial.contracts import BatchPlan,BatchMember
    if bank['workflow_data'].get('remote'):
        for p in plans: quote(p,bank['data'],bank['workflow_data'],owner)
    elif len(plans)>1: quote_batch(BatchPlan(kind='BATCH',members=[BatchMember(plan=p) for p in plans]),bank['data'],bank['workflow_data'],owner)
    else: quote(plans[0],bank['data'],bank['workflow_data'],owner)
    return {'installment_id':plans[0].installment_id},[{'plan':p.model_dump(mode='json')} for p in plans[1:]]
