"""Owner-scoped terminal reads; sensitive-looking MOCK display values bypass the agent."""
from datetime import datetime, timezone
from decimal import Decimal, localcontext
from typing import Literal
from pydantic import Field
from ..contracts import Contract, NonNegativeInt, TextBlock, CollectionBlock, CardDetailsBlock
from ..agent.capabilities import Capability
from ..banking.fixtures import PERMISSION, authorize
from ..responses.binding import RenderedResponse
from ..intelligence.provider import ProviderError
from .contracts import Alias
from .transfer_slots import matching_aliases
from .analytical import money
from ..calendar import jalali_display

SOURCE = 'extended-read-workflow-v1'
NAMES = ('compare_financial_totals', 'card_details')
Measure = Literal['LOAN_DEBT', 'ACCOUNT_BALANCE']
LABELS = {'LOAN_DEBT':'مجموع مانده بدهی وام‌ها', 'ACCOUNT_BALANCE':'مجموع موجودی حساب‌ها'}

class TotalsArguments(Contract):
    left: Measure
    right: Measure
    operation: Literal['DIVIDE','SUBTRACT','COMPARE'] = 'DIVIDE'
    completion: Literal['final'] = 'final'

class CardArguments(Contract):
    card_alias: Alias | None = None
    completion: Literal['final'] = 'final'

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
        if args.card_alias: rows=matching_aliases(rows,args.card_alias)
        aliases=list(dict.fromkeys(row['alias'] for row in rows))
        return CardSelectionResult(aliases=aliases,status='SUCCESS' if aliases else 'NO_MATCH').model_dump(mode='json')
    def total_schema(_):
        return {'type':'object','required':['left','right'],'additionalProperties':False,'properties':{
            'left':{'enum':list(LABELS)},'right':{'enum':list(LABELS)},'operation':{'enum':['DIVIDE','SUBTRACT','COMPARE']}}}
    def card_schema(_):
        return {'type':'object','additionalProperties':False,'properties':{'card_alias':{'type':'string'}}}
    return [Capability('compare_financial_totals','Compare total outstanding loan debt and total account balances from one snapshot. DIVIDE left/right, SUBTRACT left-right, or COMPARE. Final.',TotalsArguments,totals,permissions=PERMISSION,source=SOURCE,result_schema=TotalsResult,node_type='WORKFLOW',model_schema_adapter=total_schema,eager_schema=False),
            Capability('card_details','Show own MOCK card details (card/account/IBAN/expiry/test CVV2) via owner-scoped MOCK UI; omit card_alias to let user choose. No secrets in model.',CardArguments,cards,permissions=PERMISSION,source=SOURCE,result_schema=CardSelectionResult,node_type='WORKFLOW',model_schema_adapter=card_schema,eager_schema=False)]


def render(call,obs,context,run):
    context.require_access(run.scope,permissions=PERMISSION)
    if obs.scope!=run.scope or obs.run_id!=run.run_id or obs.source!=SOURCE or obs.tool_name!=call.capability.name or not run.created_at<=obs.created_at<=datetime.now(timezone.utc):
        raise ProviderError('INVALID_RESPONSE_BINDING')
    if call.capability.name=='card_details':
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
