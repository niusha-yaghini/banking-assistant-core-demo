"""Independent development-only V3 page and health endpoint."""

from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse

from .contracts import FoundationHealth
from ..runtime.foundation import FoundationRuntime, FoundationStatus
from ..security.local_access import allow_local

_PAGE = Path(__file__).with_name("playground.html")
_NO_STORE = {"Cache-Control": "no-store"}


def install_routes(app: FastAPI, runtime: FoundationRuntime, *, local_development: bool) -> None:
    router = APIRouter(tags=["V3 Foundation"])

    def require_local(request: Request) -> None:
        if not local_development or not allow_local(request, runtime.settings):
            raise HTTPException(status_code=404, detail="Not Found", headers=_NO_STORE)

    @router.get("/v3", include_in_schema=False)
    def playground(request: Request):
        require_local(request)
        return FileResponse(_PAGE, headers={
            **_NO_STORE,
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; "
                                       "object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff",
        })

    @router.get("/api/v3/health", response_model=FoundationHealth,
                responses={503: {"model": FoundationHealth}})
    def health(request: Request, response: Response) -> FoundationHealth:
        require_local(request)
        status = runtime.status
        ready = status == FoundationStatus.FOUNDATION_READY
        response.headers.update(_NO_STORE)
        response.status_code = 200 if ready else 503
        return FoundationHealth(status=status, ready=ready,
                                environment=runtime.settings.environment if runtime.settings else None)

    app.include_router(router)
