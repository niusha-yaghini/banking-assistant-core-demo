"""Model-selected, exact-span guarded single transfer. MOCK preparation only."""
from typing import Literal, Annotated
from pydantic import Field
from ..contracts import Contract
from ..intelligence.provider import ProviderError
from .contracts import Alias, TransferMethod, TransferRequest, BalanceCondition, Plan, amount_in_rial
from .transfer_slots import _MONEY, _literal, ground_transfer, alias_variants
from .domain import directory

Phrase=Annotated[str,Field(strict=True,min_length=1,max_length=80)]

class ConditionalTransferRequest(Contract):
    source_alias: Alias
    target_alias: Alias
    threshold_phrase: Phrase
    amount_phrase: Phrase
    comparison_phrase: Phrase
    op: Literal['GT','GTE','EQ','NE','LT','LTE']
    transfer_method: TransferMethod | None=None

# Literal validation of a model-selected comparison slot, not intent routing.
_COMPARISONS={'GT':{'بیشتر از','بالاتر از','بزرگتر از','بزرگ تر از'},'GTE':{'حداقل','بیشتر یا مساوی','بیشتر یا مساوی با'},'LT':{'کمتر از','پایین تر از'},'LTE':{'حداکثر','کمتر یا مساوی','کمتر یا مساوی با'},'EQ':{'برابر','برابر با','مساوی','مساوی با'},'NE':{'نابرابر با','مساوی نبود با'}}

def resolve(request,bank,owner,text):
    import re
    from .service import alias_key, resolve_transfer, complete_card_slots
    text=alias_key(text)
    def exact_span(phrase):
        phrase=alias_key(phrase)
        return list(re.finditer(r'(?<!\w)'+re.escape(phrase)+r'(?!\w)',text))
    def literal(phrase):
        spans=exact_span(phrase); match=_MONEY.fullmatch(alias_key(phrase))
        if len(spans)!=1 or match is None: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
        coefficient,scale,expanded,unit=_literal(match)
        if unit is None or expanded<=0 or expanded>10**12: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
        return spans[0],coefficient,scale,unit,amount_in_rial(coefficient,unit,scale)
    threshold,_,_,_,threshold_rial=literal(request.threshold_phrase)
    amount,coefficient,scale,unit,_=literal(request.amount_phrase)
    comparator=alias_key(request.comparison_phrase)
    if comparator not in _COMPARISONS[request.op] or not exact_span(comparator) or threshold.start()>=amount.start():
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    if not text[:threshold.start()].rstrip().endswith(comparator): raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    rows=directory(bank['data'],bank['workflow_data'],owner)
    if not any(m.end()<=threshold.start() for v in alias_variants(request.source_alias) for m in exact_span(v)) or not any(m.start()>=threshold.end() for v in alias_variants(request.target_alias) for m in exact_span(v)):
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    req=TransferRequest(kind='financial_transfer_request',source_alias=request.source_alias,target_alias=request.target_alias,
        amount=coefficient,scale=scale,unit=unit,amount_phrase=request.amount_phrase,transfer_method=request.transfer_method)
    req=ground_transfer(req,text)
    if req.amount is None or req.unit is None: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    p=complete_card_slots(resolve_transfer(req,bank,owner,require_method=True),bank,owner)
    source=next((a for a in rows['accounts'] if a['account_id']==p.source_account_id and a['status']=='ACTIVE'),None)
    if source is None: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    return Plan.model_validate({**p.model_dump(),'balance_condition':BalanceCondition(account_id=source['account_id'],op=request.op,amount_rial=threshold_rial).model_dump()})
