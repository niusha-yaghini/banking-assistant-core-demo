"""Read-only bank adapter boundary. No model or database dependency."""
from typing import Protocol
from ..security.context import SecurityContext


class BankingReader(Protocol):
    async def snapshot(self, context: SecurityContext) -> dict:
        """Return the authorized, versioned MOCK snapshot for this owner."""
        ...

    async def read(self, context: SecurityContext, entity: str, *,
                   account_id: str | None = None, loan_id: str | None = None) -> dict:
        ...
