"""Independent development-only V3 page and health endpoint."""

from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse

from .contracts import FoundationHealth, StorageHealth, AgentHealth
from .conversation_routes import install_conversation_routes
from ..runtime.foundation import FoundationRuntime, FoundationStatus
from ..security.local_access import allow_local

_PAGE = Path(__file__).with_name("playground.html")
_NO_STORE = {"Cache-Control": "no-store"}


def install_routes(app: FastAPI, runtime: FoundationRuntime, *, local_development: bool) -> None:
    router = APIRouter(tags=["V3 Foundation"])

    def require_local(request: Request) -> None:
        if not local_development or not allow_local(request, runtime.settings):
            raise HTTPException(status_code=404, detail="Not Found", headers=_NO_STORE)

    @router.get("/", include_in_schema=False)
    @router.get("/v3", include_in_schema=False)
    def playground(request: Request):
        require_local(request)
        return FileResponse(_PAGE, headers={
            **_NO_STORE,
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; "
                                       "object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff",
        })

    @router.get("/api/v3/health", response_model=FoundationHealth | StorageHealth | AgentHealth,
                responses={503: {"model": FoundationHealth | StorageHealth | AgentHealth}})
    async def health(request: Request, response: Response) -> FoundationHealth | StorageHealth | AgentHealth:
        require_local(request)
        status = runtime.status
        ready = status == FoundationStatus.FOUNDATION_READY
        response.headers.update(_NO_STORE)
        if runtime.storage:
            persistence = ready and await runtime.storage.probe()
            redis_status = await runtime.storage.cache.health() if ready else "disabled"
            response.status_code = 200 if persistence else 503
            if runtime.agent:
                return AgentHealth(banking_provider=runtime.settings.banking_provider, milestone="M17" if runtime.settings.workflow_first_enabled else "M15", workflow_first_available=persistence and runtime.agent.ready and runtime.settings.workflow_first_enabled and runtime.agent.semantic is not None and runtime.agent.computation is not None, history_recovery_available=persistence and runtime.agent.ready, evaluation_available=persistence and runtime.agent.ready, batch_operations_available=persistence and runtime.agent.ready and runtime.agent.financial is not None, financial_workflows_available=persistence and runtime.agent.ready and runtime.agent.financial is not None, interaction_available=persistence and runtime.agent.ready, response_engine_available=persistence and runtime.agent.ready, context_profile=runtime.settings.context_profile, tool_catalog_mode=runtime.settings.tool_catalog_mode, memory_available=persistence and runtime.agent.ready,
                    computation_available=persistence and runtime.agent.ready and runtime.agent.computation is not None,
                    semantic_query_available=persistence and runtime.agent.ready and runtime.agent.semantic is not None, status=status if persistence or not ready else FoundationStatus.STORAGE_UNAVAILABLE,
                    ready=persistence, environment=runtime.settings.environment, persistence_available=persistence,
                    storage_status="ready" if persistence else "unavailable", redis_status=redis_status,
                    agent_available=persistence and runtime.agent.ready, provider=runtime.settings.intelligence_provider,
                    banking_available=persistence and runtime.agent.ready and runtime.agent.bank is not None)
            return StorageHealth(status=status if persistence or not ready else FoundationStatus.STORAGE_UNAVAILABLE,
                                 ready=persistence, environment=runtime.settings.environment,
                                 persistence_available=persistence, storage_status="ready" if persistence else "unavailable",
                                 redis_status=redis_status)
        response.status_code = 200 if ready else 503
        return FoundationHealth(status=status, ready=ready,
                                environment=runtime.settings.environment if runtime.settings else None)

    app.include_router(router)
    if runtime.storage:
        install_conversation_routes(app, runtime, require_local)
