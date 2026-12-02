from copy import deepcopy

from .contracts import ChatMessage, PlannerInput, RequestToolHistory, ToolDefinition
from .state import SessionState
from .tools_catalog import TOOLS_CATALOG


class ContextBuilder:
    def __init__(self, catalog: tuple[ToolDefinition, ...] = TOOLS_CATALOG):
        self._catalog = catalog

    def build(self, session: SessionState) -> PlannerInput:
        # Keep the output detached from the session and shared catalog.
        return PlannerInput(
            user_request=deepcopy(session.latest_request),
            chat_history=deepcopy(self._select_history(session)),
            state=session.state.model_copy(deep=True),
            tools_catalog=[tool.model_copy(deep=True) for tool in self._catalog],
            tools_history=deepcopy(self._select_tools_history(session)),
            experiment=deepcopy(session.experiment),
        )

    def _select_history(self, session: SessionState) -> list[ChatMessage]:
        end = session.latest_request_index
        return session.messages[max(0, end - 3):end]

    def _select_tools_history(self, session: SessionState) -> list[RequestToolHistory]:
        if session.latest_request is None:
            return []
        return [
            record for record in session.tools_history
            if record.request_id == session.latest_request.request_id
        ]
