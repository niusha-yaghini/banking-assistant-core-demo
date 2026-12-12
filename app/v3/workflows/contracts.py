"""M11 proposals contain no authority. Only the trusted event endpoint confirms."""
from typing import Annotated, Literal
from pydantic import Field, StrictStr, StrictInt, TypeAdapter, model_validator
from ..contracts import Contract, Identifier, NonNegativeInt, ValueReference
from ..data_access.contracts import Predicate, Group, QueryArguments, predicates
from ..security.synthetic_text import safe_text

Kind = Literal['TRANSFER', 'PAY_INSTALLMENT', 'REGISTER_DESTINATION']
Amount = Annotated[int, Field(strict=True, ge=1, le=10**12)]
Alias = Annotated[str, Field(strict=True, min_length=1, max_length=80)]
Scale = Literal['UNIT','THOUSAND','MILLION','BILLION','AMBIGUOUS']
TransferMethod = Literal['INTERNAL','CARD_TO_CARD','INTERBANK']
SCALE_FACTORS = {None: 1, 'AMBIGUOUS': 1, 'UNIT': 1, 'THOUSAND': 1000, 'MILLION': 1000000, 'BILLION': 1000000000}

def amount_in_rial(amount, unit, scale=None):
    return amount * SCALE_FACTORS[scale] * (10 if unit == 'TOMAN' else 1)
Digest = Annotated[str, Field(strict=True, pattern=r'^[a-f0-9]{64}$')]
Nonce = Annotated[str, Field(strict=True, pattern=r'^[a-f0-9]{32}$')]

class BalanceCondition(Contract):
    # Evaluated against the fresh projected balance immediately before this member.
    account_id: Identifier
    op: Literal['GT','GTE','EQ','NE','LT','LTE']
    amount_rial: Annotated[int, Field(strict=True, ge=0, le=10**15)]

class SourceCondition(BalanceCondition):
    # A missing source is resolved only by an explicit, scoped draft selection.
    account_id: Identifier | None = None

class CatalogCondition(Contract):
    # Only complete authorized snapshot entities. Transactions have partial
    # coverage and cannot prove a current-state NOT_EXISTS condition.
    entity: Literal['accounts','balances','cards','loans','installments','recipients','destinations']
    filter: Predicate | Group
    quantifier: Literal['EXISTS','NOT_EXISTS'] = 'EXISTS'

    @model_validator(mode='after')
    def validate_filter(self):
        QueryArguments(entity=self.entity,filter=self.filter)
        for p in predicates(self.filter):
            for value in p.value if isinstance(p.value,list) else [p.value]:
                if isinstance(value,ValueReference): raise ValueError('Unresolved condition reference')
        return self

class Plan(Contract):
    kind: Kind
    rail: Literal['PAYA','SATNA','POL'] | None = None
    description: Alias | None = None
    require_sufficient_funds: bool | None = None
    member_condition: BalanceCondition | CatalogCondition | None = None
    source_account_id: Identifier | None = None
    destination_account_id: Identifier | None = None
    destination_id: Identifier | None = None
    amount: Amount | None = None
    unit: Literal['IRR','TOMAN'] | None = None
    scale: Scale | None = None
    transfer_method: Literal['UNSELECTED','INTERNAL','CARD_TO_CARD','INTERBANK'] | None = None
    source_card_id: Identifier | None = None
    destination_card_id: Identifier | None = None
    balance_condition: SourceCondition | None = None
    source_hint: Alias | None = None
    target_hint: Alias | None = None
    destination_reference: Annotated[str, Field(strict=True,pattern=r'^MOCK-(CARD|ACCOUNT|IBAN)-[0-9a-f]{32}-[0-9]{2}$')] | None = None
    installment_id: Identifier | None = None
    selection_due_date: Annotated[str, Field(strict=True, pattern=r'^\d{4}-\d{2}-\d{2}$')] | None = None
    loan_id: Identifier | None = None
    alias: Alias | None = None
    destination_kind: Literal['SYNTHETIC_ACCOUNT','SYNTHETIC_CARD'] | None = None

    @model_validator(mode='after')
    def shape(self):
        allowed = {
            'TRANSFER': {'rail','description','member_condition','balance_condition','source_account_id','destination_account_id','destination_id','amount','unit','scale','transfer_method','source_card_id','destination_card_id','source_hint','target_hint','destination_reference'},
            'PAY_INSTALLMENT': {'selection_due_date','member_condition','require_sufficient_funds','source_account_id','installment_id','loan_id'},
            'REGISTER_DESTINATION': {'alias','destination_kind'},
        }[self.kind]
        if any(getattr(self,k) is not None for k in type(self).model_fields if k not in allowed|{'kind'}):
            raise ValueError('Unexpected operation parameter')
        if self.source_card_id and not self.source_account_id or self.destination_card_id and not self.destination_account_id:
            raise ValueError('Card must identify its linked account')
        if sum(bool(x) for x in (self.destination_account_id,self.destination_id,self.destination_reference))>1:
            raise ValueError('Ambiguous destination')
        if self.alias is not None and (not safe_text(self.alias) or self.alias != self.alias.strip() or any(c in self.alias for c in '<>\r\n\t|')):
            raise ValueError('Invalid synthetic alias')
        if self.rail and self.transfer_method!='INTERBANK': raise ValueError('Unexpected rail')
        for hint in (self.source_hint,self.target_hint,self.description):
            if hint is not None and (not safe_text(hint) or any(c in hint for c in '<>\r\n\t|')): raise ValueError('Invalid alias hint')
        if self.balance_condition and self.balance_condition.account_id!=self.source_account_id:
            raise ValueError('Condition is bound to its source account')
        if self.source_hint and self.source_account_id: raise ValueError('Unresolved source')
        if self.destination_reference and not self.target_hint: raise ValueError('Missing destination name')
        return self

    def missing(self):
        required = {'TRANSFER': ('source_account_id','amount','unit'),
                    'PAY_INSTALLMENT': ('source_account_id','installment_id'),
                    'REGISTER_DESTINATION': ('alias','destination_kind')}[self.kind]
        missing = [k for k in required if getattr(self,k) is None]
        if self.kind == 'TRANSFER':
            if self.scale=='AMBIGUOUS': missing.append('scale')
            if self.transfer_method=='UNSELECTED' or (self.transfer_method=='INTERBANK' and not (self.rail or self.target_hint or self.destination_id or self.destination_reference)) or (self.transfer_method is None and (self.source_card_id or self.destination_card_id)):
                missing.append('transfer_method')
            if self.transfer_method=='CARD_TO_CARD':
                if not self.source_card_id: missing.append('source_card_id')
                if not self.destination_card_id and not self.destination_id and not self.destination_reference: missing.append('destination_card_id')
        if self.kind == 'TRANSFER' and not (self.destination_account_id or self.destination_id or self.destination_reference):
            missing.append('destination')
        return missing

class BatchMember(Contract):
    plan: Plan
    condition: BalanceCondition | CatalogCondition | None = None

    @model_validator(mode='after')
    def complete(self):
        if self.plan.kind not in ('TRANSFER','PAY_INSTALLMENT') or self.plan.missing():
            raise ValueError('Batch members must be complete transfers or full installments')
        return self

class Funding(Contract):
    # Explicit delegation: only listed accounts, in the approved order.
    source_account_ids: Annotated[list[Identifier], Field(min_length=1,max_length=12)]
    destination_account_id: Identifier | None = None
    destination_id: Identifier | None = None
    amount: Amount
    unit: Literal['IRR','TOMAN']
    reserve_rial: Annotated[int, Field(strict=True,ge=0,le=10**12)] = 0
    max_per_source_rial: Amount = 10**12
    max_sources: Annotated[int, Field(strict=True,ge=1,le=12)] = 12

    @model_validator(mode='after')
    def shape(self):
        if bool(self.destination_account_id)==bool(self.destination_id) or len(set(self.source_account_ids))!=len(self.source_account_ids):
            raise ValueError('Invalid funding sources/destination')
        if self.destination_account_id in self.source_account_ids or self.reserve_rial%10 or self.max_per_source_rial%10:
            raise ValueError('Invalid funding constraints')
        return self

class BatchPlan(Contract):
    kind: Literal['BATCH']
    members: Annotated[list[BatchMember], Field(min_length=1,max_length=12)] | None = None
    funding: Funding | None = None
    policy: Literal['STOP_ON_FAILURE'] = 'STOP_ON_FAILURE'

    @model_validator(mode='after')
    def shape(self):
        if (self.members is None)==(self.funding is None):
            raise ValueError('Specify members or delegated funding, never both')
        return self

    def missing(self): return []

FinancialPlan = Annotated[Plan | BatchPlan, Field(discriminator='kind')]

def parse_plan(value):
    return TypeAdapter(FinancialPlan).validate_python(value)

class Proposal(Contract):
    kind: Literal['financial_proposal']
    plan: FinancialPlan

class Prepare(Contract):
    client_event_id: Identifier
    expected_version: NonNegativeInt
    plan: FinancialPlan

Changes = Annotated[dict[Literal['source_account_id','destination_account_id','destination_id','amount','unit','installment_id','loan_id','alias','destination_kind','members','funding','scale','transfer_method','source_card_id','destination_card_id','source_hint','target_hint','destination_reference','destination_input','ranked_selection','rail','description'], StrictStr | StrictInt | list[StrictStr] | list[BatchMember] | Funding | None], Field(max_length=10)]

class Revision(Contract):
    client_event_id: Identifier
    expected_version: NonNegativeInt
    revision: NonNegativeInt
    # sparse SET/KEEP/CLEAR: explicit null clears; omission retains.
    changes: Changes

class OtpRequest(Contract):
    expected_version: NonNegativeInt
    revision: NonNegativeInt
    digest: Digest
    challenge: Nonce

class Confirm(Contract):
    client_event_id: Identifier
    expected_version: NonNegativeInt
    revision: NonNegativeInt
    digest: Digest
    challenge: Nonce
    action: Literal['CONFIRM_MOCK']
    otp: Annotated[str, Field(strict=True, pattern=r'^[0-9]{4}$', repr=False)]

class RemoteConfirm(OtpRequest):
    client_event_id: Identifier
    action: Literal['CONFIRM_OMIDBANK']
    otp: Annotated[str, Field(strict=True, pattern=r'^[0-9]{4,10}$')] | None = Field(default=None,repr=False)
    cvv2: Annotated[str, Field(strict=True, pattern=r'^[0-9]{3,4}$')] | None = Field(default=None,repr=False)
    expire_year: Annotated[str, Field(strict=True, pattern=r'^[0-9]{2}$')] | None = Field(default=None,repr=False)
    expire_month: Annotated[str, Field(strict=True, pattern=r'^(0[1-9]|1[0-2])$')] | None = Field(default=None,repr=False)


class Cancel(Contract):
    client_event_id: Identifier
    expected_version: NonNegativeInt
    revision: NonNegativeInt


class DraftRevision(Contract):
    kind: Literal['financial_revision']
    operation_id: Identifier
    revision: NonNegativeInt
    changes: Changes

class DraftItem(Contract):
    operation_id: Identifier
    revision: NonNegativeInt
    kind: Literal['TRANSFER','PAY_INSTALLMENT','REGISTER_DESTINATION','BATCH']
    status: Literal['WAITING_INPUT','AWAITING_CONFIRMATION']
    source_label: Alias | None = None
    target_label: Alias | None = None

class DraftDirectory(Contract):
    source: Literal['financial-draft-directory-v1'] = 'financial-draft-directory-v1'
    items: Annotated[list[DraftItem], Field(max_length=12)]


class TransferRequest(Contract):
    """Model selects names, not authority or raw bank identifiers."""
    kind: Literal['financial_transfer_request']
    source_alias: Alias | None = None
    target_alias: Alias | None = None
    amount: Amount | None = None
    unit: Literal['IRR','TOMAN'] | None = None
    scale: Scale | None = None
    transfer_method: TransferMethod | None = None
    amount_phrase: Annotated[str, Field(strict=True, min_length=1, max_length=80)] | None = None

    @model_validator(mode='after')
    def safe_aliases(self):
        for value in (self.source_alias,self.target_alias,self.amount_phrase):
            if value is not None and (not safe_text(value) or any(c in value for c in '<>\r\n\t|')):
                raise ValueError('Invalid synthetic alias')
        return self


def persisted_plan(plan):
    """Keep optional null loan hints out of old digest/quote shapes."""
    value=plan.model_dump(mode='json')
    def prune(node):
        if isinstance(node,dict):
            return {k:prune(v) for k,v in node.items() if not (k in ('loan_id','scale','transfer_method','source_card_id','destination_card_id','source_hint','target_hint','destination_reference','balance_condition','rail','description','require_sufficient_funds','member_condition','selection_due_date') and v is None)}
        if isinstance(node,list): return [prune(v) for v in node]
        return node
    return prune(value)
