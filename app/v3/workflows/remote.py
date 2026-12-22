"""OmidBank workflow-first preparation, independent approval and reconciliation."""
import logging
from secrets import compare_digest, token_hex
from uuid import uuid4

from psycopg.types.json import Jsonb
from ..banking.omidbank.workflow_bank import WorkflowBank
from ..banking.omidbank.dispatch import RemoteDispatch
from ..banking.omidbank.confirmed_transfer import final_payload
from ..banking.omidbank.financial_client import OutcomeUnknown
from ..banking.omidbank.receipt_lookup import lookup_receipt
from app.v3.domain.security.context import AccessDenied
from app.v3.application.ports.storage import StorageUnavailable, VersionConflict
from app.v3.domain.financial.contracts import BatchPlan, BalanceCondition, Plan, RemoteConfirm, OtpRequest, parse_plan
from app.v3.domain.financial.domain import Rejected, digest, authorize
from .service import FinancialWorkflowService, binding, public, now, resolve_queued_step

logger = logging.getLogger('uvicorn.error')
UNRESOLVED = ('DISPATCHING', 'UNKNOWN')
EMPTY_BANK = {'generation': 1, 'bank_revision': 0, 'remote': True}


class OmidBankWorkflow(FinancialWorkflowService):
    def __init__(self, repo, reader):
        super().__init__(repo, WorkflowBank(reader))
        self.dispatch = RemoteDispatch(repo)

    def _can_confirm(self, context):
        return 'omidbank.confirm' in context.permissions

    def _enabled(self, context, *, confirm=False):
        if self.repo.settings.banking_provider != 'omidbank' or not self.repo.settings.financial_workflows_enabled:
            raise AccessDenied('ACCESS_DENIED')
        authorize(context)
        if confirm:
            context.require_access(context.scope, permissions=frozenset({'omidbank.confirm'}))

    async def reset_mock(self, context, expected_version):
        raise AccessDenied('ACCESS_DENIED')

    async def _prepare_quote(self, plan, bank, context, sequence_tail=None):
        if isinstance(plan,BatchPlan):
            return {'missing': []}, 'WAITING_INPUT', 'SEPARATE_CONFIRMATIONS_REQUIRED'
        if plan.kind == 'REGISTER_DESTINATION':
            return {'missing': []}, 'FAILED', 'UNSUPPORTED_DESTINATION_REGISTRATION'
        if plan.kind == 'PAY_INSTALLMENT' and bank['workflow_data']['unavailable']:
            raise StorageUnavailable('OMIDBANK_INCOMPLETE_SCHEDULE')
        if plan.transfer_method == 'INTERBANK' and not plan.rail and not plan.balance_condition:
            return {'missing': ['rail']}, 'WAITING_INPUT', None
        if plan.kind == 'TRANSFER' and not plan.transfer_method:
            raise Rejected('TRANSFER_METHOD_REQUIRED')
        q, status, error = self._quote(plan, bank, context, sequence_tail)
        if plan.transfer_method == 'INTERBANK' and not plan.rail and status!='FAILED':
            return {**q,'missing':['rail']}, 'WAITING_INPUT', error
        if status != 'AWAITING_CONFIRMATION':
            return q, status, 'CONDITION_NOT_MET' if status == 'FAILED' and not error else error
        try:
            if plan.kind == 'PAY_INSTALLMENT':
                q, _ = await self.bank.enrich(context, plan, q, bank, None)
            else:
                async with self.bank.session(context) as client:
                    q, _ = await self.bank.enrich(context, plan, q, bank, client)
            return q, status, None
        except Rejected as exc:
            return {'missing': []}, 'WAITING_INPUT', str(exc)
        except OutcomeUnknown:
            return {'missing': []}, 'WAITING_INPUT', 'DESTINATION_INQUIRY_FAILED'

    async def _create(self, conn, context, state, bank, plan, event_id, request_digest, action, sequence_tail=None):
        if isinstance(plan, BatchPlan):
            # Expand delegated allocations once. Each member receives a fresh
            # independent quote and confirmation after the preceding receipt.
            from app.v3.domain.financial.batch import members_for
            if sequence_tail:
                raise ValueError('NESTED_BATCH')
            members = members_for(plan, bank['data'], bank['workflow_data'], context.customer_id)
            steps = []
            for member in members:
                if member.plan.member_condition or member.plan.balance_condition:
                    raise ValueError('NESTED_CONDITION')
                values = member.plan.model_dump()
                if member.plan.kind == 'TRANSFER' and not member.plan.transfer_method:
                    values['transfer_method'] = 'INTERNAL' if plan.funding else 'UNSELECTED'
                condition = member.condition
                if plan.funding:
                    condition = BalanceCondition(account_id=member.plan.source_account_id, op='GTE',
                        amount_rial=member.plan.amount + plan.funding.reserve_rial)
                steps.append(Plan.model_validate({**values, 'member_condition': condition}))
            plan, *remaining = steps
            sequence_tail = [{'plan': step.model_dump(mode='json')} for step in remaining]
        if plan.kind == 'TRANSFER' and plan.transfer_method is None:
            plan = plan.model_copy(update={'transfer_method': 'UNSELECTED'})
        return await super()._create(conn, context, state, bank, plan, event_id, request_digest,
                                     action, sequence_tail=sequence_tail)

    async def _revise(self, context, state, bank, row, changes):
        if row['plan'].get('member_condition') and changes:
            allowed = {'description'}
            if row['plan'].get('transfer_method') == 'UNSELECTED':
                allowed.add('transfer_method')
            if row['plan'].get('transfer_method') == 'INTERBANK' and not row['plan'].get('rail'):
                allowed.add('rail')
            if not set(changes) <= allowed:
                raise VersionConflict('CONDITION_DEPENDENCY_CHANGED')
        plan, rev, expiry, *_ = self._revision(context, state, bank, row, changes)
        q, status, error = await self._prepare_quote(plan, bank, context, row.get('sequence_tail'))
        challenge = token_hex(16) if status == 'AWAITING_CONFIRMATION' else None
        signature = binding(context, row['operation_id'], rev, plan, q, bank, state.version+1, expiry)
        return plan, rev, expiry, q, status, error, challenge, signature

    async def _state_only(self, conn, context):
        await self.repo._get(conn, context.scope, lock=True)
        return await self.repo._state(conn, context.scope)

    async def list(self, context):
        self._enabled(context)
        async with self.repo.connection() as conn:
            state = await self._state_only(conn, context)
            rows = await (await conn.execute("""
                SELECT * FROM niusha_v3.financial_operations WHERE customer_id=%s AND conversation_id=%s
                ORDER BY (status IN ('UNKNOWN','DISPATCHING')) DESC,created_at DESC LIMIT 100""",
                self._args(context))).fetchall()
            return {'items': [public(r, EMPTY_BANK, state, include_challenge=False, include_step=False)
                              for r in rows], 'expected_version': state.version}

    async def _trusted(self, conn, context, operation_id, body):
        self._enabled(context, confirm=True)
        state = await self._state_only(conn, context)
        row = await self._operation(conn, context, operation_id)
        self._check_state(state, body.expected_version)
        if (row['status'] != 'AWAITING_CONFIRMATION' or row['revision'] != body.revision
                or row['state_version'] != state.version or row['expires_at'] <= now()
                or not row['challenge'] or not compare_digest(row['challenge'], body.challenge)
                or not compare_digest(row['digest'], body.digest)):
            raise VersionConflict('INVALID_CONFIRMATION')
        plan = parse_plan(row['plan'])
        if not compare_digest(row['digest'], binding(context, operation_id, body.revision, plan,
                              row['quote'], EMPTY_BANK, state.version, row['expires_at'])):
            raise VersionConflict('INVALID_CONFIRMATION_BINDING')
        return state, row, plan

    async def _recheck(self, conn, context, row, plan, client, *, reserved=False):
        bank = await self.bank.load(conn, context)
        q, status, _ = self._quote(plan, bank, context, row['sequence_tail'])
        if status != 'AWAITING_CONFIRMATION':
            raise VersionConflict('REQUOTE_REQUIRED')
        try:
            fresh, inquiry = await self.bank.enrich(context, plan, q, bank, client, reserved=reserved)
        except (Rejected, OutcomeUnknown):
            raise VersionConflict('REQUOTE_REQUIRED') from None
        if fresh != row['quote'] or row['expires_at'] <= now():
            raise VersionConflict('REQUOTE_REQUIRED')
        # A profile switch revokes the old cookie even if already in flight.
        session = await (await conn.execute("""
            SELECT 1 FROM niusha_v3.bank_demo_sessions WHERE customer_id=%s AND token_hash=%s
            AND expires_at>clock_timestamp() FOR SHARE""",
            (context.customer_id, context.session_id.removeprefix('demo-session-')))).fetchone()
        if not session:
            raise AccessDenied('ACCESS_DENIED')
        return bank, inquiry

    async def _invalidate(self, conn, context, state, row):
        # Commit the revocation even when the changed terms later revert.
        row = await (await conn.execute("""
            UPDATE niusha_v3.financial_operations SET status='WAITING_INPUT',challenge=NULL,
            otp_digest=NULL,otp_expires_at=NULL,error_code='REQUOTE_REQUIRED',updated_at=now()
            WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s RETURNING *""",
            (*self._args(context), row['operation_id']))).fetchone()
        state = await self._state_event(conn, context, state, row, 'REQUOTE_REQUIRED')
        return public(row, EMPTY_BANK, state, include_step=False)

    async def issue_otp(self, context, operation_id, body):
        body = OtpRequest.model_validate(body.model_dump())
        async with self.repo.connection() as conn:
            state, row, plan = await self._trusted(conn, context, operation_id, body)
            if row.get('otp_digest'):
                raise VersionConflict('OTP_ALREADY_ISSUED')
            if not row['quote'].get('otp_required'):
                raise VersionConflict('OTP_NOT_REQUIRED')
            async with self.bank.session(context) as client:
                try:
                    bank, inquiry = await self._recheck(conn, context, row, plan, client)
                except VersionConflict:
                    return await self._invalidate(conn, context, state, row)
                try:
                    expiry = await self.bank.issue(context, row, plan, bank, client, inquiry)
                except (Rejected, OutcomeUnknown, ValueError):
                    raise VersionConflict('OTP_UNAVAILABLE') from None
            # Persist just the challenge binding, never a bank reference or OTP.
            await conn.execute("""UPDATE niusha_v3.financial_operations SET otp_digest=%s,
                otp_expires_at=%s WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s""",
                (row['digest'], expiry, *self._args(context), operation_id))
            return {'synthetic': True, 'operation_id': operation_id, 'revision': row['revision'],
                    'expires_at': expiry}

    async def change(self, context, operation_id, body, action):
        if action != 'CONFIRM':
            return await super().change(context, operation_id, body, action)
        self._enabled(context, confirm=True)
        body = RemoteConfirm.model_validate(body.model_dump())
        event_digest = digest([operation_id, body.revision, body.digest, body.expected_version, body.action])
        from contextlib import AsyncExitStack
        async with AsyncExitStack() as stack:
            async with self.repo.connection() as conn:
                await self._state_only(conn, context)
                prior = await self._prior(conn, context, body.client_event_id, event_digest, action)
                if prior is None:
                    state, row, plan = await self._trusted(conn, context, operation_id, body)
                    await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (context.customer_id,))
                    pending = await (await conn.execute("""
                        SELECT 1 FROM niusha_v3.remote_dispatch WHERE customer_id=%s
                        AND status IN ('DISPATCHING','ACKNOWLEDGED','UNKNOWN') LIMIT 1""",
                        (context.customer_id,))).fetchone()
                    if pending:
                        raise VersionConflict('RECONCILIATION_REQUIRED')
                    grant = self.bank.grant(context, row)
                    if row['quote']['otp_required'] and (not grant or row['otp_digest'] != row['digest']):
                        raise VersionConflict('OTP_SESSION_EXPIRED')
                    client = await stack.enter_async_context(self.bank.session(context, grant and grant['headers']))
                    try:
                        bank, _ = await self._recheck(conn, context, row, plan, client, reserved=bool(grant))
                    except VersionConflict:
                        return await self._invalidate(conn, context, state, row)
                    if grant and grant['expires_at'] <= now():
                        raise VersionConflict('OTP_SESSION_EXPIRED')
                    operation, payload, guard = final_payload(plan, row['quote'], bank, body, grant and grant['step'])
                    tracking = await self.dispatch.reserve(conn, context, row, client, operation, payload, guard)
                    consumed = await (await conn.execute("""
                        UPDATE niusha_v3.financial_operations SET status='DISPATCHING',challenge=NULL,
                        updated_at=now() WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s
                        RETURNING *""", (*self._args(context), operation_id))).fetchone()
                    await self._event(conn, context, body.client_event_id, event_digest, action, consumed)
                    await self._state_event(conn, context, state, consumed, 'DISPATCHING')
            # Exiting the connection commits the consumed challenge and reservation.
            if prior is None:
                await self.dispatch.send(context, tracking, client, operation, payload, guard)
        return await self.get(context, operation_id)

    async def get(self, context, operation_id):
        self._enabled(context)
        async with self.repo.connection() as conn:
            state = await self._state_only(conn, context)
            row = await self._operation(conn, context, operation_id)
            if row['status'] in UNRESOLVED and not state.active_run_ref:
                row, state = await self._reconcile(conn, context, state, row)
            bank = EMPTY_BANK
            if row['status'] in ('WAITING_INPUT','AWAITING_CONFIRMATION'):
                bank = await self.bank.load(conn, context)
            result = public(row, bank, state, include_challenge='omidbank.confirm' in context.permissions)
            grant = self.bank.grant(context, row)
            if row.get('otp_digest') and not grant and result.get('confirmable'):
                result.update(otp_status='EXPIRED',needs_revision=True)
            if grant and result.get('confirmable') and row.get('otp_digest')==row['digest']:
                result.update(otp_status='ISSUED', otp_expires_at=grant['expires_at'])
            return result

    async def _reconcile(self, conn, context, state, row):
        key = (*self._args(context), row['operation_id'])
        journal = await (await conn.execute("""
            SELECT * FROM niusha_v3.remote_dispatch WHERE customer_id=%s AND conversation_id=%s
            AND operation_id=%s FOR UPDATE""", key)).fetchone()
        if not journal:
            raise StorageUnavailable('DISPATCH_MISSING')
        try:
            status, details = await lookup_receipt(self.repo.settings, context, journal, row['quote']['amount_rial'])
        except (StorageUnavailable, ValueError, TypeError, KeyError) as exc:
            logger.warning('OMIDBANK_RECONCILIATION_FAILED error_type=%s', type(exc).__name__)
            status, details = 'UNKNOWN', None
        if status == 'UNKNOWN' and row['status'] == status:
            return row, state
        receipt = None
        error = 'RECONCILIATION_REQUIRED' if status == 'UNKNOWN' else 'BANK_REJECTED'
        if status == 'SUCCEEDED':
            receipt = {**details, 'operation_id': row['operation_id'], 'kind': row['plan']['kind'],
                       'status': status, 'synthetic': True, 'quote': row['quote']}
            error = None
        await conn.execute("""UPDATE niusha_v3.remote_dispatch SET status=%s,
            transaction_id=coalesce(%s,transaction_id),updated_at=now()
            WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s""",
            (status, details and details['transaction_id'], *key))
        row = await (await conn.execute("""UPDATE niusha_v3.financial_operations
            SET status=%s,receipt=%s,error_code=%s,updated_at=now()
            WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s RETURNING *""",
            (status, Jsonb(receipt) if receipt else None, error, *key))).fetchone()
        state = await self._state_event(conn, context, state, row, 'RECONCILED')
        following = None
        if receipt and row['sequence_tail']:
            try:
                async with conn.transaction():
                    bank = await self.bank.load(conn, context)
                    first, *tail = row['sequence_tail']
                    if first.get('source_from_previous') == 'DESTINATION' and not row['plan'].get('destination_account_id'):
                        raise Rejected('UNAVAILABLE_DEPENDENCY')
                    plan = resolve_queued_step(first, row, bank, context.customer_id)
                    following = await self._create(conn, context, state.model_copy(update={'version':state.version+3}),
                        bank, plan, uuid4().hex, digest(first), 'PREPARE', sequence_tail=tail)
            except (ValueError, AccessDenied, StorageUnavailable, VersionConflict, OutcomeUnknown) as exc:
                logger.warning('OMIDBANK_SEQUENCE_STOPPED error_type=%s', type(exc).__name__)
                following = None
            row = await (await conn.execute("""UPDATE niusha_v3.financial_operations
                SET next_operation_id=%s,error_code=%s WHERE customer_id=%s AND conversation_id=%s
                AND operation_id=%s RETURNING *""", (following and following['operation_id'],
                None if following else 'SEQUENCE_STOPPED', *key))).fetchone()
        state = await self._terminal_history(conn, context, state, row, 'CONFIRM', following)
        return row, state
