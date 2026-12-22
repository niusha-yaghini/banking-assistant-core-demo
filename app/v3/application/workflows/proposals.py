"""Validate model-proposed preparation against trusted context and evidence."""
from app.v3.domain.financial.contracts import DraftDirectory, DraftRevision, Plan, TransferRequest
from app.v3.domain.financial.policy import authorize
from .clock import now

PROMPT=('\nMOCK financial proposals only, never execution. For one simple unconditional transfer by name use final JSON {\"kind\":\"financial_transfer_request\",\"source_alias\":\"account name\",\"target_alias\":\"account or synthetic destination name\",\"amount\":123,\"unit\":\"TOMAN\"}. Copy user values; omit unknowns. Backend resolves unique scoped aliases, previews, then requires explicit UI confirmation and demo OTP. Never ask for OTP in chat. For transfer, full installment payment or synthetic destination registration final JSON may be '
        '{"kind":"financial_proposal","plan":{"kind":"TRANSFER","source_account_id":"observed id","destination_account_id":"observed id","amount":123,"unit":"TOMAN"}}. '
        'Other kinds PAY_INSTALLMENT (source_account_id,installment_id), REGISTER_DESTINATION (alias,destination_kind:SYNTHETIC_ACCOUNT|SYNTHETIC_CARD). '
        'TRANSFER destination_id OR destination_account_id; omit unknowns. For revisions read list_financial_drafts then final {"kind":"financial_revision","operation_id":"observed id","revision":0,"changes":{"amount":123}} (null clears, omission keeps). Cancel via UI. Never invent amount/unit/ID, substitute source, discard conditions, or authorize. BATCH: members=[{plan: complete transfer or installment, condition?:{account_id,op:GT|GTE|EQ|NE|LT|LTE,amount_rial} or {entity,filter (catalog predicate/group),quantifier:EXISTS|NOT_EXISTS}}], or funding={source_account_ids (explicit order),destination_account_id or destination_id,amount,unit,reserve_rial,max_per_source_rial,max_sources}. Only explicit delegation; STOP_ON_FAILURE. Preserve conditions. Text confirmation is not authority.')

def parse_proposal(raw, *, allowed, context, run, observations=None):
    from ..interactions.service import _strict_json
    from app.v3.application.ports.llm import ProviderError
    from pydantic import ValidationError
    import re
    if not isinstance(raw,str): return None
    raw=raw.strip()
    if raw.startswith('```'):
        match=re.fullmatch(r'```(?:json)?[ \t]*\r?\n(.*?)\r?\n```',raw,re.S|re.I)
        if not match: return None
        raw=match[1]
    if not raw.startswith('{') or len(raw)>32000: return None
    try: data=_strict_json(raw)
    except (ValueError,RecursionError): return None
    if not isinstance(data,dict) or data.get('kind') not in ('financial_proposal','financial_revision','financial_transfer_request'): return None
    if not allowed: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    authorize(context); context.require_access(run.scope)
    try:
        from app.v3.domain.financial.contracts import Proposal
        if data['kind']=='financial_transfer_request':
            return TransferRequest.model_validate(data)
        if data['kind']=='financial_revision':
            rev=DraftRevision.model_validate(data)
            # Explicitly use fresh scoped directory evidence, not invented IDs.
            found=False
            for o in (observations or {}).values():
                if (o.source=='financial-draft-directory-v1' and o.tool_name=='list_financial_drafts'
                        and o.scope==run.scope and o.run_id==run.run_id and o.valid_until and o.valid_until>now()):
                    found=found or any(item.operation_id==rev.operation_id and item.revision==rev.revision for item in DraftDirectory.model_validate(o.data).items)
            if not found: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
            return rev
        plan=Proposal.model_validate(data).plan
        members=[plan] if isinstance(plan,Plan) else [m.plan for m in plan.members or []]
        if any(m.source_hint or m.target_hint or m.destination_reference or m.balance_condition for m in members): raise ValueError('UI-only destination fields')
        return plan
    except (ValidationError,ValueError): raise ProviderError('INVALID_FINANCIAL_PROPOSAL') from None
