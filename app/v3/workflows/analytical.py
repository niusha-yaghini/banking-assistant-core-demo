"""Terminal read workflows: one model selection, one scoped snapshot, deterministic math."""
from datetime import date, timedelta, datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal
from pydantic import Field, model_validator
from ..contracts import Contract, NonNegativeInt, TextBlock, CollectionBlock, ChartBlock, ChartPoint, InteractionBlock, InteractionOption
from app.v3.domain.queries.contracts import Period, SemanticPeriod
from ..data_access.tool_arguments import period_schema
from app.v3.domain.calendar import resolve_period
from uuid import uuid4
from ..interactions.service import TTL
from ..agent.capabilities import Capability
from app.v3.domain.banking.access import authorize, PERMISSION
from app.v3.domain.calendar import jalali_parts, jalali_to_date, jalali_display
from app.v3.domain.queries.fixture_view import semantic_view, subtract_months
from app.v3.application.ports.llm import ProviderError
from ..responses.binding import RenderedResponse
from app.v3.domain.financial.transfer_slots import matching_aliases
from app.v3.domain.financial.contracts import Alias, Plan
from app.v3.domain.financial.domain import quote, Rejected
from .result_selection import ResultFilter, select_results

SOURCE = 'analytical-workflow-v1'
NAMES = ('installment_affordability', 'compare_spending')
MONTHS = ('فروردین','اردیبهشت','خرداد','تیر','مرداد','شهریور','مهر','آبان','آذر','دی','بهمن','اسفند')


class AffordabilityArguments(Contract):
    loan_alias: Alias | None = None
    account_alias: Alias | None = None
    selector: Literal['FIRST_UNPAID','OVERDUE','UNPAID','EXACT_DUE_DATE'] = 'FIRST_UNPAID'
    evaluation: Literal['COLLECTIVE','INDIVIDUAL'] = 'COLLECTIVE'
    result_filter: ResultFilter = "ALL"
    include_collective_summary: bool | None = None
    due_date: str | None = None
    completion: Literal['final'] = 'final'

    @model_validator(mode='after')
    def date_selector(self):
        if self.evaluation == 'COLLECTIVE' and (self.result_filter != 'ALL' or self.include_collective_summary is False):
            raise ValueError('COLLECTIVE requires ALL and collective summary')
        if (self.selector=='EXACT_DUE_DATE') != (self.due_date is not None):
            raise ValueError('EXACT_DUE_DATE requires due_date; other selectors forbid it')
        if self.due_date is not None and date.fromisoformat(self.due_date).isoformat()!=self.due_date:
            raise ValueError('Invalid ISO due date')
        return self

class ModelAffordabilityArguments(AffordabilityArguments):
    # Match the native schema: semantic choices must be explicit.
    selector: Literal['FIRST_UNPAID','OVERDUE','UNPAID','EXACT_DUE_DATE']
    evaluation: Literal['COLLECTIVE','INDIVIDUAL']


class ScopedAffordabilityArguments(ModelAffordabilityArguments):
    # Injected only by the backend reference adapter after validating the public
    # arguments. Not a model parameter or a traced argument.
    request_text: str


def affordability_scope(proposed, observations, context, run, parents):
    return {**proposed,'request_text':run.original_request}


class Month(Contract):
    month: Annotated[int, Field(strict=True, ge=1, le=12)]
    year: Annotated[int, Field(strict=True, ge=1278, le=1478)] | None = None

ALL_ACCOUNTS = 'در کل (همه حساب‌ها)'

Direction = Literal['DEBIT','CREDIT','BOTH']


class SpendingArguments(Contract):
    months: Annotated[list[Month], Field(min_length=1,max_length=12)] | None = None
    last_n: Annotated[int, Field(strict=True,ge=1,le=12)] | None = None
    period: Period | SemanticPeriod | None = None
    direction: Direction = 'DEBIT'
    account_alias: Alias | None = None
    all_accounts: bool = False
    account_scope: Literal['EACH_ACCOUNT'] | None = None
    completion: Literal['final'] = 'final'

    @model_validator(mode='after')
    def one_period(self):
        if sum(x is not None for x in (self.months,self.last_n,self.period))>1:
            raise ValueError('Choose one period')
        if sum((self.account_alias is not None,self.all_accounts,self.account_scope is not None))>1:
            raise ValueError('Conflicting account scope')
        return self

class AffordabilityRow(Contract):
    alias: str
    balance_rial: NonNegativeInt
    shortfall_rial: NonNegativeInt
    payable: bool
    individually_payable: NonNegativeInt = 0
    affordable_count: NonNegativeInt = 0
    total_debit_rial: NonNegativeInt | None = None

class InstallmentAffordabilityRow(Contract):
    loan_alias: str
    due_date: str | None = None
    amount_rial: NonNegativeInt
    status: Literal['UNPAID','OVERDUE']
    eligible_accounts: list[str] = Field(default_factory=list,max_length=100)

class SpendingRow(Contract):
    label: str
    start: str
    end: str
    effective_start: str | None = None
    effective_end: str | None = None
    amount_rial: NonNegativeInt | None = None
    credit_rial: NonNegativeInt | None = None
    count: NonNegativeInt
    partial: bool
    account_alias: str | None = None

class AnalyticalResult(Contract):
    source: Literal['analytical-workflow-v1'] = SOURCE
    status: Literal['SUCCESS','NO_MATCH','AMBIGUOUS','NO_UNPAID','CHOOSE_ACCOUNT','ACCOUNT_NOT_FOUND','ACCOUNT_AMBIGUOUS','ACCOUNT_INACTIVE','LOAN_SCOPE_MISMATCH','ACCOUNT_SCOPE_MISMATCH'] = 'SUCCESS'
    kind: Literal['affordability','spending']
    as_of: str
    loan_alias: str | None = None
    due_date: str | None = None
    installment_rial: NonNegativeInt | None = None
    selector: Literal['FIRST_UNPAID','OVERDUE','UNPAID','EXACT_DUE_DATE'] = 'FIRST_UNPAID'
    evaluation: Literal['COLLECTIVE','INDIVIDUAL'] = 'COLLECTIVE'
    result_filter: ResultFilter = "ALL"
    include_collective_summary: bool | None = None
    undated_count: NonNegativeInt = 0
    evaluated_count: NonNegativeInt | None = None
    selected_total_rial: NonNegativeInt | None = None
    installments: list[InstallmentAffordabilityRow] = Field(default_factory=list,max_length=100)
    accounts: list[AffordabilityRow] = Field(default_factory=list,max_length=100)
    months: list[SpendingRow] = Field(default_factory=list,max_length=144)
    direction: Direction = 'DEBIT'
    account_label: str | None = None
    account_scope: Literal['EACH_ACCOUNT'] | None = None
    account_options: list[str] = Field(default_factory=list,max_length=11)
    analysis_request: SpendingArguments | None = None

async def snapshot(reader,context):
    authorize(context)
    method=getattr(reader,'snapshot_with_metadata',None)
    if callable(method): data,meta=await method(context)
    else: data,meta=await reader.snapshot(context),{}
    authorize(context)
    day,rows=semantic_view(data,context.customer_id,metadata=meta)
    return data,meta,day,rows

def _loan_matches(loans, alias):
    # Resolve a model-extracted label, not a natural-language intent. A bank/loan
    # prefix is a presentation variant; ambiguity always fails closed.
    from app.v3.domain.financial.aliases import alias_key
    exact=matching_aliases(loans,alias)
    if exact: return exact
    def stem(value):
        key=alias_key(value)
        for prefix in ('وام ','بانک '):
            if key.startswith(prefix): return key[len(prefix):]
        return key
    return [r for r in loans if matching_aliases([{'alias':stem(r['alias'])}],stem(alias))]

def _explicit_aliases(rows, request, *, loan=False):
    """Exact known aliases in the current request, not an intent classifier.

    This is only used after the model chooses affordability; it does not
    select a workflow, infer a selector or guess an amount. Match full aliases
    (including possessive variants) and the canonical bank/loan prefix variant.
    """
    import re
    from app.v3.domain.financial.aliases import alias_key
    from app.v3.domain.financial.transfer_slots import alias_variants
    text=alias_key(request)
    def mentioned(row):
        label=alias_key(row['alias'])
        variants=alias_variants(label)
        if loan and label.startswith('وام '):
            variants|=alias_variants('بانک '+label[4:])
        return any(re.search(r'(?<!\w)'+re.escape(v)+r'(?!\w)',text) for v in variants)
    return [r for r in rows if mentioned(r)]


async def affordability(reader,context,args):
    data,meta,day,rows=await snapshot(reader,context)
    if 'installments' in meta.get('unavailable',[]): raise ProviderError('OMIDBANK_INCOMPLETE_SCHEDULE')
    base=dict(kind='affordability',as_of=day.isoformat(),selector=args.selector,evaluation=args.evaluation,result_filter=args.result_filter,
        include_collective_summary=args.include_collective_summary if args.include_collective_summary is not None else args.evaluation=='COLLECTIVE')
    loans=rows['loans']
    request=getattr(args,'request_text','')
    # Exact explicit scope is a trusted constraint on the model's slots. If a
    # named alias is dropped or replaced, never silently widen to all records.
    # Multiple explicit aliases are not guessed or reduced to a single one.
    named_loans=_explicit_aliases(loans,request,loan=True) if request else []
    named_accounts=_explicit_aliases(rows['accounts'],request) if request else []
    if len(named_loans)>1: return AnalyticalResult(**base,status='AMBIGUOUS')
    if len(named_accounts)>1: return AnalyticalResult(**base,status='ACCOUNT_AMBIGUOUS')
    if named_loans:
        if args.loan_alias is not None and _loan_matches(loans,args.loan_alias)!=named_loans:
            return AnalyticalResult(**base,status='LOAN_SCOPE_MISMATCH')
        args=args.model_copy(update={'loan_alias':named_loans[0]['alias']})
    if named_accounts:
        if args.account_alias is not None and matching_aliases(rows['accounts'],args.account_alias)!=named_accounts:
            return AnalyticalResult(**base,status='ACCOUNT_SCOPE_MISMATCH')
        args=args.model_copy(update={'account_alias':named_accounts[0]['alias']})
    if args.loan_alias is not None:
        loans=_loan_matches(loans,args.loan_alias)
        if len(loans)!=1: return AnalyticalResult(**base,status='AMBIGUOUS' if loans else 'NO_MATCH')
    elif args.selector in ('FIRST_UNPAID','EXACT_DUE_DATE') and len(loans)!=1 and not meta.get('remote'):
        return AnalyticalResult(**base,status='AMBIGUOUS' if loans else 'NO_MATCH')
    base['loan_alias']=loans[0]['alias'] if len(loans)==1 else 'همه وام‌ها'
    loan_by_id={l['loan_id']:l for l in loans}
    base['undated_count']=sum(i['loan_id'] in loan_by_id and i['status']!='PAID' and not i.get('due_date') for i in rows['installments'])
    candidates=sorted((i for i in rows['installments'] if i['loan_id'] in loan_by_id and i['status'] in ('UNPAID','OVERDUE')
        and (i['due_date'] or args.selector=='UNPAID')
        and (args.selector!='OVERDUE' or i['status']=='OVERDUE')
        and (args.selector!='EXACT_DUE_DATE' or i['due_date']==args.due_date)),key=lambda i:(i['due_date'] or '9999-12-31',i['installment_id']))
    if args.selector in ('FIRST_UNPAID','EXACT_DUE_DATE'):
        if len(candidates)>1 and candidates[0]['due_date']==candidates[1]['due_date']: return AnalyticalResult(**base,status='AMBIGUOUS')
        candidates=candidates[:1]
    if not candidates: return AnalyticalResult(**base,status='NO_UNPAID')
    if len(candidates)>100: raise ProviderError('INVALID_RESPONSE_BINDING')
    accounts=rows['accounts']
    if args.account_alias is not None:
        accounts=matching_aliases(accounts,args.account_alias)
        if len(accounts)!=1: return AnalyticalResult(**base,status='ACCOUNT_AMBIGUOUS' if accounts else 'ACCOUNT_NOT_FOUND')
        if accounts[0]['status']!='ACTIVE': return AnalyticalResult(**base,status='ACCOUNT_INACTIVE',account_label=accounts[0]['alias'])
        base['account_label']=accounts[0]['alias']
    accounts=[a for a in accounts if a['status']=='ACTIVE']
    available={r['account_id']:r['available_balance_rial'] for r in rows['balances']}
    total=sum(i['amount_rial'] for i in candidates)
    # Verify each installment against the existing authoritative policy. Check
    # cumulative debt and available funds separately; never simulate a debit.
    debt_totals={key:sum(i['amount_rial'] for i in candidates if i['loan_id']==key) for key in loan_by_id}
    debt_ok=all(amount<=loan_by_id[key]['remaining_debt_rial'] for key,amount in debt_totals.items())
    eligible={i['installment_id']:[] for i in candidates}; results=[]
    for a in accounts:
        balance=available[a['account_id']]; debits=0; policy_ok=True; individually=0
        possible=[]
        for i in candidates:
            plan=Plan(kind='PAY_INSTALLMENT',source_account_id=a['account_id'],loan_id=i['loan_id'],installment_id=i['installment_id'])
            try:
                q,status=quote(plan,data,meta,context.customer_id,check_eligibility=False)
                if status!='AWAITING_CONFIRMATION': raise Rejected('INCOMPLETE')
                debit=q['total_debit_rial']; debits+=debit
                if i['amount_rial']>loan_by_id[i['loan_id']]['remaining_debt_rial']: policy_ok=False
                elif balance>=debit and a['balance_rial']>=debit:
                    eligible[i['installment_id']].append(a['alias']); individually+=1
                    possible.append((debit,i['loan_id'],i['amount_rial']))
            except Rejected:
                policy_ok=False
        # Maximize whole rows under a single account budget. Each loan's
        # running principal is also bounded by its outstanding debt.
        remaining=min(balance,a['balance_rial'])
        debt={key:l['remaining_debt_rial'] for key,l in loan_by_id.items()}
        count=0
        for debit,key,principal in sorted(possible):
            if remaining>=debit and debt[key]>=principal:
                remaining-=debit
                debt[key]-=principal
                count+=1
        required=debits if policy_ok else None
        results.append(AffordabilityRow(alias=a['alias'],balance_rial=balance,shortfall_rial=max(0,(required if required is not None else total)-balance),
            payable=policy_ok and debt_ok and balance>=debits and a['balance_rial']>=debits,individually_payable=individually,affordable_count=count,total_debit_rial=required))
    details=[InstallmentAffordabilityRow(loan_alias=loan_by_id[i['loan_id']]['alias'],due_date=i['due_date'],amount_rial=i['amount_rial'],
        status=i['status'],eligible_accounts=eligible[i['installment_id']]) for i in candidates]
    details=select_results(details,args.result_filter,lambda row: bool(row.eligible_accounts))
    return AnalyticalResult(**base,evaluated_count=len(candidates),selected_total_rial=sum(i.amount_rial for i in details),due_date=candidates[0]['due_date'] if len(candidates)==1 else None,installment_rial=total,accounts=results,installments=details)

def spending_from_rows(day,rows,args,window_months):
    base=dict(kind='spending',as_of=day.isoformat(),direction=args.direction)
    year,month,_=jalali_parts(day)
    cutoff=subtract_months(day,window_months)
    if args.period:
        start,end=resolve_period(args.period,day)
        periods=[(jalali_display(start)+' تا '+jalali_display(end),start,end)]
    elif args.months or args.last_n:
        if args.months:
            selected=[(m.year if m.year is not None else year-(m.month>month),m.month) for m in args.months]
        else:
            selected=[(y,m+1) for y,m in (divmod(year*12+month-1-i,12) for i in range(args.last_n-1,-1,-1))]
        if len(set(selected))!=len(selected): raise ProviderError('INVALID_TOOL_CALL')
        periods=[(f'{MONTHS[m-1]} {y}',jalali_to_date(y,m,1),jalali_to_date(y+(m==12),m%12+1,1)-timedelta(days=1)) for y,m in sorted(selected)]
    else:
        periods=[('کل بازه در دسترس',cutoff,day)]
    # Resolve from this customer's current active accounts, not an ID supplied by the model.
    accounts=[a for a in rows['accounts'] if a['status']=='ACTIVE']
    if args.account_scope=='EACH_ACCOUNT':
        account_ids={a['account_id'] for a in accounts}; label='هر حساب به تفکیک'
    elif not args.all_accounts:
        matches=matching_aliases(accounts,args.account_alias) if args.account_alias else []
        if len(matches)!=1:
            return AnalyticalResult(**base,status='CHOOSE_ACCOUNT',account_options=[a['alias'] for a in accounts],
                analysis_request=args.model_copy(update={'account_alias':None,'all_accounts':False}))
        account_ids={matches[0]['account_id']}; label=matches[0]['alias']
    else:
        account_ids={a['account_id'] for a in accounts}; label='همه حساب‌ها'
    groups=[(a['alias'],{a['account_id']}) for a in accounts] if args.account_scope=='EACH_ACCOUNT' else [(None,account_ids)]
    if len(groups)*len(periods)>144:
        raise ProviderError('INVALID_TOOL_CALL')
    result=[]
    for name,start,end in periods:
        low,high=max(start,cutoff),min(end,day)
        covered=low<=high
        for alias,ids in groups:
            matches=[r for r in rows['transactions'] if r['account_id'] in ids
                     and (args.direction=='BOTH' or r['direction']==args.direction)
                     and low.isoformat()<=r['date']<=high.isoformat()] if covered else []
            amount=credit=None
            if args.direction=='BOTH' and covered:
                amount=sum(r['amount_rial'] for r in matches if r['direction']=='DEBIT')
                credit=sum(r['amount_rial'] for r in matches if r['direction']=='CREDIT')
            elif matches or (covered and alias is not None):
                amount=sum(r['amount_rial'] for r in matches)
            result.append(SpendingRow(label=name,start=start.isoformat(),end=end.isoformat(),
                effective_start=low.isoformat() if covered else None,effective_end=high.isoformat() if covered else None,
                amount_rial=amount,credit_rial=credit,count=len(matches),partial=(low,high)!=(start,end),account_alias=alias))
    return AnalyticalResult(**base,account_label=label,account_scope=args.account_scope,months=result)


async def spending(reader,context,args,window_months):
    _,_,day,rows=await snapshot(reader,context)
    return spending_from_rows(day,rows,args,window_months)


def account_choice(block, body, data, metadata, context, window_months):
    """Only an issued, repository-scoped block may reach this path (no model/client plan)."""
    from ..interactions.values import InvalidInteraction
    authorize(context)
    args=SpendingArguments.model_validate(block.analysis_request)
    chosen=next((o.label for o in block.options if o.option_id in body.selected),None)
    day,rows=semantic_view(data,context.customer_id,metadata=metadata)
    if chosen==ALL_ACCOUNTS:
        args=args.model_copy(update={'all_accounts':True})
    else:
        matches=[a for a in rows['accounts'] if a['alias']==chosen and a['status']=='ACTIVE']
        if len(matches)!=1: raise InvalidInteraction('Account selection no longer available')
        args=args.model_copy(update={'account_alias':chosen})
    result=spending_from_rows(day,rows,args,window_months)
    if result.status!='SUCCESS': raise InvalidInteraction('Account selection no longer available')
    return render_result(result,'compare_spending')

def explicit_each(text):
    import re
    return bool(re.search(r'(?<!\w)(?:هر حساب(?:م|ام|ی)?|به تفکیک حساب(?: ها| هام|ام)?|جداگانه برای هر حساب)(?!\w)',text))

def ground_account_scope(proposed, observations, context, run, parents):
    """Validate extracted scope against explicit user wording, never route intent.

    Unclear scope becomes a structured question, not an assumed all-account
    query. This does not affect server-issued selection continuations.
    """
    import re
    from app.v3.domain.financial.aliases import alias_key
    from app.v3.domain.financial.transfer_slots import alias_variants
    result=dict(proposed)
    text=alias_key(run.original_request)
    def mentioned(phrase):
        return bool(re.search(r'(?<!\w)'+re.escape(phrase)+r'(?!\w)',text))
    # Avoid interpreting exclusions or alternatives as a single explicit scope.
    unclear=any(mentioned(x) for x in ('به جز','بجز','غیر از','به غیر از','یا','به جای'))
    if not unclear and explicit_each(text):
        result.update(account_scope='EACH_ACCOUNT',all_accounts=False)
        result.pop('account_alias',None)
    elif result.get('account_scope')=='EACH_ACCOUNT':
        result.pop('account_scope',None)
    if result.get('all_accounts'):
        explicit=any(mentioned(x) for x in ('در کل','همه حساب ها','همه حساب هام','همه حساب هایم','همه حسابام','همه حسابها','تمام حساب ها','تمام حساب هام','تمام حسابام','کل حساب ها','کل حسابام','کل حساب هام','همه حساب های من','تمام حساب های من'))
        if unclear or not explicit: result['all_accounts']=False
    if result.get('account_alias'):
        if unclear or not any(mentioned(x) for x in alias_variants(result['account_alias'])):
            result.pop('account_alias',None)
    return result

def capabilities(reader,settings):
    async def aff(ctx,args): return (await affordability(reader,ctx,args)).model_dump(mode='json',exclude_none=True)
    async def spend(ctx,args): return (await spending(reader,ctx,args,getattr(settings,'transaction_window_months',3))).model_dump(mode='json',by_alias=True,exclude_none=True)
    def compact_aff(_): return {'type':'object','required':['selector','evaluation'],'additionalProperties':False,'properties':{
        'loan_alias':{'type':'string'},'account_alias':{'type':'string'},
        'selector':{'enum':['FIRST_UNPAID','OVERDUE','UNPAID','EXACT_DUE_DATE']},
        'evaluation':{'enum':['COLLECTIVE','INDIVIDUAL']},
        'result_filter':{'enum':['ALL','MATCHING','NON_MATCHING'],'description':'INDIVIDUAL: matching=payable from at least one scoped account; non_matching=not payable; ALL=all evaluated.'},
        'include_collective_summary':{'type':'boolean','description':'Show collective assessment of original candidates only when requested; required true for COLLECTIVE.'},'due_date':{'type':'string'}}}
    def normalize_spend(raw,changes):
        from ..data_access.tool_arguments import normalize_period
        out=dict(raw)
        if out.get('period') is not None: out['period']=normalize_period(out['period'],changes)
        return out
    def compact_spend(_):
        period=period_schema()
        period.pop('description',None)
        return {'type':'object','additionalProperties':False,'properties':{
            'last_n':{'type':'integer','minimum':1,'maximum':12},
            'months':{'type':'array','minItems':1,'maxItems':12,'items':{'type':'object','required':['month'],'additionalProperties':False,'properties':{'month':{'type':'integer','minimum':1,'maximum':12},'year':{'type':'integer'}}}},
            'period':period, 'direction':{'enum':['DEBIT','CREDIT','BOTH']},
            'account_alias':{'type':'string'},'all_accounts':{'type':'boolean'},'account_scope':{'enum':['EACH_ACCOUNT']}}}
    return [Capability('installment_affordability','Read-only balance and installment affordability. Loan/account optional if unrestricted. UNPAID includes overdue; EXACT_DUE_DATE ISO. COLLECTIVE=all together and maximum affordable count; INDIVIDUAL=each separately. Set result_filter MATCHING for which are payable, NON_MATCHING for which are not, ALL for full assessment. Set include_collective_summary only for combined assessment. COLLECTIVE requires ALL. Sole call. Copy named loan/account verbatim; never omit a named scope.',ModelAffordabilityArguments,aff,permissions=PERMISSION,source=SOURCE,result_schema=AnalyticalResult,node_type='WORKFLOW',model_schema_adapter=compact_aff,reference_adapter=affordability_scope,resolved_arguments=ScopedAffordabilityArguments,recoverable_statuses=frozenset({'ACCOUNT_SCOPE_MISMATCH','LOAN_SCOPE_MISMATCH','ACCOUNT_NOT_FOUND','NO_MATCH'})),
            Capability('compare_spending','DEBIT expenses, CREDIT inflows, BOTH to compare; months/last_n (Jalali incl current) or period; omit for available window. EACH_ACCOUNT=separate, all_accounts=combined, account_alias=one. Explicit scope only.',SpendingArguments,spend,permissions=PERMISSION,source=SOURCE,result_schema=AnalyticalResult,node_type='WORKFLOW',model_schema_adapter=compact_spend,argument_normalizer=normalize_spend,reference_adapter=ground_account_scope,resolved_arguments=SpendingArguments)]

def money(n): return f'{n:,}'.translate(str.maketrans('0123456789,','۰۱۲۳۴۵۶۷۸۹٬'))+' ریال'
def render(call,obs,context,run):
    context.require_access(run.scope,permissions=PERMISSION)
    if obs.scope!=run.scope or obs.run_id!=run.run_id or obs.source!=SOURCE or obs.tool_name!=call.capability.name or not run.created_at<=obs.created_at<=datetime.now(timezone.utc): raise ProviderError('INVALID_RESPONSE_BINDING')
    return render_result(AnalyticalResult.model_validate(obs.data),call.capability.name,(obs.producer_node_id,))

def render_result(data,name,observation_nodes=()):
    blocks=[]
    def text(s): blocks.append(TextBlock(content=s))
    if data.kind=='affordability':
        if data.undated_count and data.selector!='UNPAID':
            text(f'{data.undated_count} قسط پرداخت‌نشده تاریخ سررسید ندارد و از بررسی تاریخی کنار گذاشته شد.')
        if data.status!='SUCCESS':
            text({'NO_MATCH':'وام مورد نظر پیدا نشد. نام وام را مشخص کنید.','AMBIGUOUS':'برای انتخاب قسط یا وام، اطلاعات دقیق‌تری لازم است.',
                  'NO_UNPAID':'قسطی مطابق شرایط درخواستی وجود ندارد.', 'ACCOUNT_NOT_FOUND':'حساب مورد نظر پیدا نشد. نام حساب را مشخص کنید.',
                  'ACCOUNT_AMBIGUOUS':'بیش از یک حساب مطابق نام درخواستی پیدا شد. نام دقیق حساب را مشخص کنید.',
                  'ACCOUNT_INACTIVE':'حساب مورد نظر فعال نیست و برای پرداخت قابل استفاده نیست.',
                  'LOAN_SCOPE_MISMATCH':'وام مشخص‌شده در درخواست با وام انتخاب‌شده مطابقت ندارد. لطفاً نام وام مورد نظر را مشخص کنید.',
                  'ACCOUNT_SCOPE_MISMATCH':'حساب مشخص‌شده در درخواست با حساب انتخاب‌شده مطابقت ندارد. لطفاً نام حساب مورد نظر را مشخص کنید.'}[data.status])
        else:
            subject={'FIRST_UNPAID':'اولین قسط پرداخت‌نشده','OVERDUE':'اقساط معوقه','UNPAID':'اقساط پرداخت‌نشده (شامل معوقه)','EXACT_DUE_DATE':'قسط با سررسید انتخابی'}[data.selector]
            if data.account_label and data.accounts: text(f'موجودی قابل برداشت {data.accounts[0].alias}: {money(data.accounts[0].balance_rial)}')
            collective=data.include_collective_summary if data.include_collective_summary is not None else data.evaluation=='COLLECTIVE'
            if data.result_filter=='ALL':
                text(f'{subject} — {data.loan_alias}: مجموع {money(data.installment_rial)}')
            else:
                label='قابل پرداخت به‌صورت مستقل' if data.result_filter=='MATCHING' else 'غیرقابل پرداخت به‌صورت مستقل'
                text(f'{subject} — {data.loan_alias}: {len(data.installments)} قسط {label} از {data.evaluated_count} قسط بررسی‌شده.')
                if data.installments:
                    text(f'مجموع مبلغ اقساط نمایش‌داده‌شده: {money(data.selected_total_rial)}')
                else:
                    text('هیچ قسطی مطابق معیار انتخاب نتیجه وجود ندارد.')
            if (data.evaluated_count or 0)>1 and data.result_filter=='ALL' and data.accounts:
                text('حداکثر تعداد اقساط قابل پرداخت از هر حساب، با شروع از کمترین مبلغ و در محدوده بررسی‌شده: '+
                     '، '.join(f'{a.alias} {a.affordable_count} قسط' for a in data.accounts)+'.')
            if data.installments:
                headers=('وام','سررسید شمسی','مبلغ','وضعیت')
                detail_rows=[(i.loan_alias,jalali_display(i.due_date),money(i.amount_rial),'معوقه' if i.status=='OVERDUE' else 'پرداخت‌نشده') for i in data.installments]
                if data.evaluation=='INDIVIDUAL':
                    headers+=('حساب‌های قابل پرداخت به‌تنهایی',)
                    detail_rows=[(*row,'، '.join(i.eligible_accounts) or 'هیچ‌کدام') for row,i in zip(detail_rows,data.installments)]
                blocks.append(CollectionBlock(type='table',headers=headers,rows=tuple(detail_rows)))
            if data.evaluation=='INDIVIDUAL':
                text('امکان پرداخت هر قسط مستقل از سایر اقساط و با موجودی فعلی بررسی شده است؛ این به معنای امکان پرداخت هم‌زمان همه اقساط نیست.')
            if collective:
                if data.result_filter!='ALL':
                    text('تحلیل مجموع همه اقساط بررسی‌شده (پیش از فیلتر):')
                if data.accounts:
                    blocks.append(CollectionBlock(type='table',headers=('حساب','موجودی قابل برداشت','کسری مبلغ مجموع','امکان پرداخت همه'),rows=tuple((a.alias,money(a.balance_rial),money(a.shortfall_rial),'قابل پرداخت' if a.payable else 'غیرقابل پرداخت') for a in data.accounts)))
                eligible=[a.alias for a in data.accounts if a.payable]
                if data.account_label and data.accounts:
                    a=data.accounts[0]
                    if a.payable:
                        text(f'موجودی {a.alias} برای پرداخت همه اقساط انتخاب‌شده کافی است. موجودی پس از پرداخت فرضی: {money(a.balance_rial-a.total_debit_rial)}.')
                    elif a.shortfall_rial:
                        text(f'{a.alias} برای پرداخت همه اقساط انتخاب‌شده {money(a.shortfall_rial)} کسری مبلغ دارد.')
                    else: text(f'پرداخت همه اقساط انتخاب‌شده از {a.alias} مطابق شرایط بانکی امکان‌پذیر نیست.')
                else:
                    text('از '+ ' یا '.join(eligible)+' می‌توانید همه اقساط انتخاب‌شده را پرداخت کنید.' if eligible else 'هیچ حساب فعالی به تنهایی امکان پرداخت همه اقساط انتخاب‌شده را ندارد.')
            text('این بررسی صرفاً اطلاعاتی است؛ هیچ پرداختی انجام نشده است.')
    elif data.status=='CHOOSE_ACCOUNT':
        subject={'DEBIT':'خرج و مخارج','CREDIT':'مبالغ ورودی','BOTH':'واریزها و برداشت‌های'}[data.direction]
        prompt=f'{subject} کدام حساب را می‌خواهید بررسی کنم؟'
        block=InteractionBlock(interaction_id=uuid4().hex,kind='action_buttons',prompt=prompt,
            options=tuple(InteractionOption(option_id=uuid4().hex,label=a) for a in (*data.account_options,ALL_ACCOUNTS)),
            continuation='collect',expires_at=datetime.now(timezone.utc)+TTL,
            analysis_request=data.analysis_request.model_dump(mode='json',by_alias=True,exclude_none=True))
        return RenderedResponse('\n'.join([prompt,*(o.label for o in block.options)]),blocks=(block,),
            observation_nodes=observation_nodes,terminal_workflow=name)
    elif data.direction=='BOTH':
        text(f'مقایسهٔ واریز و برداشت — {data.account_label}')
        rows=[]
        for r in data.months:
            label=' · '.join(filter(None,[r.account_alias,r.label]))
            if r.credit_rial is None or r.amount_rial is None:
                rows.append((label,'—','—','خارج از بازه'))
            else:
                if r.partial:
                    label+=' (بازه ناقص)'
                rows.append((label,money(r.credit_rial),money(r.amount_rial),money(r.credit_rial-r.amount_rial)))
        for start in range(0,len(rows),100):
            blocks.append(CollectionBlock(type='table',headers=('بازه','واریز','برداشت','خالص واریز منهای برداشت'),
                                          rows=tuple(rows[start:start+100])))
        text('مبالغ فقط از نمونهٔ تراکنش‌ها محاسبه شده‌اند. صفر یعنی در این نمونه مبلغی ثبت نشده است.')
    else:
        metric='واریزها' if data.direction=='CREDIT' else 'برداشت‌ها'
        text(f'مجموع {metric} — {data.account_label}')
        if data.account_scope=='EACH_ACCOUNT':
            for start in dict.fromkeys(r.start for r in data.months):
                group=[r for r in data.months if r.start==start]
                text(group[0].label)
                points=tuple(ChartPoint(label=r.account_alias,value=money(r.amount_rial),number=str(r.amount_rial)) for r in group if r.amount_rial is not None)
                if points: blocks.append(ChartBlock(chart_type='bar',x_label='حساب',y_label=f'مجموع {metric} (ریال)',points=points))
                blocks.append(CollectionBlock(type='table',headers=('حساب',f'مجموع {metric}'),rows=tuple((r.account_alias,money(r.amount_rial) if r.amount_rial is not None else 'داده کافی نیست') for r in group)))
                valid=[r for r in group if r.amount_rial is not None]
                if valid:
                    total=sum(r.amount_rial for r in valid); text(f'مجموع ثبت‌شده: {money(total)}')
                    if total:
                        top=max(valid,key=lambda r:r.amount_rial); text(f'بیشترین مبلغ ثبت‌شده مربوط به {top.account_alias} است ({Decimal(top.amount_rial)*100/Decimal(total):.1f} درصد مجموع).')
            text('نتیجه فقط بر اساس نمونه محدود تراکنش‌ها است؛ صفر یعنی در نمونه رکوردی پیدا نشد، نه صورت‌حساب کامل.')
            text('تاریخ داده (شمسی): '+jalali_display(data.as_of))
            content='\n'.join(b.content if isinstance(b,TextBlock) else '\n'.join(' | '.join(row) for row in b.rows) if isinstance(b,CollectionBlock) else '' for b in blocks).strip()
            return RenderedResponse(content,observation_nodes=observation_nodes,blocks=tuple(blocks),terminal_workflow=name)
        points=tuple(ChartPoint(label=r.label,value=money(r.amount_rial),number=str(r.amount_rial)) for r in data.months if r.amount_rial is not None)
        if points and len(data.months)>1: blocks.append(ChartBlock(chart_type='bar',x_label='ماه',y_label=f'مجموع {metric} (ریال)',points=points))
        blocks.append(CollectionBlock(type='table',headers=('ماه / بازه',f'مجموع {metric}','پوشش زمانی'),rows=tuple((r.label,money(r.amount_rial) if r.amount_rial is not None else 'داده کافی نیست',('تا '+jalali_display(r.effective_end)+' (بازه ناقص)' if r.partial and r.effective_end else 'خارج از بازه' if not r.effective_end else 'نمونه محدود')) for r in data.months)))
        for a,b in zip(data.months,data.months[1:]):
            if a.amount_rial is None or b.amount_rial is None: continue
            diff=b.amount_rial-a.amount_rial
            if not diff: text(f'مجموع {metric} ثبت‌شده در {b.label} و {a.label} برابر است.');continue
            ratio=Decimal(b.amount_rial)/Decimal(a.amount_rial) if a.amount_rial else None
            change=f'؛ معادل {ratio:.2f} برابر ماه قبل' if ratio is not None else ''
            text(f'مجموع {metric} ثبت‌شده در {b.label} نسبت به {a.label}، {money(abs(diff))} {"بیشتر" if diff>0 else "کمتر"} بوده است{change}.')
        text(f'نتیجه فقط بر اساس نمونه محدود تراکنش‌ها است، نه صورت‌حساب کامل. انتقال‌ها نیز در {metric} لحاظ شده‌اند؛ ماه جاری یا بازه ناقص با ماه کامل هم‌دوره نیست.')
    text('تاریخ داده (شمسی): '+jalali_display(data.as_of))
    content='\n'.join(b.content if isinstance(b,TextBlock) else '\n'.join(' | '.join(row) for row in b.rows) if isinstance(b,CollectionBlock) else '' for b in blocks).strip()
    return RenderedResponse(content,observation_nodes=observation_nodes,blocks=tuple(blocks),terminal_workflow=name)
