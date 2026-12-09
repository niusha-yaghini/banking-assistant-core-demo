"""Terminal read workflows: one model selection, one scoped snapshot, deterministic math."""
from datetime import date, timedelta, datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal
from pydantic import Field, model_validator
from ..contracts import Contract, NonNegativeInt, TextBlock, CollectionBlock, ChartBlock, ChartPoint, InteractionBlock, InteractionOption
from ..data_access.contracts import Period, SemanticPeriod
from ..data_access.tool_arguments import period_schema
from ..calendar import resolve_period
from uuid import uuid4
from ..interactions.service import TTL
from ..agent.capabilities import Capability
from ..banking.fixtures import authorize, PERMISSION
from ..calendar import jalali_parts, jalali_to_date, jalali_display
from ..data_access.fixture_view import semantic_view, subtract_months
from ..intelligence.provider import ProviderError
from ..responses.binding import RenderedResponse
from .transfer_slots import matching_aliases
from .contracts import Alias, Plan
from .domain import quote, Rejected

SOURCE = 'analytical-workflow-v1'
NAMES = ('installment_affordability', 'compare_spending')
MONTHS = ('فروردین','اردیبهشت','خرداد','تیر','مرداد','شهریور','مهر','آبان','آذر','دی','بهمن','اسفند')

def preferred_schemas(request):
    # Catalog relevance only. No automatic intent, execution, or slot filling.
    # The model still chooses from the authorized workflows or discovery.
    from .service import alias_key
    text=alias_key(request)
    result=set()
    if any(v in text for v in ('قسط','اقساط','installment')): result.add('installment_affordability')
    if any(v in text for v in ('خرج','مخارج','هزینه','مصرف','برداشت','درآمد','ورودی','واریز','دخل','اومده','آمده','دریافتی','دریافت','spending','expense','income','credit','inflow')): result.add('compare_spending')
    return result

class AffordabilityArguments(Contract):
    loan_alias: Alias
    completion: Literal['final'] = 'final'

class Month(Contract):
    month: Annotated[int, Field(strict=True, ge=1, le=12)]
    year: Annotated[int, Field(strict=True, ge=1278, le=1478)] | None = None

ALL_ACCOUNTS = 'در کل (همه حساب‌ها)'

class SpendingArguments(Contract):
    months: Annotated[list[Month], Field(min_length=1,max_length=12)] | None = None
    last_n: Annotated[int, Field(strict=True,ge=1,le=12)] | None = None
    period: Period | SemanticPeriod | None = None
    direction: Literal['DEBIT','CREDIT'] = 'DEBIT'
    account_alias: Alias | None = None
    all_accounts: bool = False
    completion: Literal['final'] = 'final'

    @model_validator(mode='after')
    def one_period(self):
        if sum(x is not None for x in (self.months,self.last_n,self.period))>1:
            raise ValueError('Choose one period')
        if self.account_alias is not None and self.all_accounts:
            raise ValueError('Conflicting account scope')
        return self

class AffordabilityRow(Contract):
    alias: str
    balance_rial: NonNegativeInt
    shortfall_rial: NonNegativeInt
    payable: bool

class SpendingRow(Contract):
    label: str
    start: str
    end: str
    effective_start: str | None = None
    effective_end: str | None = None
    amount_rial: NonNegativeInt | None = None
    count: NonNegativeInt
    partial: bool

class AnalyticalResult(Contract):
    source: Literal['analytical-workflow-v1'] = SOURCE
    status: Literal['SUCCESS','NO_MATCH','AMBIGUOUS','NO_UNPAID','CHOOSE_ACCOUNT'] = 'SUCCESS'
    kind: Literal['affordability','spending']
    as_of: str
    loan_alias: str | None = None
    due_date: str | None = None
    installment_rial: NonNegativeInt | None = None
    accounts: list[AffordabilityRow] = Field(default_factory=list,max_length=100)
    months: list[SpendingRow] = Field(default_factory=list,max_length=12)
    direction: Literal['DEBIT','CREDIT'] = 'DEBIT'
    account_label: str | None = None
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

async def affordability(reader,context,args):
    data,meta,day,rows=await snapshot(reader,context)
    base=dict(kind='affordability',as_of=day.isoformat())
    matches=matching_aliases(rows['loans'],args.loan_alias)
    if len(matches)!=1: return AnalyticalResult(**base,status='AMBIGUOUS' if matches else 'NO_MATCH')
    loan=matches[0]; base['loan_alias']=loan['alias']
    candidates=sorted((i for i in rows['installments'] if i['loan_id']==loan['loan_id'] and i['status'] in ('UNPAID','OVERDUE')),key=lambda i:i['due_date'])
    if not candidates: return AnalyticalResult(**base,status='NO_UNPAID')
    if len(candidates)>1 and candidates[0]['due_date']==candidates[1]['due_date']: return AnalyticalResult(**base,status='AMBIGUOUS')
    inst=candidates[0]; amount=inst['amount_rial']; accounts=[]
    available={r['account_id']:r['available_balance_rial'] for r in rows['balances']}
    for a in rows['accounts']:
        if a['status']!='ACTIVE': continue
        balance=available[a['account_id']]; payable=False
        try:
            _,status=quote(Plan(kind='PAY_INSTALLMENT',source_account_id=a['account_id'],loan_id=loan['loan_id'],installment_id=inst['installment_id']),data,meta,context.customer_id)
            payable=status=='AWAITING_CONFIRMATION' and balance>=amount
        except Rejected: pass
        accounts.append(AffordabilityRow(alias=a['alias'],balance_rial=balance,shortfall_rial=max(0,amount-balance),payable=payable))
    return AnalyticalResult(**base,due_date=inst['due_date'],installment_rial=amount,accounts=accounts)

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
    if not args.all_accounts:
        matches=matching_aliases(accounts,args.account_alias) if args.account_alias else []
        if len(matches)!=1:
            return AnalyticalResult(**base,status='CHOOSE_ACCOUNT',account_options=[a['alias'] for a in accounts],
                analysis_request=args.model_copy(update={'account_alias':None,'all_accounts':False}))
        account_ids={matches[0]['account_id']}; label=matches[0]['alias']
    else:
        account_ids={a['account_id'] for a in accounts}; label='همه حساب‌ها'
    result=[]
    for name,start,end in periods:
        low,high=max(start,cutoff),min(end,day)
        matches=[r for r in rows['transactions'] if r['account_id'] in account_ids and r['direction']==args.direction and low.isoformat()<=r['date']<=high.isoformat()] if low<=high else []
        result.append(SpendingRow(label=name,start=start.isoformat(),end=end.isoformat(),effective_start=low.isoformat() if low<=high else None,effective_end=high.isoformat() if low<=high else None,amount_rial=sum(r['amount_rial'] for r in matches) if matches else None,count=len(matches),partial=(low,high)!=(start,end)))
    return AnalyticalResult(**base,account_label=label,months=result)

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

def ground_account_scope(proposed, observations, context, run, parents):
    """Validate extracted scope against explicit user wording, never route intent.

    Unclear scope becomes a structured question, not an assumed all-account
    query. This does not affect server-issued selection continuations.
    """
    import re
    from .service import alias_key
    from .transfer_slots import alias_variants
    result=dict(proposed)
    text=alias_key(run.original_request)
    def mentioned(phrase):
        return bool(re.search(r'(?<!\w)'+re.escape(phrase)+r'(?!\w)',text))
    # Avoid interpreting exclusions or alternatives as a single explicit scope.
    unclear=any(mentioned(x) for x in ('به جز','بجز','غیر از','به غیر از','یا','به جای'))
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
    def compact_aff(_): return {'type':'object','required':['loan_alias'],'additionalProperties':False,'properties':{'loan_alias':{'type':'string'}}}
    def compact_spend(_):
        return {'type':'object','additionalProperties':False,'properties':{
            'last_n':{'type':'integer','minimum':1,'maximum':12},
            'months':{'type':'array','minItems':1,'maxItems':12,'items':{'type':'object','required':['month'],'additionalProperties':False,'properties':{'month':{'type':'integer','minimum':1,'maximum':12},'year':{'type':'integer'}}}},
            'period':period_schema(), 'direction':{'enum':['DEBIT','CREDIT']},
            'account_alias':{'type':'string'},'all_accounts':{'type':'boolean'}}}
    return [Capability('installment_affordability','Read-only: which accounts can pay first unpaid/overdue installment of named loan; no draft.',AffordabilityArguments,aff,permissions=PERMISSION,source=SOURCE,result_schema=AnalyticalResult,node_type='WORKFLOW',model_schema_adapter=compact_aff),
            Capability('compare_spending','Expense/inflow totals or comparisons: DEBIT/CREDIT. months or last_n (Jalali incl current), period for explicit ranges, omit for available window. Set account_alias/all_accounts ONLY if explicitly requested; otherwise backend asks.',SpendingArguments,spend,permissions=PERMISSION,source=SOURCE,result_schema=AnalyticalResult,node_type='WORKFLOW',model_schema_adapter=compact_spend,reference_adapter=ground_account_scope,resolved_arguments=SpendingArguments)]

def money(n): return f'{n:,}'.translate(str.maketrans('0123456789,','۰۱۲۳۴۵۶۷۸۹٬'))+' ریال'
def render(call,obs,context,run):
    context.require_access(run.scope,permissions=PERMISSION)
    if obs.scope!=run.scope or obs.run_id!=run.run_id or obs.source!=SOURCE or obs.tool_name!=call.capability.name or not run.created_at<=obs.created_at<=datetime.now(timezone.utc): raise ProviderError('INVALID_RESPONSE_BINDING')
    return render_result(AnalyticalResult.model_validate(obs.data),call.capability.name,(obs.producer_node_id,))

def render_result(data,name,observation_nodes=()):
    blocks=[]
    def text(s): blocks.append(TextBlock(content=s))
    if data.kind=='affordability':
        if data.status!='SUCCESS': text({'NO_MATCH':'وام مورد نظر پیدا نشد. نام وام را مشخص کنید.','AMBIGUOUS':'برای انتخاب قسط یا وام، اطلاعات دقیق‌تری لازم است.','NO_UNPAID':'قسط پرداخت‌نشده‌ای برای این وام وجود ندارد.'}[data.status])
        else:
            text(f'اولین قسط پرداخت‌نشده {data.loan_alias}، سررسید {jalali_display(data.due_date)}، به مبلغ {money(data.installment_rial)} است.')
            if data.accounts:
                blocks.append(CollectionBlock(type='table',headers=('حساب','موجودی قابل برداشت','کسری','امکان پرداخت'),rows=tuple((a.alias,money(a.balance_rial),money(a.shortfall_rial),'قابل پرداخت' if a.payable else 'غیرقابل پرداخت') for a in data.accounts)))
            eligible=[a.alias for a in data.accounts if a.payable]
            text('از '+ ' یا '.join(eligible)+' می‌توانید این قسط را پرداخت کنید.' if eligible else 'هیچ حساب فعالی به تنهایی امکان پرداخت این قسط را ندارد.')
    elif data.status=='CHOOSE_ACCOUNT':
        subject='مبالغ ورودی' if data.direction=='CREDIT' else 'خرج و مخارج'
        prompt=f'{subject} کدام حساب را می‌خواهید بررسی کنم؟'
        block=InteractionBlock(interaction_id=uuid4().hex,kind='action_buttons',prompt=prompt,
            options=tuple(InteractionOption(option_id=uuid4().hex,label=a) for a in (*data.account_options,ALL_ACCOUNTS)),
            continuation='collect',expires_at=datetime.now(timezone.utc)+TTL,
            analysis_request=data.analysis_request.model_dump(mode='json',by_alias=True,exclude_none=True))
        return RenderedResponse('\n'.join([prompt,*(o.label for o in block.options)]),blocks=(block,),
            observation_nodes=observation_nodes,terminal_workflow=name)
    else:
        metric='واریزها' if data.direction=='CREDIT' else 'برداشت‌ها'
        text(f'مجموع {metric} — {data.account_label}')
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
