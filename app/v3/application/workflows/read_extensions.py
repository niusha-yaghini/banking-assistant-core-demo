"""Owner-scoped terminal reads; sensitive-looking MOCK display values bypass the agent."""
from datetime import datetime, timezone
from decimal import Decimal, localcontext
from typing import Literal
from pydantic import Field, model_validator
from ..contracts import Contract, NonNegativeInt, TextBlock, CollectionBlock, CardDetailsBlock
from ..agent.capabilities import Capability
from app.v3.domain.banking.access import PERMISSION, authorize
from ..responses.binding import RenderedResponse
from app.v3.application.ports.llm import ProviderError
from app.v3.domain.financial.contracts import Alias
from app.v3.domain.financial.transfer_slots import matching_aliases
from .analytical import money
from app.v3.domain.calendar import jalali_display

SOURCE = 'extended-read-workflow-v1'
NAMES = ('compare_financial_totals', 'card_details', 'bank_details')
Measure = Literal['LOAN_DEBT', 'ACCOUNT_BALANCE']
LABELS = {'LOAN_DEBT':'مجموع مانده بدهی وام‌ها', 'ACCOUNT_BALANCE':'مجموع موجودی حساب‌ها'}

class TotalsArguments(Contract):
    left: Measure
    right: Measure
    operation: Literal['DIVIDE','SUBTRACT','COMPARE'] = 'DIVIDE'
    completion: Literal['final'] = 'final'

    @model_validator(mode='after')
    def distinct_totals(self):
        if self.left == self.right:
            raise ValueError('Distinct measures required')
        return self


class CardArguments(Contract):
    card_alias: Alias | None = None
    card_aliases: list[Alias] | None = Field(default=None, min_length=1, max_length=5)
    completion: Literal['final'] = 'final'

    @model_validator(mode='after')
    def one_selection(self):
        if self.card_aliases and (self.card_alias or len(set(self.card_aliases)) != len(self.card_aliases)):
            raise ValueError('Conflicting card selection')
        return self


class TotalsResult(Contract):
    source: Literal['extended-read-workflow-v1'] = SOURCE
    kind: Literal['totals'] = 'totals'
    left: Measure
    right: Measure
    operation: Literal['DIVIDE','SUBTRACT','COMPARE']
    left_rial: NonNegativeInt
    right_rial: NonNegativeInt
    as_of: str

class CardSelectionResult(Contract):
    source: Literal['extended-read-workflow-v1'] = SOURCE
    kind: Literal['cards'] = 'cards'
    aliases: list[Alias] = Field(max_length=100)
    status: Literal['SUCCESS','NO_MATCH']


class DetailArguments(Contract):
    entity: Literal['accounts','loans','transfer_limits','transactions']
    alias: Alias | None = None
    transaction_id: str | None = Field(default=None,pattern=r'^txn-[a-f0-9]{16}-[a-f0-9]{24}$')
    completion: Literal['final'] = 'final'


class DetailResult(Contract):
    source: Literal['extended-read-workflow-v1'] = SOURCE
    headers: list[str] = Field(min_length=1,max_length=8)
    rows: list[list[str]] = Field(max_length=100)


async def remote_details(reader, ctx, args):
    authorize(ctx)
    if (args.entity=='transactions') != bool(args.transaction_id):
        raise ProviderError('INVALID_TOOL_CALL')
    if args.entity=='transactions':
        t=await reader.transaction_details(ctx,args.transaction_id)
        return DetailResult(headers=['تاریخ','نوع','اصل مبلغ','مبلغ ثبت‌شده','وضعیت'], rows=[[
            jalali_display(t['date']), 'برداشت' if t['direction']=='DEBIT' else 'واریز',
            money(t['principal_rial']),money(t['posted_rial']),'موفق' if t['success'] else 'ناموفق']])
    data,meta=await reader.snapshot_with_metadata(ctx)
    accounts={a['account_id']:a['alias'] for a in data['accounts']['items']}
    rows=data['loans' if args.entity=='loans' else 'accounts']['items']
    if args.alias: rows=matching_aliases(rows,args.alias)
    if args.entity=='loans':
        summaries={s['loan_id']:s for s in meta['loan_summaries']}
        return DetailResult(headers=['وام','مانده بدهی','حساب مرتبط','پرداخت شده','پرداخت نشده'],rows=[
            [r['alias'],money(r['remaining_debt_rial']),accounts.get(meta['loan_accounts'][r['loan_id']],'نامشخص'),
             str(summaries[r['loan_id']]['countOfPaid']),str(summaries[r['loan_id']]['countOfUnpaid'])] for r in rows])
    if args.entity=='transfer_limits':
        return DetailResult(headers=['حساب','روش','حداقل','حداکثر','باقی‌مانده روز','باقی‌مانده ماه'],rows=[
            [r['alias'],item['transferTitle'],*[money(item[k]) if item[k] is not None else 'نامشخص'
              for k in ('minTransfer','maxTransfer','transferLimitToday','transferLimitMonthly')]]
            for r in rows for item in meta['limits'].get(r['account_id'],[])])
    return DetailResult(headers=['حساب','وضعیت','مانده','قابل برداشت','کارت‌های مرتبط'],rows=[
        [r['alias'],r['status'],money(r['balance_rial']),money(meta['available_balances'][r['account_id']]),
         '، '.join(c['masked_reference'] for c in data['cards']['items'] if c['account_id']==r['account_id']) or '—']
        for r in rows])


def capabilities(reader):
    async def totals(ctx,args):
        authorize(ctx)
        method=getattr(reader,'snapshot_with_metadata',None)
        if callable(method): data,_=await method(ctx)
        else: data=await reader.snapshot(ctx)
        authorize(ctx)
        measures={'LOAN_DEBT':sum(row['remaining_debt_rial'] for row in data['loans']['items']),
                  'ACCOUNT_BALANCE':sum(row['balance_rial'] for row in data['accounts']['items'])}
        return TotalsResult(left=args.left,right=args.right,operation=args.operation,left_rial=measures[args.left],right_rial=measures[args.right],as_of=data['accounts']['as_of']).model_dump(mode='json')
    async def cards(ctx,args):
        authorize(ctx)
        data=await reader.snapshot(ctx)
        authorize(ctx)
        rows=data['cards']['items']
        if args.card_alias:
            rows = matching_aliases(rows, args.card_alias)
        elif args.card_aliases:
            matches = [matching_aliases(rows, alias) for alias in args.card_aliases]
            # A partially matched group must never look like a complete selection.
            rows = [group[0] for group in matches] if all(len(group) == 1 for group in matches) else []
        aliases=list(dict.fromkeys(row['alias'] for row in rows))
        return CardSelectionResult(aliases=aliases,status='SUCCESS' if aliases else 'NO_MATCH').model_dump(mode='json')
    def total_schema(_):
        return {'type':'object','required':['left','right'],'additionalProperties':False,'properties':{
            'left':{'enum':list(LABELS)},'right':{'enum':list(LABELS)},'operation':{'enum':['DIVIDE','SUBTRACT','COMPARE']}}}
    def card_schema(_):
        return {'type':'object','additionalProperties':False,'properties':{
            'card_alias':{'type':'string'}, 'card_aliases':{'type':'array','maxItems':5,'items':{'type':'string'}}}}
    async def details(ctx,args):
        return (await remote_details(reader,ctx,args)).model_dump(mode='json')
    extra=[Capability('bank_details','Account/card links, available funds, transfer_limits or loan details. For transactions supply opaque transaction_id from list_transactions. Final.',
        DetailArguments,details,permissions=PERMISSION,source=SOURCE,result_schema=DetailResult,node_type='WORKFLOW',
        trace_arguments=False)] if hasattr(reader,'transaction_details') else []
    return [*extra,Capability('compare_financial_totals','Compare two DISTINCT totals, loan debt vs account balance. DIVIDE left/right, SUBTRACT left-right, or COMPARE.',TotalsArguments,totals,permissions=PERMISSION,source=SOURCE,result_schema=TotalsResult,node_type='WORKFLOW',model_schema_adapter=total_schema,eager_schema=False),
            Capability('card_details','Masked card details and linked account. One call with card_alias or card_aliases. Omit both for all cards.',CardArguments,cards,permissions=PERMISSION,source=SOURCE,result_schema=CardSelectionResult,node_type='WORKFLOW',model_schema_adapter=card_schema,eager_schema=False)]


def render(call,obs,context,run):
    context.require_access(run.scope,permissions=PERMISSION)
    if obs.scope!=run.scope or obs.run_id!=run.run_id or obs.source!=SOURCE or obs.tool_name!=call.capability.name or not run.created_at<=obs.created_at<=datetime.now(timezone.utc):
        raise ProviderError('INVALID_RESPONSE_BINDING')
    if call.capability.name=='bank_details':
        result=DetailResult.model_validate(obs.data)
        if result.rows:
            blocks=(CollectionBlock(type='table',headers=tuple(result.headers),rows=tuple(map(tuple,result.rows))),)
            text='\n'.join(' | '.join(row) for row in [result.headers,*result.rows])
        else:
            text='اطلاعاتی برای این انتخاب موجود نیست.'
            blocks=(TextBlock(content=text),)
    elif call.capability.name=='card_details':
        data=CardSelectionResult.model_validate(obs.data)
        if not data.aliases:
            text='کارت مورد نظر در فهرست کارت‌های شما پیدا نشد.'
            blocks=(TextBlock(content=text),)
        else:
            text='برای مشاهده جزئیات آزمایشی، کارت مورد نظر را انتخاب کنید.' if len(data.aliases)>1 else 'جزئیات آزمایشی '+data.aliases[0]+' آماده نمایش است.'
            blocks=(TextBlock(content=text),CardDetailsBlock(card_aliases=tuple(data.aliases)))
    else:
        data=TotalsResult.model_validate(obs.data)
        left,right=LABELS[data.left],LABELS[data.right]
        a,b=data.left_rial,data.right_rial
        table=CollectionBlock(type='table',headers=('عنوان','مبلغ'),rows=((left,money(a)),(right,money(b))))
        if data.operation=='DIVIDE':
            if not b: text='محاسبه نسبت ممکن نیست؛ مقدار مبنا صفر است.'
            else:
                with localcontext() as ctx:
                    ctx.prec=40
                    ratio=Decimal(a)/Decimal(b)
                    formatted=f'{ratio:.2f}'.translate(str.maketrans('0123456789.','۰۱۲۳۴۵۶۷۸۹٫'))
                text=f'{left} تقریباً {formatted} برابر {right} است.'
        elif data.operation=='SUBTRACT':
            text=f'اختلاف {left} و {right}: {money(a-b)}.'
        else:
            text=f'{left} با {right} برابر است.' if a==b else f'{left} از {right} {"بیشتر" if a>b else "کمتر"} است.'
        date_note='تاریخ داده آزمایشی (شمسی): '+jalali_display(data.as_of)
        blocks=(table,TextBlock(content=text),TextBlock(content=date_note))
        text='\n'.join([left+': '+money(a),right+': '+money(b),text,date_note])
    return RenderedResponse(text,observation_nodes=(obs.producer_node_id,),blocks=blocks,terminal_workflow=call.capability.name)
