"""Bind one reader and workflow to each store, including CLI construction."""
from functools import cached_property

from app.v3.application.ports.storage import StorageUnavailable
from app.v3.persistence.conversations import ConversationStore, SCHEMA_VERSION, session_owner
from .banking import build_banking_provider, build_workflow


class PostgresRepository(ConversationStore):
    def __init__(self, settings):
        super().__init__(settings, load_snapshot=self._interaction_snapshot,
                         prepare_draft=self._prepare_draft)

    @cached_property
    def banking(self):
        if not self.settings.mock_banking_enabled:
            raise StorageUnavailable("BANKING_DISABLED")
        return build_banking_provider(self)

    @cached_property
    def workflow(self):
        if not self.settings.financial_workflows_enabled:
            raise StorageUnavailable("FINANCIAL_WORKFLOWS_DISABLED")
        return build_workflow(self, self.banking)

    async def _interaction_snapshot(self, conn, context):
        return await self.banking.interaction_snapshot(conn, context)

    async def _prepare_draft(self, conn, context, state, run, plan, *, argument_diagnostics):
        return await self.workflow.prepare_for_run(conn, context, state, run, plan,
                                                   argument_diagnostics=argument_diagnostics)
