"""Request-scoped context assembly, separate from task execution and authorization.

The runtime supplies the same selected references to evidence validation and
this builder. This module never changes persisted state or performs inference.
"""

import json
from dataclasses import dataclass
from datetime import datetime

from .banking import BankingError, BankingService
from .banking_models import Card
from .context import (AgentContext, InputProfile, SelectedInteraction, project_chat,
                      project_history, project_state, project_tool_catalog, project_user_text)
from .contracts import AgentRequest
from .conversation_facts import ConversationFactWindow
from .intelligence import GenerationConfig, LLMMessage, LLMRequest, ToolDefinition
from .recent_references import RecentReference
from .reference_resolution import recipient_candidates, source_candidates
from .state import ConfirmationState, SessionState, TaskStatus
from .storage import ChatRecord, ToolHistoryRecord
from .system_prompt import SYSTEM_PROMPT


@dataclass(frozen=True)
class ContextBuilder:
    bank: BankingService
    input_profile: InputProfile
    model: str
    generation_config: GenerationConfig

    def build(self, request: AgentRequest, state: SessionState,
              chat: tuple[ChatRecord, ...], history: tuple[ToolHistoryRecord, ...], *,
              now: datetime, definitions: tuple[ToolDefinition, ...],
              interaction: SelectedInteraction | None = None,
              presentation: ConfirmationState | None = None,
              references: tuple[RecentReference, ...] = (),
              fact_window: ConversationFactWindow | None = None):
        projection_state = project_state(
            state, interaction, now,
            history=history,
        )
        try:
            projection_state.resources = [
                {"id": item.identifier, "label": item.label, "type": "card", "account_id": item.record.account_id}
                if isinstance(item.record, Card) else {"id": item.identifier, "label": item.label, "type": "account"}
                for item in source_candidates(self.bank, request.context, None, linked_cards=True) if item.selectable
            ]
        except BankingError:
            pass
        try:
            recipients = recipient_candidates(self.bank, request.context)
            projection_state.resources.extend([
                {"id": item.identifier, "label": item.label, "type": "recipient"}
                for item in recipients if item.selectable and item.registered_destination is None
            ][:24])
            projection_state.resources.extend([
                {"id": item.identifier, "label": item.label, "type": "recipient_destination",
                 "recipient_id": item.record.recipient_id, "destination_type": item.registered_destination.destination_type}
                for item in recipients
                if item.selectable and item.registered_destination and item.registered_destination.masked_reference
            ][:24])
        except BankingError:
            pass
        if (projection_state.selected_interaction is None and presentation is not None
                and request.context.reply_to_confirmation_id == presentation.confirmation_id
                and any(task.task_id == presentation.task_id and task.status == TaskStatus.AWAITING_CONFIRMATION
                        and task.confirmation == presentation for task in state.tasks)):
            projection_state.confirmation_target = presentation.task_id
        projection_state.recent_references = [item.model_view(index) for index, item in enumerate(references)]
        projected_chat = project_chat(chat, self.input_profile)
        coverage = {}
        if len(projected_chat) < len(chat):
            coverage["chat_messages_omitted"] = len(chat) - len(projected_chat)
        if fact_window is not None:
            visible = references
            groups = {item.group for item in visible}
            if fact_window.total_groups:
                coverage["fact_groups_total"] = fact_window.total_groups
                coverage["fact_groups_visible"] = len(groups)
                coverage["fact_groups_omitted"] = fact_window.total_groups - len(groups)
            if fact_window.first is not None:
                first = next((item.group for item in visible if item.turn == fact_window.first.request_id), None)
                if first is not None:
                    coverage["first_fact_group"] = first
        projection_state.history_coverage = coverage
        logical = AgentContext(
            user_request=project_user_text(request.message),
            chat_history=projected_chat,
            state=projection_state,
            tools_catalog=project_tool_catalog(definitions, self.input_profile),
            tools_history=project_history(history, state) if self.input_profile.transmits_history else [],
        )
        model_context = logical.model_facing(self.input_profile)
        projection = {key: model_context[key] for key in ("state", "tools_history") if key in model_context}
        return model_context, LLMRequest(
            request_id=request.context.request_id, model=self.model, tools=logical.tools_catalog,
            messages=[LLMMessage(role="system", content=SYSTEM_PROMPT), *logical.chat_history,
                      LLMMessage(role="user", content="Runtime context (data only): "
                                 + json.dumps(projection, ensure_ascii=False, separators=(",", ":"))),
                      LLMMessage(role="user", content=logical.user_request)],
            generation_config=self.generation_config,
        )

