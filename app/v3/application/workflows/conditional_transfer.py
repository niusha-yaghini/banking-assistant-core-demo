"""Model-selected, exact-span guarded single transfer. MOCK preparation only."""
from typing import Literal, Annotated
from pydantic import Field
from ..contracts import Contract
from app.v3.application.ports.llm import ProviderError
from app.v3.domain.financial.contracts import Alias, TransferMethod, TransferRequest, SourceCondition, Plan, amount_in_rial
from app.v3.domain.financial.transfer_slots import _MONEY, _literal, ground_transfer, alias_variants
from app.v3.domain.financial.rules import directory

Phrase=Annotated[str,Field(strict=True,min_length=1,max_length=80)]

class ConditionalTransferRequest(Contract):
    source_alias: Alias | None = None
    target_alias: Alias | None = None
    threshold_phrase: Phrase
    amount_phrase: Phrase
    comparison_phrase: Phrase
    op: Literal['GT','GTE','EQ','NE','LT','LTE']
    transfer_method: TransferMethod | None=None

# Literal validation of a model-selected comparison slot, not intent routing.
_COMPARISONS={'GT':{'بیشتر از','بالاتر از','بزرگتر از','بزرگ تر از'},'GTE':{'حداقل','بیشتر یا مساوی','بیشتر یا مساوی با'},'LT':{'کمتر از','پایین تر از'},'LTE':{'حداکثر','کمتر یا مساوی','کمتر یا مساوی با'},'EQ':{'برابر','برابر با','مساوی','مساوی با'},'NE':{'نابرابر با','مساوی نبود با'}}

def grounded_terms(request, text):
    """Pure validation available both before dispatch and under the bank lock."""
    from app.v3.domain.financial.aliases import alias_key
    text=alias_key(text)
    def exact_span(phrase):
        phrase=alias_key(phrase)
        if not phrase:
            return []
        spans=[]
        start=text.find(phrase)
        while start>=0:
            end=start+len(phrase)
            if ((not start or not (text[start-1].isalnum() or text[start-1]=='_'))
                    and (end==len(text) or not (text[end].isalnum() or text[end]=='_'))):
                spans.append((start,end))
            start=text.find(phrase,start+1)
        return spans
    def literal(phrase):
        # Match only the model-selected literal. A different spelling of
        # the same currency is acceptable, a conversion or changed scale isn't.
        phrase=alias_key(phrase).removesuffix('ه')
        match=_MONEY.fullmatch(phrase)
        if not match or not match['unit']:
            raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
        spans=[]
        prefix=phrase[:match.start('unit')]
        start=text.find(prefix)
        while start>=0:
            end=start+len(prefix)
            while end<len(text) and text[end].isalpha():
                end+=1
            candidate=text[start:end].removesuffix('ه')
            actual=_MONEY.fullmatch(candidate)
            if (actual and _literal(actual)==_literal(match)
                    and (not start or not (text[start-1].isalnum() or text[start-1]=='_'))
                    and (end==len(text) or not (text[end].isalnum() or text[end]=='_'))):
                spans.append((start,end,candidate))
            start=text.find(prefix,start+1)
        if len(spans)!=1: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
        coefficient,scale,expanded,unit=_literal(match)
        if unit is None or expanded<=0 or expanded>10**12: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
        return spans[0],coefficient,scale,unit,amount_in_rial(coefficient,unit,scale)
    threshold,_,_,_,threshold_rial=literal(request.threshold_phrase)
    amount,coefficient,scale,unit,_=literal(request.amount_phrase)
    comparator=alias_key(request.comparison_phrase)
    if comparator not in _COMPARISONS[request.op] or not exact_span(comparator) or threshold[0]>=amount[0]:
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    if not text[:threshold[0]].rstrip().endswith(comparator): raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    if (request.source_alias and not any(m[1]<=threshold[0] for v in alias_variants(request.source_alias) for m in exact_span(v))
        or request.target_alias and not any(m[0]>=threshold[1] for v in alias_variants(request.target_alias) for m in exact_span(v))):
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    req=TransferRequest(kind='financial_transfer_request',source_alias=request.source_alias,target_alias=request.target_alias,
        amount=coefficient,scale=scale,unit=unit,amount_phrase=amount[2],transfer_method=request.transfer_method)
    req=ground_transfer(req,text)
    if req.amount is None or req.unit is None: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    return req,threshold_rial


def resolve(request,bank,owner,text):
    from .transfers import resolve_transfer, complete_card_slots
    req,threshold_rial=grounded_terms(request,text)
    rows=directory(bank['data'],bank['workflow_data'],owner)
    p=complete_card_slots(resolve_transfer(req,bank,owner,require_method=True),bank,owner)
    source=next((a for a in rows['accounts'] if a['account_id']==p.source_account_id and a['status']=='ACTIVE'),None)
    if source is None and (request.source_alias or not bank['workflow_data'].get('remote')): raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    return Plan.model_validate({**p.model_dump(),'balance_condition':SourceCondition(account_id=p.source_account_id,op=request.op,amount_rial=threshold_rial).model_dump()})
