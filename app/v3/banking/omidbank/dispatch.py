"""Reserve within the confirmation transaction. Only its winner may send once."""
import logging
from .financial_client import FINAL_OPERATIONS
from .financial_contracts import validate_payload
from .identity import owner
from app.v3.domain.security.context import AccessDenied
from app.v3.application.ports.storage import VersionConflict
from app.v3.domain.financial.domain import digest

logger = logging.getLogger('uvicorn.error')


class RemoteDispatch:
    def __init__(self, repository, ledger):
        self.repository = repository
        self.ledger = ledger

    async def reserve(self, conn, context, row, client, operation, payload, guard):
        context.require_access(context.scope, permissions=frozenset({'omidbank.confirm'}))
        if (context.environment != 'MOCK' or self.repository.settings.banking_provider != 'omidbank'
                or owner(client.identity) != context.customer_id or operation not in FINAL_OPERATIONS
                or row['status'] != 'AWAITING_CONFIRMATION' or not row['challenge']
                or bool(guard) != (operation == 'pay_installment')):
            raise AccessDenied('ACCESS_DENIED')
        validate_payload(operation, payload)
        # Bind immutable approved terms, never OTP, card secrets, or session tokens.
        guard_digest = digest(guard) if guard else None
        fingerprint = digest([operation, row['digest'], guard_digest])
        key = (context.customer_id, context.conversation_id, row['operation_id'])
        result = await self.ledger.reserve_dispatch(conn, key, fingerprint, operation, guard_digest)
        if not result:
            raise VersionConflict('DISPATCH_ALREADY_RESERVED')
        return {'operation_ref': row['operation_id'], 'phase_ref': 'FINAL:0', 'payload_digest': fingerprint}

    async def send(self, context, tracking, client, operation, payload, guard):
        try:
            result = await client.financial_call(operation, payload, tracking=tracking, guard=guard)
            tid = str(result['transactionId'])
            if not tid.isascii() or not tid.isdecimal() or not 0 < int(tid) < 2**63:
                raise ValueError()
        except Exception as exc:
            logger.warning('OMIDBANK_DISPATCH_UNCERTAIN operation=%s error_type=%s', operation, type(exc).__name__)
            tid = None
        async with self.repository.connection() as conn:
            key = (context.customer_id, context.conversation_id, tracking['operation_ref'])
            if tid is not None:
                # A concurrent status lookup may have moved DISPATCHING to UNKNOWN.
                # Preserve late evidence, but never overwrite terminal proof or a
                # different transaction reference. ACKNOWLEDGED is not success.
                await self.ledger.acknowledge_dispatch(conn, key, tid)
            else:
                # A transport failure cannot invalidate evidence already recorded.
                await self.ledger.mark_unknown(conn, key)
