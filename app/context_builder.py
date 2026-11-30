from copy import deepcopy

from .contracts import ChatMessage, PlannerInput
from .state import SessionState
from .tools_catalog import TOOLS_CATALOG


class ContextBuilder:
    def build(self, session: SessionState) -> PlannerInput:
        # Keep the output detached from the session and shared catalog.
        return PlannerInput(
            user_request=deepcopy(session.latest_request),
            chat_history=deepcopy(self._select_history(session)),
            working_state=session.working_state.model_copy(deep=True),
            tools_catalog=[tool.model_copy() for tool in TOOLS_CATALOG],
            tools_history=deepcopy(session.tools_history),
            experiment=deepcopy(session.experiment),
        )

    def _select_history(self, session: SessionState) -> list[ChatMessage]:
        end = session.latest_request_index
        return session.messages[max(0, end - 3):end]
