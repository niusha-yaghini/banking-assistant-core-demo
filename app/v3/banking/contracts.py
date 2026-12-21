"""Typed and bounded MOCK read result contracts, no sensitive bank fields."""
from typing import Annotated, Generic, Literal, TypeVar
from pydantic import Field, model_validator
from ..contracts import Contract, Identifier, NonNegativeInt, PositiveInt, Text

ISODate = Annotated[str, Field(strict=True, pattern=r'^\d{4}-\d{2}-\d{2}$')]
AccountID = Annotated[str, Field(strict=True, pattern=r'^acct-[0-9a-f]{16}-(main|salary|savings|[0-9a-f]{24})$')]
LoanID = Annotated[str, Field(strict=True, pattern=r'^loan-[0-9a-f]{16}-(marriage|housing|[0-9a-f]{24})$')]

class CustomerRow(Contract):
    name: Text
    synthetic: Literal[True] = True

class AccountRow(Contract):
    account_id: AccountID
    alias: Text
    balance_rial: NonNegativeInt
    balance_toman: NonNegativeInt
    status: Literal['ACTIVE','INACTIVE']
    @model_validator(mode='after')
    def currency_consistent(self):
        if self.balance_rial != self.balance_toman*10:
            raise ValueError('Currency mismatch')
        return self

class CardRow(Contract):
    card_id: Identifier
    account_id: AccountID
    alias: Text
    masked_reference: Annotated[str, Field(pattern=r'^SYN-\*{4}-\d{2}$')]
    status: Literal['ACTIVE','INACTIVE']

class TransactionRow(Contract):
    transaction_id: Identifier
    account_id: AccountID
    date: ISODate
    direction: Literal['CREDIT','DEBIT']
    amount_rial: PositiveInt
    amount_toman: NonNegativeInt
    @model_validator(mode='after')
    def currency_consistent(self):
        if self.amount_rial != self.amount_toman*10:
            raise ValueError('Currency mismatch')
        return self

class LoanRow(Contract):
    loan_id: LoanID
    alias: Text
    remaining_debt_rial: NonNegativeInt
    remaining_debt_toman: NonNegativeInt
    @model_validator(mode='after')
    def currency_consistent(self):
        if self.remaining_debt_rial != self.remaining_debt_toman*10:
            raise ValueError('Currency mismatch')
        return self

class InstallmentRow(Contract):
    installment_id: Identifier
    loan_id: LoanID
    amount_rial: PositiveInt
    amount_toman: NonNegativeInt
    due_date: ISODate | None = None
    status: Literal['PAID','OVERDUE','UNPAID']
    @model_validator(mode='after')
    def currency_consistent(self):
        if self.amount_rial != self.amount_toman*10:
            raise ValueError('Currency mismatch')
        return self

class Coverage(Contract):
    # Alias keeps the public JSON name stable.
    from_date: ISODate = Field(alias='from')
    to: ISODate
    complete: Literal[False] = False
    note: Text

class BalanceSummary(Contract):
    total_balance_rial: NonNegativeInt
    total_balance_toman: NonNegativeInt

T=TypeVar('T')
class ReadResult(Contract, Generic[T]):
    status: Literal['SUCCESS','EMPTY']
    source: Literal['mock-banking-v1','omidbank-simulator-v1']
    entity: Literal['customer','accounts','cards','transactions','loans','installments']
    currency: Literal['IRR']
    as_of: ISODate
    items: Annotated[list[T],Field(max_length=1000)]
    count: NonNegativeInt
    coverage: Coverage | None = None
    summary: BalanceSummary | None = None
    @model_validator(mode='after')
    def validate_counts(self):
        if self.source=='mock-banking-v1' and len(self.items)>100: raise ValueError('Local result limit')
        if self.count!=len(self.items) or (self.status=='EMPTY')!= (self.count==0):
            raise ValueError('Invalid result count/status')
        if (self.coverage is not None)!=(self.entity=='transactions'):
            raise ValueError('Invalid coverage')
        if (self.summary is not None)!=(self.entity=='accounts'):
            raise ValueError('Invalid summary')
        return self

RESULT_MODELS = {'customer':ReadResult[CustomerRow], 'accounts':ReadResult[AccountRow],
    'cards':ReadResult[CardRow], 'transactions':ReadResult[TransactionRow],
    'loans':ReadResult[LoanRow], 'installments':ReadResult[InstallmentRow]}

def validate_result(entity,result):
    parsed=RESULT_MODELS[entity].model_validate(result)
    if parsed.entity!=entity:
        raise ValueError('Wrong result entity')
    if entity=='accounts':
        total=sum(row.balance_rial for row in parsed.items)
        if parsed.summary.total_balance_rial!=total or parsed.summary.total_balance_toman*10!=total:
            raise ValueError('Invalid total')
    result = parsed.model_dump(mode='json',by_alias=True,exclude_none=True)
    if entity == 'installments':
        for item in result['items']:
            item.setdefault('due_date', None)
    return result
