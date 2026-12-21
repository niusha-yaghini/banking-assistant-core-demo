"""Application entry point for Niusha V3."""
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import dotenv_values
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .v3.bootstrap import attach_foundation, build_foundation

STATIC = Path(__file__).resolve().parent.parent / "static"


def read_environment() -> dict[str, str | None]:
    return {**dotenv_values(STATIC.parent / ".env", interpolate=False), **os.environ}


def create_app(*, local_development: bool = True) -> FastAPI:
    try:
        environment = read_environment() if local_development else {}
    except (OSError, UnicodeError):
        environment = {}
    runtime = build_foundation(environment, local_development=local_development)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with runtime.lifespan():
            yield

    app = FastAPI(title="Niusha Banking Assistant", lifespan=lifespan)
    attach_foundation(app, runtime, local_development=local_development)

    @app.exception_handler(RequestValidationError)
    async def invalid_submission(request: Request, error: RequestValidationError) -> JSONResponse:
        return JSONResponse(status_code=422, content={
            "detail": "ساختار درخواست معتبر نیست.", "turn_committed": False,
        })

    # Serve only the public UI assets, never arbitrary project files.
    app.mount("/static/v3", StaticFiles(directory=STATIC / "v3"), name="v3-static")
    app.mount("/static/fonts", StaticFiles(directory=STATIC / "fonts"), name="fonts")
    return app


app = create_app()
