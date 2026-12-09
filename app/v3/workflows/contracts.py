"""M11 proposals contain no authority. Only the trusted event endpoint confirms."""
from typing import Annotated, Literal
from pydantic import Field, StrictStr, StrictInt, TypeAdapter, model_validator
from ..contracts import Contract, Identifier, NonNegativeInt, ValueReference
from ..data_access.contracts import Predicate, Group, QueryArguments, predicates
from ..security.synthetic_text import safe_text

Kind = Literal['TRANSFER', 'PAY_INSTALLMENT', 'REGISTER_DESTINATION']
Amount = Annotated[int, Field(strict=True, ge=1, le=10**12)]
Alias = Annotated[str, Field(strict=True, min_length=1, max_length=80)]
Digest = Annotated[str, Field(strict=True, pattern=r'^[a-f0-9]{64}$')]
Nonce = Annotated[str, Field(strict=True, pattern=r'^[a-f0-9]{32}$')]

class Plan(Contract):
    kind: Kind
    source_account_id: Identifier | None = None
    destination_account_id: Identifier | None = None
    destination_id: Identifier | None = None
    amount: Amount | None = None
    unit: Literal['IRR','TOMAN'] | None = None
    installment_id: Identifier | None = None
    alias: Alias | None = None
    destination_kind: Literal['SYNTHETIC_ACCOUNT','SYNTHETIC_CARD'] | None = None

    @model_validator(mode='after')
    def shape(self):
        allowed = {
            'TRANSFER': {'source_account_id','destination_account_id','destination_id','amount','unit'},
            'PAY_INSTALLMENT': {'source_account_id','installment_id'},
            'REGISTER_DESTINATION': {'alias','destination_kind'},
        }[self.kind]
        if any(getattr(self,k) is not None for k in type(self).model_fields if k not in allowed|{'kind'}):
            raise ValueError('Unexpected operation parameter')
        if self.destination_account_id and self.destination_id:
            raise ValueError('Ambiguous destination')
        if self.alias is not None and (not safe_text(self.alias) or self.alias != self.alias.strip() or any(c in self.alias for c in '<>\r\n\t|')):
            raise ValueError('Invalid synthetic alias')
        return self

    def missing(self):
        required = {'TRANSFER': ('source_account_id','amount','unit'),
                    'PAY_INSTALLMENT': ('source_account_id','installment_id'),
                    'REGISTER_DESTINATION': ('alias','destination_kind')}[self.kind]
        missing = [k for k in required if getattr(self,k) is None]
        if self.kind == 'TRANSFER' and not (self.destination_account_id or self.destination_id):
            missing.append('destination')
        return missing

class BalanceCondition(Contract):
    # Evaluated against the fresh projected balance immediately before this member.
    account_id: Identifier
    op: Literal['GT','GTE','EQ','NE','LT','LTE']
    amount_rial: Annotated[int, Field(strict=True, ge=0, le=10**15)]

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

Changes = Annotated[dict[Literal['source_account_id','destination_account_id','destination_id','amount','unit','installment_id','alias','destination_kind','members','funding'], StrictStr | StrictInt | list[BatchMember] | Funding | None], Field(max_length=10)]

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
    otp: Annotated[str, Field(strict=True, pattern=r'^[0-9]{6}$', repr=False)]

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

    @model_validator(mode='after')
    def safe_aliases(self):
        for value in (self.source_alias,self.target_alias):
            if value is not None and (not safe_text(value) or any(c in value for c in '<>\r\n\t|')):
                raise ValueError('Invalid synthetic alias')
        return self
