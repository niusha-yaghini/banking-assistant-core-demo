"""Pure, terminal financial preparation capabilities. No bank writes here.

The runtime commits the proposal through the existing locked financial service.
Confirmation, OTP, and execution are never model capabilities.
"""
from typing import Literal, Annotated
from pydantic import Field
from datetime import date
from pydantic import model_validator
from ..agent.capabilities import Capability
from ..agent.argument_normalization import normalize_steps
from ..contracts import Contract, TextBlock, Identifier, NonNegativeInt
from app.v3.application.ports.llm import ProviderError
from app.v3.domain.security.synthetic_text import safe_text
from app.v3.domain.financial.contracts import TransferRequest, BatchPlan, Alias, Plan, Scale, TransferMethod
from app.v3.domain.financial.rules import PERMISSION, authorize

from .installment_funding import FundingRequest, schema as funding_schema
from .conditional_transfer import ConditionalTransferRequest

NOTICE = 'پیش‌نویس عملیات آماده بررسی است؛ هنوز هیچ عملیات مالی انجام نشده است.'
SOURCE = 'financial-preparation-v1'
# Essential in every phase. This is guidance, never an authorization switch.
POLICY = ('\nOnly for explicit financial actions: call prepare_* immediately, even for incomplete actions. Edit with continue_*. '
          'The UI asks for missing slots and offers verified choices. Do not ask in chat. '
          'Fill every stated role and condition. Use amount_phrase verbatim including currency, never convert. Omit unknowns. '
          'Preserve conditions and order: prepare_conditional_transfer, prepare_sequence, prepare_batch. '
          'Discover missing tools. UI confirms each step. No execution or OTP in chat.')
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
        if all(getattr(self,k) is None for k in ('source_alias','target_alias','amount','unit','scale','transfer_method','amount_phrase')):
            raise ValueError('Empty transfer update')
        return self


def continuation_capability(active):
    installment=active['summary']['kind']=='PAY_INSTALLMENT'
    allowed={'source_alias','loan_alias','selector','due_date','row_number'} if installment else {'source_alias','target_alias','amount','unit','scale','transfer_method','amount_phrase'}
    def normalize(raw,changes):
        if set(raw)-allowed: raise ProviderError('INVALID_TOOL_CALL')
        return {**raw,'operation_id':active['operation_id'],'revision':active['revision']}
    def schema(value):
        value=_compact_schema(value)
        value['properties'] = {k: v for k, v in value['properties'].items() if k in allowed}
        value.pop('required',None)
        return value
    import json
    summary=json.dumps(active['summary'],ensure_ascii=False,separators=(',',':'))
    return Capability('continue_installment_payment' if installment else 'continue_transfer',
        'Update ONLY the active draft from user text; omit unchanged values. For a new goal choose its workflow; reads preserve this draft. Current draft: '+summary,
        InstallmentContinuation if installment else TransferContinuation,_propose,permissions=PERMISSION,source=SOURCE,result_schema=PreparedProposal,node_type='WORKFLOW',
        model_schema_adapter=schema,argument_normalizer=normalize,eager_schema=True)

class InstallmentRequest(Contract):
    require_sufficient_funds: bool | None = None
    source_alias: Alias | None = None
    loan_alias: Alias | None = None
    selector: Literal['FIRST_UNPAID','EXACT_DUE_DATE'] | None = None
    due_date: str | None = None
    row_number: Annotated[int, Field(strict=True, ge=1, le=100)] | None = None

    @model_validator(mode='after')
    def shape(self):
        for value in (self.source_alias,self.loan_alias):
            if value is not None and (not safe_text(value) or any(c in value for c in '<>\r\n\t|')):
                raise ValueError('Invalid synthetic alias')
        if self.row_number is not None and (self.selector is not None or self.due_date is not None or self.loan_alias is not None):
            raise ValueError('Use displayed row or loan selector, not both')
        if self.due_date is not None:
            if self.selector != 'EXACT_DUE_DATE' or date.fromisoformat(self.due_date).isoformat()!=self.due_date:
                raise ValueError('Invalid due date selector')
        if self.selector=='EXACT_DUE_DATE' and self.due_date is None:
            raise ValueError('Missing due date')
        return self

class InstallmentContinuation(InstallmentRequest):
    operation_id: Identifier
    revision: NonNegativeInt

    @model_validator(mode='after')
    def nonempty(self):
        if not any(getattr(self,k) is not None for k in ('source_alias','loan_alias','selector','row_number')):
            raise ValueError('Empty installment update')
        return self


class RankedInstallments(Contract):
    source_alias: Alias | None = None
    count: Annotated[int, Field(strict=True,ge=1,le=5)]
    rank_by: Literal['AMOUNT','DUE_DATE'] = 'AMOUNT'
    overdue_only: bool = False
    affordable_only: bool = False
    order: Literal['ASC','DESC'] = 'ASC'


class SequenceMember(Contract):
    kind: Literal['TRANSFER','PAY_INSTALLMENT']
    source_alias: Alias | None = None
    target_alias: Alias | None = None
    amount: Annotated[int, Field(strict=True, ge=1, le=10**12)] | None = None
    unit: Literal['IRR','TOMAN'] | None = None
    scale: Scale | None = None
    transfer_method: TransferMethod | None = None
    amount_phrase: Annotated[str, Field(strict=True,min_length=1,max_length=80)] | None = None
    source_from_previous: Literal['SOURCE','DESTINATION'] | None = None
    require_sufficient_funds: bool | None = None
    loan_alias: Alias | None = None
    selector: Literal['FIRST_UNPAID','EXACT_DUE_DATE'] | None = None
    due_date: str | None = None
    row_number: Annotated[int, Field(strict=True, ge=1, le=100)] | None = None

    def request(self):
        data=self.model_dump(exclude_none=True,exclude={'kind','source_from_previous'})
        if self.kind=='TRANSFER':
            return TransferRequest(kind='financial_transfer_request',**data)
        return InstallmentRequest(**data)

    @model_validator(mode='after')
    def valid_request(self):
        if self.source_alias is not None and self.source_from_previous is not None:
            raise ValueError('Conflicting source reference')
        self.request()
        return self


class SequenceRequest(Contract):
    steps: Annotated[list[SequenceMember],Field(min_length=2,max_length=5)]

    @model_validator(mode='after')
    def dependencies(self):
        if self.steps[0].source_from_previous:
            raise ValueError('First step has no predecessor')
        for previous, current in zip(self.steps, self.steps[1:]):
            if current.source_from_previous == 'DESTINATION' and previous.kind != 'TRANSFER':
                raise ValueError('Previous step has no destination account')
        return self


def sequence_schema(_):
    # A flat union incorrectly advertises installment selectors on transfers.
    def step(kind, fields):
        return {'type': 'object', 'additionalProperties': False, 'required': ['kind'], 'properties': {
            'kind': {'const': kind}, 'source_alias': {'type': 'string'},
            'source_from_previous': {'enum': ['SOURCE', 'DESTINATION']}, **fields}}

    text = {'type': 'string'}
    transfer = step('TRANSFER', {
        'target_alias': text, 'amount_phrase': {'type':'string', 'description':'Exact amount and unit. Omit amount and scale when copied.'},
        'amount': {'type': 'integer'},
        'unit': {'enum': ['IRR', 'TOMAN']}, 'scale': {'enum': ['UNIT', 'THOUSAND', 'MILLION', 'BILLION']},
        'transfer_method': {'enum': ['INTERNAL', 'CARD_TO_CARD', 'INTERBANK']}})
    payment = step('PAY_INSTALLMENT', {
        'loan_alias': text, 'selector': {'enum': ['FIRST_UNPAID', 'EXACT_DUE_DATE']},
        'due_date': text, 'row_number': {'type': 'integer'}, 'require_sufficient_funds': {'type': 'boolean'}})
    return {'type': 'object', 'required': ['steps'], 'additionalProperties': False, 'properties': {
        'steps': {'type': 'array', 'minItems': 2, 'maxItems': 5, 'items': {'oneOf': [transfer, payment]}}}}


class BatchArguments(BatchPlan):
    kind: Literal['BATCH'] = 'BATCH'

    @model_validator(mode='after')
    def trusted_fields(self):
        if any(m.plan.source_hint or m.plan.target_hint or m.plan.destination_reference or m.plan.balance_condition for m in self.members or []):
            raise ValueError('UI-only destination fields')
        return self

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
    plan=schema.get('$defs',{}).get('Plan',{}).get('properties',{})
    for key in ('source_hint','target_hint','destination_reference','balance_condition','member_condition','rail','description','selection_due_date'): plan.pop(key,None)
    for key in list(schema['properties']):
        prop=schema['properties'][key]
        if 'anyOf' in prop:
            non_null=[x for x in prop['anyOf'] if x.get('type')!='null']
            if len(non_null)==1:
                schema['properties'][key]=non_null[0]
        # Backend enforces bounds; compact selection schema avoids repeated
        # scalar limits while retaining types and enum constraints.
        for attr in ('maxLength','minLength','maximum','minimum','default','title'):
            if key!='count':
                schema['properties'][key].pop(attr,None)
    for key,description in (('source_alias','FROM account/card.'),('target_alias','TO account/card/person.')):
        if key in schema['properties']: schema['properties'][key]['description']=description
    if 'operation_id' not in schema['properties'] and 'selector' in schema['properties']:
        schema['required'] = ['source_alias', 'loan_alias']
        for key in schema['required']:
            schema['properties'][key] = {'type': ['string', 'null']}
    if 'threshold_phrase' in schema['properties']:
        # Require an explicit decision for each role in the advertised schema.
        # Null and omission both leave the choice to the scoped form.
        schema['required']=['source_alias','target_alias',*schema['required']]
        for key,role in (('source_alias','Copy account/card name whose balance is tested.'),
                         ('target_alias','Copy recipient or destination name.')):
            schema['properties'][key]={'type':['string','null'],'description':role+' Null when unnamed.'}
        for field,description in (
            ('threshold_phrase','Exact balance threshold substring including original unit.'),
            ('amount_phrase','Exact transfer amount substring including original unit.'),
            ('comparison_phrase','Exact comparison words before the threshold, excluding the amount.'),
        ):
            schema['properties'][field]['description']=description
    return schema


def without_row_selection(cap):
    """A disabled recall grant also disables implicit historical selectors."""
    from dataclasses import replace

    def schema(value):
        value = cap.model_schema_adapter(value)
        props = value['properties']
        props.pop('row_number', None)
        if 'steps' in props:
            for variant in props['steps']['items']['oneOf']:
                variant['properties'].pop('row_number', None)
        return value

    def normalize(raw, changes):
        data = cap.argument_normalizer(raw, changes) if cap.argument_normalizer else raw
        steps = data.get('steps')
        parts = steps if isinstance(steps, list) else [data]
        if any(isinstance(part, dict) and 'row_number' in part for part in parts):
            raise ProviderError('INVALID_TOOL_CALL')
        return data

    return replace(cap, model_schema_adapter=schema, argument_normalizer=normalize,
                   description=cap.description.replace(' or displayed row_number', ''))


def capabilities():
    return [Capability('prepare_ranked_installments',
        'Prepare PAYMENT of 1–5 ranked installments only on an explicit payment request. For a sorted list use query_and_present.',
        RankedInstallments,_propose,permissions=PERMISSION,source=SOURCE,result_schema=PreparedProposal,node_type='WORKFLOW',model_schema_adapter=_compact_schema,eager_schema=True),
        Capability('prepare_conditional_transfer',
        'Transfer only if the source balance meets a condition. Copy named source and destination aliases. Copy phrases verbatim in the user language, no conversions. UI asks for missing accounts. Sole call.',
        ConditionalTransferRequest,_propose,permissions=PERMISSION,source=SOURCE,result_schema=PreparedProposal,node_type='WORKFLOW',
        model_schema_adapter=_compact_schema,eager_schema=False),
        Capability('prepare_transfer',
        'Single transfer. Copy FROM/TO names and exact amount_phrase. For fractions of loan debt/account balance omit amount/unit. Numeric amount=coefficient if scaled, else expanded.',
        TransferArguments,_propose,permissions=PERMISSION,source=SOURCE,result_schema=PreparedProposal,node_type='WORKFLOW',
        model_schema_adapter=_compact_schema,eager_schema=True),
        Capability('prepare_installment_payment',
        'Pay installment. Copy debit source_alias and loan_alias or displayed row_number. Preserve selector and require_sufficient_funds if stated.',
        InstallmentRequest,_propose,permissions=PERMISSION,source=SOURCE,result_schema=PreparedProposal,node_type='WORKFLOW',
        model_schema_adapter=_compact_schema,eager_schema=True),
        Capability('prepare_installment_funding','Cover first unpaid installment shortfall from named funding account, then pay from named payment account. Backend computes exact IRR; no amount/unit. Omit unknown method.',
        FundingRequest,_propose,permissions=PERMISSION,source=SOURCE,result_schema=PreparedProposal,node_type='WORKFLOW',
        model_schema_adapter=funding_schema,eager_schema=True),
        Capability('prepare_sequence','2–5 ordered actions. Copy exact amount_phrase and names. Use source_alias OR source_from_previous, never both.',
        SequenceRequest,_propose,permissions=PERMISSION,source=SOURCE,result_schema=PreparedProposal,node_type='WORKFLOW',
        model_schema_adapter=sequence_schema,argument_normalizer=normalize_steps,eager_schema=True),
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
    elif isinstance(args,(InstallmentRequest,SequenceRequest,FundingRequest,ConditionalTransferRequest,RankedInstallments)): plan=args
    else: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    return RenderedResponse(NOTICE,blocks=(TextBlock(content=NOTICE),),financial_plan=plan,
                            terminal_workflow=call.capability.name,observation_nodes=(observation.producer_node_id,))


def resolve_installment(request,bank,customer_id,*,memory=None,retained_loan_id=None):
    """Resolve names and requested selector under the existing bank lock."""
    from app.v3.domain.financial.transfer_slots import matching_aliases
    from app.v3.domain.financial.rules import directory
    rows=directory(bank['data'],bank['workflow_data'],customer_id)
    def matches(items,alias):
        return matching_aliases(items,alias)
    accounts=matches(rows['accounts'],request.source_alias)
    cards=matches([c for c in rows['cards'] if c['status']=='ACTIVE'],request.source_alias)
    ids={a['account_id'] for a in accounts+cards}
    accounts=[a for a in rows['accounts'] if a['account_id'] in ids]
    loans=matches(rows['loans'],request.loan_alias)
    if retained_loan_id is not None:
        # An edit keeps the authoritative selection even when aliases collide.
        loans = [r for r in rows['loans'] if r['loan_id'] == retained_loan_id]
        if len(loans) != 1 or request.loan_alias or request.row_number:
            from ..ports.storage import VersionConflict
            raise VersionConflict('STALE_OR_TERMINAL_OPERATION')
    candidates=[]
    if request.row_number is not None:
        # Ordinals refer to the latest displayed collection, never the bank's raw order.
        presentations=list(memory.presentations) if memory is not None else []
        if presentations:
            latest=presentations[-1]
            same_run=[p for p in presentations if p.source_run_id==latest.source_run_id]
            if len(same_run)==1 and latest.entity=='installments' and request.row_number<=len(latest.rows) and latest.customer_id==customer_id:
                identity=latest.rows[request.row_number-1].entity_id
                candidates=[r for r in rows['installments'] if r['installment_id']==identity]
                if len(candidates)==1: loans=[r for r in rows['loans'] if r['loan_id']==candidates[0]['loan_id']]
    elif len(loans)==1 or (bank['workflow_data'].get('remote') and not request.loan_alias and request.selector):
        candidates=[r for r in rows['installments'] if not loans or r['loan_id']==loans[0]['loan_id']]
        if request.selector=='FIRST_UNPAID':
            candidates=[r for r in candidates if r['status'] in ('UNPAID','OVERDUE') and r.get('due_date')]
            if candidates:
                earliest=min(r['due_date'] for r in candidates)
                candidates=[r for r in candidates if r['due_date']==earliest]
        elif request.selector=='EXACT_DUE_DATE':
            candidates=[r for r in candidates if r['due_date']==request.due_date]
        else:
            # No implicit selection if multiple unpaid installments exist.
            candidates=[r for r in candidates if r['status'] in ('UNPAID','OVERDUE')]
    if len(candidates)==1 and not loans:
        loans=[r for r in rows['loans'] if r['loan_id']==candidates[0]['loan_id']]
    # Keep an exact date even when it has no match. Otherwise the next
    # interaction would silently offer installments outside the requested date.
    due = request.due_date
    if request.selector == 'FIRST_UNPAID' and candidates and (len(candidates) > 1 or bank['workflow_data'].get('remote')):
        due = candidates[0]['due_date']
    return Plan(kind='PAY_INSTALLMENT',selection_due_date=due,require_sufficient_funds=request.require_sufficient_funds,source_account_id=accounts[0]['account_id'] if len(accounts)==1 else None,
                installment_id=candidates[0]['installment_id'] if len(candidates)==1 else None,
                loan_id=loans[0]['loan_id'] if len(loans)==1 else None)
