"""Additive second-loan fixture for the explicitly marked local conversation demo.

This is synthetic example data, not a new banking product or credit operation.
No account, balance, payment or existing loan is changed. Forward mode never
constructs StateStore and never uses this migration.
"""
from copy import deepcopy

EXTENSION = 'omidbank-conversation-demo-loans-v1'
FIXTURE_KEY = 'conversationDemoLoanExtension'
STATE_KEY = '_conversation_demo_loans_v1'
LONG_LOANS_KEY = 'demo_24_month_loans_v1'


def _identity(user):
    for index in range(1, 5):
        if (user.get('userName') == f'demo{index}'
                and user.get('nationalCode') == str(index).zfill(10)):
            deposit = str(900000000000 + index * 1000 + 1)
            owned = {row.get('depositNumber') for row in user.get('deposits', [])}
            deposit = next((number for number in (deposit, deposit.zfill(13)) if number in owned), None)
            if deposit:
                return dict(nationalCode=str(index).zfill(10), userName=f'demo{index}',
                    loanNumber=f'L{index}002', firstLoanNumber=f'L{index}001', depositNumber=deposit)
    return None


def synthetic_second_loan(deposit):
    return dict(amount=18000, depositNumber=deposit, auto=False,
        rows=[dict(payStatus=0, penaltyAmount=0, unpaidAmount=4500, payedAmount=0,
                   delayDay=0, payDate=None) for _ in range(4)])


def _extend_fixture(fixture):
    """Mark only generated demo identities; preserve every existing record/key."""
    if not isinstance(fixture, dict) or fixture.get('simulationOnly') is not True:
        return False
    prior = fixture.get(FIXTURE_KEY)
    if prior is not None:
        # An existing manifest (including a future version) remains authoritative.
        return False
    entries = []
    for user in fixture.get('users', []):
        identity = _identity(user)
        loans = user.get('loans')
        if not identity or not isinstance(loans, dict) or identity['firstLoanNumber'] not in loans:
            continue
        # A custom second loan is already sufficient; it is never replaced or
        # silently expanded with a third record.
        if identity['loanNumber'] not in loans and len(loans) < 2:
            loans[identity['loanNumber']] = synthetic_second_loan(identity['depositNumber'])
        entries.append(identity)
    if not entries:
        return False
    fixture[FIXTURE_KEY] = dict(extension_id=EXTENSION, schema_version=1, simulationOnly=True, entries=entries)
    return True


def _migrate(state, fixture):
    """Called inside the existing StateStore transaction; apply at most once."""
    if STATE_KEY in state or not isinstance(fixture, dict) or fixture.get('simulationOnly') is not True:
        return False
    extension = fixture.get(FIXTURE_KEY)
    if (not isinstance(extension, dict) or extension.get('extension_id') != EXTENSION
            or extension.get('schema_version') != 1 or extension.get('simulationOnly') is not True
            or not isinstance(extension.get('entries'), list) or not 1 <= len(extension['entries']) <= 4):
        return False
    # Check the complete descriptor before making any change. A marker cannot
    # refer to a different customer, a new account or arbitrary fixture data.
    supplied = extension['entries']
    fixture_users = fixture.get('users')
    if not isinstance(fixture_users, list):return False
    identities = [_identity(user) for user in fixture_users if isinstance(user, dict)]
    if (any(not isinstance(entry, dict) or entry not in identities for entry in supplied)
            or len({entry['nationalCode'] for entry in supplied}) != len(supplied)):
        return False
    outcomes = {}
    for entry in supplied:
        national = entry['nationalCode']; user = state.get('users', {}).get(national)
        if not user or user.get('userName') != entry['userName']:
            outcomes[national] = 'CUSTOMER_NOT_PRESENT';continue
        loans = user.get('loans')
        if not isinstance(loans, dict) or entry['firstLoanNumber'] not in loans:
            outcomes[national] = 'EXISTING_CUSTOM_LOANS_PRESERVED';continue
        if entry['loanNumber'] in loans:
            outcomes[national] = 'EXISTING_LOAN_PRESERVED';continue
        if len(loans) >= 2:
            outcomes[national] = 'EXISTING_MULTIPLE_LOANS_PRESERVED';continue
        if entry['depositNumber'] not in {row.get('depositNumber') for row in user.get('deposits', [])}:
            outcomes[national] = 'OWNED_ACCOUNT_NOT_PRESENT';continue
        if any(entry['loanNumber'] in other.get('loans', {})
               for other_national, other in state.get('users', {}).items() if other_national != national):
            outcomes[national] = 'IDENTIFIER_COLLISION_PRESERVED';continue
        loans[entry['loanNumber']] = deepcopy(synthetic_second_loan(entry['depositNumber']))
        outcomes[national] = 'ADDED_SYNTHETIC_LOAN'
    state[STATE_KEY] = dict(extension_id=EXTENSION, schema_version=1, outcomes=outcomes)
    return True


def extend_fixture(fixture):
    changed = _extend_fixture(fixture)
    from .installment_schedule import declare_fixture
    return declare_fixture(fixture) or changed


def migrate(state, fixture):
    changed = _migrate(state, fixture)
    from .installment_schedule import migrate as migrate_schedules
    schedules_changed = migrate_schedules(state, fixture)
    return _add_long_loans(state, fixture) or schedules_changed or changed


def _add_long_loans(state, fixture):
    """Install three independent 24-month loans in the current synthetic seed."""
    if (not isinstance(fixture, dict) or fixture.get('simulationOnly') is not True
            or fixture.get('fixtureVersion') != 4):
        return False
    from . import installment_schedule as schedule

    parent = state.setdefault(STATE_KEY, {})
    if LONG_LOANS_KEY in parent:
        return False
    saved = parent.setdefault(schedule.STATE_KEY, dict(
        schema_version=schedule.VERSION, provenance='EXPLICIT_SYNTHETIC_SCHEDULE', schedules={}))
    if saved.get('schema_version') != schedule.VERSION:
        return False
    owners = state['users']
    existing_ids = {number for user in owners.values() for number in user.get('loans', {})}
    aliases = fixture.get('sepahDemoAliases', {})
    for index in range(1, 5):
        national = str(index).zfill(10)
        user = owners.get(national)
        primary = aliases.get(national, [])
        if not user or user.get('userName') != f'demo{index}' or not primary:
            continue
        accounts = {row['depositNumber'] for row in user['deposits']}
        deposit = next((number for number in primary[0]['account'] if number in accounts), None)
        if deposit is None:
            continue
        owner_schedules = saved['schedules'].setdefault(national, {})
        for suffix, monthly, first_month, first_paid, title in (
                ('003', 6_000_000, 9, 0, 'تسهیلات ۲۴ماهه خرید کالا'),
                ('004', 9_000_000, 8, 4_500_000, 'تسهیلات ۲۴ماهه قرض‌الحسنه'),
                ('005', 12_000_000, 7, 12_000_000, 'تسهیلات ۲۴ماهه مرابحه')):
            number = f'L{index}{suffix}'
            if number in existing_ids or number in owner_schedules:
                continue
            items, rows = [], []
            for sequence in range(1, 25):
                year, month = divmod(1405 * 12 + first_month + sequence - 2, 12)
                items.append(dict(installment_id=f'sim-inst-{number}-{sequence}', sequence=sequence,
                    due_date=f'{year:04d}-{month + 1:02d}-15', calendar='JALALI', original_amount_irr=monthly))
                paid = first_paid if sequence == 1 else 0
                rows.append(dict(payStatus=1 if paid == monthly else 2 if paid else 0,
                    penaltyAmount=0, unpaidAmount=monthly-paid, payedAmount=paid, delayDay=0,
                    payDate='2026-10-01T09:00:00+03:30' if paid else None))
            user['loans'][number] = dict(amount=monthly * 24, depositNumber=deposit, auto=False, rows=rows)
            owner_schedules[number] = dict(loan_number=number, currency='IRR',
                                           allocation_policy='EXACT_TARGET', items=items)
            user.setdefault('_fixture', {}).setdefault('loans', {}).setdefault(number, {
                'displayNumber': f'1405{int(national):02d}{int(number[1:]):08d}',
                'contractType': 'قرض‌الحسنه' if suffix == '004' else 'مرابحه',
                'productName': title,
            })
            existing_ids.add(number)
    parent[LONG_LOANS_KEY] = True
    return True
