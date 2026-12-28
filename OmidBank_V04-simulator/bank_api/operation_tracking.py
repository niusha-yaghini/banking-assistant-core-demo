"""Versioned LOCAL SIMULATOR extension, not a documented upstream bank API.

Records live in the simulator's existing atomic state transaction.  A repeated
tracked phase is rejected before dispatch, even after response loss/restart.
Records are retained for the lifetime of that simulator database; no automatic
retention deletion or retry of an unknown effect is implemented.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
from copy import deepcopy

from .errors import BankError

VERSION = 'simulator-operation-status-1'
SCOPE = 'LOCAL_SIMULATOR_ONLY'
HEADERS = ('x-sophia-operation-ref', 'x-sophia-phase-ref', 'x-sophia-payload-digest')
TRACKING_KEYS = ('operation_ref', 'phase_ref', 'payload_digest')
QUERY_KEYS = frozenset((*TRACKING_KEYS, 'request_nonce'))
MONEY_FINAL = frozenset(('transfer_to_own', 'transfer_to_other_step3', 'card_transfer',
                         'smart_card_transfer', 'pay_installment'))
INTERBANK_APPROVALS = frozenset(('approve_paya', 'approve_satna', 'approve_pol'))
ACCEPTED_ONLY = frozenset(('register_investment_redemption', 'issue_gift_card', 'transfer_sayad_cheque'))
EMPTY_COMMANDS = frozenset(('update_gift_card_order_preview', 'change_mobile_transfer_deposit_number', 'delete_car_plate',
                            'remove_selected_cheque_recipient', 'set_cheque_reminder',
                            'accept_or_reject_sayad_cheque', 'issue_sayad_cheque'))
OTHER_COMMANDS = frozenset(('set_loan_auto_payment', 'add_installment_payment_other',
                            'update_installments_other', 'delete_installments_other',
                            'change_mobile_transfer_active_state', 'verify_card_status_otp',
                            'add_car_plate', 'update_car_plate', 'give_back_sayad_cheque',
                            'verify_facility_score_otp', 'verify_gift_card_payment_otp'))
FINAL_KNOWN = MONEY_FINAL | INTERBANK_APPROVALS | ACCEPTED_ONLY | EMPTY_COMMANDS | OTHER_COMMANDS


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def valid_tracking(value):
    if not isinstance(value, dict) or set(value) != set(TRACKING_KEYS):
        return False
    return (isinstance(value['operation_ref'], str)
            and re.fullmatch(r'[A-Za-z0-9_-]{8,128}', value['operation_ref']) is not None
            and isinstance(value['phase_ref'], str)
            and re.fullmatch(r'[A-Z_]{1,32}:[0-9]{1,8}', value['phase_ref']) is not None
            and isinstance(value['payload_digest'], str)
            and re.fullmatch(r'[a-f0-9]{64}', value['payload_digest']) is not None)


def parse_headers(headers):
    values = [headers.get(name) for name in HEADERS]
    if all(value is None for value in values):
        return None
    value = dict(zip(TRACKING_KEYS, values))
    if not valid_tracking(value):
        raise BankError('شناسهٔ پیگیری شبیه‌ساز معتبر نیست', 400, 400)
    return value


def validate_query(value):
    if (not isinstance(value, dict) or set(value) != QUERY_KEYS
            or not valid_tracking({key: value[key] for key in TRACKING_KEYS})
            or not isinstance(value['request_nonce'], str)
            or re.fullmatch(r'[A-Za-z0-9_-]{32,128}', value['request_nonce']) is None):
        raise BankError('قرارداد استعلام شبیه‌ساز معتبر نیست', 400, 400)


def record_key(national, tracking):
    return hashlib.sha256(canonical([national, tracking['operation_ref'], tracking['phase_ref']]).encode()).hexdigest()


def request_binding(secret, operation, payload, installment_guard=None):
    # A plain digest of a six-digit OTP is not durable evidence.  This keyed
    # binding never stores supplied credentials, and is not sent to the client.
    bound = [operation, payload] if installment_guard is None else [operation, payload, installment_guard]
    return hmac.new(secret.encode(), ('sophia-provider-request-v1\n' + canonical(bound)).encode(), hashlib.sha256).hexdigest()


def ensure_new(state, national, tracking, operation, payload, secret, installment_guard=None):
    key = record_key(national, tracking)
    old = state.setdefault('_sophia_operations_v1', {}).get(key)
    if old:
        same = (old['bank_operation'] == operation
                and old['payload_digest'] == tracking['payload_digest']
                and hmac.compare_digest(old['request_binding'], request_binding(secret, operation, payload, installment_guard)))
        message = 'این مرحله قبلاً ثبت شده است؛ فقط نتیجه را استعلام کنید' if same else 'شناسهٔ مرحله با درخواست دیگری استفاده شده است'
        raise BankError(message, 409, 409)
    return key


def replay_guarded_installment(state, national, tracking, operation, payload, secret, guard):
    """The exact guarded phase may recover its original result, never dispatch."""
    old = state.get('_sophia_operations_v1', {}).get(record_key(national, tracking))
    if old is None:return None
    same = (operation == old['bank_operation'] == 'pay_installment'
            and old['payload_digest'] == tracking['payload_digest']
            and hmac.compare_digest(old['request_binding'], request_binding(secret, operation, payload, guard)))
    if not same:raise BankError('شناسهٔ مرحله با درخواست یا محافظ دیگری استفاده شده است', 409, 409)
    if old['outcome'] == 'SUCCEEDED' and type(old.get('allocation_evidence')) is dict and _positive_id(old.get('provider_ref')):
        return {'transactionId': int(old['provider_ref'])}
    rejection = old.get('rejection')
    if old['outcome'] == 'REJECTED_FINAL' and type(rejection) is dict:
        raise BankError(rejection['message'], rejection['http_status'], rejection['status_code'])
    raise BankError('نتیجهٔ این مرحله باید استعلام شود؛ ارسال دوباره مجاز نیست', 409, 409)


def _positive_id(value):
    return ((type(value) is int and value > 0)
            or (type(value) is str and value.isascii() and value.isdigit() and int(value) > 0))


def outcome_for(operation, payload, data, tracking):
    if not tracking['phase_ref'].startswith('FINAL:'):
        return 'UNKNOWN', ['PREPARATION_ONLY_CONTEXT_REQUIRED']
    if operation in INTERBANK_APPROVALS or operation in ACCEPTED_ONLY:
        valid=type(data) is dict
        if operation in ('approve_paya','approve_satna','approve_pol'):
            valid=valid and _positive_id(data.get('transactionId'))
        elif operation=='register_investment_redemption':
            valid=valid and type(data.get('requestId')) is str and bool(data['requestId'])
        elif operation=='issue_gift_card':
            valid=valid and _positive_id(data.get('requestId')) and type(data.get('tracker')) is str and bool(data['tracker'])
        elif operation=='transfer_sayad_cheque':
            valid=valid and type(data.get('result')) is int and data['result']==1
        return ('PENDING', ['ACCEPTANCE_IS_NOT_SETTLEMENT']) if valid else ('UNKNOWN',['FINALITY_PROFILE_UNAVAILABLE'])
    valid = False
    if operation in MONEY_FINAL:
        valid = type(data) is dict and _positive_id(data.get('transactionId'))
        if operation == 'transfer_to_own':
            valid = valid and bool(data.get('refranceNumber'))
        if operation == 'transfer_to_other_step3':
            valid = valid and bool(data.get('transactionCode')) and _positive_id(data.get('transactionTransferId'))
        if operation in ('card_transfer', 'smart_card_transfer'):
            valid = valid and type(data.get('tracker')) is str and bool(data['tracker'])
    elif operation in EMPTY_COMMANDS:
        valid = data == {} and type(data) is dict
    elif operation in ('add_car_plate', 'update_car_plate'):
        valid = data is True
    elif operation == 'delete_installments_other':
        valid = data is None
    elif operation == 'set_loan_auto_payment':
        valid = type(data) is dict and all(data.get(key) == payload.get(key) for key in ('loanNumber', 'depositNumber'))
    elif operation == 'change_mobile_transfer_active_state':
        valid = type(data) is dict and data.get('depositNumber') == payload.get('depositNumber') and bool(data.get('mobileNumber'))
    elif operation == 'verify_card_status_otp':
        valid = type(data) is dict and type(data.get('message')) is str and bool(data['message'])
    elif operation == 'add_installment_payment_other':
        valid = type(data) is dict and _positive_id(data.get('installmentsOtherId')) and data.get('loanNumber') == payload.get('loanNumber')
    elif operation == 'update_installments_other':
        valid = type(data) is dict and data.get('installmentsOtherId') == payload.get('installmentsOtherId') and ('title' not in payload or data.get('title') == payload['title'])
    elif operation == 'give_back_sayad_cheque':
        valid = type(data) is dict and type(data.get('result')) is int and data['result'] == 0
    # Score and gift success require persisted business evidence in save_record, not just envelope shape.
    return ('SUCCEEDED', ['LOCAL_SIMULATOR_COMMITTED']) if valid else ('UNKNOWN', ['FINALITY_PROFILE_UNAVAILABLE'])


def _settled_interbank(state, national, row):
    """Prove both local postings for the exact final tracked bank transaction."""
    operation = row['bank_operation']
    if (operation not in INTERBANK_APPROVALS or row['outcome'] != 'PENDING'
            or row['effect_committed'] is not True or not row['phase_ref'].startswith('FINAL:')):
        return False
    reference = row.get('provider_ref')
    transaction = state.get('transactions', {}).get(reference)
    if not isinstance(transaction, dict) or not _positive_id(reference):
        return False
    if (str(transaction.get('id')) != reference or transaction.get('owner') != national
            or transaction.get('kind') != operation.removeprefix('approve_')):
        return False
    amount, fee = transaction.get('amount'), transaction.get('fee', 0)
    source, destination = transaction.get('source'), transaction.get('destination')
    if (not source or not destination or source == destination or type(amount) is not int
            or amount <= 0 or type(fee) is not int or fee < 0
            or transaction.get('debitAmount') != amount + fee or not transaction.get('tracker')):
        return False
    tracker_digest = row.get('approval_tracker_digest')
    if tracker_digest is not None:
        observed = hashlib.sha256(transaction['tracker'].encode()).hexdigest()
        if not hmac.compare_digest(observed, tracker_digest):
            return False
    else:
        # Pre-upgrade rows only carry the provider reference. Correlate it with the
        # original settled bank approval, as well as the two exact ledger postings.
        approval = state.get('pending', {}).get(transaction['tracker'], {})
        if (approval.get('owner') != national or approval.get('state') != 'applied'
                or approval.get('transfer_id') != transaction.get('transfer_id')
                or str((approval.get('result') or {}).get('transactionId')) != reference):
            return False
    legs = [leg for leg in state.get('ledger', []) if leg.get('id') == transaction['id']]
    if len(legs) != 2 or any(
        leg.get(key) != transaction.get(key)
        for leg in legs for key in ('tracker', 'kind', 'amount', 'fee', 'debitAmount', 'source', 'destination')
    ):
        return False
    return (any(leg.get('owner') == national and leg.get('account') == source and leg.get('credit') is False for leg in legs)
            and any(leg.get('account') == destination and leg.get('credit') is True for leg in legs))


def save_record(state, national, tracking, operation, payload, secret, *, data=None, rejected=False,
                installment_guard=None, allocation_evidence=None, rejection=None):
    outcome, reasons = ('REJECTED_FINAL', ['LOCAL_SIMULATOR_TRANSACTION_REJECTED']) if rejected else outcome_for(operation, payload, data, tracking)
    reference = str(data['transactionId']) if type(data) is dict and _positive_id(data.get('transactionId')) else None
    if not rejected and operation=='issue_gift_card' and tracking['phase_ref'].startswith('PREP:') and type(data) is dict:
        rec=state.get('v21',{}).get('gift_orders',{}).get(str(data.get('requestId')))
        if (rec and rec.get('owner')==national and rec.get('step')==1 and rec.get('tracker')==data.get('tracker') and _positive_id(data.get('requestId'))):
            outcome,reasons='PENDING',['LOCAL_SIMULATOR_GIFT_ISSUANCE_PREPARED']
            reference=str(data['requestId'])
    if not rejected and tracking['phase_ref'].startswith('FINAL:') and type(data) is dict:
        if operation == 'verify_facility_score_otp':
            rec=state.get('v21',{}).get('facility_transfers',{}).get(str(payload.get('refrenceCode')))
            if (rec and rec.get('owner')==national and rec.get('result')==data and data.get('simulationOnly') is True
                    and data.get('refrenceCode')==payload.get('refrenceCode') and type(data.get('transferredScore')) is int
                    and data['transferredScore']>0 and data['transferredScore']==rec.get('amount')):
                outcome,reasons='SUCCEEDED',['LOCAL_SIMULATOR_SCORE_COMMITTED']
                reference=str(data['refrenceCode'])
        elif operation == 'verify_gift_card_payment_otp':
            rec=state.get('v21',{}).get('gift_orders',{}).get(str(int(payload['requestId'])))
            txn=state.get('transactions',{}).get(str(rec.get('transactionId'))) if rec else None
            if (rec and rec.get('owner')==national and rec.get('id')==payload.get('id') and rec.get('tracker')==payload.get('tracker')
                    and rec.get('payment_tracking')==tracking and rec.get('result')==data and rec.get('step')==2 and data.get('currentStatus')==2 and data.get('pan')==rec.get('pan')
                    and txn and txn.get('kind')=='gift_card' and txn.get('owner')==national
                    and txn.get('amount')==rec['card']['totalPayment'] and txn.get('source')==rec['card']['sourceDepositNumber']
                    and txn.get('debitAmount')==txn['amount'] and txn.get('fee',0)==0
                    and len([leg for leg in state.get('ledger',[]) if leg.get('id')==txn['id']])==1
                    and any(leg.get('id')==txn['id'] and leg.get('owner')==national and leg.get('credit') is False
                            and leg.get('account')==txn['source'] and leg.get('kind')=='gift_card'
                            and leg.get('debitAmount')==txn['amount'] for leg in state.get('ledger',[]))):
                outcome,reasons='SUCCEEDED',['LOCAL_SIMULATOR_GIFT_PAYMENT_COMMITTED']
                reference=str(txn['id'])
    state.setdefault('_sophia_operations_v1', {})[record_key(national, tracking)] = {
        **tracking, 'owner': national, 'bank_operation': operation,
        'request_binding': request_binding(secret, operation, payload, installment_guard),
        'outcome': outcome, 'reason_codes': reasons, 'provider_ref': reference,
        'proof_id': 'sim-evidence-' + secrets.token_hex(16), 'record_revision': 1,
        'updated_at': int(time.time()), 'effect_committed': not rejected,
    }
    row = state['_sophia_operations_v1'][record_key(national, tracking)]
    if operation in INTERBANK_APPROVALS and isinstance(payload.get('tracker'), str):
        row['approval_tracker_digest'] = hashlib.sha256(payload['tracker'].encode()).hexdigest()
    if _settled_interbank(state, national, row):
        row.update(outcome='SUCCEEDED', reason_codes=['LOCAL_SIMULATOR_COMMITTED'])
    if installment_guard is not None:
        from .installment_schedule import digest
        row['installment_guard_digest'] = digest(installment_guard)
        if outcome == 'SUCCEEDED' and type(allocation_evidence) is dict:
            row['allocation_evidence'] = deepcopy(allocation_evidence)
        if rejected and rejection is not None:
            row['rejection'] = dict(message=rejection.message, http_status=rejection.http_status,
                status_code=rejection.status_code)


def status_document(state, national, query):
    validate_query(query)
    row = state.get('_sophia_operations_v1', {}).get(record_key(national, query))
    # Do not disclose whether another authenticated customer owns this key.
    if row is not None and row['payload_digest'] != query['payload_digest']:
        raise BankError('اثر اقتصادی با شناسهٔ پیگیری مطابقت ندارد', 409, 409)
    # Older installations recorded approvals as pending even after both ledger postings.
    # Resolve them on the existing read-only lookup, without sending a second payment.
    if row and _settled_interbank(state, national, row):
        row = dict(row, outcome='SUCCEEDED', reason_codes=['LOCAL_SIMULATOR_COMMITTED'],
                   record_revision=row['record_revision'] + 1)
    stamp = int(time.time())
    result = {
        'schema_version': VERSION, 'deployment_scope': SCOPE,
        **{key: query[key] for key in QUERY_KEYS},
        'found': row is not None,
        'bank_operation': row['bank_operation'] if row else None,
        'outcome': row['outcome'] if row else 'UNKNOWN',
        'provider_ref': row['provider_ref'] if row else None,
        'proof_id': row['proof_id'] if row else None,
        'record_revision': row['record_revision'] if row else 0,
        'observed_at': stamp, 'expires_at': stamp + 15,
        'effect_committed': row['effect_committed'] if row else None,
        'reason_codes': list(row['reason_codes']) if row else ['PROVIDER_RECORD_NOT_FOUND'],
    }
    if row and type(row.get('allocation_evidence')) is dict:
        result['allocation_evidence'] = deepcopy(row['allocation_evidence'])
    return result


def capabilities():
    return {
        'schema_version': 'simulator-reconciliation-capabilities-1',
        'deployment_scope': SCOPE, 'status_contract': VERSION,
        'status_lookup_supported': True,
        'duplicate_policy': 'REJECT_TRACKED_PHASE_THEN_LOOKUP',
        'automatic_effect_retry_supported': False,
        'retention': 'UNTIL_SIMULATOR_DATABASE_IS_EXPLICITLY_REMOVED',
        'accepted_only_operations': sorted(ACCEPTED_ONLY),
        'final_outcome_operations': sorted(FINAL_KNOWN - ACCEPTED_ONLY),
        'unknown_never_means_not_executed': True,
    }
