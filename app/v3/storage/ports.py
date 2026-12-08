"""Storage contracts. Navigation uses a trusted session; chat data uses a bound context."""
from __future__ import annotations
from datetime import datetime
from typing import Protocol
from dataclasses import dataclass

from ..contracts import Conversation, ConversationState, ExecutionEvent, Message, Run, RunStatus
from ..security.context import SecurityContext, Session

class StorageUnavailable(RuntimeError):
    pass

class NotFound(LookupError):
    pass

class VersionConflict(RuntimeError):
    pass

@dataclass(frozen=True)
class Cursor:
    timestamp: datetime
    identifier: str

class ConversationRepository(Protocol):
    async def create(self, session: Session) -> Conversation: ...
    async def list(self, session: Session, limit: int, cursor: Cursor | None = None) -> list[Conversation]: ...
    async def get(self, session: Session, conversation_id: str) -> Conversation: ...
    async def state(self, context: SecurityContext) -> ConversationState: ...
    async def messages(self, context: SecurityContext, limit: int, cursor: Cursor | None = None) -> list[Message]: ...
    async def update_state(self, context: SecurityContext, expected_version: int, state: ConversationState,
                           event: ExecutionEvent) -> ConversationState: ...
    async def accept_message(self, context: SecurityContext, client_message_id: str, content: str,
                             expected_version: int) -> Run: ...
    async def rename(self, context: SecurityContext, title: str, expected_version: int) -> Conversation: ...
    async def get_run(self, context: SecurityContext, run_id: str) -> Run: ...

    async def events(self, context: SecurityContext, *, after: int = 0, limit: int = 100) -> list[ExecutionEvent]: ...
    async def transition_run(self, context: SecurityContext, run_id: str, *, expected_run_version: int,
                             expected_state_version: int, status: RunStatus,
                             assistant_content: str | None = None, termination_reason: str | None = None) -> Run: ...

class DemoIdentityRepository(Protocol):
    async def resolve_identity(self, token: str) -> dict | None: ...
    async def issue_identity(self, expires_at: datetime) -> tuple[str, dict]: ...
