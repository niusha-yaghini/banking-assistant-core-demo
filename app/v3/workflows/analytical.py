"""Terminal read workflows: one model selection, one scoped snapshot, deterministic math."""
from datetime import date, timedelta, datetime, timezone
from decimal import Decimal
from typing import Annotated, Literal
from pydantic import Field, model_validator
from ..contracts import Contract, NonNegativeInt, TextBlock, CollectionBlock, ChartBlock, ChartPoint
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
    if any(v in text for v in ('خرج','مخارج','هزینه','مصرف','برداشت','spending','expense')): result.add('compare_spending')
    return result

class AffordabilityArguments(Contract):
    loan_alias: Alias
    completion: Literal['final'] = 'final'

class Month(Contract):
    month: Annotated[int, Field(strict=True, ge=1, le=12)]
    year: Annotated[int, Field(strict=True, ge=1278, le=1478)] | None = None

class SpendingArguments(Contract):
    months: Annotated[list[Month], Field(min_length=2,max_length=12)] | None = None
    last_n: Annotated[int, Field(strict=True,ge=2,le=12)] | None = None
    completion: Literal['final'] = 'final'

    @model_validator(mode='after')
    def one_period(self):
        if (self.months is None)==(self.last_n is None): raise ValueError('Choose months or last_n')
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
    status: Literal['SUCCESS','NO_MATCH','AMBIGUOUS','NO_UNPAID'] = 'SUCCESS'
    kind: Literal['affordability','spending']
    as_of: str
    loan_alias: str | None = None
    due_date: str | None = None
    installment_rial: NonNegativeInt | None = None
    accounts: list[AffordabilityRow] = Field(default_factory=list,max_length=100)
    months: list[SpendingRow] = Field(default_factory=list,max_length=12)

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

async def spending(reader,context,args,window_months):
    _,_,day,rows=await snapshot(reader,context)
    year,month,_=jalali_parts(day)
    if args.months:
        periods=[(m.year if m.year is not None else year-(m.month>month),m.month) for m in args.months]
    else:
        periods=[(y,m+1) for y,m in (divmod(year*12+month-1-i,12) for i in range(args.last_n-1,-1,-1))]
    if len(set(periods))!=len(periods): raise ProviderError('INVALID_TOOL_CALL')
    cutoff=subtract_months(day,window_months); result=[]
    for y,m in sorted(periods):
        start=jalali_to_date(y,m,1); end=jalali_to_date(y+(m==12),m%12+1,1)-timedelta(days=1)
        low,high=max(start,cutoff),min(end,day)
        matches=[r for r in rows['transactions'] if r['direction']=='DEBIT' and low.isoformat()<=r['date']<=high.isoformat()] if low<=high else []
        result.append(SpendingRow(label=f'{MONTHS[m-1]} {y}',start=start.isoformat(),end=end.isoformat(),effective_start=low.isoformat() if low<=high else None,effective_end=high.isoformat() if low<=high else None,amount_rial=sum(r['amount_rial'] for r in matches) if matches else None,count=len(matches),partial=(low,high)!=(start,end)))
    return AnalyticalResult(kind='spending',as_of=day.isoformat(),months=result)

def capabilities(reader,settings):
    async def aff(ctx,args): return (await affordability(reader,ctx,args)).model_dump(mode='json',exclude_none=True)
    async def spend(ctx,args): return (await spending(reader,ctx,args,getattr(settings,'transaction_window_months',3))).model_dump(mode='json',exclude_none=True)
    def compact_aff(_): return {'type':'object','required':['loan_alias'],'additionalProperties':False,'properties':{'loan_alias':{'type':'string'}}}
    def compact_spend(_): return {'type':'object','additionalProperties':False,'properties':{'last_n':{'type':'integer','minimum':2,'maximum':12},'months':{'type':'array','minItems':2,'maxItems':12,'items':{'type':'object','required':['month'],'additionalProperties':False,'properties':{'month':{'type':'integer','minimum':1,'maximum':12},'year':{'type':'integer'}}}}}}
    return [Capability('installment_affordability','Read-only: which accounts can pay first unpaid/overdue installment of named loan; no draft.',AffordabilityArguments,aff,permissions=PERMISSION,source=SOURCE,result_schema=AnalyticalResult,node_type='WORKFLOW',model_schema_adapter=compact_aff),
            Capability('compare_spending','Compare monthly debit totals: months=[{month:8},{month:9}] or last_n=3 (Jalali, includes current). Chart/table/analysis.',SpendingArguments,spend,permissions=PERMISSION,source=SOURCE,result_schema=AnalyticalResult,node_type='WORKFLOW',model_schema_adapter=compact_spend)]

def money(n): return f'{n:,}'.translate(str.maketrans('0123456789,','۰۱۲۳۴۵۶۷۸۹٬'))+' ریال'
def render(call,obs,context,run):
    context.require_access(run.scope,permissions=PERMISSION)
    if obs.scope!=run.scope or obs.run_id!=run.run_id or obs.source!=SOURCE or obs.tool_name!=call.capability.name or not run.created_at<=obs.created_at<=datetime.now(timezone.utc): raise ProviderError('INVALID_RESPONSE_BINDING')
    data=AnalyticalResult.model_validate(obs.data); blocks=[]
    def text(s): blocks.append(TextBlock(content=s))
    if data.kind=='affordability':
        if data.status!='SUCCESS': text({'NO_MATCH':'وام مورد نظر پیدا نشد. نام وام را مشخص کنید.','AMBIGUOUS':'برای انتخاب قسط یا وام، اطلاعات دقیق‌تری لازم است.','NO_UNPAID':'قسط پرداخت‌نشده‌ای برای این وام وجود ندارد.'}[data.status])
        else:
            text(f'اولین قسط پرداخت‌نشده {data.loan_alias}، سررسید {jalali_display(data.due_date)}، به مبلغ {money(data.installment_rial)} است.')
            if data.accounts:
                blocks.append(CollectionBlock(type='table',headers=('حساب','موجودی قابل برداشت','کسری','امکان پرداخت'),rows=tuple((a.alias,money(a.balance_rial),money(a.shortfall_rial),'قابل پرداخت' if a.payable else 'غیرقابل پرداخت') for a in data.accounts)))
            eligible=[a.alias for a in data.accounts if a.payable]
            text('از '+ ' یا '.join(eligible)+' می‌توانید این قسط را پرداخت کنید.' if eligible else 'هیچ حساب فعالی به تنهایی امکان پرداخت این قسط را ندارد.')
    else:
        text('مقایسه مجموع برداشت‌ها به تفکیک ماه شمسی')
        points=tuple(ChartPoint(label=r.label,value=money(r.amount_rial),number=str(r.amount_rial)) for r in data.months if r.amount_rial is not None)
        if points: blocks.append(ChartBlock(chart_type='bar',x_label='ماه',y_label='مجموع برداشت‌ها (ریال)',points=points))
        blocks.append(CollectionBlock(type='table',headers=('ماه','مجموع برداشت‌ها','پوشش زمانی'),rows=tuple((r.label,money(r.amount_rial) if r.amount_rial is not None else 'داده کافی نیست',('تا '+jalali_display(r.effective_end)+' (بازه ناقص)' if r.partial and r.effective_end else 'خارج از بازه' if not r.effective_end else 'نمونه محدود')) for r in data.months)))
        for a,b in zip(data.months,data.months[1:]):
            if a.amount_rial is None or b.amount_rial is None: continue
            diff=b.amount_rial-a.amount_rial
            if not diff: text(f'برداشت ثبت‌شده در {b.label} و {a.label} برابر است.');continue
            ratio=Decimal(b.amount_rial)/Decimal(a.amount_rial) if a.amount_rial else None
            change=f'؛ معادل {ratio:.2f} برابر ماه قبل' if ratio is not None else ''
            text(f'برداشت ثبت‌شده در {b.label} نسبت به {a.label}، {money(abs(diff))} {"بیشتر" if diff>0 else "کمتر"} بوده است{change}.')
        text('نتیجه فقط بر اساس نمونه محدود تراکنش‌ها است، نه صورت‌حساب کامل. انتقال‌ها نیز در برداشت‌ها لحاظ شده‌اند؛ ماه جاری یا بازه ناقص با ماه کامل هم‌دوره نیست.')
    text('تاریخ داده (شمسی): '+jalali_display(data.as_of))
    content='\n'.join(b.content if isinstance(b,TextBlock) else '\n'.join(' | '.join(row) for row in b.rows) if isinstance(b,CollectionBlock) else '' for b in blocks).strip()
    return RenderedResponse(content,observation_nodes=(obs.producer_node_id,),blocks=tuple(blocks),terminal_workflow=call.capability.name)
