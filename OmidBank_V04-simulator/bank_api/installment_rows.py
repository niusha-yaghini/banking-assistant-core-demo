"""Read-only addresses for existing LOCAL_SIMULATOR_ONLY installment rows.

A row position identifies a place in one complete, immutable snapshot. It is
not a bank installment ID. No dates, rows, fixtures or persisted metadata are
created by this module. The existing declared schedule contract is separate.
"""
from copy import deepcopy
import hmac
import re
import time

from .errors import BankError, denied
from .installment_schedule import (
    ROW_KEYS, _hash, _loan_number, _money, digest, project as declared_schedule,
    validate_query,
)

VERSION = 'simulator-installment-rows-1'
GUARD_VERSION = 'simulator-installment-guard-2'
ALLOCATION_VERSION = 'simulator-installment-allocation-2'
MODE = 'EXACT_SNAPSHOT_ROW'
MAX_ITEMS = 500
GUARD_KEYS = frozenset(('schema_version', 'mode', 'loan_number', 'row_position',
    'snapshot_revision', 'target_revision', 'expected_outstanding_irr', 'amount_irr', 'currency'))


def _position(value):
    return type(value) is int and 1 <= value <= MAX_ITEMS


def _timestamp(value):
    return (value is None or type(value) is str and 1 <= len(value) <= 128
        and re.search(r'[\x00-\x1f\x7f]', value) is None)


def _valid_loan(loan, user):
    if (type(loan) is not dict or set(loan) != {'amount', 'depositNumber', 'auto', 'rows'}
            or not _money(loan.get('amount')) or type(loan.get('auto')) is not bool
            or type(loan.get('rows')) is not list or type(user.get('deposits')) is not list
            or loan.get('depositNumber') not in {row.get('depositNumber') for row in user['deposits']
                if type(row) is dict}):return False
    total = 0
    for row in loan['rows']:
        if (type(row) is not dict or set(row) != ROW_KEYS
                or not _money(row.get('unpaidAmount')) or not _money(row.get('payedAmount'))
                or type(row.get('payStatus')) is not int or row['payStatus'] not in (0, 1, 2)
                or type(row.get('penaltyAmount')) is not int or row['penaltyAmount'] != 0
                or type(row.get('delayDay')) is not int or not 0 <= row['delayDay'] < 2**31
                or not _timestamp(row.get('payDate'))):return False
        unpaid, paid = row['unpaidAmount'], row['payedAmount']
        if not 0 < unpaid + paid < 2**63:return False
        expected = 1 if unpaid == 0 else 2 if paid else 0
        if row['payStatus'] != expected:return False
        total += unpaid + paid
        if total >= 2**63:return False
    return total == loan['amount']


def project(state, national, number):
    """Project only the owner's existing complete rows, without any writes."""
    users = state.get('users', {})
    user = users.get(national)
    if not user or number not in user.get('loans', {}):raise denied()
    base = dict(schema_version=VERSION, deployment_scope='LOCAL_SIMULATOR_ONLY',
        representation='STORED_ROW_SNAPSHOT', allocation_policy=MODE, loan_number=number,
        loan_amount_irr=None, currency='IRR', availability='UNAVAILABLE', reason='ROW_STATE_INVALID',
        complete=False, snapshot_revision=None, items=[])
    loan = user['loans'][number]
    if (type(loan) is dict and type(loan.get('rows')) is list and len(loan['rows']) > MAX_ITEMS):
        base['reason'] = 'ROW_COLLECTION_LIMIT';return base
    if (sum(type(other) is dict and number in other.get('loans', {}) for other in users.values()) != 1
            or not _valid_loan(loan, user)):return base
    # A broken declared schedule cannot be made payable by selecting a weaker
    # representation. A genuinely absent declaration is different from corrupt
    # or inconsistent declared metadata.
    try:declared = declared_schedule(state, national, number)
    except (AttributeError, KeyError, TypeError, ValueError):
        base['reason'] = 'DECLARED_SCHEDULE_STATE_MISMATCH';return base
    if declared.get('reason') == 'SCHEDULE_STATE_MISMATCH':
        base['reason'] = 'DECLARED_SCHEDULE_STATE_MISMATCH';return base
    revision = digest([VERSION, 'SNAPSHOT', national, number, loan])
    items = []
    for position, row in enumerate(loan['rows'], 1):
        unpaid, paid = row['unpaidAmount'], row['payedAmount']
        items.append(dict(row_position=position,
            target_revision=digest([VERSION, 'TARGET', national, number, revision, position, row]),
            outstanding_amount_irr=unpaid, paid_amount_irr=paid,
            status='PAID' if unpaid == 0 else 'PARTIALLY_PAID' if paid else 'UNPAID',
            penalty_amount_irr=0, delay_days=row['delayDay'], payment_timestamp=row['payDate'],
            due_date=None, calendar=None))
    base.update(availability='AVAILABLE', reason=None, complete=True,
        snapshot_revision=revision, loan_amount_irr=loan['amount'], items=items)
    return base


def document(state, national, query):
    validate_query(query)
    stamp = int(time.time())
    return dict(project(state, national, query['loan_number']), request_nonce=query['request_nonce'],
        observed_at=stamp, expires_at=stamp + 120)


def valid_guard(guard):
    return (type(guard) is dict and set(guard) == GUARD_KEYS
        and guard['schema_version'] == GUARD_VERSION and guard['mode'] == MODE
        and guard['currency'] == 'IRR' and _loan_number(guard['loan_number'])
        and _position(guard['row_position']) and _hash(guard['snapshot_revision'])
        and _hash(guard['target_revision']) and _money(guard['expected_outstanding_irr'])
        and 0 < guard['expected_outstanding_irr'] and _money(guard['amount_irr'])
        and 0 < guard['amount_irr'] <= guard['expected_outstanding_irr'])


def validate_guard(state, national, request, guard):
    """Called under the same BEGIN IMMEDIATE transaction as the debit."""
    if not valid_guard(guard):raise BankError('محافظ ردیف قسط معتبر نیست', 400, 400)
    if (request.get('loanNumber') != guard['loan_number'] or type(request.get('amount')) is not int
            or request['amount'] != guard['amount_irr'] or request.get('isOtherInstallment') is not False):
        raise BankError('درخواست پرداخت با ردیف قسط تأییدشده مطابقت ندارد', 409, 409)
    user = state.get('users', {}).get(national)
    if not user or not any(row.get('depositNumber') == request.get('depositNumber')
            and row.get('depositState') == 'OPEN' for row in user.get('deposits', [])):
        raise denied()
    snapshot = project(state, national, guard['loan_number'])
    position = guard['row_position']
    target = snapshot['items'][position - 1] if position <= len(snapshot['items']) else None
    if (snapshot['availability'] != 'AVAILABLE' or target is None
            or not hmac.compare_digest(snapshot['snapshot_revision'], guard['snapshot_revision'])
            or not hmac.compare_digest(target['target_revision'], guard['target_revision'])
            or target['outstanding_amount_irr'] != guard['expected_outstanding_irr']
            or target['status'] == 'PAID'):
        raise BankError('وضعیت ردیف قسط از زمان تأیید تغییر کرده است؛ پیش‌نمایش تازه لازم است', 409, 409)
    return deepcopy(target)


def allocation_evidence(state, national, request, guard, before):
    after = project(state, national, guard['loan_number'])
    target = after['items'][guard['row_position'] - 1]
    return dict(schema_version=ALLOCATION_VERSION, mode=MODE, loan_number=guard['loan_number'],
        row_position=target['row_position'], currency='IRR', amount_irr=guard['amount_irr'],
        outstanding_before_irr=before['outstanding_amount_irr'], outstanding_after_irr=target['outstanding_amount_irr'],
        target_revision_before=guard['target_revision'], target_revision_after=target['target_revision'],
        snapshot_revision_before=guard['snapshot_revision'], snapshot_revision_after=after['snapshot_revision'],
        guard_digest=digest(guard))
