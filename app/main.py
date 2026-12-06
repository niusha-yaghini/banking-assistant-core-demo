import json
from contextlib import asynccontextmanager
from ipaddress import ip_address
from pathlib import Path
from time import perf_counter

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from .context_builder import ContextBuilder
from .attempt_inspection import SENSITIVE, reject_attempt
from .contracts import (
    InferenceInspection, InteractiveSubmission, PlannerInput, SelectTool, SessionResponse, TaskSlotsProposal,
)
from .ollama import OllamaConfig, OllamaRuntime, load_planner_config as load_config
from .openrouter_smoke import OpenRouterConfig, OpenRouterRuntime, SmokeError, read_environment, redact_diagnostic, run_smoke
from .profiling import elapsed_ms, measure
from .state import SessionConflict, SessionNotFound, SessionState, SessionStore
from .task_policy import TaskProposalError, selectable_reply
from .tools_catalog import catalog_for_profile
from .v2.context import InputProfile
from .v2.ollama_provider import OllamaConfig as V2OllamaConfig, OllamaProvider as V2OllamaProvider
from .v2.ollama_provider import DEFAULT_MODEL as V2_DEFAULT_MODEL
from .v2.ollama_provider import DEFAULT_BASE_URL as V2_DEFAULT_BASE_URL
from .v2.ollama_provider import DEFAULT_MAX_OUTPUT_TOKENS as V2_DEFAULT_MAX_OUTPUT_TOKENS
from .v2.ollama_provider import DEFAULT_NUM_CTX as V2_DEFAULT_NUM_CTX
from .v2.persian_text import PersianTextUnavailable
from .v2.playground import LanAccess as V2LanAccess, Playground as V2Playground, install_routes as install_v2_routes


STATIC = Path(__file__).resolve().parent.parent / "static"

def has_sensitive_text(value: object) -> bool:
    if isinstance(value, dict):
        return any(has_sensitive_text(item) for item in value.values())
    if isinstance(value, list):
        return any(has_sensitive_text(item) for item in value)
    return isinstance(value, str) and bool(SENSITIVE.search(value))


class TurnFailure(Exception):
    def __init__(self, status: int, message: str, diagnostics: dict):
        self.status = status
        self.message = message
        self.diagnostics = diagnostics


def is_loopback(host: str | None) -> bool:
    if host is None:
        return False
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def create_app(*, transport: httpx.BaseTransport | None = None, local_development: bool = True,
               v2_transport: httpx.BaseTransport | None = None) -> FastAPI:
    config_error = None
    try:
        config = load_config()
    except SmokeError as error:
        config = None
        config_error = str(error)
    requires_acknowledgement = config is not None and config.data_collection == "allow"
    local_inspection = isinstance(config, OllamaConfig) and config.synthetic_development_mode
    ollama_profile = config.prompt_profile if isinstance(config, OllamaConfig) else None
    builder = ContextBuilder(catalog_for_profile(ollama_profile))
    runtime = None
    v2 = None
    try:
        environment = read_environment() if local_development else {}
    except SmokeError:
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

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        nonlocal runtime, v2, v2_configuration_error
        if isinstance(config, OllamaConfig):
            runtime = OllamaRuntime(config, transport)
        elif config is not None:
            runtime = OpenRouterRuntime(config, transport)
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
            yield
        finally:
            v2 = None
            if v2_provider is not None:
                v2_provider.close()
            if runtime is not None:
                runtime.close()
                runtime = None

    app = FastAPI(title="Niusha Planner Playground", lifespan=lifespan)
    install_v2_routes(app, lambda: v2, STATIC, local_development=local_development, sensitive=has_sensitive_text,
                      configuration_error=lambda: v2_configuration_error, lan_access=v2_lan_access)

    def allows_local_io(request: Request) -> bool:
        server = request.scope.get("server")
        try:
            host = request.url.hostname
        except ValueError:
            return False
        return (
            local_development and isinstance(config, OllamaConfig)
            and request.client is not None and is_loopback(request.client.host)
            and server is not None and (is_loopback(server[0]) or server[0] == "localhost")
            and (host == "localhost" or is_loopback(host))
            and not any(name == "forwarded" or name.startswith("x-forwarded-") for name in request.headers)
        )

    def plan(staged: SessionState) -> InferenceInspection:
        trace = staged.development_trace
        if config is None or runtime is None:
            if trace is not None:
                trace.stage, trace.category = "provider_configuration", "provider_unavailable"
            raise TurnFailure(503, "پیکربندی برنامه‌ریز آماده نیست.", {"configuration_error": config_error})
        if requires_acknowledgement and not config.synthetic_development_mode:
            if trace is not None:
                trace.stage, trace.category = "submission_privacy", "synthetic_mode_required"
            raise TurnFailure(503, "برای ارسال با سیاست allow، حالت آزمایشی را فعال کنید.", {
                "configuration_error": "LLM_SYNTHETIC_DEVELOPMENT_MODE=true is required for allow.",
                "data_collection": config.data_collection,
            })
        if requires_acknowledgement and not staged.acknowledged_synthetic:
            if trace is not None:
                trace.stage, trace.category = "submission_privacy", "acknowledgement_required"
            raise TurnFailure(403, "پیش از ارسال، استفاده از داده‌های غیرواقعی و غیرمحرمانه را تأیید کنید.", {})

        timings: dict[str, float] = {}
        with measure(timings, "context_building"):
            pre = builder.build(staged)
        text = pre.user_request.message
        if SENSITIVE.search(text) or redact_diagnostic(text, config.api_key) != text:
            if trace is not None:
                trace.stage, trace.category = "submission_privacy", "protected_text"
                trace.block_private("request_privacy_screen")
            raise TurnFailure(422, "پیام ممکن است حاوی شناسه یا اطلاعات حساس باشد. از دادهٔ غیرواقعی و غیرمحرمانه استفاده کنید.", {})
        report: dict = {"timings_ms": timings}
        if trace is not None and isinstance(runtime, OllamaRuntime):
            report["_development_trace"] = trace
        amount_scale_binding = None
        previous = staged.inference
        if ollama_profile == "p2.5.1" and previous is not None and previous.committed_task is not None:
            decision = previous.output.decision
            if decision.type == "ASK_CLARIFICATION" and decision.slot == "amount.scale":
                task = previous.committed_task
                amount_scale_binding = (task.task_id, task.state_version)
        try:
            output = (
                runtime.plan(
                    pre, report, inspect_request=local_inspection and staged.acknowledged_synthetic,
                    amount_scale_binding=amount_scale_binding,
                )
                if isinstance(runtime, OllamaRuntime)
                else run_smoke(pre, config, report, runtime=runtime)
            )
        except SmokeError as error:
            timeout = report.get("ollama_timeout")
            reject_attempt(report, report.get("validation_failure") or {
                "stage": timeout["stage"] if timeout else "provider_request",
                "category": f"{timeout['kind']}_timeout" if timeout else "provider_request_failed",
            })
            if timeout is not None:
                report.pop("model_context", None)
                message = (
                    "مهلت پاسخ‌گویی مدل محلی Ollama به پایان رسید. پیام ثبت نشد."
                    if timeout["stage"] == "completion_request"
                    else "مهلت بررسی مدل‌های نصب‌شدهٔ Ollama به پایان رسید. پیام ثبت نشد."
                )
                raise TurnFailure(504, message, inspection_diagnostics(report, config, error=str(error))) from None
            provider_status = report.get("provider_error", {}).get("http_status")
            raise TurnFailure(
                429 if provider_status == 429 else 502,
                "برنامه‌ریز نتوانست پاسخ معتبری برگرداند. پیام ثبت نشد.",
                inspection_diagnostics(report, config, error=str(error)),
            ) from None

        # Avoid storing and later resending obvious sensitive identifiers generated by the model.
        update = output.state_update
        if (isinstance(update, TaskSlotsProposal) and has_sensitive_text(update.slots.model_dump())
                or any(has_sensitive_text(entity.text) for entity in output.entities)):
            reject_attempt(report, {"stage": "output_validation", "category": "protected_text"})
            raise TurnFailure(502, "پاسخ برنامه‌ریز ممکن است حاوی اطلاعات حساس باشد. پیام ثبت نشد.",
                              inspection_diagnostics(report, config))
        return InferenceInspection(
            pre_inference=pre,
            output=output,
            semantic_proposal=report.get("semantic_proposal"),
            diagnostics=inspection_diagnostics(
                report, config, decision_type=output.decision.type,
                selected_tool=output.decision.tool if isinstance(output.decision, SelectTool) else None,
            ),
        )

    store = SessionStore(
        plan, confirmation_enabled=ollama_profile in ("p2.2", "p2.3", "p2.4", "p2.5.1"),
        robust_interaction=ollama_profile in ("p2.4", "p2.5.1"), method_recovery=ollama_profile == "p2.5.1",
    )

    def session_response(state: SessionState, context: PlannerInput | None = None) -> SessionResponse:
        inference = state.inference
        reply = None
        if ollama_profile in ("p2.3", "p2.4", "p2.5.1") and inference is not None:
            reply = selectable_reply(inference.output, inference.committed_task, state.messages[-1].content)
        return SessionResponse(
            session_id=state.session_id,
            messages=state.messages,
            planner_input=context if context is not None else builder.build(state),
            full_tools_history=state.tools_history,
            inference=inference,
            synthetic_development_mode=bool(config and config.synthetic_development_mode),
            acknowledgement_required=requires_acknowledgement and not state.acknowledged_synthetic,
            inspection_acknowledgement_available=local_inspection and not state.acknowledged_synthetic,
            assistant_reply=reply,
        )

    @app.exception_handler(SessionNotFound)
    async def unknown_session(request: Request, error: SessionNotFound) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "Session not found"})

    @app.exception_handler(TurnFailure)
    async def failed_turn(request: Request, error: TurnFailure) -> JSONResponse:
        return JSONResponse(status_code=error.status, headers={"Cache-Control": "no-store"}, content={
            "detail": error.message, "turn_committed": False, "diagnostics": error.diagnostics,
        })

    @app.exception_handler(SessionConflict)
    async def conflicting_turn(request: Request, error: SessionConflict) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(error), "turn_committed": False})

    @app.exception_handler(RequestValidationError)
    async def invalid_submission(request: Request, error: RequestValidationError) -> JSONResponse:
        if request.method == "POST" and request.url.path.endswith("/messages"):
            session_id = request.path_params.get("session_id")
            if isinstance(session_id, str):
                store.record_invalid_submission(session_id, "ساختار درخواست معتبر نیست.")
        return JSONResponse(status_code=422, content={
            "detail": "ساختار درخواست معتبر نیست.", "turn_committed": False,
        })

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
    def get_session(session_id: str, response: Response) -> SessionResponse:
        response.headers["Cache-Control"] = "no-store"
        return session_response(store.get(session_id))

    @app.get("/api/sessions/{session_id}/context")
    def get_context(session_id: str) -> PlannerInput:
        return builder.build(store.get(session_id))

    @app.get("/api/sessions/{session_id}/traces")
    def list_traces(session_id: str) -> JSONResponse:
        return JSONResponse(store.list_traces(session_id), headers={"Cache-Control": "no-store"})

    @app.get("/api/sessions/{session_id}/llm-io")
    def latest_llm_io(session_id: str, request: Request) -> Response:
        headers = {"Cache-Control": "no-store"}
        if not allows_local_io(request):
            return JSONResponse({"detail": "Exact capture is available only in direct loopback Ollama development."},
                                status_code=403, headers=headers)
        return Response(json.dumps(store.latest_llm_io(session_id)), media_type="application/json", headers=headers)

    @app.get("/api/sessions/{session_id}/traces/{request_id}")
    def trace_detail(session_id: str, request_id: str) -> JSONResponse:
        trace = store.get_trace(session_id, request_id)
        if trace is None:
            return JSONResponse({"detail": "Trace not found"}, status_code=404, headers={"Cache-Control": "no-store"})
        return JSONResponse(trace, headers={"Cache-Control": "no-store"})

    @app.post("/api/sessions/{session_id}/messages", response_model=SessionResponse)
    def submit_message(session_id: str, submission: InteractiveSubmission, request: Request) -> JSONResponse:
        started = perf_counter()
        timings: dict[str, float] = {}
        try:
            state = store.submit(
                session_id, submission, acknowledge_synthetic=submission.acknowledge_synthetic,
                timings=timings, local_io=allows_local_io(request),
            )
        except TurnFailure as error:
            error.diagnostics.setdefault("timings_ms", {}).update(timings, total_backend=elapsed_ms(started))
            raise
        except TaskProposalError as error:
            failure = {"stage": "session_validation", "category": error.category, "field_path": list(error.path)}
            reject_attempt(error.diagnostics, failure)
            raise TurnFailure(502, "پیشنهاد برنامه‌ریز معتبر نبود. پیام ثبت نشد.", {
                **error.diagnostics,
                "error": str(error),
                "validation_failure": failure,
                "timings_ms": {**timings, "total_backend": elapsed_ms(started)},
            }) from None
        with measure(timings, "post_processing_context"):
            context = builder.build(state)
        with measure(timings, "response_model_serialization"):
            payload = session_response(state, context).model_dump(mode="json")
        timings["total_backend"] = elapsed_ms(started)
        payload["inference"]["diagnostics"]["timings_ms"].update(timings)
        return JSONResponse(payload, headers={"Cache-Control": "no-store"})

    @app.post("/api/sessions/{session_id}/reset")
    def reset_session(session_id: str) -> SessionResponse:
        return session_response(store.reset(session_id))

    return app


def inspection_diagnostics(report: dict, config: OpenRouterConfig | OllamaConfig, **extra) -> dict:
    native = report.get("native_response", {})
    usage = native.get("usage", {})
    choices = native.get("choices", [])
    return redact_diagnostic({
        "configured_model": config.model,
        "context_mode": config.context_mode,
        "model": native.get("model"),
        "provider": native.get("provider"),
        "schema_validation": report.get("schema_validation"),
        "latency_ms": report.get("latency_ms"),
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "total_tokens": usage.get("total_tokens"),
        "reasoning_tokens": usage.get("reasoning_tokens"),
        "reasoning_requested": report.get("reasoning_requested"),
        "reasoning_configuration_sent": report.get("reasoning_configuration_sent"),
        "reasoning_warning": report.get("reasoning_warning"),
        "completion_token_budget_reached": report.get("completion_token_budget_reached"),
        "validation_failure": report.get("validation_failure"),
        "argument_quality_warnings": report.get("argument_quality_warnings", []),
        "timings_ms": report.get("timings_ms", {}),
        "external_http": report.get("external_http"),
        "external_http_request_count": report.get("external_http_request_count", 0),
        "provider_metadata_cache": report.get("provider_metadata_cache"),
        "http_client_reused": report.get("http_client_reused"),
        "cost_usd": native.get("cost_usd"),
        "finish_reason": choices[0].get("finish_reason") if choices else None,
        "data_collection": config.data_collection,
        "provider_error": report.get("provider_error"),
        **({"ollama": report["ollama"]} if "ollama" in report else {}),
        **({"ollama_execution": report["ollama_execution"]} if "ollama_execution" in report else {}),
        **{key: report[key] for key in ("ollama_timeout_seconds", "ollama_timeout", "ollama_request_size",
                                        "attempted_decision", "model_context", "task_resolution",
                                        "normalized_slot_updates", "derived_decision", "actual_ollama_request",
                                        "ollama_prompt_profile", "ollama_generation", "digit_equivalence",
                                        "confirmation_binding", "execution_duplicate_prevention",
                                        "amount_evidence_match", "semantic_validation", "raw_semantic_proposal")
           if key in report},
        **extra,
    }, config.api_key)


app = create_app()
