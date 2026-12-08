"""Apply V3-only migrations explicitly: python -m app.v3.storage.migrate."""
import asyncio
import os
from pathlib import Path
from dotenv import dotenv_values
from ..config.settings import V3Settings
from .postgres import PostgresRepository, SCHEMA_VERSION
from .ports import StorageUnavailable

async def migrate(settings):
    repo=PostgresRepository(settings)
    async with repo.connection() as conn:
        await conn.execute("SELECT pg_advisory_xact_lock(684120302)")
        await conn.execute("CREATE SCHEMA IF NOT EXISTS niusha_v3")
        await conn.execute("CREATE TABLE IF NOT EXISTS niusha_v3.schema_migrations(version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
        rows=await (await conn.execute("SELECT version FROM niusha_v3.schema_migrations ORDER BY version")).fetchall()
        versions=[r['version'] for r in rows]
        if versions not in ([],[SCHEMA_VERSION]):
            raise StorageUnavailable("UNSUPPORTED_SCHEMA_VERSION")
        if not versions:
            sql=Path(__file__).with_name('migrations').joinpath('0001_initial.sql').read_text(encoding='utf-8')
            # The fixed v1 script contains simple DDL, with no embedded semicolons.
            for statement in sql.split(";"):
                if statement.strip():
                    await conn.execute(statement)
            await conn.execute("INSERT INTO niusha_v3.schema_migrations(version) VALUES (%s)",(SCHEMA_VERSION,))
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
        print('V3 schema version 1 ready.')
    except (ValueError,StorageUnavailable,ImportError):
        raise SystemExit('V3 migration failed. Check dependencies, V3 DSN, database permissions and server readiness. No secrets logged.') from None
