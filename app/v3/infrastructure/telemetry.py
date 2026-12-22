"""Minimal lifecycle instrumentation; no user payload or secrets are logged."""

import json
import logging
from datetime import datetime, timezone
from typing import Literal

from app.v3.domain.version import ASSISTANT_VERSION, MILESTONE

LifecycleEvent = Literal["FOUNDATION_STARTED", "FOUNDATION_STOPPED", "CONFIGURATION_REJECTED",
                         "STORAGE_READY", "STORAGE_UNAVAILABLE"]


class FoundationTelemetry:
    def __init__(self, milestone: str = MILESTONE) -> None:
        self._milestone = milestone
        self._logger = logging.getLogger("niusha.v3.foundation")

    def emit(self, event: LifecycleEvent) -> None:
        # Uvicorn's default logging configuration has no root handler. Provide
        # a default sink only for this V3 logger if none is configured. Respect
        # application-owned logging policies when a handler already exists.
        if not self._logger.hasHandlers():
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter("%(message)s"))
            self._logger.addHandler(handler)
            if self._logger.level == logging.NOTSET:
                self._logger.setLevel(logging.INFO)
        # Fixed safe metadata only; never log environment values or raw exceptions.
        record = {
            "event": event,
            "assistant_version": ASSISTANT_VERSION,
            "milestone": self._milestone,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        level = logging.WARNING if event in {"CONFIGURATION_REJECTED", "STORAGE_UNAVAILABLE"} else logging.INFO
        self._logger.log(level, "%s", json.dumps(record, separators=(",", ":")))
