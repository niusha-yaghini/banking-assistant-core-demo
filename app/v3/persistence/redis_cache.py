"""Disposable coordination/cache primitives. No authorization or state authority."""
import asyncio
import re

class RedisCache:
    def __init__(self, settings):
        self.settings=settings
        self.client=None

    def _client(self):
        if self.client is None:
            from redis.asyncio import Redis
            self.client=Redis.from_url(self.settings.redis_url.get_secret_value(),
                socket_connect_timeout=self.settings.storage_timeout_seconds,
                socket_timeout=self.settings.storage_timeout_seconds, decode_responses=True)
        return self.client

    async def health(self):
        if self.settings.redis_url is None:
            return 'disabled'
        try:
            async with asyncio.timeout(self.settings.storage_timeout_seconds):
                return 'ready' if await self._client().ping() else 'unavailable'
        except Exception:
            return 'unavailable'

    def _key(self, suffix):
        if not re.fullmatch(r'[A-Za-z0-9:_-]{1,256}',suffix):
            raise ValueError('Invalid cache key')
        return f'{self.settings.redis_namespace}:{suffix}'

    async def signal_version(self, scope, version):
        """Best-effort version hint, not used to authorize reads or writes."""
        if self.settings.redis_url is None:
            return False
        try:
            async with asyncio.timeout(min(0.25, self.settings.storage_timeout_seconds)):
                return bool(await self._client().set(self._key(f'version:{scope.customer_id}:{scope.conversation_id}'),str(version),ex=60))
        except Exception:
            return False

    async def close(self):
        if self.client is not None:
            try:
                async with asyncio.timeout(self.settings.storage_timeout_seconds):
                    await self.client.aclose()
            except Exception:
                pass
            self.client=None
