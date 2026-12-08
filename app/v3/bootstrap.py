"""Compose V3 without any dependency on V2 internals."""

from typing import Mapping

from fastapi import FastAPI

from .api.routes import install_routes
from .config.settings import V3Settings
from .observability.foundation import FoundationTelemetry
from .runtime.foundation import FoundationRuntime


def build_foundation(environment: Mapping[str, str | None], *,
                     local_development: bool) -> FoundationRuntime:
    try:
        settings = V3Settings.from_environment(environment if local_development else {})
    except ValueError:
        # V3 configuration errors must not break the existing V2 application.
        # Pydantic errors may contain raw secret values, so never log them.
        settings = None
    return FoundationRuntime(settings, telemetry=FoundationTelemetry(
        milestone="M05" if settings and settings.mock_banking_enabled else "M04" if settings and settings.agent_enabled else "M02" if settings and settings.storage_enabled else "M01"))


def attach_foundation(app: FastAPI, runtime: FoundationRuntime, *, local_development: bool) -> None:
    install_routes(app, runtime, local_development=local_development)
