"""Apply V3-only migrations explicitly: python -m app.v3.storage.migrate."""
import asyncio
import os
from pathlib import Path
from dotenv import dotenv_values
from ..config.settings import V3Settings
from .postgres import PostgresRepository, SCHEMA_VERSION
from app.v3.application.ports.storage import StorageUnavailable

async def migrate(settings):
    repo=PostgresRepository(settings)
    async with repo.connection() as conn:
        await conn.execute("SELECT pg_advisory_xact_lock(684120302)")
        await conn.execute("CREATE SCHEMA IF NOT EXISTS niusha_v3")
        await conn.execute("CREATE TABLE IF NOT EXISTS niusha_v3.schema_migrations(version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
        rows=await (await conn.execute("SELECT version FROM niusha_v3.schema_migrations ORDER BY version")).fetchall()
        versions=[r['version'] for r in rows]
        if versions!=list(range(1,len(versions)+1)) or len(versions)>SCHEMA_VERSION:
            raise StorageUnavailable("UNSUPPORTED_SCHEMA_VERSION")
        scripts={1:'0001_initial.sql',2:'0002_mock_bank_snapshots.sql',3:'0003_mock_financial_workflows.sql',4:'0004_batch_outcomes.sql',5:'0005_mock_otp.sql',6:'0006_workflow_sequence.sql',7:'0007_expanded_mock_seed.sql',8:'0008_twelve_installments.sql',9:'0009_varied_installments.sql',10:'0010_rich_transactions.sql',11:'0011_bank_demo_sessions.sql',12:'0012_remote_dispatch.sql',13:'0013_omidbank_workflows.sql'}
        for version in range(len(versions)+1,SCHEMA_VERSION+1):
            sql=Path(__file__).with_name('migrations').joinpath(scripts[version]).read_text(encoding='utf-8')
            # Trusted bundled DDL scripts contain no embedded semicolons.
            for statement in sql.split(";"):
                if statement.strip():
                    await conn.execute(statement)
            await conn.execute("INSERT INTO niusha_v3.schema_migrations(version) VALUES (%s)",(version,))
    await repo.health()

if __name__ == '__main__':
    try:
        root=Path(__file__).resolve().parents[3]
        settings=V3Settings.from_environment({**dotenv_values(root/'.env',interpolate=False),**os.environ})
        if not settings.enabled or not settings.storage_enabled:
            raise ValueError('Storage disabled')
        if os.name == "nt":
            asyncio.run(migrate(settings), loop_factory=asyncio.SelectorEventLoop)
        else:
            asyncio.run(migrate(settings))
        print(f'V3 schema version {SCHEMA_VERSION} ready.')
    except (ValueError,StorageUnavailable,ImportError):
        raise SystemExit('V3 migration failed. Check dependencies, V3 DSN, database permissions and server readiness. No secrets logged.') from None
