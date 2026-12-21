"""M12 finite, ordered synthetic batches. No execution authority here.

Preflight on a private copy, bind every member/condition/quote to the group
challenge, then revalidate before executing. Only the M11 trusted transaction
persists effects. Never split an installment or silently substitute sources.
"""
from datetime import date
from operator import gt, ge, eq, ne, lt, le
from .contracts import persisted_plan, BatchPlan, BatchMember, Plan, CatalogCondition
from . import domain
from ..data_access.fixture_view import semantic_view
from ..data_access.catalog import CATALOG, field_spec
from ..data_access.contracts import Predicate, predicates
from ..data_access.service import _matches
from ..security.context import AccessDenied

OPS={'GT':gt,'GTE':ge,'EQ':eq,'NE':ne,'LT':lt,'LTE':le}


def members_for(plan, snapshot, metadata, owner):
    if plan.members is not None:
        return plan.members
    f=plan.funding
    rows=domain.directory(snapshot,metadata,owner)
    # Validate ALL delegated identities, even if the target is already funded.
    accounts=[domain.find(rows['accounts'],'account_id',i) for i in f.source_account_ids]
    domain.find(rows['accounts'],'account_id',f.destination_account_id)
    domain.find(rows['destinations'],'destination_id',f.destination_id)
    remaining=f.amount*(10 if f.unit=='TOMAN' else 1)
    if remaining>domain.MAX_AMOUNT_RIAL or remaining%10:
        raise domain.Rejected('INVALID_AMOUNT_OR_UNIT')
    output=[]
    for a in accounts:
        capacity=max(0,min(f.max_per_source_rial,a['balance_rial']-f.reserve_rial))
        assigned=min(capacity,remaining)
        if assigned and len(output)<f.max_sources:
            output.append(BatchMember(plan=Plan(kind='TRANSFER',source_account_id=a['account_id'],
                destination_account_id=f.destination_account_id,destination_id=f.destination_id,amount=assigned,unit='IRR')))
            remaining-=assigned
    if remaining: raise domain.Rejected('FUNDING_SHORTFALL')
    return output


def condition_view(condition, snapshot, metadata, owner):
    if condition is None: return None
    if isinstance(condition,CatalogCondition):
        _,rows=semantic_view(snapshot,owner,metadata=metadata)
        # Validate every ID before evaluating AND/OR/NOT_EXISTS. Missing or
        # foreign IDs are access failures, never proof of a negative condition.
        def display_operand(spec,value):
            if spec.kind!='id' or value is None: return value
            target=CATALOG[spec.target]
            record=domain.find(rows[spec.target],target.key,value)
            if 'alias' in record: return record['alias']
            if spec.target=='installments':
                loan=domain.find(rows['loans'],'loan_id',record['loan_id'])
                return f"{loan['alias']} / {record['due_date']}"
            raise AccessDenied('ACCESS_DENIED')
        for p in predicates(condition.filter):
            spec=field_spec(condition.entity,p.field)
            for v in p.value if isinstance(p.value,list) else [p.value]: display_operand(spec,v)
        def display(node):
            if not isinstance(node,Predicate): return {'op':node.op,'children':[display(c) for c in node.children]}
            spec=field_spec(condition.entity,node.field)
            val=[display_operand(spec,v) for v in node.value] if isinstance(node.value,list) else display_operand(spec,node.value)
            return {'field':node.field,'label':spec.label,'op':node.op,'value':val,'unit':spec.unit}
        count=sum(_matches(r,condition.filter) for r in rows[condition.entity])
        return {'type':'CATALOG','entity':condition.entity,'quantifier':condition.quantifier,
                'filter':display(condition.filter),'match_count':count,
                'matched':bool(count) if condition.quantifier=='EXISTS' else not count}
    row=domain.find(domain.directory(snapshot,metadata,owner)['accounts'],'account_id',condition.account_id)
    return {'account_label':row['alias'],'op':condition.op,'amount_rial':condition.amount_rial,
            'observed_rial':row['balance_rial'],'matched':OPS[condition.op](row['balance_rial'],condition.amount_rial)}


def quote_batch(plan, snapshot, metadata, owner):
    plan=BatchPlan.model_validate(plan.model_dump())
    members=members_for(plan,snapshot,metadata,owner)
    # Every member is authorized and fully validated, including false conditions.
    # Eligibility of a false member is not required, but IDs/amounts remain checked.
    data,meta=snapshot,metadata; items=[]
    day=date.fromisoformat(snapshot['accounts']['as_of'])
    for i,m in enumerate(members):
        if m.plan.balance_condition: raise domain.Rejected('NESTED_CONDITION_NOT_SUPPORTED')
        cond=condition_view(m.condition,data,meta,owner)
        execute=cond is None or cond['matched']
        q,status=domain.quote(m.plan,data,meta,owner,check_eligibility=execute)
        if status!='AWAITING_CONFIRMATION': raise domain.Rejected('BATCH_MEMBER_INCOMPLETE')
        items.append({'index':i,'plan':persisted_plan(m.plan),'condition':cond,'quote':q,
                      'decision':'EXECUTE' if execute else 'SKIP_CONDITION'})
        if execute:
            data,meta,_=domain.apply(m.plan,q,data,meta,owner,'preview-'+str(i),day)
    chosen=[r['quote'] for r in items if r['decision']=='EXECUTE']
    funding_sources=None
    if plan.funding:
        rows=domain.directory(snapshot,metadata,owner)
        funding_sources=[domain.find(rows['accounts'],'account_id',ref)['alias'] for ref in plan.funding.source_account_ids]
    return {'kind':'BATCH','synthetic':True,'funding_sources':funding_sources,'policy_version':'m12-mock-batch-v1','policy':plan.policy,
            'missing':[],'items':items,'amount_rial':sum(q['amount_rial'] for q in chosen),
            'fee_rial':sum(q['fee_rial'] for q in chosen),'total_debit_rial':sum(q['total_debit_rial'] for q in chosen)},'AWAITING_CONFIRMATION'


def apply_batch(plan, approved, snapshot, metadata, owner, operation_id, today):
    actual,_=quote_batch(plan,snapshot,metadata,owner)
    if actual!=approved: raise domain.Rejected('QUOTE_CHANGED')
    members=members_for(plan,snapshot,metadata,owner)
    data,meta=snapshot,metadata; outcomes=[]; stopped=False
    for i,(member,item) in enumerate(zip(members,approved['items'],strict=True)):
        outcome={'index':i,'status':'NOT_EXECUTED' if stopped else 'SKIPPED','receipt':None,'error_code':None}
        if not stopped:
            try:
                cond=condition_view(member.condition,data,meta,owner)
                if cond!=item['condition']: raise domain.Rejected('CONDITION_CHANGED')
                if item['decision']=='EXECUTE':
                    data,meta,receipt=domain.apply(member.plan,item['quote'],data,meta,owner,f'{operation_id}-{i}',today)
                    outcome.update(status='SUCCEEDED',receipt=receipt)
            except domain.Rejected as exc:
                outcome.update(status='FAILED',error_code=str(exc));stopped=True
        outcomes.append(outcome)
    successes=sum(x['status']=='SUCCEEDED' for x in outcomes)
    if stopped and not successes:
        # No effects: retain the complete failed member receipt via FAILED_BATCH.
        result='FAILED_BATCH'
    else: result='PARTIAL' if stopped else 'SUCCEEDED'
    return data,meta,{'operation_id':operation_id,'kind':'BATCH','status':result,'synthetic':True,
        'executed_date':today.isoformat(),'quote':approved,'items':outcomes,
        'executed_count':successes,'skipped_count':sum(x['status']=='SKIPPED' for x in outcomes)}
