"""Pure, terminal financial preparation capabilities. No bank writes here.

The runtime commits the proposal through the existing locked financial service.
Confirmation, OTP, and execution are never model capabilities.
"""
from typing import Literal
from datetime import date
from pydantic import model_validator
from ..agent.capabilities import Capability
from ..contracts import Contract, TextBlock, Identifier, NonNegativeInt
from ..intelligence.provider import ProviderError
from ..security.synthetic_text import safe_text
from .contracts import TransferRequest, BatchPlan, Alias, Plan
from .domain import PERMISSION, authorize
from .service import NOTICE

SOURCE = 'financial-preparation-v1'
# Essential in every phase. This is guidance, never an authorization switch.
POLICY = ('\nMOCK financial preparation is available, not read-only overall. Only trusted UI confirmation and demo OTP can execute. '
          'For an explicit simple unconditional transfer call prepare_transfer directly; for full installment payment call prepare_installment_payment. '
          'No preliminary account queries when names suffice. Use prepare_batch via discovery for conditional/grouped plans; preserve every condition and source. '
          'For analysis or hypothetical questions use read workflows, never prepare. Omit unknowns, clarify ambiguity, never invent values or ask for OTP in chat. '
          'Financial preparation ends the run with a draft/preview; never report payment success. '
          'Legacy financial_proposal (plan), financial_transfer_request and financial_revision remain supported; revisions require fresh list_financial_drafts evidence.')
LEGACY_POLICY = ('\nMOCK financial preparation is available, not read-only overall. Only trusted UI confirmation and demo OTP can execute. '
                 'Propose drafts only for explicit action requests; preserve all constraints, clarify ambiguity, never invent values or ask for OTP in chat. '
                 'Financial proposal formats: financial_transfer_request, financial_proposal, financial_revision. Never report execution success.')
LEGACY_DETAIL = ('\nLegacy plan kinds TRANSFER(source_account_id,destination_account_id OR destination_id,amount,unit), '
                 'PAY_INSTALLMENT(source_account_id,installment_id), REGISTER_DESTINATION(alias,destination_kind). '
                 'Return {"kind":"financial_proposal","plan":{...}} with observed IDs; revision {"kind":"financial_revision","operation_id":id,"revision":n,"changes":{...}}. '
                 'BATCH uses members or explicit funding, STOP_ON_FAILURE; preserve all constraints. Text confirmation is not authority.')

class TransferArguments(TransferRequest):
    kind: Literal['financial_transfer_request'] = 'financial_transfer_request'

class TransferContinuation(TransferArguments):
    operation_id: Identifier
    revision: NonNegativeInt

    @model_validator(mode='after')
    def nonempty(self):
        if all(getattr(self,k) is None for k in ('source_alias','target_alias','amount','unit')):
            raise ValueError('Empty transfer update')
        return self


def continuation_capability(active):
    def normalize(raw,changes):
        if set(raw)-{'source_alias','target_alias','amount','unit'}: raise ProviderError('INVALID_TOOL_CALL')
        return {**raw,'operation_id':active['operation_id'],'revision':active['revision']}
    def schema(value):
        value=_compact_schema(value)
        value['properties'].pop('operation_id',None);value['properties'].pop('revision',None)
        value.pop('required',None)
        return value
    import json
    summary=json.dumps(active['summary'],ensure_ascii=False,separators=(',',':'))
    return Capability('continue_transfer',
        'Update ONLY the active transfer when user text supplies or changes parameters; omit unchanged values. If new/unrelated goal choose another workflow. Current draft: '+summary,
        TransferContinuation,_propose,permissions=PERMISSION,source=SOURCE,result_schema=PreparedProposal,node_type='WORKFLOW',
        model_schema_adapter=schema,argument_normalizer=normalize,eager_schema=True)

class InstallmentRequest(Contract):
    source_alias: Alias | None = None
    loan_alias: Alias | None = None
    selector: Literal['FIRST_UNPAID','EXACT_DUE_DATE'] | None = None
    due_date: str | None = None

    @model_validator(mode='after')
    def shape(self):
        for value in (self.source_alias,self.loan_alias):
            if value is not None and (not safe_text(value) or any(c in value for c in '<>\r\n\t|')):
                raise ValueError('Invalid synthetic alias')
        if self.due_date is not None:
            if self.selector != 'EXACT_DUE_DATE' or date.fromisoformat(self.due_date).isoformat()!=self.due_date:
                raise ValueError('Invalid due date selector')
        if self.selector=='EXACT_DUE_DATE' and self.due_date is None:
            raise ValueError('Missing due date')
        return self

class BatchArguments(BatchPlan):
    kind: Literal['BATCH'] = 'BATCH'

class PreparedProposal(Contract):
    # Only a marker, never a quote, operation ID or proof of execution.
    source: Literal['financial-preparation-v1'] = SOURCE
    status: Literal['PROPOSAL_VALIDATED'] = 'PROPOSAL_VALIDATED'


def _propose(context,args):
    authorize(context)
    return PreparedProposal().model_dump(mode='json')


def _compact_schema(schema):
    # The backend's strict Pydantic contracts remain authoritative. Omission
    # means unknown, not an invented value. Hide constant kind from the model.
    schema['properties'].pop('kind',None)
    for key in list(schema['properties']):
        prop=schema['properties'][key]
        if 'anyOf' in prop:
            non_null=[x for x in prop['anyOf'] if x.get('type')!='null']
            if len(non_null)==1:
                schema['properties'][key]=non_null[0]
    return schema


def capabilities():
    return [Capability('prepare_transfer',
        'Prepare one explicit unconditional MOCK transfer. Use full account/destination aliases without possessive suffixes and integer amount, unit IRR or TOMAN; omit unknowns. Ends with preview, never executes. Do not use for hypothetical, conditional or grouped goals.',
        TransferArguments,_propose,permissions=PERMISSION,source=SOURCE,result_schema=PreparedProposal,node_type='WORKFLOW',
        model_schema_adapter=_compact_schema,eager_schema=True),
        Capability('prepare_installment_payment',
        'Prepare one explicit full MOCK installment payment. Use source_alias, loan_alias, FIRST_UNPAID only when first unpaid requested, or EXACT_DUE_DATE with Gregorian ISO date. Omit unknowns. Never select a different installment or source. Preview only.',
        InstallmentRequest,_propose,permissions=PERMISSION,source=SOURCE,result_schema=PreparedProposal,node_type='WORKFLOW',
        model_schema_adapter=_compact_schema,eager_schema=True),
        Capability('prepare_batch',
        'Prepare a MOCK group/conditional/funding plan with observed scoped IDs, exact members/order/conditions or explicitly delegated funding. STOP_ON_FAILURE. Preview only; no execution.',
        BatchArguments,_propose,permissions=PERMISSION,source=SOURCE,result_schema=PreparedProposal,node_type='WORKFLOW',
        model_schema_adapter=_compact_schema,eager_schema=False)]


def render(call, observation, context, run):
    from ..responses.binding import RenderedResponse
    authorize(context); context.require_access(run.scope)
    if (observation.source!=SOURCE or observation.scope!=run.scope or observation.run_id!=run.run_id
            or observation.tool_name!=call.capability.name):
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    PreparedProposal.model_validate(observation.data)
    args=call.arguments
    if isinstance(args,TransferContinuation): plan=args
    elif isinstance(args,TransferArguments): plan=TransferRequest.model_validate(args.model_dump())
    elif isinstance(args,BatchArguments): plan=BatchPlan.model_validate(args.model_dump())
    elif isinstance(args,InstallmentRequest): plan=args
    else: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    return RenderedResponse(NOTICE,blocks=(TextBlock(content=NOTICE),),financial_plan=plan,
                            terminal_workflow=call.capability.name,observation_nodes=(observation.producer_node_id,))


def resolve_installment(request,bank,customer_id):
    """Resolve names and requested selector under the existing bank lock."""
    from .service import alias_key
    from .domain import directory
    rows=directory(bank['data'],bank['workflow_data'],customer_id)
    def matches(items,alias):
        return [r for r in items if alias and alias_key(r['alias'])==alias_key(alias)]
    accounts=matches(rows['accounts'],request.source_alias)
    loans=matches(rows['loans'],request.loan_alias)
    candidates=[]
    if len(loans)==1:
        candidates=[r for r in rows['installments'] if r['loan_id']==loans[0]['loan_id']]
        if request.selector=='FIRST_UNPAID':
            candidates=[r for r in candidates if r['status'] in ('UNPAID','OVERDUE')]
            if candidates:
                earliest=min(r['due_date'] for r in candidates)
                candidates=[r for r in candidates if r['due_date']==earliest]
        elif request.selector=='EXACT_DUE_DATE':
            candidates=[r for r in candidates if r['due_date']==request.due_date]
        else:
            # No implicit selection if multiple unpaid installments exist.
            candidates=[r for r in candidates if r['status'] in ('UNPAID','OVERDUE')]
    return Plan(kind='PAY_INSTALLMENT',source_account_id=accounts[0]['account_id'] if len(accounts)==1 else None,
                installment_id=candidates[0]['installment_id'] if len(candidates)==1 else None)
