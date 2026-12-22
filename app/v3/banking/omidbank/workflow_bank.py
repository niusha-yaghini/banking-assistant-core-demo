"""Scoped workflow projections and short-lived simulator references.

Only opaque references enter durable drafts. A restart loses the raw destination
and any bank session grant. Neither can be reconstructed from chat history.
"""
import asyncio
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from secrets import token_hex

from .financial_client import FinancialClient
from .identity import for_owner
from .confirmed_transfer import transfer_quote, request_otp
from app.v3.application.ports.storage import StorageUnavailable, VersionConflict
from app.v3.domain.financial.domain import Rejected, digest
from app.v3.domain.financial.recipient_resolution import KINDS


def scope(context):
    return context.customer_id, context.conversation_id, context.session_id


class WorkflowBank:
    def __init__(self, reader):
        self.reader = reader
        self.settings = reader.settings
        self._values = {}

    def final_payload(self, plan, quote, bank, body, step):
        from .confirmed_transfer import final_payload
        return final_payload(plan, quote, bank, body, step)

    async def lookup_receipt(self, context, journal, amount):
        from .receipt_lookup import lookup_receipt
        return await lookup_receipt(self.settings, context, journal, amount)

    def _remember(self, key, value, seconds):
        if len(self._values) >= 500:
            raise StorageUnavailable('BANK_SESSION_CAPACITY')
        self._values[key] = value
        def expire():
            if self._values.get(key) is value:
                self._values.pop(key, None)
        asyncio.get_running_loop().call_later(seconds, expire)

    def destination(self, context, method, raw):
        if not isinstance(raw, str) or method not in KINDS:
            raise ValueError('INVALID_DESTINATION')
        value = raw.translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')).upper()
        value = value.replace(' ', '').replace('-', '')
        kind = KINDS[method]
        if not re.fullmatch({'ACCOUNT': r'[0-9]{8,20}', 'CARD': r'[0-9]{16}', 'IBAN': r'IR[0-9]{24}'}[kind], value):
            raise ValueError('INVALID_DESTINATION')
        ref = f'MOCK-{kind}-{token_hex(16)}-{value[-2:]}'
        self._remember((*scope(context), ref), value, 600)
        return ref

    async def load(self, conn, context, *, lock=False):
        private = {}
        data, meta = await self.reader.snapshot_with_metadata(context, private=private)
        return {'generation': 1, 'bank_revision': 0, 'remote': True, 'data': data,
                'workflow_data': meta, 'private': private}

    @asynccontextmanager
    async def session(self, context, headers=None):
        client = FinancialClient(self.settings, for_owner(self.settings, context.customer_id))
        if headers is None:
            async with client:
                yield client
        else:
            # Reuse the exact bank login that issued the references. Never
            # replace an expired OTP session with a newly authenticated one.
            client.headers = headers.copy()
            try:
                yield client
            finally:
                await client.http.aclose()

    async def enrich(self, context, plan, q, bank, client, *, reserved=False):
        q = {**q, 'policy_version': 'omidbank-simulator-v1', 'otp_required': False}
        if plan.kind == 'PAY_INSTALLMENT':
            guard = bank['private']['guards'].get(plan.installment_id)
            if not guard or guard['amount_irr'] != q['amount_rial']:
                raise Rejected('INSTALLMENT_CHANGED')
            return {**q, 'allocation': digest(guard),
                    'installment_position': bank['workflow_data']['positions'][plan.installment_id]}, None
        if plan.destination_reference:
            value = self._values.get((*scope(context), plan.destination_reference))
            if not value:
                raise Rejected('DESTINATION_EXPIRED')
            bank['destination'] = value
        return await transfer_quote(client, plan, q, bank, reserved=reserved)

    def grant(self, context, row):
        key = (*scope(context), row['operation_id'], row['revision'], row['digest'])
        grant = self._values.get(key)
        if grant and grant['expires_at'] > datetime.now(timezone.utc):
            return grant
        return None

    async def issue(self, context, row, plan, bank, client, inquiry):
        if self.grant(context, row):
            raise VersionConflict('OTP_ALREADY_ISSUED')
        expiry = min(row['expires_at'], datetime.now(timezone.utc) + timedelta(seconds=115))
        step = await request_otp(client, plan, row['quote'], bank, inquiry)
        key = (*scope(context), row['operation_id'], row['revision'], row['digest'])
        self._remember(key, {'headers': client.headers.copy(), 'step': step, 'expires_at': expiry}, 115)
        return expiry
