from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .context_builder import ContextBuilder
from .contracts import MessageSubmission, PlannerInput, SessionResponse
from .state import SessionNotFound, SessionState, SessionStore


STATIC = Path(__file__).resolve().parent.parent / "static"


def create_app() -> FastAPI:
    app = FastAPI(title="Niusha Planner Playground")
    store = SessionStore()
    builder = ContextBuilder()

    def session_response(state: SessionState) -> SessionResponse:
        return SessionResponse(
            session_id=state.session_id,
            messages=state.messages,
            planner_input=builder.build(state),
            full_tools_history=state.tools_history,
        )

    @app.exception_handler(SessionNotFound)
    async def unknown_session(request: Request, error: SessionNotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "Session not found"})

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/static/app.js", include_in_schema=False)
    def script() -> FileResponse:
        return FileResponse(STATIC / "app.js", headers={"Cache-Control": "no-cache"})

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.post("/api/sessions", status_code=201)
    def create_session() -> SessionResponse:
        return session_response(store.create())

    @app.get("/api/sessions/{session_id}")
    def get_session(session_id: str) -> SessionResponse:
        return session_response(store.get(session_id))

    @app.get("/api/sessions/{session_id}/context")
    def get_context(session_id: str) -> PlannerInput:
        return builder.build(store.get(session_id))

    @app.post("/api/sessions/{session_id}/messages")
    def submit_message(session_id: str, submission: MessageSubmission) -> SessionResponse:
        return session_response(store.submit(session_id, submission))

    @app.post("/api/sessions/{session_id}/reset")
    def reset_session(session_id: str) -> SessionResponse:
        return session_response(store.reset(session_id))

    return app


app = create_app()
