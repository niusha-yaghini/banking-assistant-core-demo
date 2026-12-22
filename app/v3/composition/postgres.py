"""Composition root for the V3 conversation store, including CLI construction."""
from app.v3.persistence.conversations import ConversationStore, SCHEMA_VERSION, session_owner
from .banking import build_banking_provider, financial_service


class PostgresRepository(ConversationStore):
    def __init__(self, settings):
        super().__init__(settings, banking_factory=build_banking_provider,
                         workflow_factory=financial_service)
