"""Compose V3 without any dependency on V2 internals."""

from typing import Mapping

from fastapi import FastAPI

from .api.routes import install_routes
from app.v3.infrastructure.settings import V3Settings
from app.v3.infrastructure.telemetry import FoundationTelemetry
from app.v3.composition.foundation import FoundationRuntime


def build_foundation(environment: Mapping[str, str | None], *,
                     local_development: bool) -> FoundationRuntime:
    try:
        settings = V3Settings.from_environment(environment if local_development else {"NIUSHA_V3_ENABLED": "false"})
    except ValueError:
        # Configuration errors must preserve safe diagnostics.
        # Pydantic errors may contain raw secret values, so never log them.
        settings = None
    return FoundationRuntime(settings, telemetry=FoundationTelemetry(
        milestone="M05" if settings and settings.mock_banking_enabled else "M04" if settings and settings.agent_enabled else "M02" if settings and settings.storage_enabled else "M01"))


def attach_foundation(app: FastAPI, runtime: FoundationRuntime, *, local_development: bool) -> None:
    install_routes(app, runtime, local_development=local_development)
