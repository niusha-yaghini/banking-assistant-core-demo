"""Explicit local demo schedules and atomic exact-installment allocation guards.

This is NOT a documented upstream banking contract. Dates and identities are
declared in an opt-in synthetic fixture manifest; no date or installment identity
is inferred from a payment timestamp, an aggregate, or an arbitrary loan.
"""
from copy import deepcopy
from datetime import date, timedelta
import base64
import hashlib
import hmac
import json
import re
import time

from .errors import BankError, denied
from .strict_json import loads as strict_loads

VERSION = 'simulator-installment-schedule-1'
GUARD_VERSION = 'simulator-installment-guard-1'
ALLOCATION_VERSION = 'simulator-installment-allocation-1'
SCOPE = 'LOCAL_SIMULATOR_ONLY'
FIXTURE_KEY = 'conversationDemoInstallmentSchedule'
STATE_KEY = 'installment_schedules_v1'
FIXTURE_EXTENSION = 'omidbank-conversation-demo-installment-schedule-v1'
HEADER = 'x-sophia-installment-guard'
MAX_ITEMS = 500
MAX_HEADER = 4096
GUARD_KEYS = frozenset(('schema_version', 'mode', 'loan_number', 'installment_id',
    'schedule_revision', 'target_revision', 'expected_outstanding_irr', 'amount_irr', 'currency'))
ITEM_KEYS = frozenset(('installment_id', 'sequence', 'due_date', 'calendar', 'original_amount_irr'))
ROW_KEYS = frozenset(('payStatus', 'penaltyAmount', 'unpaidAmount', 'payedAmount', 'delayDay', 'payDate'))
# Concrete dates are synthetic test data, deliberately independent of clock,
# loan totals, loan start/end dates, and any row's payDate.
DECLARED_DATES = {
    '001': ('1405-08-15', '1405-09-15', '1405-10-15'),
    '002': ('1405-08-20', '1405-09-20', '1405-10-20', '1405-11-20'),
}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf8')).hexdigest()


def _identifier(value):
    return type(value) is str and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value) is not None


def _loan_number(value):
    # Legacy loanNumber is an opaque string, not a URL/path or ASCII token.
    return (type(value) is str and 1 <= len(value) <= 128 and bool(value.strip())
        and re.search(r'[\x00-\x1f\x7f]', value) is None)


def _hash(value):
    return type(value) is str and re.fullmatch(r'[a-f0-9]{64}', value) is not None


def _money(value):
    return type(value) is int and 0 <= value < 2**63


def _jalali_new_year(year):
    """Pure copy of the project's bounded Borkowski civil-year calculation.

    Reference: backend/app/application/conversation/input_fields.py
    _jalali_new_year. This standalone bank package never imports the backend.
    """
    if not 1300 <= year <= 1500:raise ValueError('JALALI_YEAR_OUT_OF_RANGE')
    breaks = (-61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210,
              1635, 2060, 2097, 2192, 2262, 2324, 2394, 2456, 3178)
    previous = breaks[0];leap_days = -14
    for stop in breaks[1:]:
        jump = stop - previous
        if year < stop:break
        leap_days += (jump // 33) * 8 + (jump % 33) // 4
        previous = stop
    offset = year - previous
    leap_days += (offset // 33) * 8 + ((offset % 33) + 3) // 4
    if jump % 33 == 4 and jump - offset == 4:leap_days += 1
    gregorian_year = year + 621
    gregorian_leaps = gregorian_year // 4 - ((gregorian_year // 100 + 1) * 3) // 4 - 150
    return date(gregorian_year, 3, 20 + leap_days - gregorian_leaps)


def _date(value):
    if type(value) is not str or not re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])-[0-3][0-9]', value):return False
    year, month, day = map(int, value.split('-'))
    if not 1300 <= year <= 1499:return False
    maximum = 31 if month <= 6 else 30 if month <= 11 or (_jalali_new_year(year + 1) - _jalali_new_year(year)).days == 366 else 29
    return 1 <= day <= maximum


def _valid_declaration(value):
    if (type(value) is not dict or set(value) != {'loan_number', 'currency', 'allocation_policy', 'items'}
            or not _loan_number(value['loan_number']) or value['currency'] != 'IRR'
            or value['allocation_policy'] != 'EXACT_TARGET' or type(value['items']) is not list
            or not 1 <= len(value['items']) <= MAX_ITEMS):return False
    seen = set()
    for sequence, item in enumerate(value['items'], 1):
        if (type(item) is not dict or set(item) != ITEM_KEYS or not _identifier(item['installment_id'])
                or item['installment_id'] in seen or type(item['sequence']) is not int or item['sequence'] != sequence
                or item['calendar'] != 'JALALI' or not _date(item['due_date'])
                or not _money(item['original_amount_irr']) or item['original_amount_irr'] <= 0):return False
        seen.add(item['installment_id'])
    return True


def _declaration(identity, number):
    suffix = number[-3:]
    return dict(loan_number=number, currency='IRR', allocation_policy='EXACT_TARGET',
        items=[dict(installment_id='sim-inst-' + digest([FIXTURE_EXTENSION,
            identity['nationalCode'], number, sequence])[:32], sequence=sequence,
            due_date=due_date, calendar='JALALI', original_amount_irr=3000 if suffix == '001' else 4500)
            for sequence, due_date in enumerate(DECLARED_DATES[suffix], 1)])


def _loan_matches(loan, declaration, deposits):
    """Permit payments/settings changes, never reinterpret custom loan data."""
    if (type(loan) is not dict or set(loan) != {'amount', 'depositNumber', 'auto', 'rows'}
            or loan.get('depositNumber') not in deposits or type(loan.get('auto')) is not bool
            or type(loan.get('rows')) is not list
            or len(loan['rows']) != len(declaration['items'])
            or type(loan.get('amount')) is not int
            or loan['amount'] != sum(item['original_amount_irr'] for item in declaration['items'])):
        return False
    for row, item in zip(loan['rows'], declaration['items']):
        if (type(row) is not dict or set(row) != ROW_KEYS
                or type(row.get('payStatus')) is not int or row['payStatus'] not in (0, 1, 2)
                or not _money(row.get('unpaidAmount')) or not _money(row.get('payedAmount'))
                or row['unpaidAmount'] + row['payedAmount'] != item['original_amount_irr']
                or row.get('penaltyAmount') != 0 or type(row.get('penaltyAmount')) is not int
                or type(row.get('delayDay')) is not int or row['delayDay'] < 0
                or row.get('payDate') is not None and type(row['payDate']) is not str):
            return False
        expected = 1 if row['unpaidAmount'] == 0 else 2 if row['payedAmount'] else 0
        if row['payStatus'] != expected:return False
    return True


def _recognized(fixture):
    from .demo_loans import EXTENSION, FIXTURE_KEY as LOAN_FIXTURE_KEY, _identity
    if type(fixture) is not dict or fixture.get('simulationOnly') is not True:
        return None
    marker = fixture.get(LOAN_FIXTURE_KEY)
    if (type(marker) is not dict or marker.get('extension_id') != EXTENSION
            or marker.get('schema_version') != 1 or marker.get('simulationOnly') is not True
            or type(marker.get('entries')) is not list or not 1 <= len(marker['entries']) <= 4):
        return None
    users = fixture.get('users')
    if type(users) is not list:return None
    identities = [_identity(user) for user in users if type(user) is dict]
    if (any(type(entry) is not dict or entry not in identities for entry in marker['entries'])
            or len({entry['nationalCode'] for entry in marker['entries']}) != len(marker['entries'])):
        return None
    return marker['entries']


def declare_fixture(fixture):
    """Add only a sidecar declaration; preserve all loan/customer data."""
    if type(fixture) is not dict or FIXTURE_KEY in fixture:return False
    identities = _recognized(fixture)
    if identities is None:return False
    entries = []
    for identity in identities:
        user = next(user for user in fixture['users'] if user.get('nationalCode') == identity['nationalCode'])
        deposits = {row.get('depositNumber') for row in user.get('deposits', [])}
        for number in (identity['firstLoanNumber'], identity['loanNumber']):
            declaration = _declaration(identity, number)
            if _loan_matches(user.get('loans', {}).get(number), declaration, deposits):
                entries.append(dict(national_code=identity['nationalCode'], **declaration))
    if not entries:return False
    fixture[FIXTURE_KEY] = dict(extension_id=FIXTURE_EXTENSION, schema_version=1,
        simulationOnly=True, provenance='EXPLICIT_SYNTHETIC_SCHEDULE', entries=entries)
    return True


def migrate(state, fixture):
    """Persist declared metadata once, under the existing demo migration marker."""
    from .demo_loans import STATE_KEY as LOAN_STATE_KEY, EXTENSION as LOAN_EXTENSION
    parent = state.get(LOAN_STATE_KEY)
    identities = _recognized(fixture)
    if (type(parent) is not dict or parent.get('extension_id') != LOAN_EXTENSION
            or parent.get('schema_version') != 1 or STATE_KEY in parent or identities is None):return False
    declaration = fixture.get(FIXTURE_KEY)
    if (type(declaration) is not dict or set(declaration) != {'extension_id', 'schema_version',
            'simulationOnly', 'provenance', 'entries'}
            or declaration['extension_id'] != FIXTURE_EXTENSION or declaration['schema_version'] != 1
            or declaration['simulationOnly'] is not True
            or declaration['provenance'] != 'EXPLICIT_SYNTHETIC_SCHEDULE'
            or type(declaration['entries']) is not list or not 1 <= len(declaration['entries']) <= 8):
        return False
    valid = {}
    for entry in declaration['entries']:
        if type(entry) is not dict or set(entry) != {'national_code', 'loan_number', 'currency', 'allocation_policy', 'items'}:
            return False
        identity = next((item for item in identities if item['nationalCode'] == entry['national_code']), None)
        if identity is None or entry['loan_number'] not in (identity['firstLoanNumber'], identity['loanNumber']):return False
        supplied = {key: value for key, value in entry.items() if key != 'national_code'}
        expected = _declaration(identity, entry['loan_number'])
        if not _valid_declaration(supplied) or len(supplied['items']) != len(expected['items']):return False
        # Dates may be explicitly declared across supported years. All other
        # identity/financial facts still belong to the recognized demo fixture.
        if (any({key: value for key, value in actual.items() if key != 'due_date'} !=
                {key: value for key, value in original.items() if key != 'due_date'}
                for actual, original in zip(supplied['items'], expected['items']))
                or (entry['national_code'], entry['loan_number']) in valid):return False
        valid[(entry['national_code'], entry['loan_number'])] = entry
    schedules = {}
    for (national, number), entry in valid.items():
        user = state.get('users', {}).get(national)
        if not user or user.get('userName') != next(i['userName'] for i in identities if i['nationalCode'] == national):continue
        if sum(number in other.get('loans', {}) for other in state.get('users', {}).values()) != 1:continue
        deposits = {row.get('depositNumber') for row in user.get('deposits', [])}
        if not _loan_matches(user.get('loans', {}).get(number), entry, deposits):continue
        schedules.setdefault(national, {})[number] = deepcopy({key: value for key, value in entry.items() if key != 'national_code'})
    if not schedules:return False
    parent[STATE_KEY] = dict(schema_version=VERSION, provenance='EXPLICIT_SYNTHETIC_SCHEDULE', schedules=schedules)
    return True


def validate_query(query):
    if (type(query) is not dict or set(query) != {'loan_number', 'request_nonce'}
            or not _loan_number(query['loan_number']) or type(query['request_nonce']) is not str
            or re.fullmatch(r'[A-Za-z0-9_-]{32,128}', query['request_nonce']) is None):
        raise BankError('قرارداد استعلام برنامهٔ اقساط شبیه‌ساز معتبر نیست', 400, 400)


def project(state, national, number):
    """Authenticated owner only. Snapshot/revisions contain no invented dates."""
    from .demo_loans import STATE_KEY as LOAN_STATE_KEY
    user = state.get('users', {}).get(national)
    if not user or number not in user.get('loans', {}):raise denied()
    base = dict(schema_version=VERSION, deployment_scope=SCOPE, loan_number=number,
        availability='UNAVAILABLE', reason='SCHEDULE_NOT_DECLARED', schedule_revision=None,
        currency='IRR', allocation_policy='EXACT_TARGET', complete=True, items=[])
    saved = state.get(LOAN_STATE_KEY, {}).get(STATE_KEY, {})
    if saved.get('schema_version') != VERSION:return base
    declaration = saved.get('schedules', {}).get(national, {}).get(number)
    if type(declaration) is not dict:return base
    if not _valid_declaration(declaration) or declaration['loan_number'] != number:
        base['reason'] = 'SCHEDULE_STATE_MISMATCH';return base
    deposits = {row.get('depositNumber') for row in user.get('deposits', [])}
    loan = user['loans'][number]
    if not _loan_matches(loan, declaration, deposits):
        base['reason'] = 'SCHEDULE_STATE_MISMATCH';return base
    items = []
    for declared, row in zip(declaration['items'], loan['rows']):
        unpaid, paid = row['unpaidAmount'], row['payedAmount']
        item = dict(declared, outstanding_amount_irr=unpaid, paid_amount_irr=paid,
            status='PAID' if unpaid == 0 else 'PARTIALLY_PAID' if paid else 'UNPAID')
        item['target_revision'] = digest([VERSION, national, number, declared, row])
        items.append(item)
    base.update(availability='AVAILABLE', reason=None, items=items,
        schedule_revision=digest([VERSION, national, number, declaration, loan['rows']]))
    return base


def maturity_totals(state, national, number, as_of):
    """Count outstanding declared installments due on or before ``as_of``.

    ``as_of`` is the caller's Tehran civil date. A date-only installment is
    mature on its due date; this explicit simulator convention does not imply
    a penalty or a bank-specific late-payment rule. Unknown or invalid
    schedules remain unknown rather than being reported as zero overdue debt.
    """
    schedule = project(state, national, number)
    if schedule['availability'] != 'AVAILABLE':
        return None, None
    matured = []
    for item in schedule['items']:
        if item['outstanding_amount_irr'] <= 0:
            continue
        year, month, day = map(int, item['due_date'].split('-'))
        offset = (month - 1) * 31 if month <= 6 else 186 + (month - 7) * 30
        due_date = _jalali_new_year(year) + timedelta(days=offset + day - 1)
        if due_date <= as_of:
            matured.append(item['outstanding_amount_irr'])
    return len(matured), sum(matured)


def document(state, national, query):
    validate_query(query)
    stamp = int(time.time())
    return dict(project(state, national, query['loan_number']), request_nonce=query['request_nonce'],
        observed_at=stamp, expires_at=stamp + 120)


def valid_guard(guard):
    if type(guard) is dict and guard.get('schema_version') == 'simulator-installment-guard-2':
        from .installment_rows import valid_guard as valid_row_guard
        return valid_row_guard(guard)
    return (type(guard) is dict and set(guard) == GUARD_KEYS
        and guard['schema_version'] == GUARD_VERSION and guard['mode'] == 'EXACT_TARGET'
        and guard['currency'] == 'IRR' and _loan_number(guard['loan_number'])
        and _identifier(guard['installment_id']) and _hash(guard['schedule_revision'])
        and _hash(guard['target_revision']) and _money(guard['expected_outstanding_irr'])
        and 0 < guard['expected_outstanding_irr'] and _money(guard['amount_irr'])
        and 0 < guard['amount_irr'] <= guard['expected_outstanding_irr'])


def parse_header(headers):
    raw = headers.get(HEADER)
    if raw is None:return None
    try:
        if hasattr(headers, 'getlist') and len(headers.getlist(HEADER)) != 1:raise ValueError()
        if type(raw) is not str or not 1 <= len(raw) <= MAX_HEADER or not re.fullmatch(r'[A-Za-z0-9_-]+', raw):
            raise ValueError()
        guard = strict_loads(base64.b64decode(raw + '=' * (-len(raw) % 4), altchars=b'-_', validate=True))
        if not valid_guard(guard):raise ValueError()
    except (ValueError, UnicodeDecodeError, TypeError):
        raise BankError('قرارداد محافظ پرداخت قسط شبیه‌ساز معتبر نیست', 400, 400) from None
    return guard


def validate_guard(state, national, request, guard):
    """Run inside the debit transaction, after authenticated principal binding."""
    if type(guard) is dict and guard.get('schema_version') == 'simulator-installment-guard-2':
        from .installment_rows import validate_guard as validate_row_guard
        return validate_row_guard(state, national, request, guard)
    if not valid_guard(guard):raise BankError('محافظ پرداخت قسط معتبر نیست', 400, 400)
    if (request.get('loanNumber') != guard['loan_number'] or type(request.get('amount')) is not int
            or request['amount'] != guard['amount_irr'] or request.get('isOtherInstallment') is not False):
        raise BankError('درخواست پرداخت با قسط تأییدشده مطابقت ندارد', 409, 409)
    user = state.get('users', {}).get(national)
    if not user or not any(row.get('depositNumber') == request.get('depositNumber')
            and row.get('depositState') == 'OPEN' for row in user.get('deposits', [])):
        raise denied()
    schedule = project(state, national, guard['loan_number'])
    target = next((item for item in schedule['items'] if item['installment_id'] == guard['installment_id']), None)
    if (schedule['availability'] != 'AVAILABLE' or target is None
            or not hmac.compare_digest(schedule['schedule_revision'], guard['schedule_revision'])
            or not hmac.compare_digest(target['target_revision'], guard['target_revision'])
            or target['outstanding_amount_irr'] != guard['expected_outstanding_irr']
            or target['status'] == 'PAID'):
        raise BankError('وضعیت قسط از زمان تأیید تغییر کرده است؛ پیش‌نمایش تازه لازم است', 409, 409)
    return target


def allocation_evidence(state, national, request, guard, before):
    if guard.get('schema_version') == 'simulator-installment-guard-2':
        from .installment_rows import allocation_evidence as row_allocation_evidence
        return row_allocation_evidence(state, national, request, guard, before)
    after = project(state, national, guard['loan_number'])
    target = next(item for item in after['items'] if item['installment_id'] == guard['installment_id'])
    return dict(schema_version=ALLOCATION_VERSION, mode='EXACT_TARGET', loan_number=guard['loan_number'],
        installment_id=target['installment_id'], sequence=target['sequence'], due_date=target['due_date'],
        calendar='JALALI', currency='IRR', amount_irr=guard['amount_irr'],
        outstanding_before_irr=before['outstanding_amount_irr'], outstanding_after_irr=target['outstanding_amount_irr'],
        target_revision_before=guard['target_revision'], target_revision_after=target['target_revision'],
        schedule_revision_before=guard['schedule_revision'], schedule_revision_after=after['schedule_revision'],
        guard_digest=digest(guard))
