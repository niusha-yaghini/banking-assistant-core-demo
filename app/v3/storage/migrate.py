"""Apply V3-only migrations explicitly: python -m app.v3.storage.migrate."""
import asyncio
import os
from pathlib import Path
from dotenv import dotenv_values
from app.v3.infrastructure.settings import V3Settings
from app.v3.composition.postgres import PostgresRepository, SCHEMA_VERSION
from app.v3.application.ports.storage import StorageUnavailable

from app.v3.persistence.migrate import apply_migrations


async def migrate(settings):
    await apply_migrations(PostgresRepository(settings))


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
