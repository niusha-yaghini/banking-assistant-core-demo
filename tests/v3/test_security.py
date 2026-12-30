from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.v3.application.contracts import ConversationScope
from app.v3.domain.security.context import AccessDenied, Session

NOW = datetime(2026, 12, 7, 12, tzinfo=timezone.utc)
SCOPE = ConversationScope(customer_id="CUSTOMER-1", conversation_id="CONV-1")


def principal(**overrides):
    values = dict(session_id="SESSION-1", customer_id="CUSTOMER-1", environment="MOCK",
                  authenticated=True, expires_at=NOW + timedelta(minutes=10), permissions={"accounts.read"})
    return Session(**(values | overrides))


def test_backend_binding_and_permission_check():
    context = principal().bind_conversation(SCOPE, now=NOW)
    context.require_access(SCOPE, permissions=frozenset({"accounts.read"}), now=NOW)
    assert context.scope == SCOPE
    assert not hasattr(context, "bind_conversation")
    with pytest.raises(AccessDenied, match="ACCESS_DENIED"):
        context.require_access(SCOPE, permissions=frozenset({"transfers.execute"}), now=NOW)


@pytest.mark.parametrize("scope", [ConversationScope(customer_id="CUSTOMER-2", conversation_id="CONV-1"),
                                    ConversationScope(customer_id="CUSTOMER-1", conversation_id="CONV-2")])
def test_context_cannot_access_another_customer_or_chat(scope):
    context = principal().bind_conversation(SCOPE, now=NOW)
    with pytest.raises(AccessDenied, match="ACCESS_DENIED"):
        context.require_access(scope, now=NOW)


def test_foreign_customer_cannot_bind():
    scope = ConversationScope(customer_id="CUSTOMER-2", conversation_id="CONV-2")
    with pytest.raises(AccessDenied):
        principal().bind_conversation(scope, now=NOW)


@pytest.mark.parametrize("overrides", [{"authenticated": False}, {"expires_at": NOW}])
def test_unauthenticated_or_expired_session_cannot_bind(overrides):
    with pytest.raises(AccessDenied):
        principal(**overrides).bind_conversation(SCOPE, now=NOW)


def test_bound_context_expires_and_cannot_gain_permissions():
    context = principal().bind_conversation(SCOPE, now=NOW)
    with pytest.raises(AccessDenied):
        context.require_access(SCOPE, now=context.expires_at)
    with pytest.raises(ValidationError):
        context.permissions = frozenset({"transfers.execute"})
    with pytest.raises(ValidationError):
        principal(authenticated="true")
