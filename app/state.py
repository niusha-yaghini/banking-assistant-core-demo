from dataclasses import dataclass, field
from threading import Lock
from uuid import uuid4

from pydantic import JsonValue

from .contracts import ChatMessage, MessageSubmission, ToolSelection, UserRequest, WorkingState
from .rule_based_processor import FAILED_REPLY, process_request


@dataclass
class SessionState:
    working_state: WorkingState
    messages: list[ChatMessage] = field(default_factory=list)
    latest_request: UserRequest | None = None
    latest_request_index: int = 0
    tools_history: list[ToolSelection] = field(default_factory=list)
    experiment: JsonValue = None


class SessionNotFound(Exception):
    pass


class SessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, SessionState] = {}
        self._lock = Lock()

    def create(self) -> SessionState:
        session_id = f"SESSION_{uuid4().hex}"
        state = SessionState(WorkingState(session_id=session_id))
        with self._lock:
            self._sessions[session_id] = state
        return state

    def get(self, session_id: str) -> SessionState:
        with self._lock:
            return self._get_session(session_id)

    def _get_session(self, session_id: str) -> SessionState:
        try:
            return self._sessions[session_id]
        except KeyError as error:
            raise SessionNotFound(session_id) from error

    def submit(self, session_id: str, submission: MessageSubmission) -> SessionState:
        with self._lock:
            current = self._get_session(session_id)
            request = UserRequest(request_id=f"REQ_{uuid4().hex}", message=submission.message)
            messages = [*current.messages, ChatMessage(role="user", content=request.message)]
            request_index = len(current.messages)
            task = process_request(request, task_id=f"TASK_{uuid4().hex}")
            selection = ToolSelection(
                request_id=request.request_id, task_id=task.task_id,
                selected_tool=task.tool, status=task.status,
            )
            working_state = WorkingState(
                session_id=session_id,
                state_version=current.working_state.state_version + 1,
                active_task_id=task.task_id,
                tasks={**current.working_state.tasks, task.task_id: task},
            )
            messages.append(ChatMessage(role="assistant", content=task.tool or FAILED_REPLY))
            # Publish the whole turn together so readers see a consistent snapshot.
            state = SessionState(
                working_state=working_state,
                messages=messages,
                latest_request=request,
                latest_request_index=request_index,
                tools_history=[*current.tools_history, selection],
                experiment=current.experiment,
            )
            self._sessions[session_id] = state
            return state

    def reset(self, session_id: str) -> SessionState:
        with self._lock:
            current = self._get_session(session_id)
            state = SessionState(WorkingState(session_id=current.working_state.session_id))
            self._sessions[session_id] = state
            return state
