"""Resolve a proposal against the authorized directory without persistence."""
from app.v3.domain.financial.contracts import Plan
from app.v3.domain.financial.rules import directory


def resolve_transfer(request,bank,customer_id,*,require_method=False):
    """Resolve a unique account/card reference; cards retain linked account identity."""
    from app.v3.domain.financial.transfer_slots import matching_aliases
    from app.v3.domain.financial.recipient_resolution import recipient_matches
    rows=directory(bank['data'],bank['workflow_data'],customer_id)
    accounts=rows['accounts']; cards=[r for r in rows['cards'] if r['status']=='ACTIVE']
    def endpoints(alias, *, source):
        prefix='source' if source else 'destination'
        found=[{prefix+'_account_id':r['account_id']} for r in matching_aliases(accounts,alias)]
        found.extend({prefix+'_account_id':r['account_id'],prefix+'_card_id':r['card_id']} for r in matching_aliases(cards,alias))
        if not source:
            found.extend({'destination_id':r['destination_id']} for r in recipient_matches(rows['destinations'],alias))
        return found[0] if len(found)==1 else {}
    src=endpoints(request.source_alias,source=True); dst=endpoints(request.target_alias,source=False)
    return Plan(kind='TRANSFER',amount=request.amount,unit=request.unit,scale=request.scale,
                transfer_method=request.transfer_method or ('UNSELECTED' if require_method else None),
                source_hint=request.source_alias if not src else None,
                target_hint=request.target_alias if not dst else None,
                **src,**dst)


def complete_card_slots(plan,bank,customer_id):
    if not isinstance(plan,Plan) or plan.kind!='TRANSFER' or plan.transfer_method!='CARD_TO_CARD': return plan
    rows=directory(bank['data'],bank['workflow_data'],customer_id)
    updates={}
    for account_key,card_key in (('source_account_id','source_card_id'),('destination_account_id','destination_card_id')):
        if not getattr(plan,account_key) or getattr(plan,card_key): continue
        candidates=[c for c in rows['cards'] if c['account_id']==getattr(plan,account_key) and c['status']=='ACTIVE']
        if len(candidates)==1: updates[card_key]=candidates[0]['card_id']
    return Plan.model_validate({**plan.model_dump(),**updates})
