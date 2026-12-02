from copy import deepcopy
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from threading import Lock
from time import perf_counter
from uuid import uuid4

from pydantic import JsonValue, ValidationError

from .contracts import (
    ChatMessage, ConfirmTask, InferenceInspection, MessageSubmission, RequestToolHistory, SimplifiedTransferSlots, State,
    ToolCallRecord, ToolName, UserRequest,
)
from .development_trace import TRACE_LIMIT, TurnTrace
from .profiling import elapsed_ms, measure
from .simulated_executor import SimulationFailure, simulate
from .task_policy import TaskProposalError, apply_proposal


@dataclass
class SessionState:
    session_id: str
    state: State = field(default_factory=State)
    messages: list[ChatMessage] = field(default_factory=list)
    latest_request: UserRequest | None = None
    latest_request_index: int = 0
    tools_history: list[RequestToolHistory] = field(default_factory=list)
    experiment: JsonValue = None
    inference: InferenceInspection | None = None
    acknowledged_synthetic: bool = False
    development_trace: TurnTrace | None = None

    def stage_request(self, request: UserRequest) -> "SessionState":
        return replace(
            self,
            messages=[*self.messages, ChatMessage(role="user", content=request.message)],
            latest_request=request,
            latest_request_index=len(self.messages),
            tools_history=[
                *self.tools_history,
                RequestToolHistory(request_id=request.request_id, text=request.message),
            ],
        )


class SessionNotFound(Exception):
    pass


class SessionConflict(Exception):
    pass


def append_call(
    history: RequestToolHistory, tool: ToolName, arguments: dict[str, JsonValue],
    result: dict[str, JsonValue] | None = None,
) -> RequestToolHistory:
    call = ToolCallRecord.model_validate({
        "call_id": f"CALL_{uuid4().hex}",
        "step": len(history.tool_calls) + 1,
        "tool": tool,
        "arguments": arguments,
        "status": "selected" if result is None else "success" if result["status"] == "SUCCESS" else "failed",
        "result": result,
    })
    return history.model_copy(update={"tool_calls": [*history.tool_calls, call]})


class SessionStore:
    def __init__(
        self, plan: Callable[[SessionState], InferenceInspection], *,
        confirmation_enabled: bool = False, robust_interaction: bool = False, method_recovery: bool = False,
    ) -> None:
        self._plan = plan
        self._confirmation_enabled = confirmation_enabled
        self._robust_interaction = robust_interaction
        self._method_recovery = method_recovery
        self._sessions: dict[str, SessionState] = {}
        self._in_flight: set[str] = set()
        self._traces: dict[str, list[TurnTrace]] = {}
        self._attempt_numbers: dict[str, int] = {}
        self._lock = Lock()

    def create(self) -> SessionState:
        session_id = f"SESSION_{uuid4().hex}"
        state = SessionState(session_id=session_id)
        with self._lock:
            self._sessions[session_id] = state
        return state

    def get(self, session_id: str) -> SessionState:
        with self._lock:
            return self._get_session(session_id)

    def list_traces(self, session_id: str) -> list[dict]:
        with self._lock:
            self._get_session(session_id)
            return [trace.summary() for trace in self._traces.get(session_id, ())]

    def get_trace(self, session_id: str, request_id: str) -> dict | None:
        with self._lock:
            self._get_session(session_id)
            for trace in self._traces.get(session_id, ()):
                if trace.request_id == request_id:
                    return {**trace.summary(), "sections": deepcopy(trace.sections)}
        return None

    def latest_llm_io(self, session_id: str) -> dict | None:
        with self._lock:
            self._get_session(session_id)
            traces = self._traces.get(session_id)
            return traces[-1].latest_io() if traces else None

    def _new_trace(self, session_id: str) -> TurnTrace:
        number = self._attempt_numbers.get(session_id, 0) + 1
        self._attempt_numbers[session_id] = number
        return TurnTrace(f"REQ_{uuid4().hex}", number)

    def _retain_trace(self, session_id: str, trace: TurnTrace) -> None:
        traces = self._traces.setdefault(session_id, [])
        traces.append(trace)
        traces.sort(key=lambda item: item.number)
        del traces[:-TRACE_LIMIT]
        for previous in traces[:-1]:
            previous.exact_io.clear()

    def record_invalid_submission(self, session_id: str, reply: str) -> None:
        with self._lock:
            if (session := self._sessions.get(session_id)) is None:
                return
            trace = self._new_trace(session_id)
            trace.finish(session.state, session.state, reply=reply, diagnostics={
                "validation_failure": {"stage": "submission_validation", "category": "invalid_submission"},
            })
            self._retain_trace(session_id, trace)

    def get_tools_history(self, session_id: str) -> list[RequestToolHistory]:
        return deepcopy(self.get(session_id).tools_history)

    def get_tool_calls(self, session_id: str, request_id: str) -> list[ToolCallRecord]:
        session = self.get(session_id)
        index = self._history_index(session, request_id)
        return deepcopy(session.tools_history[index].tool_calls)

    def append_tool_call(
        self, session_id: str, request_id: str, tool: ToolName, arguments: dict[str, JsonValue]
    ) -> ToolCallRecord:
        with self._lock:
            current = self._get_session(session_id)
            index = self._history_index(current, request_id)
            history = current.tools_history.copy()
            history[index] = append_call(history[index], tool, arguments)
            self._sessions[session_id] = replace(current, tools_history=history)
            return history[index].tool_calls[-1].model_copy(deep=True)

    @staticmethod
    def _history_index(session: SessionState, request_id: str) -> int:
        for index, entry in enumerate(session.tools_history):
            if entry.request_id == request_id:
                return index
        raise KeyError(request_id)

    def _get_session(self, session_id: str) -> SessionState:
        try:
            return self._sessions[session_id]
        except KeyError as error:
            raise SessionNotFound(session_id) from error

    def submit(
        self, session_id: str, submission: MessageSubmission, *, acknowledge_synthetic: bool = False,
        timings: dict[str, float] | None = None, local_io: bool = False,
    ) -> SessionState:
        if timings is None:
            timings = {}
        started = perf_counter()
        with self._lock:
            current = self._get_session(session_id)
            trace = self._new_trace(session_id)
            trace.local_io_enabled = local_io
            if session_id in self._in_flight:
                reply = "درخواستی برای این گفت‌وگو در حال پردازش است."
                trace.finish(current.state, current.state, reply=reply, diagnostics={
                    "validation_failure": {"stage": "session_staging", "category": "session_in_flight"},
                })
                self._retain_trace(session_id, trace)
                raise SessionConflict(reply)
            request = UserRequest(request_id=trace.request_id, message=submission.message)
            staged = current.stage_request(request)
            staged.development_trace = trace
            staged.acknowledged_synthetic = current.acknowledged_synthetic or acknowledge_synthetic
            self._in_flight.add(session_id)
        timings["session_staging"] = elapsed_ms(started)
        planned = None
        try:
            planned = self._plan(staged)
            with measure(timings, "session_validation"):
                try:
                    inference = InferenceInspection.model_validate(planned.model_dump())
                except ValidationError:
                    raise TaskProposalError("The proposed decision failed validation.") from None
                next_state, reply, selected = apply_proposal(
                    current.state, inference.output, request.request_id, request.message,
                    {tool.name for tool in inference.pre_inference.tools_catalog}, diagnostics=planned.diagnostics,
                    confirmation_enabled=self._confirmation_enabled,
                    robust_interaction=self._robust_interaction,
                    method_recovery=self._method_recovery,
                    latest_reply=current.messages[-1].content if current.messages else None,
                )
                inference.diagnostics.update(planned.diagnostics)
            started = perf_counter()
            with self._lock:
                if self._get_session(session_id) is not current:
                    raise SessionConflict("گفت‌وگو تغییر کرده است. پاسخ این درخواست ثبت نشد.")
                changed = None
                if next_state.version != current.state.version:
                    changed = next(task for task in next_state.tasks if task.state_version == next_state.version)
                result = None
                if isinstance(inference.output.state_update, ConfirmTask):
                    assert changed is not None
                    with measure(timings, "simulated_execution"):
                        try:
                            result = simulate(changed)
                        except SimulationFailure:
                            result = {"status": "FAILED", "execution_mode": "SIMULATED", "tool": changed.tool}
                            if isinstance(changed.slots, SimplifiedTransferSlots):
                                result["transfer_method"] = changed.slots.transfer_method
                    success = result["status"] == "SUCCESS"
                    changed = changed.model_copy(update={"status": "COMPLETED" if success else "EXECUTION_FAILED"})
                    next_state.tasks = [changed if task.task_id == changed.task_id else task for task in next_state.tasks]
                    selected = changed
                    operation = "انتقال وجه" if changed.tool == "money_transfer" else "پرداخت قسط"
                    reply = (f"عملیات آزمایشی {operation} با موفقیت انجام شد." if success
                             else f"عملیات آزمایشی {operation} ناموفق بود.")
                    inference.diagnostics.update(
                        mock_executor_status=result["status"], simulated_tool_result=result,
                        execution_duplicate_prevention="pending_revision_consumed",
                    )
                if changed is not None:
                    inference.committed_task = changed
                    if self._confirmation_enabled:
                        inference.diagnostics.update(
                            task_complete=not changed.missing_slots and not changed.ambiguous_slots,
                            confirmation_status=changed.status, final_task_status=changed.status,
                        )
                if selected is not None:
                    staged.tools_history[-1] = append_call(
                        staged.tools_history[-1], selected.tool, selected.slots.model_dump(), result,
                    )
                staged.messages.append(ChatMessage(role="assistant", content=reply))
                state = replace(staged, state=next_state, inference=inference, development_trace=None)
                if (attempt := inference.diagnostics.get("attempted_decision")) is not None:
                    attempt["status"] = "committed"
                if (validation := inference.diagnostics.get("semantic_validation")) is not None:
                    validation["state_changed"] = next_state.version != current.state.version
                self._sessions[session_id] = state
                timings["session_commit"] = elapsed_ms(started)
                trace.finish(current.state, next_state, inference=inference, reply=reply,
                             diagnostics=inference.diagnostics, timings=timings)
                self._retain_trace(session_id, trace)
                return state
        except Exception as error:
            if isinstance(error, TaskProposalError) and planned is not None:
                error.diagnostics = planned.diagnostics
            diagnostics = dict(getattr(error, "diagnostics", {}))
            if isinstance(error, TaskProposalError):
                diagnostics["validation_failure"] = {
                    "stage": "session_validation", "category": error.category, "field_path": list(error.path),
                }
                if (validation := diagnostics.get("semantic_validation")) is not None:
                    diagnostics["semantic_validation"] = {
                        **validation, "outcome": "rejection", "category": error.category,
                        "accepted_slots": [], "state_changed": False, "confirmation_or_execution_prevented": True,
                    }
            elif not diagnostics.get("validation_failure") and not (diagnostics.get("attempted_decision") or {}).get("stage"):
                diagnostics["validation_failure"] = {
                    "stage": "session_staging" if planned is None else "session_processing",
                    "category": "turn_rejected",
                }
            with self._lock:
                if self._get_session(session_id) is current:
                    trace.finish(current.state, current.state, validated=planned,
                                 reply=getattr(error, "message", "پیام ثبت نشد."),
                                 diagnostics=diagnostics, timings=timings)
                    self._retain_trace(session_id, trace)
            raise
        finally:
            with self._lock:
                self._in_flight.discard(session_id)

    def reset(self, session_id: str) -> SessionState:
        with self._lock:
            self._get_session(session_id)
            state = SessionState(session_id=session_id)
            self._sessions[session_id] = state
            self._traces.pop(session_id, None)
            self._attempt_numbers.pop(session_id, None)
            return state
