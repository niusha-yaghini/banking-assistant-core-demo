"""Application entry point for the native-tool banking assistant."""

import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from dotenv import dotenv_values
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .v2.context import InputProfile
from .v2.ollama_provider import OllamaConfig as V2OllamaConfig, OllamaProvider as V2OllamaProvider
from .v2.ollama_provider import DEFAULT_MODEL as V2_DEFAULT_MODEL
from .v2.ollama_provider import DEFAULT_BASE_URL as V2_DEFAULT_BASE_URL
from .v2.ollama_provider import DEFAULT_MAX_OUTPUT_TOKENS as V2_DEFAULT_MAX_OUTPUT_TOKENS
from .v2.ollama_provider import DEFAULT_NUM_CTX as V2_DEFAULT_NUM_CTX
from .v2.persian_text import PersianTextUnavailable
from .v2.playground import LanAccess as V2LanAccess, Playground as V2Playground, install_routes as install_v2_routes
from .v2.output_privacy import has_sensitive_text
from .v3.bootstrap import attach_foundation as attach_v3_foundation, build_foundation as build_v3_foundation

STATIC = Path(__file__).resolve().parent.parent / "static"


def read_environment() -> dict[str, str | None]:
    return {**dotenv_values(STATIC.parent / ".env", interpolate=False), **os.environ}


def create_app(*, local_development: bool = True,
               v2_transport: httpx.BaseTransport | None = None) -> FastAPI:
    v2 = None
    try:
        environment = read_environment() if local_development else {}
    except (OSError, UnicodeError):
        environment = {}
    v2_enabled = (environment.get("NIUSHA_V2_ENABLED") or "").lower() == "true"
    v2_capture = (environment.get("NIUSHA_V2_CAPTURE") or "").lower() == "true"
    v2_config = None
    v2_configuration_error = None
    v2_input_profile = InputProfile.COMPACT
    v2_lan_access = None
    if v2_enabled:
        try:
            v2_lan_access = V2LanAccess.from_environment(environment)
        except ValueError:
            v2_configuration_error = "invalid_lan_configuration"
    if v2_enabled and v2_configuration_error is None:
        try:
            v2_input_profile = InputProfile(environment.get("NIUSHA_V2_INPUT_PROFILE", InputProfile.COMPACT))
            v2_config = V2OllamaConfig.model_validate({
                "model": (environment.get("NIUSHA_V2_MODEL", V2_DEFAULT_MODEL) or "").strip(),
                "base_url": environment.get("NIUSHA_V2_BASE_URL", V2_DEFAULT_BASE_URL),
                "max_output_tokens": environment.get("NIUSHA_V2_MAX_TOKENS", V2_DEFAULT_MAX_OUTPUT_TOKENS),
                "num_ctx": environment.get("NIUSHA_V2_NUM_CTX", V2_DEFAULT_NUM_CTX),
                "capture_synthetic_transport": v2_capture,
            })
        except ValidationError as error:
            locations = {item["loc"] for item in error.errors()}
            if ("base_url",) in locations:
                v2_configuration_error = "invalid_base_url"
            elif ("max_output_tokens",) in locations:
                v2_configuration_error = "invalid_max_tokens"
            elif ("num_ctx",) in locations:
                v2_configuration_error = "invalid_num_ctx"
            else:
                v2_configuration_error = "invalid_model"
        except ValueError:
            v2_configuration_error = "invalid_input_profile"

    v3 = build_v3_foundation(environment, local_development=local_development)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        nonlocal v2, v2_configuration_error
        v2_provider = None
        try:
            if v2_config is not None:
                v2_provider = V2OllamaProvider(v2_config, transport=v2_transport)
                v2_configuration_error = None
                try:
                    v2 = V2Playground(v2_provider, input_profile=v2_input_profile)
                except PersianTextUnavailable:
                    v2_configuration_error = "persian_text_unavailable"
                    v2_provider.close()
                    v2_provider = None
            async with v3.lifespan():
                yield
        finally:
            v2 = None
            if v2_provider is not None:
                v2_provider.close()

    app = FastAPI(title="Niusha Banking Assistant", lifespan=lifespan)
    install_v2_routes(app, lambda: v2, STATIC, local_development=local_development, sensitive=has_sensitive_text,
                      configuration_error=lambda: v2_configuration_error, lan_access=v2_lan_access)
    attach_v3_foundation(app, v3, local_development=local_development)

    @app.exception_handler(RequestValidationError)
    async def invalid_submission(request: Request, error: RequestValidationError) -> JSONResponse:
        # Never echo raw invalid request input, including synthetic identifiers.
        return JSONResponse(status_code=422, content={
            "detail": "ساختار درخواست معتبر نیست.", "turn_committed": False,
        })

    @app.get("/", include_in_schema=False)
    def index():
        # The existing /v2 route applies the Playground's access policy.
        return RedirectResponse("/v2", status_code=307, headers={"Cache-Control": "no-store"})

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


app = create_app()
