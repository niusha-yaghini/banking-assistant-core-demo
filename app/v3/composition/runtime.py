"""Storage composition, bounded readiness probes, optional Redis."""
from .postgres import PostgresRepository
from app.v3.persistence.redis_cache import RedisCache
from app.v3.application.ports.storage import StorageUnavailable

class StorageRuntime:
    def __init__(self, settings, telemetry=None):
        self.repository=PostgresRepository(settings)
        self.cache=RedisCache(settings)
        self.ready=False
        self._telemetry = telemetry
        self._last_report = None

    async def probe(self):
        try:
            await self.repository.health()
            self.ready=True
        except StorageUnavailable:
            self.ready=False
        if self._telemetry is not None and self._last_report != self.ready:
            self._telemetry.emit("STORAGE_READY" if self.ready else "STORAGE_UNAVAILABLE")
            self._last_report = self.ready
        return self.ready

    async def close(self):
        self.ready=False
        await self.cache.close()
