"""M11 proposals contain no authority. Only the trusted event endpoint confirms."""
from typing import Annotated, Literal
from pydantic import Field, StrictStr, StrictInt, model_validator
from ..contracts import Contract, Identifier, NonNegativeInt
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

class Proposal(Contract):
    kind: Literal['financial_proposal']
    plan: Plan

class Prepare(Contract):
    client_event_id: Identifier
    expected_version: NonNegativeInt
    plan: Plan

Changes = Annotated[dict[Literal['source_account_id','destination_account_id','destination_id','amount','unit','installment_id','alias','destination_kind'], StrictStr | StrictInt | None], Field(max_length=8)]

class Revision(Contract):
    client_event_id: Identifier
    expected_version: NonNegativeInt
    revision: NonNegativeInt
    # sparse SET/KEEP/CLEAR: explicit null clears; omission retains.
    changes: Changes

class Confirm(Contract):
    client_event_id: Identifier
    expected_version: NonNegativeInt
    revision: NonNegativeInt
    digest: Digest
    challenge: Nonce
    action: Literal['CONFIRM_MOCK']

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
    kind: Kind
    status: Literal['WAITING_INPUT','AWAITING_CONFIRMATION']
    source_label: Alias | None = None
    target_label: Alias | None = None

class DraftDirectory(Contract):
    source: Literal['financial-draft-directory-v1'] = 'financial-draft-directory-v1'
    items: Annotated[list[DraftItem], Field(max_length=12)]
