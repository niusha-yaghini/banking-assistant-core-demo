"""MOCK-only browser identity, distinct from real customer authentication.

Opaque token is server-issued and stored only as a hash; session validity is
checked from PostgreSQL on each request. Losing the cookie loses demo access.
"""
from datetime import datetime, timezone, timedelta
from ..security.context import Session
from hashlib import sha256
from ..banking.fixtures import PERMISSION as MOCK_BANKING_PERMISSION

COOKIE = 'niusha_v3_demo'
PERMISSIONS = frozenset({'conversation.read','conversation.write'})

class ConversationService:
    def __init__(self, runtime):
        self.runtime=runtime
        self.repo=runtime.storage.repository

    async def identify(self, token):
        row=await self.repo.resolve_identity(token) if token else None
        if not row:
            return None
        financial_permissions=frozenset({'mock_banking.prepare','mock_banking.confirm','mock_banking.reset'}) if self.runtime.settings.financial_workflows_enabled else frozenset()
        return Session(session_id='demo-session-'+sha256(token.encode()).hexdigest(),
                       customer_id=row['customer_id'], environment='MOCK', authenticated=True,
                       permissions=PERMISSIONS | (MOCK_BANKING_PERMISSION if self.runtime.settings.mock_banking_enabled else frozenset()) | financial_permissions,
                       expires_at=row['expires_at'])

    async def issue(self):
        expires=datetime.now(timezone.utc)+timedelta(days=self.runtime.settings.demo_identity_days)
        token,_=await self.repo.issue_identity(expires)
        return token

    async def bind(self, session, conversation_id):
        # Ownership is checked before a context can be bound.
        conv=await self.repo.get(session,conversation_id)
        return conv,session.bind_conversation(conv.scope)
