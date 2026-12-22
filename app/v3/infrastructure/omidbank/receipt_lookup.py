"""Only correlated, fresh simulator proof can settle a reserved operation."""
from .identity import for_owner
from .client import Client
from app.v3.application.ports.storage import StorageUnavailable


async def lookup_receipt(settings, context, dispatch, amount):
    tracking = {'operation_ref': dispatch['operation_id'], 'phase_ref': 'FINAL:0',
                'payload_digest': dispatch['request_digest']}
    async with Client(settings, for_owner(settings, context.customer_id)) as client:
        proof = await client.extension('operations/status', tracking)
        if (proof.get('found') is not True or proof.get('bank_operation') != dispatch['operation']
                or not proof.get('proof_id') or proof.get('record_revision', 0) < 1):
            return 'UNKNOWN', None
        if proof['outcome'] == 'REJECTED_FINAL' and proof['effect_committed'] is False:
            # A final rejection contradicting a direct transaction reference
            # needs investigation, not a terminal failure that unlocks dispatch.
            return ('UNKNOWN', None) if dispatch.get('transaction_id') else ('FAILED', None)
        tid = proof['provider_ref']
        if (proof['outcome'] != 'SUCCEEDED' or proof['effect_committed'] is not True
                or not isinstance(tid, str) or not tid.isascii() or not tid.isdecimal()
                or not 0 < int(tid) < 2**63 or dispatch.get('transaction_id') not in (None, tid)):
            return 'UNKNOWN', None
        if dispatch['operation'] == 'pay_installment':
            allocation = proof.get('allocation_evidence') or {}
            if (not dispatch['guard_digest'] or allocation.get('guard_digest') != dispatch['guard_digest']
                    or allocation.get('amount_irr') != amount or allocation.get('currency') != 'IRR'
                    or allocation.get('outstanding_after_irr') != 0):
                return 'UNKNOWN', None
        detail = await client.call('get_transaction_detail', {'transactionId': int(tid)})
        values = {item['key']: item['value'] for item in detail['items']}
        if (values.get('transactionId') != tid or values.get('success') is not True
                or values.get('amount') != amount):
            raise StorageUnavailable('OMIDBANK_RECEIPT_MISMATCH')
        from datetime import date
        return 'SUCCEEDED', {'transaction_id': tid, 'executed_date': date.fromisoformat(values['dateTime'][:10]).isoformat()}
