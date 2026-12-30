"""Deterministic next interaction for a durable financial draft.

The existing financial operation row is the state machine. The only write path
is the trusted revision endpoint, with its scope/version/generation checks.
No model output can confirm an operation or grant execution authority.
"""
from app.v3.domain.financial.contracts import Plan, amount_in_rial
from app.v3.domain.financial.rules import directory, quote, Rejected
from app.v3.domain.calendar import jalali_display


def next_step(plan, snapshot, metadata, customer_id, *, error=None):
    plan = Plan.model_validate(plan)
    missing = set(plan.missing())
    if error=='INSUFFICIENT_FUNDS': missing.add('source_account_id')
    if error=='CARD_DESTINATION_REQUIRED': missing.add('destination_card_id')
    if error=='DESTINATION_METHOD_MISMATCH': missing.add('transfer_method')
    if plan.kind=='PAY_INSTALLMENT' and error in ('INSTALLMENT_ALREADY_PAID','INSTALLMENT_EXCEEDS_DEBT','INVALID_AMOUNT_OR_UNIT'):
        missing.add('installment_id')
    if plan.kind=='TRANSFER' and error=='INVALID_AMOUNT_OR_UNIT': missing.add('amount')
    # Bind the condition to the chosen source before collecting destination
    # details. A false condition terminates on this revision without a send.
    if plan.balance_condition and not plan.source_account_id:
        accounts=directory(snapshot,metadata,customer_id)['accounts']
        return {'slot':'source_account_id','prompt':'شرط موجودی را برای کدام حساب مبدأ بررسی کنم؟',
                'options':[{'label':a['alias'],'changes':{'source_account_id':a['account_id']}}
                           for a in accounts if a['status']=='ACTIVE' and a['account_id']!=plan.destination_account_id],
                'can_stop':True}
    if metadata.get('remote') and plan.transfer_method=='INTERBANK' and not plan.rail:
        return {'slot':'rail','prompt':'روش بین بانکی را انتخاب کنید.','options':[
            {'label':label,'changes':{'rail':rail}} for rail,label in [('PAYA','پایا'),('SATNA','ساتنا'),('POL','پل')]]}
    if metadata.get('remote') and plan.destination_reference and error in (
            'DESTINATION_EXPIRED','DESTINATION_INQUIRY_FAILED','UNVERIFIED_DESTINATION','DESTINATION_OWNERSHIP_CHANGED'):
        return {'slot':'destination','prompt':'شناسه مقصد را بررسی و دوباره وارد کنید.',
                'options':[{'label':'ورود دوباره مقصد','changes':{'target_hint':plan.target_hint}}],'can_stop':True}
    if not missing:
        return None
    rows = directory(snapshot, metadata, customer_id)
    def step(slot, prompt, choices=(), **extra):
        return {'slot': slot, 'prompt': prompt, 'options': list(choices), **extra}
    def money(rial):
        return f'{rial:,} ریال'
    # Determine recovery from the same authoritative quote rules as execution.
    # Never select an alternative on the user's behalf or mutate the draft here.
    payment_source_cache={}
    def payment_sources(inst):
        key=inst['installment_id']
        if key in payment_source_cache: return payment_source_cache[key]
        valid=[]
        for account in rows['accounts']:
            if account['status']!='ACTIVE': continue
            candidate=Plan(kind='PAY_INSTALLMENT',loan_id=inst['loan_id'],installment_id=inst['installment_id'],source_account_id=account['account_id'])
            try:
                _, status=quote(candidate,snapshot,metadata,customer_id)
            except Rejected:
                continue
            if status=='AWAITING_CONFIRMATION': valid.append(account['account_id'])
        payment_source_cache[key]=valid
        return valid

    def installment_options(loan_id, *, exclude=None, payable_only=False, clear_source=False):
        loans={r['loan_id']:r['alias'] for r in rows['loans']}
        options=[]
        for inst in rows['installments']:
            if inst['status'] not in ('UNPAID','OVERDUE') or inst['installment_id']==exclude or (loan_id and inst['loan_id']!=loan_id): continue
            if plan.selection_due_date and inst['due_date']!=plan.selection_due_date: continue
            if payable_only and not payment_sources(inst): continue
            changes={'installment_id':inst['installment_id'],'loan_id':inst['loan_id']}
            if clear_source: changes['source_account_id']=None
            position=metadata.get('positions',{}).get(inst['installment_id'])
            label=loans[inst['loan_id']]+(f'، ردیف {position}' if position else '')
            options.append({'label':label+' — '+jalali_display(inst['due_date'])+' — '+money(inst['amount_rial']), 'changes':changes})
        return options

    def recover_installment(inst, reason):
        loan_id=inst['loan_id'] if inst else plan.loan_id
        alternatives=installment_options(loan_id,exclude=plan.installment_id,payable_only=True,clear_source=True)
        prompt=reason
        if alternatives:
            prompt+=' می‌خواهید قسط دیگری از همین وام را انتخاب کنید؟' if loan_id else ' می‌خواهید قسط دیگری را انتخاب کنید؟'
        else:
            prompt+=' در حال حاضر قسط دیگری با امکان پرداخت در این محدوده وجود ندارد.'
        # Broadening the loan scope requires an explicit click. It is not an
        # implicit substitution of the user's requested financial objective.
        other=installment_options(None,exclude=plan.installment_id,payable_only=True,clear_source=True) if loan_id and not alternatives else []
        if any(o['changes']['loan_id']!=loan_id for o in other):
            alternatives.append({'label':'مشاهده اقساط همه وام‌ها','changes':{'installment_id':None,'loan_id':None,'source_account_id':None}})
        return step('installment_id',prompt,alternatives,recovery=True,can_stop=True)

    if plan.kind=='PAY_INSTALLMENT':
        inst=next((r for r in rows['installments'] if r['installment_id']==plan.installment_id),None)
        if inst:
            if inst['status']=='PAID': return recover_installment(inst,'این قسط قبلاً پرداخت شده است.')
            if not payment_sources(inst):
                loan=next(r for r in rows['loans'] if r['loan_id']==inst['loan_id'])
                reason=(f"{loan['alias']}، سررسید {jalali_display(inst['due_date'])}، مبلغ {money(inst['amount_rial'])}. "
                        + ('این قسط در حال حاضر قابل پرداخت نیست.' if error in ('INSTALLMENT_EXCEEDS_DEBT','INVALID_AMOUNT_OR_UNIT') else 'هیچ حساب فعالی امکان پرداخت این قسط را ندارد.'))
                return recover_installment(inst,reason)
    if plan.kind=='TRANSFER' and plan.source_hint:
        return step('source_account_id','مبدأ گفته‌شده در اختیار شما نیست. فقط از حساب یا کارت خودتان می‌توانید پول منتقل کنید. اگر قصد تغییر مبدأ را دارید، یکی از حساب‌های خود را انتخاب کنید.',
            ({'label':a['alias'],'changes':{'source_account_id':a['account_id'],'source_card_id':None,'source_hint':None}} for a in rows['accounts'] if a['status']=='ACTIVE' and a['account_id']!=plan.destination_account_id),recovery=True,can_stop=True)
    if 'scale' in missing and plan.amount is not None:
        return step('scale','منظورتان هزار تومان است یا میلیون تومان؟', (
            {'label':f'{plan.amount:,} هزار تومان','changes':{'scale':'THOUSAND','unit':'TOMAN'}},
            {'label':f'{plan.amount:,} میلیون تومان','changes':{'scale':'MILLION','unit':'TOMAN'}},
            {'label':f'{plan.amount:,} تومان','changes':{'scale':'UNIT','unit':'TOMAN'}}))
    if 'unit' in missing and plan.amount is not None:
        return step('unit', 'منظورتان ریال است یا تومان؟', (
            {'label':'تومان','changes':{'unit':'TOMAN'}}, {'label':'ریال','changes':{'unit':'IRR'}}))
    if 'amount' in missing:
        return step('amount', 'چه مبلغی منتقل کنم؟', input_kind='amount')
    if plan.kind=='TRANSFER' and plan.target_hint and not (plan.destination_id or plan.destination_account_id or plan.destination_reference):
        from app.v3.domain.financial.recipient_resolution import recipient_matches, KINDS
        matches=recipient_matches(rows['destinations'],plan.target_hint)
        if matches:
            return step('destination',f'منظورتان از «{plan.target_hint}» کدام گیرنده است؟',
                ({'label':r['alias']+' — '+r['masked_reference'],'changes':{'destination_id':r['destination_id'],'destination_account_id':None,'destination_card_id':None,'target_hint':None}} for r in matches),can_stop=True)
    if 'transfer_method' in missing and metadata.get('remote'):
        return step('transfer_method','روش انتقال را انتخاب کنید.',(
            {'label':'حساب به حساب','changes':{'transfer_method':'INTERNAL'}},
            {'label':'کارت به کارت','changes':{'transfer_method':'CARD_TO_CARD'}},
            {'label':'انتقال بین بانکی','changes':{'transfer_method':'INTERBANK'}}))
    if 'transfer_method' in missing:
        dest=next((r for r in rows['destinations'] if r['destination_id']==plan.destination_id),None)
        if dest and dest['kind']=='SYNTHETIC_IBAN':
            return step('transfer_method','با کدام روش مبلغ را منتقل کنم؟',({'label':'انتقال بین بانکی','changes':{'transfer_method':'INTERBANK'}},))
        return step('transfer_method','با کدام روش مبلغ را منتقل کنم؟', (
            {'label':'انتقال داخلی (حساب به حساب)','changes':{'transfer_method':'INTERNAL'}},
            {'label':'کارت به کارت','changes':{'transfer_method':'CARD_TO_CARD'},'disabled':bool(dest and dest['kind']!='SYNTHETIC_CARD')},
            {'label':'انتقال بین بانکی' if plan.target_hint else 'انتقال بین بانکی (در دسترس نیست)','changes':{'transfer_method':'INTERBANK'},'disabled':not bool(plan.target_hint)}))
    if plan.kind=='TRANSFER' and plan.target_hint and not (plan.destination_id or plan.destination_account_id or plan.destination_reference):
        from app.v3.domain.financial.recipient_resolution import KINDS
        kind=KINDS.get(plan.transfer_method)
        if kind:
            label={'CARD':'شماره کارت','ACCOUNT':'شماره حساب','IBAN':'شماره شبا'}[kind]
            return step('destination',f'گیرنده «{plan.target_hint}» در فهرست نیست. {label} مقصد را وارد کنید.',input_kind='destination',reference_kind=kind,can_stop=True)
    if metadata.get('remote') and 'destination' in missing and not plan.target_hint:
        external={'label':'ورود مقصد شبیه‌ساز','changes':{'target_hint':'گیرنده'}}
        return step('destination','مقصد را انتخاب کنید.',[
            *({'label':r['alias'],'changes':{'destination_account_id':r['account_id']}} for r in rows['accounts']
              if r['status']=='ACTIVE' and r['account_id']!=plan.source_account_id),external])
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
        options=installment_options(plan.loan_id)
        if plan.selection_due_date:
            prompt=f'سررسید {jalali_display(plan.selection_due_date)}. کدام قسط را پرداخت کنم؟' if options else 'در این تاریخ قسط پرداخت‌نشده‌ای برای انتخاب نیست.'
            if any(not r.get('due_date') and r['status']!='PAID' for r in rows['installments']):
                prompt+=' اقساط بدون تاریخ در انتخاب زمانی لحاظ نشده‌اند.'
            return step('installment_id',prompt,options,can_stop=True)
        if not options:
            return recover_installment(None,'قسط پرداخت‌نشده‌ای برای انتخاب پیدا نشد.')
        if not installment_options(plan.loan_id,payable_only=True):
            return recover_installment(None,'هیچ‌کدام از اقساط این محدوده با موجودی فعلی قابل پرداخت نیستند.')
        return step('installment_id',f'کدام قسط {label} را پرداخت کنم؟' if label else 'کدام قسط را پرداخت کنم؟',options)
    if 'source_account_id' in missing:
        prompt='از کدام حساب منتقل کنم؟' if plan.kind=='TRANSFER' else 'از کدام حساب پرداخت کنم؟'
        needed=None; payable_accounts=None
        if plan.kind=='PAY_INSTALLMENT' and plan.installment_id:
            inst=next((r for r in rows['installments'] if r['installment_id']==plan.installment_id),None)
            if inst:
                loan=next(r for r in rows['loans'] if r['loan_id']==inst['loan_id'])
                needed=inst['amount_rial']
                payable_accounts=set(payment_sources(inst))
                prompt=f"{loan['alias']}، سررسید {jalali_display(inst['due_date'])}، مبلغ {money(needed)}. از کدام حساب پرداخت کنم؟"
        elif plan.kind=='TRANSFER' and plan.amount and plan.unit:
            needed=amount_in_rial(plan.amount,plan.unit,plan.scale)
        choices=[]
        for r in rows['accounts']:
            if r['status']!='ACTIVE' or r['account_id']==plan.destination_account_id: continue
            enough=(r['account_id'] in payable_accounts) if payable_accounts is not None else (needed is None or r['balance_rial']>=needed)
            choices.append({'label':r['alias']+' — '+money(r['balance_rial'])+('' if enough else ' (موجودی ناکافی)'),
                'changes':{'source_account_id':r['account_id'],**({'source_card_id':None} if plan.kind=='TRANSFER' else {})},'disabled':not enough})
        if metadata.get('remote') and plan.kind=='PAY_INSTALLMENT':
            linked={c['changes']['source_account_id']:c for c in choices}
            for card in rows['cards']:
                option=linked.get(card['account_id'])
                if card['status']=='ACTIVE' and option:
                    choices.append({**option,'label':card['alias']+' — حساب متصل: '+option['label']})
        if plan.kind=='TRANSFER' and not any(not c['disabled'] for c in choices):
            if needed is not None:
                return step('amount','موجودی هیچ حسابی برای این انتقال کافی نیست. می‌خواهید مبلغ را تغییر دهید؟',
                    ({'label':'تغییر مبلغ','changes':{'amount':None,'scale':None}},),recovery=True,can_stop=True)
            return step('source_account_id','حساب فعالی برای انتقال در دسترس نیست.',(),recovery=True,can_stop=True)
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
                'due_date':inst['due_date'] if inst else p.selection_due_date,'missing':p.missing(),
                **({'require_sufficient_funds':True} if p.require_sufficient_funds else {})}
    return {'kind':'TRANSFER','source_alias':cards.get(p.source_card_id) or account.get(p.source_account_id) or p.source_hint,
            'target_alias':cards.get(p.destination_card_id) or account.get(p.destination_account_id) or destinations.get(p.destination_id) or p.target_hint,
            'amount':p.amount,'unit':p.unit,'scale':p.scale,'transfer_method':p.transfer_method,'missing':p.missing(),
            **({'balance_condition':p.balance_condition.model_dump(include={'op','amount_rial'})}
               if p.balance_condition else {})}


def transfer_changes(request, bank, customer_id):
    """Map only explicitly supplied changes. Omitted parameters stay unchanged."""
    from .transfers import resolve_transfer
    from app.v3.domain.financial.contracts import TransferRequest
    provided=request.model_dump(exclude_none=True,exclude={'operation_id','revision'})
    resolved=resolve_transfer(TransferRequest.model_validate(provided),bank,customer_id)
    changes={}
    if request.source_alias is not None:
        changes['source_account_id']=resolved.source_account_id
        changes['source_card_id']=resolved.source_card_id
        if resolved.source_hint: changes['source_hint']=resolved.source_hint
    if request.target_alias is not None:
        changes.update(destination_account_id=resolved.destination_account_id,destination_id=resolved.destination_id,destination_card_id=resolved.destination_card_id)
        if resolved.target_hint: changes['target_hint']=resolved.target_hint
    if request.amount is not None:
        changes['amount']=request.amount; changes['scale']=request.scale
    for k in ('unit','transfer_method'):
        if getattr(request,k) is not None: changes[k]=getattr(request,k)
    if not changes: raise ValueError('Empty transfer update')
    return changes


def installment_changes(request, current, bank, customer_id, memory):
    from .routing import resolve_installment, InstallmentRequest
    data=request.model_dump(exclude_none=True,exclude={'operation_id','revision'})
    retained = current.loan_id if request.selector and not request.loan_alias else None
    resolved = resolve_installment(InstallmentRequest.model_validate(data), bank, customer_id,
                                   memory=memory, retained_loan_id=retained)
    changes={}
    if request.source_alias is not None: changes['source_account_id']=resolved.source_account_id
    if any(getattr(request,k) is not None for k in ('loan_alias','selector','row_number')):
        changes.update(installment_id=resolved.installment_id, loan_id=resolved.loan_id,
                       selection_due_date=resolved.selection_due_date)
    if not changes: raise ValueError('Empty installment update')
    return changes
