from copy import deepcopy
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from threading import Lock
from time import perf_counter
from uuid import uuid4

from pydantic import JsonValue, ValidationError

from .contracts import (
    ChatMessage, InferenceInspection, MessageSubmission, RequestToolHistory, State,
    ToolCallRecord, ToolName, UserRequest,
)
from .profiling import elapsed_ms, measure
from .task_policy import TaskProposalError, apply_proposal
from .tools_catalog import TOOLS_CATALOG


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
    history: RequestToolHistory, tool: ToolName, arguments: dict[str, JsonValue]
) -> RequestToolHistory:
    call = ToolCallRecord.model_validate({
        "call_id": f"CALL_{uuid4().hex}",
        "step": len(history.tool_calls) + 1,
        "tool": tool,
        "arguments": arguments,
        "status": "selected",
        "result": None,
    })
    return history.model_copy(update={"tool_calls": [*history.tool_calls, call]})


class SessionStore:
    def __init__(self, plan: Callable[[SessionState], InferenceInspection]) -> None:
        self._plan = plan
        self._sessions: dict[str, SessionState] = {}
        self._in_flight: set[str] = set()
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
        timings: dict[str, float] | None = None,
    ) -> SessionState:
        if timings is None:
            timings = {}
        started = perf_counter()
        with self._lock:
            current = self._get_session(session_id)
            if session_id in self._in_flight:
                raise SessionConflict("درخواستی برای این گفت‌وگو در حال پردازش است.")
            request = UserRequest(request_id=f"REQ_{uuid4().hex}", message=submission.message)
            staged = current.stage_request(request)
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
                    {tool.name for tool in TOOLS_CATALOG},
                )
                if next_state.version != current.state.version:
                    inference.committed_task = next(task for task in next_state.tasks
                                                     if task.state_version == next_state.version)
            started = perf_counter()
            if selected is not None:
                staged.tools_history[-1] = append_call(
                    staged.tools_history[-1], selected.tool, selected.slots.model_dump()
                )
            staged.messages.append(ChatMessage(role="assistant", content=reply))
            state = replace(
                staged,
                state=next_state,
                inference=inference,
            )
            with self._lock:
                if self._get_session(session_id) is not current:
                    raise SessionConflict("گفت‌وگو تغییر کرده است. پاسخ این درخواست ثبت نشد.")
                if (attempt := inference.diagnostics.get("attempted_decision")) is not None:
                    attempt["status"] = "committed"
                self._sessions[session_id] = state
                timings["session_commit"] = elapsed_ms(started)
                return state
        except TaskProposalError as error:
            if planned is not None:
                error.diagnostics = planned.diagnostics
            raise
        finally:
            with self._lock:
                self._in_flight.discard(session_id)

    def reset(self, session_id: str) -> SessionState:
        with self._lock:
            self._get_session(session_id)
            state = SessionState(session_id=session_id)
            self._sessions[session_id] = state
            return state
