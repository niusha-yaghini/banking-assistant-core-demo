"""Backend-owned identity/scope contract and independent authorization guard.

No authentication service or execution authorization is implemented in M01.
Only a trusted authentication layer may construct a Session and bind the
currently authorized conversation. Neither record is a request body or a
model-facing tool schema.
"""

from datetime import datetime, timezone

from pydantic import AwareDatetime, Field

from ..contracts import ConversationScope, Environment, Identifier, VersionedContract


class AccessDenied(PermissionError):
    """Use a generic public error; do not reveal foreign resource existence."""


def _authorization_time(now: datetime | None) -> datetime:
    current = now if now is not None else datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("Authorization clock must be timezone aware")
    return current


class _Principal(VersionedContract):
    """Shared internal principal fields."""

    session_id: Identifier
    customer_id: Identifier
    environment: Environment
    authenticated: bool = Field(strict=True)
    permissions: frozenset[Identifier] = frozenset()
    expires_at: AwareDatetime


class Session(_Principal):
    """Authenticated principal, independent of the lifetime of a conversation."""

    def bind_conversation(self, scope: ConversationScope, *, now: datetime | None = None) -> "SecurityContext":
        """Trusted navigation only; scope comes from an authorized repository lookup.

        This checks owner and session validity but does not perform that lookup.
        Model tools must use the existing bound context, never rebind it.
        """
        current = _authorization_time(now)
        if not self.authenticated or current >= self.expires_at or self.customer_id != scope.customer_id:
            raise AccessDenied("ACCESS_DENIED")
        return SecurityContext(conversation_id=scope.conversation_id, **self.model_dump())


class SecurityContext(_Principal):
    conversation_id: Identifier

    @property
    def scope(self) -> ConversationScope:
        return ConversationScope(customer_id=self.customer_id, conversation_id=self.conversation_id)

    def require_access(self, scope: ConversationScope, *,
                       permissions: frozenset[str] = frozenset(),
                       now: datetime | None = None) -> None:
        current = _authorization_time(now)
        if (not self.authenticated or current >= self.expires_at
                or self.scope != scope or not permissions.issubset(self.permissions)):
            raise AccessDenied("ACCESS_DENIED")
