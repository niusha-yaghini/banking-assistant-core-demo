"""Scoped, deterministic alternatives for an editable financial draft.

These are presentation data, not capabilities or execution grants. Every selected
alternative still passes through the ordinary version-bound revision endpoint.
"""
from app.v3.domain.financial.contracts import Plan, SCALE_FACTORS, amount_in_rial
from app.v3.domain.financial.domain import directory
from app.v3.domain.calendar import jalali_display


def edit_controls(plan, snapshot, metadata, customer_id):
    p = Plan.model_validate(plan)
    if p.kind not in ('TRANSFER', 'PAY_INSTALLMENT'):
        return []
    rows = directory(snapshot, metadata, customer_id)
    accounts = {r['account_id']: r for r in rows['accounts']}
    cards = {r['card_id']: r for r in rows['cards']}
    loans = {r['loan_id']: r for r in rows['loans']}
    installments = {r['installment_id']: r for r in rows['installments']}
    destinations = {r['destination_id']: r for r in rows['destinations']}
    controls = []
    def money(value):
        return f'{value:,} ریال'
    def option(label, changes, *, disabled=False):
        return {'label': label, 'changes': changes, 'disabled': disabled}
    def menu(slot, label, value, prompt, options=(), **extra):
        controls.append({'slot': slot, 'label': label, 'value': value, 'prompt': prompt,
                         'options': list(options), **extra})
    def account_label(r):
        return r['alias'] + ' — ' + money(r['balance_rial'])
    def card_label(r):
        return r['alias'] + ' — ' + r['masked_reference']
    def installment_label(r):
        return loans[r['loan_id']]['alias']+' — '+jalali_display(r['due_date'])+' — '+money(r['amount_rial'])
    inst = installments.get(p.installment_id)
    needed = (amount_in_rial(p.amount,p.unit,p.scale) if p.kind=='TRANSFER' and p.amount and p.unit
              else inst['amount_rial'] if inst else None)
    def insufficient(account):
        return needed is not None and account['balance_rial'] < needed
    active_accounts = [r for r in accounts.values() if r['status']=='ACTIVE']
    active_cards = [r for r in cards.values() if r['status']=='ACTIVE' and accounts[r['account_id']]['status']=='ACTIVE']
    if p.kind=='TRANSFER':
        if p.amount is not None:
            raw = p.amount*SCALE_FACTORS[p.scale]
            menu('amount','تغییر مبلغ',money(needed) if needed is not None else f'{raw:,}',
                 'مبلغ جدید را وارد کنید.',input_kind='amount',input_value=raw)
        if p.unit:
            labels={'IRR':'ریال','TOMAN':'تومان'}
            menu('unit','تغییر واحد مبلغ',labels[p.unit],'واحد مبلغ را انتخاب کنید. مقدار عددی مبلغ حفظ می‌شود.',
                 (option(label,{'unit':key}) for key,label in labels.items() if key!=p.unit))
        if p.transfer_method in ('INTERNAL','CARD_TO_CARD','INTERBANK'):
            labels={'INTERNAL':'انتقال داخلی','CARD_TO_CARD':'کارت به کارت','INTERBANK':'انتقال بین بانکی'}
            menu('transfer_method','تغییر روش انتقال',labels[p.transfer_method],'روش انتقال را انتخاب کنید.',
                 (option(label,{'transfer_method':key,**({'source_card_id':None,'destination_card_id':None} if key=='INTERNAL' else {})},disabled=key=='INTERBANK' and not metadata.get('remote'))
                  for key,label in labels.items() if key!=p.transfer_method))
    if p.source_account_id in accounts:
        source=accounts[p.source_account_id]
        menu('source_account_id','تغییر حساب مبدأ',source['alias'],'حساب مبدأ را انتخاب کنید.',
             (option(account_label(r)+(' (موجودی ناکافی)' if insufficient(r) else ''),
                     {'source_account_id':r['account_id'],**({'source_card_id':None} if p.kind=='TRANSFER' else {})},disabled=insufficient(r))
              for r in active_accounts if r['account_id'] not in (p.source_account_id,p.destination_account_id)))
    if p.kind=='TRANSFER':
        if p.source_card_id in cards:
            menu('source_card_id','تغییر کارت مبدأ',card_label(cards[p.source_card_id]),'کارت مبدأ را انتخاب کنید.',
                 (option(card_label(r)+(' (موجودی ناکافی)' if insufficient(accounts[r['account_id']]) else ''),
                         {'source_card_id':r['card_id'],'source_account_id':r['account_id']},disabled=insufficient(accounts[r['account_id']]))
                  for r in active_cards if r['card_id']!=p.source_card_id and r['account_id']!=p.destination_account_id))
        target=accounts.get(p.destination_account_id) or destinations.get(p.destination_id)
        if target:
            choices=[option(r['alias'],{'destination_account_id':r['account_id'],'destination_id':None,'destination_card_id':None})
                     for r in active_accounts if r['account_id'] not in (p.source_account_id,p.destination_account_id)]
            choices.extend(option(r['alias'],{'destination_id':r['destination_id'],'destination_account_id':None,'destination_card_id':None})
                           for r in destinations.values() if r['destination_id']!=p.destination_id
                           and (p.transfer_method!='CARD_TO_CARD' or r['kind']=='SYNTHETIC_CARD'))
            menu('destination','تغییر مقصد',target['alias'],'مقصد انتقال را انتخاب کنید.',choices)
        if p.destination_card_id in cards or (p.transfer_method=='CARD_TO_CARD' and p.destination_id in destinations):
            current=card_label(cards[p.destination_card_id]) if p.destination_card_id in cards else destinations[p.destination_id]['alias']
            choices=[option(card_label(r),{'destination_card_id':r['card_id'],'destination_account_id':r['account_id'],'destination_id':None})
                     for r in active_cards if r['card_id']!=p.destination_card_id and r['account_id']!=p.source_account_id]
            choices.extend(option(r['alias'],{'destination_id':r['destination_id'],'destination_account_id':None,'destination_card_id':None})
                           for r in destinations.values() if r['kind']=='SYNTHETIC_CARD' and r['destination_id']!=p.destination_id)
            menu('destination_card_id','تغییر کارت مقصد',current,'کارت مقصد را انتخاب کنید.',choices)
    else:
        loan_id=inst['loan_id'] if inst else p.loan_id
        unpaid=[r for r in installments.values() if r['status'] in ('UNPAID','OVERDUE')]
        if loan_id in loans:
            menu('loan_id','تغییر وام',loans[loan_id]['alias'],'کدام وام را انتخاب می‌کنید؟',
                 (option(r['alias'],{'loan_id':r['loan_id'],'installment_id':None})
                  for r in loans.values() if r['loan_id']!=loan_id and any(i['loan_id']==r['loan_id'] for i in unpaid)))
        if inst:
            menu('installment_id','تغییر قسط',installment_label(inst),'کدام قسط را پرداخت کنم؟',
                 (option(installment_label(r),{'installment_id':r['installment_id'],'loan_id':r['loan_id']})
                  for r in unpaid if r['loan_id']==loan_id and r['installment_id']!=p.installment_id))
    return controls
