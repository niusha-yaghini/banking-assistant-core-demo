"""Application-scoped M01 lifecycle and truthful readiness status."""

from contextlib import asynccontextmanager
from enum import StrEnum

from ..config.settings import V3Settings
from ..observability.foundation import FoundationTelemetry


class FoundationStatus(StrEnum):
    DISABLED = "disabled"
    INVALID_CONFIGURATION = "invalid_configuration"
    NOT_STARTED = "not_started"
    FOUNDATION_READY = "foundation_ready"


class FoundationRuntime:
    """No inference, banking, storage connections or simulated chat replies."""

    def __init__(self, settings: V3Settings | None, *, telemetry: FoundationTelemetry) -> None:
        self.settings = settings
        self._telemetry = telemetry
        self._started = False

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
            self._started = True
            self._telemetry.emit("FOUNDATION_STARTED")
        try:
            yield
        finally:
            if self._started:
                self._started = False
                self._telemetry.emit("FOUNDATION_STOPPED")
