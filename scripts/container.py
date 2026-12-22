"""Docker Desktop launcher for an existing, migrated V3 database."""
import asyncio
import os
from urllib.parse import urlsplit

import uvicorn

from app.v3.application.ports.storage import StorageUnavailable
from app.v3.composition.postgres import PostgresRepository
from app.v3.persistence.migrate import apply_migrations
from scripts.run import launch_settings


def desktop_url(value):
    url = urlsplit(value)
    if url.hostname not in {"localhost", "127.0.0.1", "::1"}:
        return value
    auth, sep, _ = url.netloc.rpartition("@")
    port = f":{url.port}" if url.port else ""
    return url._replace(netloc=f"{auth}{sep}host.docker.internal{port}").geturl()


class DesktopPort:
    """Identify only the dedicated Docker Desktop port mapping, never HTTP headers."""

    def __init__(self, app, bind):
        self.app = app
        self.bind = bind

    async def __call__(self, scope, receive, send):
        if (scope["type"] == "http" and scope.get("client")
                and scope["client"][0] == "172.30.251.1"
                and scope.get("server") == ("172.30.251.2", 8000)):
            scope = {**scope, "niusha.desktop_bind": self.bind}
        await self.app(scope, receive, send)


async def main():
    bind = os.environ["DESKTOP_BIND"]
    try:
        for key in ("NIUSHA_V3_DATABASE_URL", "NIUSHA_V3_REDIS_URL"):
            if os.environ.get(key):
                os.environ[key] = desktop_url(os.environ[key])
        settings, overrides = launch_settings({}, os.environ)
        # launch_settings validates provider, workflow-first and hybrid catalog.
        # Repository health below enforces the schema for the selected mode.
        if not settings.enabled or not settings.storage_enabled:
            raise ValueError
        if bind != "127.0.0.1" and not (
            settings.allow_lan and bind in settings.allowed_hosts
            and [str(net) for net in settings.allowed_networks] == [os.environ.get("DESKTOP_NETWORK")]
        ):
            raise ValueError
    except ValueError:
        raise SystemExit("Invalid V3 Desktop configuration. Check provider, storage and LAN settings.") from None
    os.environ.update(overrides)
    repo = PostgresRepository(settings)
    for attempt in range(20):
        try:
            await repo.health()
            break
        except StorageUnavailable:
            if attempt == 19:
                raise SystemExit("V3 database unavailable. Check PostgreSQL and schema version.") from None
            await asyncio.sleep(2)

    if settings.agent_enabled:
        await apply_migrations(repo, desktop_upgrade=True)

    from app.main import app
    app.add_middleware(DesktopPort, bind=bind)
    await uvicorn.Server(uvicorn.Config(
        app, host="0.0.0.0", port=8000, proxy_headers=False, access_log=False,
    )).serve()


if __name__ == "__main__":
    asyncio.run(main())
