"""Persistent synthetic bank snapshot, with M11 transaction-owned mutations.

The row is locked by financial workflows; read-only callers never mutate existing
balances. Historical fixture generations remain readable.
"""
from datetime import datetime, timezone
from app.v3.application.ports.storage import StorageUnavailable, NotFound
from app.v3.application.banking.fixtures import make_snapshot
from app.v3.domain.banking.access import authorize, select_entity
from app.v3.domain.banking.contracts import validate_result


async def current_fixture_version(conn):
    row=await (await conn.execute('SELECT max(version) AS version FROM niusha_v3.schema_migrations')).fetchone()
    version=row['version'] if row else None
    return 5 if version and version>=10 else 4 if version and version>=9 else 3 if version and version>=8 else 2 if version and version>=7 else 1


async def load_bank(conn,context,*,lock=False):
    authorize(context)
    allowed=await (await conn.execute('''SELECT 1 FROM niusha_v3.conversations c
        JOIN niusha_v3.demo_identities d ON d.customer_id=c.customer_id
        WHERE c.customer_id=%s AND c.conversation_id=%s AND c.status='ACTIVE' AND d.expires_at>now()''',
        (context.customer_id,context.conversation_id))).fetchone()
    if not allowed: raise NotFound('NOT_FOUND')
    query='SELECT * FROM niusha_v3.mock_bank_snapshots WHERE customer_id=%s'+(' FOR UPDATE' if lock else '')
    row=await (await conn.execute(query,(context.customer_id,))).fetchone()
    if row is None:
        from psycopg.types.json import Jsonb
        as_of=datetime.now(timezone.utc).date(); version=await current_fixture_version(conn)
        await conn.execute('''INSERT INTO niusha_v3.mock_bank_snapshots(customer_id,fixture_version,as_of,data)
            VALUES (%s,%s,%s,%s) ON CONFLICT(customer_id) DO NOTHING''',(context.customer_id,version,as_of,Jsonb(make_snapshot(context,as_of,version=version))))
        row=await (await conn.execute(query,(context.customer_id,))).fetchone()
    authorize(context)
    try:
        if not row or row['fixture_version'] not in (1,2,3,4,5): raise ValueError('Invalid fixture')
        seed=make_snapshot(context,row['as_of'],version=row['fixture_version'])
        if row.get('bank_revision',0)==0:
            if row['data']!=seed or row.get('workflow_data',{}): raise ValueError('Invalid seed')
        else:
            from app.v3.domain.queries.fixture_view import semantic_view
            data=row['data']; metadata=row['workflow_data']
            semantic_view(data,context.customer_id,metadata=metadata)
            # Identity, labels, links, original installment amounts, due dates,
            # and customer/cards are immutable within one generation.
            for entity,mutable in {'accounts':{'balance_rial','balance_toman'},'loans':{'remaining_debt_rial','remaining_debt_toman'},'installments':{'status'},'cards':set(),'customer':set()}.items():
                def project(items): return [{k:v for k,v in x.items() if k not in mutable} for x in items]
                if project(data[entity]['items'])!=project(seed[entity]['items']): raise ValueError('Identity drift')
            if any(r['date']>data['transactions']['as_of'] for r in data['transactions']['items']): raise ValueError('Invalid transaction date')
            if not set(metadata.get('payment_dates',{})) <= {r['installment_id'] for r in data['installments']['items'] if r['status']=='PAID'}: raise ValueError('Invalid payment history')
        return row
    except (ValueError,KeyError,TypeError,AttributeError):
        raise StorageUnavailable('MOCK_BANK_SNAPSHOT_INVALID') from None


class PostgresBankingReader:
    def __init__(self,repository):
        self.repository=repository

    async def snapshot_with_metadata(self,context):
        if getattr(self.repository.settings, 'banking_provider', 'local_mock') != 'local_mock':
            raise StorageUnavailable('BANKING_PROVIDER_MISMATCH')
        async with self.repository.connection() as conn:
            row=await load_bank(conn,context)
            return row['data'],{**row.get('workflow_data',{}),
                'financial_enabled':bool(getattr(self.repository.settings,'financial_workflows_enabled',False)),
                'generation':row.get('generation',1),'bank_revision':row.get('bank_revision',0)}

    async def card_details(self, context, alias):
        from app.v3.application.banking.mock_card_details import card_details
        return await card_details(self, context, alias)

    async def snapshot(self,context):
        return (await self.snapshot_with_metadata(context))[0]

    async def read(self,context,entity,*,account_id=None,loan_id=None):
        return select_entity(context,await self.snapshot(context),entity,account_id=account_id,loan_id=loan_id)


class PostgresTransactionalBank:
    """Local-only bank writes in the caller's existing transaction."""
    async def load(self, conn, context, *, lock=False):
        return await load_bank(conn, context, lock=lock)

    async def commit_effect(self, conn, context, bank, data, metadata, revision):
        from psycopg.types.json import Jsonb
        from app.v3.application.ports.storage import VersionConflict
        result = await conn.execute('''UPDATE niusha_v3.mock_bank_snapshots SET data=%s,workflow_data=%s,bank_revision=%s
            WHERE customer_id=%s AND generation=%s AND bank_revision=%s''',
            (Jsonb(data),Jsonb(metadata),revision,context.customer_id,bank['generation'],bank['bank_revision']))
        if result.rowcount != 1:
            raise VersionConflict('BANK_REVISION_CONFLICT')

    async def reset(self, conn, context, today):
        from psycopg.types.json import Jsonb
        version = await current_fixture_version(conn)
        data = make_snapshot(context,today,version=version)
        await conn.execute('''UPDATE niusha_v3.mock_bank_snapshots SET data=%s,as_of=%s,fixture_version=%s,workflow_data='{}',generation=generation+1,bank_revision=0
            WHERE customer_id=%s''',(Jsonb(data),today,version,context.customer_id))
