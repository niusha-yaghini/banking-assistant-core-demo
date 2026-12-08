"""Persistent MOCK bank read adapter; immutable version-one seed per demo owner.

The first authorized read initializes a deterministic synthetic snapshot. Later
reads use its stored snapshot/date. Only this adapter writes the initial seed;
there are no customer/model-facing financial mutation capabilities.
"""
from datetime import datetime, timezone
from ..storage.ports import StorageUnavailable, NotFound
from .fixtures import authorize, make_snapshot, select_entity


class PostgresBankingReader:
    def __init__(self,repository):
        self.repository=repository

    async def snapshot(self,context):
        authorize(context)
        async with self.repository.connection() as conn:
            # Recheck both the real demo identity and the active conversation at
            # the bank boundary, not just at initial HTTP/model admission.
            allowed=await (await conn.execute('''SELECT 1 FROM niusha_v3.conversations c
                JOIN niusha_v3.demo_identities d ON d.customer_id=c.customer_id
                WHERE c.customer_id=%s AND c.conversation_id=%s AND c.status='ACTIVE' AND d.expires_at>now()''',
                (context.customer_id,context.conversation_id))).fetchone()
            if not allowed:
                raise NotFound('NOT_FOUND')
            row=await (await conn.execute('''SELECT fixture_version,as_of,data FROM niusha_v3.mock_bank_snapshots
                WHERE customer_id=%s''',(context.customer_id,))).fetchone()
            if row is None:
                from psycopg.types.json import Jsonb
                as_of=datetime.now(timezone.utc).date()
                data=make_snapshot(context,as_of)
                # Safe for parallel first reads and separate conversations of
                # the same owner. No duplicate state and no overwrite/reset.
                await conn.execute('''INSERT INTO niusha_v3.mock_bank_snapshots(customer_id,fixture_version,as_of,data)
                    VALUES (%s,1,%s,%s) ON CONFLICT(customer_id) DO NOTHING''',(context.customer_id,as_of,Jsonb(data)))
                row=await (await conn.execute('''SELECT fixture_version,as_of,data FROM niusha_v3.mock_bank_snapshots
                    WHERE customer_id=%s''',(context.customer_id,))).fetchone()
            authorize(context)
            # M04 seed is immutable by design. Reject corrupt/foreign or
            # incompatible payloads rather than regenerating over stored data.
            if not row or row['fixture_version']!=1 or row['data']!=make_snapshot(context,row['as_of']):
                raise StorageUnavailable('MOCK_BANK_SNAPSHOT_INVALID')
            return row['data']

    async def read(self,context,entity,*,account_id=None,loan_id=None):
        return select_entity(context,await self.snapshot(context),entity,account_id=account_id,loan_id=loan_id)
