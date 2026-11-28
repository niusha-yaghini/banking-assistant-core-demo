"""FastAPI and local synthetic session ingress."""
import asyncio
import hashlib
import hmac
import os
import secrets
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .banking import BankingContext, DEMO_USER, MULTI_USER, ReadInput
from .contracts import Contract
from .conversation import ConversationOrchestrator, DialogueState, TurnTrace
from .mcp import McpBanking
from .nlu import BoundedInference, MiniLM
from .transfer_banking import TransferInput
from .transfer_dialogue import TransferState

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / "models/weights/niusha_mvp/v0.4/stage_b_p4"
LOOPBACK = {"127.0.0.1", "::1"}


class SessionRequest(Contract):
    fixture: Literal["demo", "multiple_cards"] = "demo"


class ChatRequest(Contract):
    request_id: UUID
    session_id: UUID
    message: str = Field(min_length=1, max_length=1500)
    expected_state_version: int | None = Field(default=None, ge=0)
    style: Literal["colloquial", "formal"] = "colloquial"


class ChatEvent(Contract):
    type: Literal["START_TRANSFER", "SUBMIT_MOCK_OTP"]
    request_id: UUID
    session_id: UUID
    operation_id: UUID | None = None
    detail_revision: int | None = Field(default=None, ge=1)
    challenge_id: UUID | None = None
    code: str | None = Field(default=None, pattern=r"^[0-9]{6}$")
    recipient_reference: UUID | None = None


@dataclass
class Session:
    user: str
    digest: bytes
    expires_at: int
    state: DialogueState = field(default_factory=DialogueState)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    receipts: OrderedDict = field(default_factory=OrderedDict)


class NoStore:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        async def send_safe(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), (b"cache-control", b"no-store")]
            await send(message)
        await self.app(scope, receive, send_safe)


def create_app(model_factory=None, banking_factory=McpBanking, diagnostics: bool | None = None) -> FastAPI:
    debug = os.getenv("NIUSHA_DEBUG") == "1" if diagnostics is None else diagnostics
    sessions: dict[UUID, Session] = {}

    @asynccontextmanager
    async def lifespan(app):
        banking = banking_factory()
        await banking.start()
        worker = None
        try:
            model = await asyncio.to_thread(model_factory or (lambda: MiniLM(MODEL_PATH)))
            worker = BoundedInference(model)
            app.state.conversation = ConversationOrchestrator(worker, banking)
            app.state.banking = banking
            yield
        finally:
            sessions.clear()
            if worker:
                await worker.close()
            await banking.close()

    app = FastAPI(title="Niusha synthetic banking", lifespan=lifespan, redoc_url=None)
    app.add_middleware(NoStore)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]"])

    def local(request: Request) -> None:
        if not request.client or request.client.host not in LOOPBACK:
            raise HTTPException(403, "Local synthetic endpoint")
        origin = request.headers.get("origin")
        if origin and origin != f"{request.url.scheme}://{request.headers.get('host')}":
            raise HTTPException(403, "Cross-origin request")

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, error: RequestValidationError):
        return JSONResponse({"detail": "Invalid request"}, status_code=422)

    @app.get("/", include_in_schema=False)
    async def index(request: Request):
        local(request)
        return FileResponse(Path(__file__).with_name("chat.html"))

    @app.get("/health/live")
    async def live():
        return {"status": "live"}

    @app.get("/health/ready")
    async def ready():
        banking = getattr(app.state, "banking", None)
        if banking is None or (isinstance(banking, McpBanking) and
                               (banking.process is None or banking.process.returncode is not None)):
            raise HTTPException(503, "Banking unavailable")
        return {"status": "ready"}

    @app.post("/api/v1/sessions", status_code=201)
    async def create_session(data: SessionRequest, request: Request):
        local(request)
        now = int(time.time())
        for sid in [sid for sid, session in sessions.items() if session.expires_at <= now and not session.lock.locked()]:
            sessions.pop(sid)
        if len(sessions) >= 128:
            raise HTTPException(429, "Synthetic session capacity exhausted")
        token, session_id = secrets.token_urlsafe(32), uuid4()
        user = DEMO_USER if data.fixture == "demo" else MULTI_USER
        session = Session(user, hashlib.sha256(token.encode()).digest(), now + 1800)
        sessions[session_id] = session
        return {"session_id": session_id, "token": token, "expires_at": session.expires_at, "state_version": 0}

    def authenticate(request: Request, session_id: UUID) -> Session:
        local(request)
        session = sessions.get(session_id)
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        digest = hashlib.sha256(token.encode()).digest()
        if (not session or scheme.lower() != "bearer" or session.expires_at <= int(time.time())
                or not hmac.compare_digest(session.digest, digest)):
            raise HTTPException(401, "Invalid or expired synthetic session")
        return session

    def banking_context(session: Session, session_id: UUID, request_id: UUID) -> BankingContext:
        return BankingContext(request_id=str(request_id), user_reference=session.user,
                              session_id=str(session_id),
                              expires_at=min(session.expires_at, int(time.time()) + 30))

    @app.get("/ui/{asset}", include_in_schema=False)
    async def dashboard_asset(asset: str, request: Request):
        local(request)
        if asset == "Vazirmatn.woff2":
            return FileResponse(Path(__file__).with_name("fonts") / asset, media_type="font/woff2")
        if asset not in {"dashboard.css", "dashboard.js"}:
            raise HTTPException(404, "Unknown asset")
        return FileResponse(Path(__file__).with_name(asset))

    @app.get("/api/v1/banking/recipients")
    async def previous_recipients(request: Request, session_id: UUID):
        session = authenticate(request, session_id)
        context = banking_context(session, session_id, uuid4())
        response = await app.state.banking.transfer("list_previous_recipients", TransferInput(context=context))
        if response["status"] != "OK":
            raise HTTPException(503, "Recipient history unavailable")
        return {"recipients": response["recipients"]}

    @app.get("/api/v1/banking/operations/{operation_id}")
    async def operation_status(operation_id: UUID, request: Request, session_id: UUID):
        session = authenticate(request, session_id)
        context = banking_context(session, session_id, uuid4())
        response = await app.state.banking.transfer("get_operation_status",
                                                    TransferInput(context=context, operation_id=operation_id))
        if response["status"] == "NOT_FOUND":
            raise HTTPException(404, "Operation unavailable")
        if response["status"] in {"UNCERTAIN", "UNAVAILABLE", "INVALID_SESSION"}:
            raise HTTPException(503, "Operation status unavailable")
        return response

    @app.get("/api/v1/banking/{view}")
    async def banking_read(view: Literal["transactions", "cards"], request: Request, session_id: UUID,
                           card: str | None = Query(default=None, max_length=80)):
        session = authenticate(request, session_id)
        if view == "cards" and card is not None:
            raise HTTPException(422, "Unexpected card filter")
        tool = "list_user_cards" if view == "cards" else "get_recent_transactions"
        result = await app.state.banking.read(tool, ReadInput(
            context=banking_context(session, session_id, uuid4()),
            reference=card, kind="card" if card else None, limit=20))
        if result.status != "OK":
            status = {"UNAUTHORIZED_RESOURCE": 403, "INVALID_SESSION": 401}.get(result.status, 503)
            raise HTTPException(status, "Banking read unavailable")
        return {"cards": result.cards} if view == "cards" else {"transactions": result.transactions, "limit": 20}

    @app.post("/api/v1/chat/events")
    async def chat_event(data: ChatEvent, request: Request):
        session = authenticate(request, data.session_id)
        if session.lock.locked():
            raise HTTPException(409, "Another turn is active")
        async with session.lock:
            fingerprint = hmac.digest(session.digest, data.model_dump_json().encode(), "sha256")
            if data.request_id in session.receipts:
                recorded, previous = session.receipts[data.request_id]
                if not hmac.compare_digest(recorded, fingerprint):
                    raise HTTPException(409, "Request ID was used with different input")
                return previous
            context = banking_context(session, data.session_id, data.request_id)
            orchestrator = app.state.conversation
            handler = orchestrator.transfer_dialogue
            state = session.state
            trace = TurnTrace(data.type)
            trace.orchestration_start = time.perf_counter()
            if data.type == "START_TRANSFER":
                if not data.recipient_reference:
                    raise HTTPException(422, "Recipient required")
                if (state.transfer and state.transfer.expected != "FINISHED") or state.suspended_transfer or state.active:
                    raise HTTPException(409, "Complete or cancel the current task")
                transfer = TransferState()
                found = await handler.call("resolve_recipient", context, transfer,
                                           recipient=str(data.recipient_reference))
                if found["status"] != "OK" or len(found["recipients"]) != 1:
                    raise HTTPException(403, "Recipient unavailable")
                handler.choose_recipient(transfer, found["recipients"][0])
                state.transfer = transfer
                state.read_offer = False
                state.analysis = None
                state.source_text = ""
                state.register(())
                message, outcome = await handler.advance(context, transfer)
            else:
                transfer = state.transfer
                if (not transfer or data.operation_id != transfer.id or
                    data.detail_revision != transfer.revision or not data.challenge_id or not data.code or
                    transfer.expected not in {"OTP", "STATUS", "FINISHED"}):
                    raise HTTPException(409, "No matching transfer challenge")
                message, outcome = await handler.otp(context, transfer, data.challenge_id, data.code)
                state.remember_completed_recipient(context)
            state.current_flow = "TRANSFER"
            state.detected_control = "PROVIDE_INFORMATION"
            response = orchestrator.response(state, outcome, message, debug, trace)
            response.update(request_id=data.request_id, session_id=data.session_id)
            session.receipts[data.request_id] = (fingerprint,
                                                     {k: v for k, v in response.items() if k != "sms_event"})
            if len(session.receipts) > 32:
                session.receipts.popitem(last=False)
            return response

    @app.post("/api/v1/chat")
    async def chat(data: ChatRequest, request: Request):
        session = authenticate(request, data.session_id)
        if not data.message.strip():
            raise HTTPException(422, "Empty message")
        if session.lock.locked():
            raise HTTPException(409, "Another turn is active")
        async with session.lock:
            fingerprint = hmac.digest(session.digest, data.model_dump_json().encode(), "sha256")
            if data.request_id in session.receipts:
                recorded, response = session.receipts[data.request_id]
                if not hmac.compare_digest(recorded, fingerprint):
                    raise HTTPException(409, "Request ID was used with different input")
                return response
            if data.expected_state_version is not None and data.expected_state_version != session.state.version:
                raise HTTPException(409, "Stale dialogue state")
            context = banking_context(session, data.session_id, data.request_id)
            response = await app.state.conversation.turn(data.message, session.state, context, data.style, debug)
            response.update(request_id=data.request_id, session_id=data.session_id)
            session.receipts[data.request_id] = (fingerprint,
                                                     {k: v for k, v in response.items() if k != "sms_event"})
            if len(session.receipts) > 32:
                session.receipts.popitem(last=False)
            return response

    return app


app = create_app()
