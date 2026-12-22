"""MOCK-only browser identity, distinct from real customer authentication.

Opaque token is server-issued and stored only as a hash; session validity is
checked from PostgreSQL on each request. Losing the cookie loses demo access.
"""
import logging
from app.v3.application.ports.storage import StorageUnavailable

logger = logging.getLogger("uvicorn.error")

from datetime import datetime, timezone, timedelta
from app.v3.domain.security.context import Session
from hashlib import sha256
from app.v3.domain.banking.access import PERMISSION as MOCK_BANKING_PERMISSION

COOKIE = 'niusha_v3_demo'
PERMISSIONS = frozenset({'conversation.read','conversation.write'})

class ConversationService:
    def __init__(self, runtime):
        self.runtime=runtime
        self.repo=runtime.storage.repository

    async def identify(self, token):
        remote=self.runtime.settings.banking_provider=='omidbank'
        row=await (self.repo.resolve_bank_identity(token) if remote else self.repo.resolve_identity(token)) if token else None
        if row and remote:
            from ..banking.omidbank.identity import for_owner
            try: for_owner(self.runtime.settings,row['customer_id'])
            except PermissionError: return None
        if not row:
            return None
        financial_permissions=frozenset({'mock_banking.prepare','mock_banking.confirm','mock_banking.reset'}) if self.runtime.settings.financial_workflows_enabled else frozenset()
        if remote and financial_permissions:
            financial_permissions=frozenset({'mock_banking.prepare','omidbank.confirm'})
        return Session(session_id='demo-session-'+sha256(token.encode()).hexdigest(),
                       customer_id=row['customer_id'], environment='MOCK', authenticated=True,
                       permissions=PERMISSIONS | (MOCK_BANKING_PERMISSION if self.runtime.settings.mock_banking_enabled else frozenset()) | financial_permissions,
                       expires_at=row['expires_at'])

    async def issue_bank(self, username=None, previous=None):
        from ..banking.omidbank.identity import identities,owner
        from ..banking.omidbank.client import Client
        from app.v3.domain.security.context import AccessDenied
        settings=self.runtime.settings
        identity=identities(settings).get(username or settings.default_demo_user)
        if not identity: raise AccessDenied('ACCESS_DENIED')
        stage='bank_login'
        try:
            async with Client(settings,identity) as bank:
                stage='customer_info'
                profile=await bank.call('get_customer_info',{'nationalCode':identity['national_code']})
                stage='identity_verification'
                if not isinstance(profile,dict) or profile.get('nationalCode')!=identity['national_code']:
                    raise AccessDenied('ACCESS_DENIED')
            stage='session_storage'
            expires=datetime.now(timezone.utc)+timedelta(days=settings.demo_identity_days)
            return await self.repo.issue_bank_identity(owner(identity),expires,previous)
        except Exception as exc:
            logger.warning('DEMO_SESSION_FAILED stage=%s error_type=%s',stage,type(exc).__name__)
            if isinstance(exc,AccessDenied): raise
            raise StorageUnavailable('BANK_DEMO_SESSION_FAILED') from None

    async def issue(self):
        expires=datetime.now(timezone.utc)+timedelta(days=self.runtime.settings.demo_identity_days)
        token,_=await self.repo.issue_identity(expires)
        return token

    async def bind(self, session, conversation_id):
        # Ownership is checked before a context can be bound.
        conv=await self.repo.get(session,conversation_id)
        return conv,session.bind_conversation(conv.scope)
