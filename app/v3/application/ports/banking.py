"""Read-only bank adapter boundary. No model or database dependency."""
from typing import Protocol
from app.v3.domain.security.context import SecurityContext


class BankingReader(Protocol):
    async def snapshot(self, context: SecurityContext) -> dict:
        """Return the authorized, versioned MOCK snapshot for this owner."""
        ...

    async def read(self, context: SecurityContext, entity: str, *,
                   account_id: str | None = None, loan_id: str | None = None) -> dict:
        ...


class LocalTransactionalBank(Protocol):
    """Legacy atomic database boundary, not a remote payment contract.

    The caller owns the transaction and confirmation/revision checks. Remote
    effects require a separate durable dispatch/reconciliation contract.
    """
    async def load(self, conn, context: SecurityContext, *, lock: bool = False) -> dict: ...
    async def commit_effect(self, conn, context: SecurityContext, bank: dict,
                            data: dict, metadata: dict, revision: int) -> None: ...
    async def reset(self, conn, context: SecurityContext, today) -> None: ...
