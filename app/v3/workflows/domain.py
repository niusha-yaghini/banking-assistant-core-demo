"""Deterministic mock workflow policy. No network, model, credentials or real rails."""
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
from ..banking.contracts import validate_result
from ..security.context import AccessDenied
from ..data_access.fixture_view import semantic_view
from .contracts import Plan, amount_in_rial

POLICY_VERSION = 'm11-mock-v1'
PERMISSION = frozenset({'mock_banking.read','mock_banking.prepare','conversation.write'})
CONFIRM_PERMISSION = PERMISSION | {'mock_banking.confirm'}
TERMINAL = frozenset({'SUCCEEDED','FAILED','CANCELLED','EXPIRED','INVALIDATED','PARTIAL','FAILED_BATCH'})
PENDING = frozenset({'WAITING_INPUT','AWAITING_CONFIRMATION'})
MAX_AMOUNT_RIAL = 10**12
MAX_DESTINATIONS = 100

class Rejected(ValueError):
    """Safe enumerated business rejection; no effect has occurred."""

def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()

def digest(value):
    return sha256(canonical(value)).hexdigest()

def authorize(context, *, confirm=False):
    context.require_access(context.scope,permissions=CONFIRM_PERMISSION if confirm else PERMISSION)
    if context.environment!='MOCK': raise AccessDenied('ACCESS_DENIED')

def find(rows, key, identity):
    if identity is None: return None
    match=next((r for r in rows if r[key]==identity),None)
    if match is None: raise AccessDenied('ACCESS_DENIED')
    return match

def prefix_for(customer_id):
    return sha256(('m04:'+customer_id).encode()).hexdigest()[:16]

def directory(snapshot, metadata, customer_id):
    _, rows=semantic_view(snapshot,customer_id,metadata=metadata)
    if metadata.get('remote'):
        # Funding choices, reserves and shortfalls use withdrawable balances.
        balances=metadata['available_balances']
        rows['accounts']=[{**a,'balance_rial':balances[a['account_id']],
                           'balance_toman':balances[a['account_id']]//10} for a in rows['accounts']]
    return {k:rows[k] for k in ('accounts','cards','installments','loans','destinations','transfer_methods')}

def quote(plan, snapshot, metadata, customer_id, *, check_eligibility=True):
    """Validate even supplied partial identifiers before reporting missing fields."""
    from .contracts import BatchPlan
    if isinstance(plan,BatchPlan) and metadata.get('remote'):
        raise Rejected('SEPARATE_CONFIRMATIONS_REQUIRED')
    if isinstance(plan,BatchPlan):
        from .batch import quote_batch
        return quote_batch(plan,snapshot,metadata,customer_id)
    plan=Plan.model_validate(plan.model_dump())
    if not metadata.get('remote') and (plan.member_condition or plan.rail or plan.description):
        raise Rejected('UNSUPPORTED_PARAMETER')
    rows=directory(snapshot,metadata,customer_id)
    source=find(rows['accounts'],'account_id',plan.source_account_id)
    dest_account=find(rows['accounts'],'account_id',plan.destination_account_id)
    dest=find(rows['destinations'],'destination_id',plan.destination_id)
    if plan.destination_reference:
        from .recipient_resolution import token_destination, token_parts, KINDS
        if KINDS.get(plan.transfer_method)!=token_parts(plan.destination_reference)[0]: raise Rejected('DESTINATION_METHOD_MISMATCH')
        dest=token_destination(plan,customer_id)
        saved=next((r for r in rows['destinations'] if r['destination_id']==dest['destination_id']),None)
        if saved:
            if saved['alias']!=plan.target_hint: raise Rejected('DESTINATION_ALIAS_EXISTS')
            dest=saved
        elif len(metadata.get('destinations',[]))>=MAX_DESTINATIONS: raise Rejected('DESTINATION_LIMIT')
    source_card=find(rows['cards'],'card_id',plan.source_card_id)
    target_card=find(rows['cards'],'card_id',plan.destination_card_id)
    for card,account in ((source_card,source),(target_card,dest_account)):
        if card and (not account or card['account_id']!=account['account_id'] or card['status']!='ACTIVE'):
            raise Rejected('INVALID_CARD_ACCOUNT')
    inst=find(rows['installments'],'installment_id',plan.installment_id)
    if source and dest_account and source['account_id']==dest_account['account_id']:
        raise Rejected('SAME_ACCOUNT')
    loan_hint=find(rows['loans'],'loan_id',plan.loan_id)
    if inst and plan.selection_due_date and inst['due_date']!=plan.selection_due_date:
        raise Rejected('INSTALLMENT_DATE_MISMATCH')
    if inst and loan_hint and inst['loan_id']!=loan_hint['loan_id']:
        raise Rejected('INSTALLMENT_LOAN_MISMATCH')
    if plan.kind=='TRANSFER' and plan.transfer_method=='CARD_TO_CARD' and dest and dest['kind']!='SYNTHETIC_CARD':
        raise Rejected('CARD_DESTINATION_REQUIRED')
    if plan.kind=='TRANSFER' and plan.transfer_method=='INTERBANK' and dest and dest['kind']!='SYNTHETIC_IBAN':
        raise Rejected('DESTINATION_METHOD_MISMATCH')
    if plan.kind=='TRANSFER' and plan.transfer_method=='INTERNAL' and dest and dest['kind']=='SYNTHETIC_IBAN':
        raise Rejected('DESTINATION_METHOD_MISMATCH')
    condition={}
    if plan.member_condition:
        from .batch import condition_view
        if getattr(plan.member_condition,'entity',None) in ('recipients','destinations') or getattr(plan.member_condition,'entity',None) in metadata.get('unavailable',[]):
            raise Rejected('UNSUPPORTED_CONDITION')
        view=condition_view(plan.member_condition,snapshot,metadata,customer_id)
        condition={'member_condition':view}
        if not view['matched']: return {'missing':[],**condition},'FAILED'
    if plan.balance_condition and plan.source_account_id:
        from .batch import condition_view
        view=condition_view(plan.balance_condition,snapshot,metadata,customer_id)
        condition={'balance_condition':view}
        if not view['matched']:
            return {'missing':[],**condition},'FAILED'
    missing=plan.missing()
    if missing: return {'missing':missing,**condition},'WAITING_INPUT'
    amount=0; label=None; target=None; loan=None
    if plan.kind=='TRANSFER':
        amount=amount_in_rial(plan.amount,plan.unit,plan.scale)
        label=(dest_account or dest)['alias']
        target='OWN_ACCOUNT' if dest_account else dest['kind']
    elif plan.kind=='PAY_INSTALLMENT':
        loan=find(rows['loans'],'loan_id',inst['loan_id'])
        if check_eligibility and inst['status']=='PAID': raise Rejected('INSTALLMENT_ALREADY_PAID')
        amount=inst['amount_rial']; label=loan['alias']; target='INSTALLMENT'
        if check_eligibility and loan['remaining_debt_rial']<amount: raise Rejected('INSTALLMENT_EXCEEDS_DEBT')
    else:
        if len(metadata.get('destinations',[]))>=MAX_DESTINATIONS: raise Rejected('DESTINATION_LIMIT')
        if any(r['alias']==plan.alias for r in rows['destinations']): raise Rejected('DESTINATION_ALIAS_EXISTS')
        label=plan.alias; target=plan.destination_kind
    # Exact existing whole-toman bank contract. Never round an operation amount.
    if amount>MAX_AMOUNT_RIAL or amount%10: raise Rejected('INVALID_AMOUNT_OR_UNIT')
    fee=0  # explicit Stage A fixed policy, not a real fee schedule
    available=metadata.get('available_balances',{}).get(plan.source_account_id,source['balance_rial'] if source else 0)
    if source and source['status']!='ACTIVE' or dest_account and dest_account['status']!='ACTIVE':
        raise Rejected('ACCOUNT_INACTIVE')
    if plan.require_sufficient_funds:
        condition['funds_condition']={'observed_rial':available,'required_rial':amount+fee,'matched':available>=amount+fee}
        if available<amount+fee: return {'missing':[],**condition},'FAILED'
    if check_eligibility and source and available<amount+fee: raise Rejected('INSUFFICIENT_FUNDS')
    if check_eligibility and dest_account and dest_account['balance_rial']+amount>10**15: raise Rejected('BALANCE_LIMIT')
    method_details={}
    if plan.kind=='TRANSFER' and plan.transfer_method in ('INTERNAL','CARD_TO_CARD','INTERBANK'):
        method_details={'transfer_method':plan.transfer_method}
        if source_card: method_details['source_card_label']=source_card['alias']
        if target_card: method_details['target_card_label']=target_card['alias']
        if dest: method_details['target_card_label']=dest['masked_reference']
    return {**method_details,**condition,'missing':[], 'kind':plan.kind, 'source_label':source['alias'] if source else None,
            'target_label':label,'target_type':target,'amount_rial':amount,'fee_rial':fee,
            'total_debit_rial':amount+fee,'policy_version':POLICY_VERSION,
            'installment_due_date':inst['due_date'] if inst else None,
            'synthetic':True},'AWAITING_CONFIRMATION'

def apply(plan, approved_quote, snapshot, metadata, customer_id, operation_id, today):
    """Revalidate and mutate only a local copy. Caller atomically persists bank + receipt."""
    if metadata.get('remote'): raise AccessDenied('REMOTE_EFFECT_REQUIRED')
    from .contracts import BatchPlan
    if isinstance(plan,BatchPlan):
        from .batch import apply_batch
        return apply_batch(plan,approved_quote,snapshot,metadata,customer_id,operation_id,today)
    actual,status=quote(plan,snapshot,metadata,customer_id)
    if status!='AWAITING_CONFIRMATION' or actual!=approved_quote: raise Rejected('QUOTE_CHANGED')
    data=deepcopy(snapshot); meta=deepcopy(metadata); amount=actual['amount_rial']; prefix=prefix_for(customer_id)
    receipt={'operation_id':operation_id,'kind':plan.kind,'status':'SUCCEEDED','synthetic':True,
             'executed_date':today.isoformat(),'quote':deepcopy(actual)}
    if plan.kind=='REGISTER_DESTINATION':
        recipient_id=f'recipient-{prefix}-reg-{operation_id}'
        destination_id=f'destination-{prefix}-reg-{operation_id}'
        # Backend issues only synthetic destination identifiers. No external bank account data.
        meta.setdefault('destinations',[]).append({'destination_id':destination_id,'recipient_id':recipient_id,
            'alias':plan.alias,'kind':plan.destination_kind,'masked_reference':'SYN-****-00'})
    else:
        if plan.kind=='TRANSFER' and plan.destination_reference:
            from .recipient_resolution import token_destination
            dest=token_destination(plan,customer_id)
            registered=meta.setdefault('destinations',[])
            if not any(r['destination_id']==dest['destination_id'] for r in registered): registered.append(dest)
        accounts=data['accounts']['items']; source=find(accounts,'account_id',plan.source_account_id)
        def balance(row,delta):
            row['balance_rial']+=delta; row['balance_toman']=row['balance_rial']//10
        balance(source,-actual['total_debit_rial'])
        tx=[]
        def transaction(account,direction,amount,suffix):
            tx.append({'transaction_id':f'txn-{prefix}-{operation_id}-{suffix}','account_id':account['account_id'],
                       'date':today.isoformat(),'direction':direction,'amount_rial':amount,'amount_toman':amount//10})
        transaction(source,'DEBIT',amount,'debit')
        if plan.destination_account_id:
            destination=find(accounts,'account_id',plan.destination_account_id)
            balance(destination,amount); transaction(destination,'CREDIT',amount,'credit')
        if plan.kind=='PAY_INSTALLMENT':
            inst=find(data['installments']['items'],'installment_id',plan.installment_id)
            loan=find(data['loans']['items'],'loan_id',inst['loan_id'])
            inst['status']='PAID'; loan['remaining_debt_rial']-=amount; loan['remaining_debt_toman']=loan['remaining_debt_rial']//10
            meta.setdefault('payment_dates',{})[inst['installment_id']]=today.isoformat()
        transactions=data['transactions']; transactions['items']=(tx+transactions['items'])[:100]
        category='BILL' if plan.kind=='PAY_INSTALLMENT' else 'TRANSFER'
        categories={**meta.get('transaction_categories',{}),**{r['transaction_id']:category for r in tx}}
        retained={r['transaction_id'] for r in transactions['items']}
        meta['transaction_categories']={key:value for key,value in categories.items() if key in retained}
        total=sum(a['balance_rial'] for a in accounts)
        data['accounts']['summary']={'total_balance_rial':total,'total_balance_toman':total//10}
    for entity,result in data.items():
        result['as_of']=max(result['as_of'],today.isoformat())
        result['count']=len(result['items']); result['status']='SUCCESS' if result['count'] else 'EMPTY'
        if entity=='transactions':
            result['coverage']['from']=min(r['date'] for r in result['items'])
            result['coverage']['to']=result['as_of']
        data[entity]=validate_result(entity,result)
    directory(data,meta,customer_id)  # typed rows/relations, duplicate identities, limits
    return data,meta,receipt
