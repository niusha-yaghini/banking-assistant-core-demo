"""MOCK-only browser identity, distinct from real customer authentication.

Opaque token is server-issued and stored only as a hash; session validity is
checked from PostgreSQL on each request. Losing the cookie loses demo access.
"""
import logging
from app.v3.application.ports.storage import StorageUnavailable

logger = logging.getLogger("uvicorn.error")

from datetime import datetime, timezone, timedelta
from app.v3.domain.security.context import AccessDenied, Session
from app.v3.application.ports.identity import DemoDirectory
from hashlib import sha256
from app.v3.domain.banking.access import PERMISSION as MOCK_BANKING_PERMISSION

COOKIE = 'niusha_v3_demo'
PERMISSIONS = frozenset({'conversation.read','conversation.write'})

class ConversationService:
    def __init__(self, settings, repository, directory: DemoDirectory | None):
        if (settings.banking_provider == 'omidbank') != (directory is not None):
            raise StorageUnavailable('BANKING_PROVIDER_MISMATCH')
        self.settings = settings
        self.repo = repository
        self.directory = directory

    async def identify(self, token):
        if not token:
            return None
        remote = self.directory is not None
        resolve = self.repo.resolve_bank_identity if remote else self.repo.resolve_identity
        row = await resolve(token)
        if not row or (remote and not self.directory.recognizes(row['customer_id'])):
            return None
        financial_permissions=frozenset({'mock_banking.prepare','mock_banking.confirm','mock_banking.reset'}) if self.settings.financial_workflows_enabled else frozenset()
        if remote and financial_permissions:
            financial_permissions=frozenset({'mock_banking.prepare','omidbank.confirm'})
        return Session(session_id='demo-session-'+sha256(token.encode()).hexdigest(),
                       customer_id=row['customer_id'], environment='MOCK', authenticated=True,
                       permissions=PERMISSIONS | (MOCK_BANKING_PERMISSION if self.settings.mock_banking_enabled else frozenset()) | financial_permissions,
                       expires_at=row['expires_at'])

    async def issue_bank(self, username=None, previous=None):
        if self.directory is None:
            raise AccessDenied('ACCESS_DENIED')
        customer = await self.directory.authenticate(username or self.settings.default_demo_user)
        try:
            expires = datetime.now(timezone.utc) + timedelta(days=self.settings.demo_identity_days)
            return await self.repo.issue_bank_identity(customer, expires, previous)
        except Exception as exc:
            logger.warning('DEMO_SESSION_FAILED stage=session_storage error_type=%s', type(exc).__name__)
            if isinstance(exc, AccessDenied):
                raise
            raise StorageUnavailable('BANK_DEMO_SESSION_FAILED') from None

    def profiles(self, session, *, masked=False):
        if self.directory is None:
            return {'users': [], 'active': None}
        return self.directory.profiles(session.customer_id if session else None, masked=masked)

    async def issue(self):
        expires=datetime.now(timezone.utc)+timedelta(days=self.settings.demo_identity_days)
        token,_=await self.repo.issue_identity(expires)
        return token

    async def bind(self, session, conversation_id):
        # Ownership is checked before a context can be bound.
        conv=await self.repo.get(session,conversation_id)
        return conv,session.bind_conversation(conv.scope)
