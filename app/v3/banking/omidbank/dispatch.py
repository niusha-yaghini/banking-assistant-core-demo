"""Durable at-most-one dispatch foundation, not wired to public endpoints.
Caller must validate the exact confirmation, ownership and quote before use.
A crashed DISPATCHING record is deliberately not eligible for redispatch.
"""
import hashlib
import json
from .financial_contracts import validate_payload
from .financial_client import OutcomeUnknown
from ...security.context import AccessDenied

FINAL_OPERATIONS = frozenset({'transfer_to_own','pay_installment','transfer_to_other_step3','card_transfer'})

class RemoteDispatch:
    def __init__(self, repository):
        self.repository = repository

    async def execute(self, context, operation_id, operation, payload, client):
        context.require_access(context.scope, permissions=frozenset({'omidbank.confirm'}))
        if context.environment != 'MOCK' or self.repository.settings.banking_provider != 'omidbank':
            raise AccessDenied('ACCESS_DENIED')
        from .identity import owner
        if owner(client.identity) != context.customer_id:
            raise AccessDenied('ACCESS_DENIED')
        if operation not in FINAL_OPERATIONS:
            raise ValueError('NOT_FINAL_OPERATION')
        validate_payload(operation, payload)
        if 'amount' in payload and (type(payload['amount']) is not int or payload['amount'] <= 0):
            raise ValueError('INVALID_AMOUNT')
        # Do not persist OTP, PIN or their low-entropy hashes. The caller's
        # immutable operation ID binds the already-confirmed financial intent.
        safe = {k:v for k,v in payload.items() if k not in {'otp','pin','cvv2','transactionToken','tracker','referenceNumber'}}
        digest = hashlib.sha256(json.dumps([operation,safe],sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
        scope = (context.customer_id, context.conversation_id, operation_id)
        async with self.repository.connection() as conn:
            inserted = await (await conn.execute('''INSERT INTO niusha_v3.remote_dispatch
                (customer_id,conversation_id,operation_id,request_digest,operation,status)
                VALUES (%s,%s,%s,%s,%s,'DISPATCHING') ON CONFLICT DO NOTHING RETURNING status''',
                (*scope,digest,operation))).fetchone()
            if not inserted:
                prior = await (await conn.execute('''SELECT request_digest,status,transaction_id FROM niusha_v3.remote_dispatch
                    WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s''',scope)).fetchone()
                if prior['request_digest'] != digest:
                    raise ValueError('DISPATCH_CONFLICT')
                return {'status':prior['status'],'transaction_id':prior['transaction_id'],'reused':True}
        # The reservation transaction has committed before any bank request.
        try:
            result = await client.financial_call(operation,payload)
            transaction_id = result.get('transactionId') if isinstance(result,dict) else None
            if type(transaction_id) is int and transaction_id > 0:
                transaction_id = str(transaction_id)
            elif not isinstance(transaction_id, str) or not transaction_id.strip():
                transaction_id = None
            status = 'ACKNOWLEDGED' if transaction_id else 'UNKNOWN'
        except Exception:
            transaction_id = None
            status = 'UNKNOWN'
        async with self.repository.connection() as conn:
            await conn.execute('''UPDATE niusha_v3.remote_dispatch SET status=%s,transaction_id=%s,updated_at=now()
                WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s AND status='DISPATCHING' ''',
                (status,transaction_id,*scope))
        return {'status':status,'transaction_id':transaction_id,'reused':False}
