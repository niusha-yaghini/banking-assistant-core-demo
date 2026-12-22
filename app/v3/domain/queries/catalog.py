"""Backend-owned entity, field and one-hop relationship catalog.

Only registered fields may be projected, filtered, sorted or rendered. A field
marked internal is usable in typed data references but not visible prose/UI.
No database column names or execution permissions are derived from the model.
"""
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Literal
import re
from ..security.synthetic_text import safe_text

CATALOG_VERSION = 1
QUERY_SOURCE = 'mock-banking-query-v1'
COMPUTE_SOURCE = 'mock-banking-compute-v1'
BANK_DATA_SOURCES = frozenset({'mock-banking-v1','omidbank-simulator-v1', QUERY_SOURCE, COMPUTE_SOURCE})
EntityName = Literal['customer', 'accounts', 'balances', 'cards', 'transactions',
                     'loans', 'installments', 'recipients', 'destinations',
                     'transfer_methods', 'banking_policies', 'payment_records']


@dataclass(frozen=True)
class FieldSpec:
    kind: str
    label: str
    meaning: str
    unit: str | None = None
    values: tuple[str, ...] = ()
    target: str | None = None
    displayable: bool = True

    @property
    def operators(self):
        base = ('EQ', 'NE', 'IN', 'IS_NULL')
        if self.kind in ('money', 'integer', 'date'):
            base += ('GT', 'GTE', 'LT', 'LTE', 'BETWEEN')
        if self.kind == 'date':
            base += ('IN_PERIOD',)
        return base

    @property
    def sortable(self):
        return self.kind not in ('id', 'boolean')


@dataclass(frozen=True)
class Relation:
    target: str
    local_key: str
    remote_key: str


@dataclass(frozen=True)
class EntitySpec:
    meaning: str
    key: str | None
    fields: MappingProxyType
    relations: MappingProxyType
    default_sort: tuple[tuple[str, str], ...] = ()


def id_field(label, target):
    return FieldSpec('id', label, 'Opaque synthetic reference; not displayable', target=target, displayable=False)


def text(label, meaning):
    return FieldSpec('text', label, meaning)


def enum(label, meaning, *values):
    return FieldSpec('enum', label, meaning, values=tuple(values))


def money(label, meaning, unit):
    return FieldSpec('money', label, meaning, unit=unit)


def amounts(base, label, meaning):
    return {base+'_rial': money(label, meaning, 'IRR'), base+'_toman': money(label, meaning, 'TOMAN')}


def entity(meaning, key, fields, relations=None, sort=()):
    return EntitySpec(meaning, key, MappingProxyType(fields), MappingProxyType(relations or {}), sort)


ALIAS = text('عنوان', 'Synthetic display alias')
STATUS = enum('وضعیت', 'Synthetic active state', 'ACTIVE','INACTIVE')
MASK = text('شناسه ماسک‌شده', 'Masked synthetic reference, not a real account or card number')
DATE = FieldSpec('date', 'تاریخ شمسی', 'Gregorian UTC business date (YYYY-MM-DD)')
CATALOG = MappingProxyType({
    'customer': entity('Synthetic customer profile', None, {
        'name': text('نام', 'Synthetic display name'), 'synthetic': FieldSpec('boolean','آزمایشی','Always synthetic')}),
    'accounts': entity('Authoritative account balances; cards are not extra assets', 'account_id', {
        'account_id': id_field('حساب','accounts'), 'alias': ALIAS,
        **amounts('balance','موجودی','Stored account balance; integer IRR is authoritative'), 'status': STATUS}),
    'balances': entity('Balance view of accounts, not additional assets; MOCK has no holds', 'account_id', {
        'account_id': id_field('حساب','accounts'), 'alias': ALIAS,
        **amounts('ledger_balance','موجودی دفتری','Ledger balance of the authoritative account'),
        **amounts('available_balance','موجودی قابل برداشت','Mock no-holds available balance; not a transfer authorization')},
        {'account': Relation('accounts','account_id','account_id')}),
    'cards': entity('Masked cards linked to their accounts', 'card_id', {
        'card_id': id_field('کارت','cards'), 'account_id': id_field('حساب','accounts'),
        'alias': ALIAS, 'masked_reference': MASK, 'status': STATUS},
        {'account': Relation('accounts','account_id','account_id')}),
    'transactions': entity('Limited synthetic transactions, within the three-month access window', 'transaction_id', {
        'transaction_id': id_field('تراکنش','transactions'), 'account_id': id_field('حساب','accounts'),
        'date': DATE, 'direction': enum('نوع','Credit or debit relative to account','CREDIT','DEBIT'),
        **amounts('amount','مبلغ','Unsigned transaction magnitude; direction is separate'),
        'category': enum('دسته','Illustrative synthetic transaction category','SALARY','TRANSFER','PURCHASE','DEPOSIT','BILL','INSTALLMENT','UNKNOWN')},
        {'account': Relation('accounts','account_id','account_id')}, (('date','DESC'),)),
    'loans': entity('Loans and authoritative remaining principal/debt from the mock seed', 'loan_id', {
        'loan_id': id_field('تسهیلات','loans'), 'alias': ALIAS,
        **amounts('remaining_debt','مانده بدهی','Remaining unpaid mock debt')}),
    'installments': entity('Loan installment schedule and payment status', 'installment_id', {
        'installment_id': id_field('قسط','installments'), 'loan_id': id_field('تسهیلات','loans'),
        **amounts('amount','مبلغ','Scheduled installment amount'),
        'due_date': FieldSpec('date','سررسید شمسی','Gregorian due date; independent of transaction window'),
        'status': enum('وضعیت','Actual installment state; filter OUTSTANDING includes UNPAID and OVERDUE; NOT_OVERDUE selects UNPAID only','PAID','OVERDUE','UNPAID')},
        {'loan': Relation('loans','loan_id','loan_id')}, (('due_date','ASC'),)),
    'recipients': entity('Synthetic saved recipient aliases, no actual identity or credentials', 'recipient_id', {
        'recipient_id': id_field('گیرنده','recipients'), 'alias': ALIAS}),
    'destinations': entity('Synthetic saved destinations; read-only query', 'destination_id', {
        'destination_id': id_field('مقصد','destinations'), 'recipient_id': id_field('گیرنده','recipients'),
        'alias': ALIAS, 'masked_reference': MASK,
        'kind': enum('نوع','Mock destination kind; not an actual bank identifier','SYNTHETIC_ACCOUNT','SYNTHETIC_CARD','SYNTHETIC_IBAN')},
        {'recipient': Relation('recipients','recipient_id','recipient_id')}),
    'transfer_methods': entity('Synthetic method catalog; separate trusted execution', 'method_id', {
        'method_id': id_field('روش','transfer_methods'), 'alias': ALIAS,
        'execution_enabled': FieldSpec('boolean','اجرای فعال','True only for supported MOCK workflow')}),
    'banking_policies': entity('Mock runtime policy metadata, not real bank rules', 'policy_id', {
        'policy_id': id_field('سیاست','banking_policies'), 'alias': ALIAS,
        'description': text('توضیح','Informational mock policy description')}),
    'payment_records': entity('Synthetic paid installment history; not a trusted receipt', 'payment_id', {
        'payment_id': id_field('پرداخت','payment_records'), 'installment_id': id_field('قسط','installments'),
        **amounts('amount','مبلغ','Amount of the paid installment'),
        'paid_date': FieldSpec('date','تاریخ پرداخت شمسی','Recorded completion date for a fully paid installment'),
        'status': enum('وضعیت','Historical mock payment status','PAID')},
        {'installment': Relation('installments','installment_id','installment_id')}, (('paid_date','DESC'),)),
})


def field_spec(entity_name, field, includes=()):
    spec = CATALOG[entity_name]
    if '.' not in field:
        return spec.fields[field]
    relation, name = field.split('.', 1)
    if relation not in includes or '.' in name:
        raise KeyError('Unknown relation field')
    return CATALOG[spec.relations[relation].target].fields[name]


def installment_status_field(entity_name, field, includes=()):
    if field == 'status':
        return entity_name == 'installments'
    relation, _, name = field.partition('.')
    return (name == 'status' and relation in includes
            and CATALOG[entity_name].relations[relation].target == 'installments')


INSTALLMENT_STATUS_GROUPS = {'OUTSTANDING': ('UNPAID', 'OVERDUE'), 'NOT_OVERDUE': ('UNPAID',)}


def field_label(entity_name, field):
    if entity_name=='installments' and field=='loan.alias':
        return 'نام وام'
    if '.' not in field:
        return CATALOG[entity_name].fields[field].label
    relation, name = field.split('.',1)
    target = CATALOG[entity_name].relations[relation].target
    prefix = {'accounts':'حساب','loans':'تسهیلات','recipients':'گیرنده','installments':'قسط'}[target]
    return prefix + ' — ' + CATALOG[target].fields[name].label


def valid_value(spec, value):
    """Strict primitives, no coercion of bool/float/strings into amounts."""
    if spec.kind in ('money','integer'):
        return type(value) is int and 0 <= value <= 9_223_372_036_854_775_807
    if spec.kind == 'boolean':
        return type(value) is bool
    if spec.kind == 'date':
        try:
            return type(value) is str and date.fromisoformat(value).isoformat() == value
        except ValueError:
            return False
    if spec.kind == 'id':
        return type(value) is str and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}',value) is not None
    if spec.kind == 'enum':
        return type(value) is str and value in spec.values
    return (type(value) is str and len(value)<=160 and safe_text(value)
            and not re.search(r'[\r\n\t|]',value))


def visible_fields(entity_name, fields):
    includes=CATALOG[entity_name].relations
    return {f for f in fields if field_spec(entity_name,f,includes).displayable}


PERIOD_FIELDS = {'transactions': 'date', 'installments': 'due_date', 'payment_records': 'paid_date'}


def describe(entity_name=None):
    if entity_name is None:
        # Compact discovery: only one entity's full metadata per call.
        entities=[{'entity':name,'meaning':spec.meaning} for name,spec in CATALOG.items()]
    else:
        spec=CATALOG[entity_name]
        fields=[]
        for name, f in spec.fields.items():
            fields.append({'name':name,'type':f.kind,'label':f.label,'meaning':f.meaning,
                           'unit':f.unit,'values':list(f.values),'operators':list(f.operators),
                           'sortable':f.sortable,'displayable':f.displayable,'target':f.target})
        entities=[{'entity':entity_name,'meaning':spec.meaning,'key':spec.key,'fields':fields,'period_field':PERIOD_FIELDS.get(entity_name),
                   'relations':[{'name':name,'target':r.target,'local_key':r.local_key,'remote_key':r.remote_key}
                                for name,r in spec.relations.items()]}]
    return {'status':'SUCCESS','source':'semantic-catalog-v1','catalog_version':CATALOG_VERSION,'entities':entities}
