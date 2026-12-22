"""Application-scoped V3 lifecycle with optional storage and agent."""

from contextlib import asynccontextmanager
from app.v3.application.health import FoundationStatus
from secrets import token_bytes

from app.v3.infrastructure.settings import V3Settings
from app.v3.infrastructure.telemetry import FoundationTelemetry
from .runtime import StorageRuntime
from .agent_runtime import AgentRuntime


def build_conversations(settings, repository):
    from app.v3.application.conversations.service import ConversationService
    from app.v3.infrastructure.omidbank.login import OmidBankDirectory
    directory = OmidBankDirectory(settings) if settings.banking_provider == "omidbank" else None
    return ConversationService(settings, repository, directory)


class FoundationRuntime:
    """Owns storage, agent and the optional independent read-only mock adapter."""

    def __init__(self, settings: V3Settings | None, *, telemetry: FoundationTelemetry) -> None:
        self.settings = settings
        self._telemetry = telemetry
        self._started = False
        self.demo_cookie_key: bytes | None = None
        self.storage = StorageRuntime(settings, telemetry=telemetry) if settings and settings.enabled and settings.storage_enabled else None
        self.conversations = build_conversations(settings, self.storage.repository) if self.storage else None
        self.agent = AgentRuntime(settings, self.storage.repository) if self.storage and settings.agent_enabled else None

    @property
    def status(self) -> FoundationStatus:
        if self.settings is None:
            return FoundationStatus.INVALID_CONFIGURATION
        if not self.settings.enabled:
            return FoundationStatus.DISABLED
        return FoundationStatus.FOUNDATION_READY if self._started else FoundationStatus.NOT_STARTED

    @asynccontextmanager
    async def lifespan(self):
        if self.settings is None:
            self._telemetry.emit("CONFIGURATION_REJECTED")
        elif self.settings.enabled:
            # V3 runs a single worker. A new lifespan ends OmidBank browser sessions.
            self.demo_cookie_key = token_bytes(32)
            self._started = True
            self._telemetry.emit("FOUNDATION_STARTED")
        try:
            if self.storage:
                if await self.storage.probe() and self.agent:
                    await self.agent.start()
            yield
        finally:
            self.demo_cookie_key = None
            if self.agent:
                await self.agent.close()
            if self.storage:
                await self.storage.close()
            if self._started:
                self._started = False
                self._telemetry.emit("FOUNDATION_STOPPED")
