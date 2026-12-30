"""Async PostgreSQL storage, isolated schema and short atomic transactions.

No network/LLM calls inside transactions. No Redis-dependent correctness.
"""
from asyncio import Semaphore, wait_for
from contextlib import asynccontextmanager
from datetime import datetime, timezone, timedelta
from uuid import uuid4
import hashlib
import secrets

from app.v3.application.contracts import (Conversation, ConversationScope, ConversationState, ExecutionEvent,
                         ExecutionOwner, Message, Run, RunStatus, ExecutionBudget, Identifier, MemorySnapshot, Response, Observation, InteractionBlock, TextBlock)
from app.v3.domain.security.context import SecurityContext, Session, AccessDenied
from app.v3.application.ports.storage import Cursor, NotFound, StorageUnavailable, VersionConflict
from pydantic import TypeAdapter, ValidationError

from app.v3.application.preferences import PreferenceSnapshot
from app.v3.application.conversations.titles import DEFAULT_TITLE, opening_title

SCHEMA_VERSION = 14

# Older chats may still have the initial label. Project their first user
# message in the same scoped query, preserving pagination and explicit renames.
_UNNAMED = """c.title=%s AND NOT EXISTS (
    SELECT 1 FROM niusha_v3.events e
    WHERE e.customer_id=c.customer_id AND e.conversation_id=c.conversation_id
      AND e.type='CONVERSATION_RENAMED')"""
_HEADER = """SELECT c.*, CASE WHEN c.message_count>0 AND """ + _UNNAMED + """ THEN (
    SELECT m.content FROM niusha_v3.messages m
    WHERE m.customer_id=c.customer_id AND m.conversation_id=c.conversation_id AND m.role='user'
    ORDER BY m.created_at,m.message_id LIMIT 1) END AS opening
    FROM niusha_v3.conversations c WHERE customer_id=%s AND status='ACTIVE'"""


def _header(row):
    opening = row.pop("opening", None)
    if opening:
        row["title"] = opening_title(opening)
    return Conversation.model_validate(row)


def now():
    return datetime.now(timezone.utc)


def new_id():
    return uuid4().hex


def json_data(model, exclude):
    from psycopg.types.json import Jsonb
    return Jsonb(model.model_dump(mode="json", exclude=set(exclude)))


def scoped(context: SecurityContext, permission: str):
    context.require_access(context.scope, permissions=frozenset({permission}))
    if context.environment != "MOCK":
        raise AccessDenied("ACCESS_DENIED")
    return (context.customer_id, context.conversation_id)


def session_owner(session: Session, permission: str) -> str:
    if (not session.authenticated or session.environment != "MOCK"
            or session.expires_at <= now() or permission not in session.permissions):
        raise AccessDenied("ACCESS_DENIED")
    return session.customer_id


class ConversationStore:
    def __init__(self, settings, *, load_snapshot, prepare_draft):
        self._load_snapshot = load_snapshot
        self._prepare_financial_draft = prepare_draft
        self.settings = settings
        self.preferences_available = None
        self._slots = Semaphore(settings.max_storage_connections)

    @asynccontextmanager
    async def connection(self):
        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError:
            raise StorageUnavailable("POSTGRES_DRIVER_UNAVAILABLE") from None
        try:
            await wait_for(self._slots.acquire(), self.settings.storage_timeout_seconds)
            try:
                async with await psycopg.AsyncConnection.connect(
                    self.settings.database_url.get_secret_value(), row_factory=dict_row,
                    connect_timeout=self.settings.storage_timeout_seconds,
                    options=f"-c statement_timeout={self.settings.storage_timeout_seconds * 1000} "
                            f"-c lock_timeout={self.settings.storage_timeout_seconds * 1000}",
                ) as conn:
                    yield conn
            finally:
                self._slots.release()
        except (psycopg.Error, OSError, TimeoutError, ValidationError):
            # Never include DSN, query parameters, record contents or raw database errors.
            raise StorageUnavailable("POSTGRES_UNAVAILABLE") from None

    async def health(self):
        async with self.connection() as conn:
            row = await (await conn.execute("SELECT array_agg(version ORDER BY version) AS versions FROM niusha_v3.schema_migrations")).fetchone()
            versions=row["versions"]
            # Existing M02/M03 schemas remain usable when banking is disabled;
            # M04 banking requires the additive v2 migration.
            if (not versions or versions != list(range(1,len(versions)+1)) or len(versions)>SCHEMA_VERSION
                    or (self.settings.banking_provider == "omidbank" and len(versions)<(13 if self.settings.financial_workflows_enabled else 11))
                    or (self.settings.mock_banking_enabled and len(versions)<2)
                    or (self.settings.financial_workflows_enabled and len(versions)<6)):
                raise StorageUnavailable("SCHEMA_VERSION_MISMATCH")
            required = ("demo_identities", "conversations", "conversation_states", "messages", "runs", "events", "outbox_events")
            if self.settings.banking_provider == "omidbank":
                required += ("bank_demo_sessions",)
            if len(versions)>=2 and self.settings.banking_provider=='local_mock':
                required += ("mock_bank_snapshots",)
            if len(versions)>=3:
                required += ("financial_operations", "financial_events")
            if len(versions) >= 14:
                required += ("agent_preferences",)
            if len(versions)>=12:
                required += ("remote_dispatch",)
            relations = await (await conn.execute(
                "SELECT count(*) AS present FROM unnest(%s::text[]) AS t(name) WHERE to_regclass(t.name) IS NOT NULL",
                (["niusha_v3." + name for name in required],))).fetchone()
            if relations["present"] != len(required):
                raise StorageUnavailable("SCHEMA_INCOMPLETE")

            self.preferences_available = len(versions) >= 14

    async def load_preferences(self, principal):
        owner = session_owner(principal, "conversation.read")
        if self.preferences_available is False:
            return PreferenceSnapshot()
        async with self.connection() as conn:
            row = await (await conn.execute(
                "SELECT revision, preferences FROM niusha_v3.agent_preferences WHERE customer_id=%s",
                (owner,))).fetchone()
            return PreferenceSnapshot.model_validate(row or {})

    async def save_preferences(self, session, revision, preferences):
        owner = session_owner(session, "conversation.write")
        if self.preferences_available is False:
            raise StorageUnavailable("PREFERENCES_MIGRATION_REQUIRED")
        async with self.connection() as conn:
            if revision == 0:
                result = await conn.execute(
                    """INSERT INTO niusha_v3.agent_preferences(customer_id, revision, preferences)
                       VALUES (%s, 1, %s) ON CONFLICT DO NOTHING RETURNING revision""",
                    (owner, json_data(preferences, ())))
            else:
                result = await conn.execute(
                    """UPDATE niusha_v3.agent_preferences SET preferences=%s, revision=revision+1, updated_at=now()
                       WHERE customer_id=%s AND revision=%s RETURNING revision""",
                    (json_data(preferences, ()), owner, revision))
            row = await result.fetchone()
            if not row:
                raise VersionConflict("STALE_AGENT_PREFERENCES")
            return PreferenceSnapshot(revision=row["revision"], preferences=preferences)

    async def resolve_identity(self, token: str):
        if not isinstance(token, str) or len(token) != 64 or any(c not in "0123456789abcdef" for c in token):
            return None
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        async with self.connection() as conn:
            return await (await conn.execute(
                "SELECT customer_id, expires_at FROM niusha_v3.demo_identities WHERE token_hash=%s AND expires_at>now()", (digest,))).fetchone()

    async def issue_identity(self, expires_at):
        token = secrets.token_hex(32)
        customer_id = "demo-" + new_id()
        digest = hashlib.sha256(token.encode("ascii")).hexdigest()
        async with self.connection() as conn:
            await conn.execute("INSERT INTO niusha_v3.demo_identities(token_hash, customer_id, expires_at) VALUES (%s,%s,%s)",
                               (digest, customer_id, expires_at))
        return token, {"customer_id": customer_id, "expires_at": expires_at}

    async def resolve_bank_identity(self, token):
        if not isinstance(token,str) or len(token)!=64: return None
        async with self.connection() as conn:
            return await (await conn.execute("SELECT customer_id,expires_at FROM niusha_v3.bank_demo_sessions WHERE token_hash=%s AND expires_at>now()",(hashlib.sha256(token.encode()).hexdigest(),))).fetchone()

    async def revoke_bank_identity(self, token):
        async with self.connection() as conn:
            await conn.execute("DELETE FROM niusha_v3.bank_demo_sessions WHERE token_hash=%s",
                               (hashlib.sha256(token.encode()).hexdigest(),))

    async def issue_bank_identity(self, customer_id, expires_at, previous=None):
        token=secrets.token_hex(32)
        async with self.connection() as conn:
            if previous:
                await conn.execute("DELETE FROM niusha_v3.bank_demo_sessions WHERE token_hash=%s",(hashlib.sha256(previous.encode()).hexdigest(),))
            await conn.execute("INSERT INTO niusha_v3.bank_demo_sessions(token_hash,customer_id,expires_at) VALUES (%s,%s,%s)",(hashlib.sha256(token.encode()).hexdigest(),customer_id,expires_at))
        return token

    async def create(self, session):
        customer_id = session_owner(session, "conversation.write")
        conv = Conversation(customer_id=customer_id, conversation_id=new_id(), title=DEFAULT_TITLE,
                            created_at=now(), updated_at=now())
        state = ConversationState(customer_id=customer_id, conversation_id=conv.conversation_id,
                                  last_event_sequence=1)
        async with self.connection() as conn:
            await conn.execute("""INSERT INTO niusha_v3.conversations
                (customer_id,conversation_id,title,status,created_at,updated_at) VALUES (%s,%s,%s,%s,%s,%s)""",
                               (customer_id, conv.conversation_id, conv.title, conv.status.value, conv.created_at, conv.updated_at))
            await conn.execute("""INSERT INTO niusha_v3.conversation_states
                (customer_id,conversation_id,version,last_event_sequence,data) VALUES (%s,%s,%s,%s,%s)""",
                               (customer_id, conv.conversation_id, 0, 1, self._state_data(state)))
            await self._insert_event(conn, ExecutionEvent(customer_id=customer_id, conversation_id=conv.conversation_id,
                event_id=new_id(), sequence=1, type="CONVERSATION_CREATED", timestamp=now()))
        return conv

    async def list(self, session, limit, cursor=None):
        customer_id = session_owner(session, "conversation.read")
        self._limit(limit)
        sql = _HEADER
        args = [DEFAULT_TITLE, customer_id]
        if cursor:
            sql += " AND (updated_at,conversation_id)<(%s,%s)"
            args += [cursor.timestamp, cursor.identifier]
        async with self.connection() as conn:
            rows = await (await conn.execute(sql + " ORDER BY updated_at DESC,conversation_id DESC LIMIT %s", (*args, limit))).fetchall()
        return [_header(row) for row in rows]

    @staticmethod
    def _limit(limit):
        if type(limit) is not int or not 1 <= limit <= 101:
            raise ValueError("Invalid page size")

    async def _get(self, conn, scope, lock=False):
        row = await (await conn.execute("SELECT * FROM niusha_v3.conversations WHERE customer_id=%s AND conversation_id=%s AND status='ACTIVE'" + (" FOR UPDATE" if lock else ""),
                                        (scope.customer_id, scope.conversation_id))).fetchone()
        if not row:
            raise NotFound("CONVERSATION_NOT_FOUND")
        return Conversation.model_validate(row)

    async def get(self, session, conversation_id):
        scope = ConversationScope(customer_id=session_owner(session, "conversation.read"), conversation_id=conversation_id)
        async with self.connection() as conn:
            row = await (await conn.execute(_HEADER + " AND conversation_id=%s",
                         (DEFAULT_TITLE, scope.customer_id, scope.conversation_id))).fetchone()
            if not row:
                raise NotFound("CONVERSATION_NOT_FOUND")
            return _header(row)

    @staticmethod
    def _state_data(state):
        return json_data(state, ("customer_id", "conversation_id", "version", "last_event_sequence"))

    async def lock_state(self, conn, context):
        await self._get(conn, context.scope, lock=True)
        return await self._state(conn, context.scope)

    async def write_event(self, conn, current, proposed, event, *, message_added=False):
        await self._write_state(conn, current, proposed, event, message_added=message_added)

    async def _state(self, conn, scope):
        row = await (await conn.execute("SELECT * FROM niusha_v3.conversation_states WHERE customer_id=%s AND conversation_id=%s",
                                        (scope.customer_id, scope.conversation_id))).fetchone()
        if not row:
            raise NotFound("STATE_NOT_FOUND")
        data = row.pop("data")
        return ConversationState.model_validate({**data, **row})

    async def state(self, context):
        scoped(context, "conversation.read")
        async with self.connection() as conn:
            await self._get(conn, context.scope)
            return await self._state(conn, context.scope)

    async def messages(self, context, limit, cursor=None):
        args = list(scoped(context, "conversation.read"))
        self._limit(limit)
        # The terminal event is the durable response snapshot, committed with
        # the message and state. No migration or parallel response store.
        sql = """SELECT m.customer_id,m.conversation_id,m.message_id,m.role,m.content,m.created_at,m.run_id,m.response_id,
            (SELECT e.payload->'response' FROM niusha_v3.events e
             WHERE e.customer_id=m.customer_id AND e.conversation_id=m.conversation_id AND e.run_id=m.run_id
               AND e.type='RUN_COMPLETED' AND e.payload->'response'->>'response_id'=m.response_id
             ORDER BY e.sequence DESC LIMIT 1) AS response,
            CASE WHEN m.role='user' THEN (SELECT GREATEST(0, FLOOR(EXTRACT(EPOCH FROM (e.timestamp-m.created_at))*1000))::bigint
             FROM niusha_v3.events e WHERE e.customer_id=m.customer_id AND e.conversation_id=m.conversation_id
               AND e.run_id=m.run_id AND e.type='RUN_COMPLETED' ORDER BY e.sequence DESC LIMIT 1) END AS response_duration_ms
            FROM niusha_v3.messages m WHERE m.customer_id=%s AND m.conversation_id=%s"""
        if cursor:
            sql += " AND (created_at,message_id)<(%s,%s)"
            args += [cursor.timestamp, cursor.identifier]
        async with self.connection() as conn:
            await self._get(conn, context.scope)
            rows = await (await conn.execute(sql + " ORDER BY created_at DESC,message_id DESC LIMIT %s", (*args, limit))).fetchall()
        return [Message.model_validate(row) for row in rows]

    async def _insert_event(self, conn, event):
        from psycopg.types.json import Jsonb
        await conn.execute("""INSERT INTO niusha_v3.events
            (customer_id,conversation_id,sequence,event_id,type,run_id,trace_id,node_id,payload,timestamp)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (event.customer_id,event.conversation_id,event.sequence,event.event_id,event.type,event.run_id,
             event.trace_id,event.node_id,Jsonb(event.payload),event.timestamp))
        await conn.execute("INSERT INTO niusha_v3.outbox_events(event_id) VALUES (%s)", (event.event_id,))

    async def _write_state(self, conn, current, proposed, event, *, message_added=False):
        scope = current.scope
        if proposed.scope != scope or event.scope != scope:
            raise PermissionError("SCOPE_MISMATCH")
        if proposed.version != current.version + 1 or proposed.last_event_sequence != current.last_event_sequence + 1 or event.sequence != proposed.last_event_sequence:
            raise VersionConflict("INVALID_STATE_TRANSITION")
        result = await conn.execute("""UPDATE niusha_v3.conversation_states SET version=%s,last_event_sequence=%s,data=%s
            WHERE customer_id=%s AND conversation_id=%s AND version=%s""",
            (proposed.version,proposed.last_event_sequence,self._state_data(proposed),scope.customer_id,scope.conversation_id,current.version))
        if result.rowcount != 1:
            raise VersionConflict("STATE_VERSION_CONFLICT")
        stamp = event.timestamp
        await conn.execute("""UPDATE niusha_v3.conversations SET state_version=%s, updated_at=%s,
            message_count=message_count+%s,last_message_at=CASE WHEN %s THEN %s ELSE last_message_at END
            WHERE customer_id=%s AND conversation_id=%s""",
            (proposed.version,stamp,int(message_added),message_added,stamp,scope.customer_id,scope.conversation_id))
        await self._insert_event(conn,event)
        return proposed

    async def update_state(self, context, expected_version, state, event):
        scoped(context,"conversation.write")
        context.require_access(state.scope)
        context.require_access(event.scope)
        async with self.connection() as conn:
            await self._get(conn,context.scope,lock=True)
            current=await self._state(conn,context.scope)
            if current.version != expected_version:
                raise VersionConflict("STATE_VERSION_CONFLICT")
            # Active-run links can change only in the atomic admission/transition primitives.
            if state.active_run_ref != current.active_run_ref or state.execution_owner != current.execution_owner:
                raise VersionConflict("USE_RUN_TRANSITION")
            if state.active_run_ref:
                await self._get_run(conn,context.scope,state.active_run_ref)
            if state.open_task_refs != current.open_task_refs or state.memory != current.memory or state.pending_interaction_refs != current.pending_interaction_refs:
                raise VersionConflict("USE_RUN_TRANSITION_FOR_MEMORY")
            return await self._write_state(conn,current,state,event)

    async def _get_run(self, conn, scope, run_id):
        row=await (await conn.execute("SELECT * FROM niusha_v3.runs WHERE customer_id=%s AND conversation_id=%s AND run_id=%s",
            (scope.customer_id,scope.conversation_id,run_id))).fetchone()
        if not row:
            raise NotFound("RUN_NOT_FOUND")
        data=row.pop("data")
        return Run.model_validate({**data,**row})

    async def get_run(self, context, run_id):
        scoped(context,"conversation.read")
        async with self.connection() as conn:
            await self._get(conn,context.scope)
            return await self._get_run(conn,context.scope,run_id)

    async def accept_message(self, context, client_message_id, content, expected_version, *, selection_token=None):
        """Atomically admit an authorized message and reserve its conversation."""
        scope=context.scope
        scoped(context,"conversation.write")
        TypeAdapter(Identifier).validate_python(client_message_id)
        if not isinstance(content,str) or not content.strip() or len(content)>16000 or "\x00" in content:
            raise ValueError("Invalid message")
        async with self.connection() as conn:
            chat = await self._get(conn,scope,lock=True)
            prior=await (await conn.execute("SELECT run_id,content FROM niusha_v3.messages WHERE customer_id=%s AND conversation_id=%s AND client_message_id=%s",
                (scope.customer_id,scope.conversation_id,client_message_id))).fetchone()
            if prior:
                if prior['content'] != content:
                    raise VersionConflict("CLIENT_MESSAGE_ID_CONFLICT")
                return await self._get_run(conn,scope,prior['run_id'])
            current=await self._state(conn,scope)
            if current.version != expected_version or current.active_run_ref:
                raise VersionConflict("STATE_VERSION_CONFLICT_OR_ACTIVE_RUN")
            stamp=now()
            run=Run(**scope.model_dump(),run_id=new_id(),message_id=new_id(),original_request=content,selection_token=selection_token,created_at=stamp,
                    budget=ExecutionBudget(max_iterations=self.settings.max_iterations,max_tool_calls=self.settings.max_tool_calls))
            await conn.execute("""INSERT INTO niusha_v3.messages(customer_id,conversation_id,message_id,role,content,created_at,run_id,client_message_id)
                VALUES (%s,%s,%s,'user',%s,%s,%s,%s)""",(scope.customer_id,scope.conversation_id,run.message_id,content,stamp,run.run_id,client_message_id))
            await conn.execute("""INSERT INTO niusha_v3.runs(customer_id,conversation_id,run_id,message_id,status,version,created_at,data)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",(scope.customer_id,scope.conversation_id,run.run_id,run.message_id,run.status.value,run.version,stamp,
                json_data(run,("customer_id","conversation_id","run_id","message_id","status","version","created_at"))))
            state=ConversationState.model_validate({**current.model_dump(),"version":current.version+1,
                "last_event_sequence":current.last_event_sequence+1,"active_run_ref":run.run_id,"execution_owner":ExecutionOwner.AGENT,
                "pending_interaction_refs":()})
            event=ExecutionEvent(**scope.model_dump(),event_id=new_id(),sequence=state.last_event_sequence,type="RUN_QUEUED",run_id=run.run_id,timestamp=stamp,
                payload={"superseded_interaction_refs":list(current.pending_interaction_refs)} if current.pending_interaction_refs else {})
            if not chat.message_count and chat.title == DEFAULT_TITLE:
                await conn.execute("UPDATE niusha_v3.conversations c SET title=%s "
                                   "WHERE customer_id=%s AND conversation_id=%s AND " + _UNNAMED,
                                   (opening_title(content), scope.customer_id, scope.conversation_id, DEFAULT_TITLE))
            await self._write_state(conn,current,state,event,message_added=True)
            return run

    async def accept_interaction(self, context, interaction_id, body, *, disabled=()):
        """Lock scope, validate issued block, consume once and admit continuation atomically.

        The terminal response event is the immutable definition; pending refs are
        the live checkpoint. An accepted-event digest provides durable retry
        identity without storing rejected payloads or duplicating raw form data.
        """
        from app.v3.application.interactions.service import EventBody, fingerprint, resolve, historical_text
        scope=context.scope
        scoped(context,'conversation.write')
        TypeAdapter(Identifier).validate_python(interaction_id)
        body=EventBody.model_validate(body.model_dump())
        digest=fingerprint(interaction_id,body)
        args=(scope.customer_id,scope.conversation_id)
        async with self.connection() as conn:
            await self._get(conn,scope,lock=True)
            prior=await (await conn.execute("""SELECT run_id,payload FROM niusha_v3.events
                WHERE customer_id=%s AND conversation_id=%s AND type='INTERACTION_ACCEPTED'
                AND payload->>'client_event_id'=%s LIMIT 1""",(*args,body.client_event_id))).fetchone()
            if prior:
                if prior['payload']['event_fingerprint']!=digest:
                    raise VersionConflict('CLIENT_EVENT_ID_CONFLICT')
                return await self._get_run(conn,scope,prior['run_id'])
            current=await self._state(conn,scope)
            if (current.version!=body.expected_version or current.active_run_ref
                    or current.pending_interaction_refs!=(interaction_id,)):
                raise VersionConflict('STALE_INTERACTION')
            row=await (await conn.execute("""SELECT run_id,payload->'response' AS response FROM niusha_v3.events
                WHERE customer_id=%s AND conversation_id=%s AND type='RUN_COMPLETED'
                AND payload->'response'->'interaction_refs'->>0=%s LIMIT 1""",(*args,interaction_id))).fetchone()
            if row is None: raise VersionConflict('INTERACTION_NOT_ISSUED')
            response=Response.model_validate(row['response'])
            source=await self._get_run(conn,scope,row['run_id'])
            if (response.scope!=scope or response.run_id!=source.run_id or source.status!=RunStatus.COMPLETED
                    or source.checkpoint_ref!=interaction_id):
                raise VersionConflict('INTERACTION_CHECKPOINT_MISMATCH')
            block=next((b for b in response.blocks if isinstance(b,InteractionBlock) and b.interaction_id==interaction_id),None)
            if block is None: raise VersionConflict('INTERACTION_NOT_ISSUED')
            stamp=now()
            continuation=resolve(block,body,source.original_request,stamp)
            if continuation.next_block and continuation.next_block.expires_at<=stamp+timedelta(microseconds=1):
                raise VersionConflict('STALE_INTERACTION')
            analytical_response=None; transaction_pending=False; bank=None
            if block.analysis_request is not None and body.action=='submit':
                from app.v3.application.agent.catalog import permits_resume
                from app.v3.application.workflows.analytical import account_choice
                if disabled and not permits_resume(block.analysis_request, disabled):
                    raise VersionConflict("DISABLED_WORKFLOW")
                if not self.settings.mock_banking_enabled or not self.settings.workflow_first_enabled:
                    raise AccessDenied('ACCESS_DENIED')
                bank = await self._load_snapshot(conn, context)
                transaction_pending=block.analysis_request.get('kind')=='transaction_scope'
                if not transaction_pending:
                    analytical_response=account_choice(block,body,bank['data'],bank.get('workflow_data',{}),context,self.settings.transaction_window_months)
            deterministic=continuation.owner==ExecutionOwner.BACKEND
            reason='INTERACTION_REVISED' if continuation.next_block else 'INTERACTION_CANCELLED' if body.action=='cancel' else 'INTERACTION_COLLECTED'
            if analytical_response is not None or transaction_pending: reason='WORKFLOW_FINAL_RESPONSE'
            run=Run(**scope.model_dump(),run_id=new_id(),message_id=new_id(),original_request=continuation.request,
                created_at=stamp,execution_owner=continuation.owner,interaction_ref=interaction_id,
                checkpoint_ref=continuation.next_block.interaction_id if continuation.next_block else None,
                status=RunStatus.COMPLETED if deterministic else RunStatus.QUEUED,
                version=1 if deterministic else 0,termination_reason=reason if deterministic else None,
                budget=ExecutionBudget(max_iterations=self.settings.max_iterations,max_tool_calls=self.settings.max_tool_calls))
            trace_events=[]
            async def record_resume(kind,payload):
                trace_events.append((kind,payload))
            if transaction_pending:
                from app.v3.application.workflows.transaction_scope import resume
                analytical_response=await resume(block,body,bank,context,self.settings,run,record=record_resume)
            await conn.execute("""INSERT INTO niusha_v3.messages(customer_id,conversation_id,message_id,role,content,created_at,run_id)
                VALUES (%s,%s,%s,'user',%s,%s,%s)""",(*args,run.message_id,continuation.display,stamp,run.run_id))
            await conn.execute("""INSERT INTO niusha_v3.runs(customer_id,conversation_id,run_id,message_id,status,version,created_at,data)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",(*args,run.run_id,run.message_id,run.status.value,run.version,stamp,
                json_data(run,("customer_id","conversation_id","run_id","message_id","status","version","created_at"))))
            state=ConversationState.model_validate({**current.model_dump(),'version':current.version+1,
                'last_event_sequence':current.last_event_sequence+1,
                'pending_interaction_refs':(continuation.next_block.interaction_id,) if continuation.next_block else (),
                'active_run_ref':None if deterministic else run.run_id,
                'execution_owner':None if deterministic else ExecutionOwner.AGENT})
            payload={'interaction_id':interaction_id,'source_run_id':source.run_id,'revision':block.revision,
                'action':body.action,'handler':analytical_response.terminal_workflow if analytical_response is not None else block.continuation if body.action=='submit' else body.action,
                'owner':continuation.owner.value,'client_event_id':body.client_event_id,'event_fingerprint':digest}
            if continuation.next_block:
                payload.update(reissued_interaction_id=continuation.next_block.interaction_id,reissued_revision=continuation.next_block.revision)
            if deterministic:
                payload.update(node_id='request',node_type='USER_INTERACTION',name='structured_event',parents=[],status='SUCCESS')
            event=ExecutionEvent(**scope.model_dump(),event_id=new_id(),sequence=state.last_event_sequence,
                type='INTERACTION_ACCEPTED',run_id=run.run_id,timestamp=stamp,payload=payload)
            await self._write_state(conn,current,state,event,message_added=True)
            if deterministic:
                response_parents=['request']
                for kind,details in trace_events:
                    stamp+=timedelta(microseconds=1)
                    next_state=state.model_copy(update={'version':state.version+1,'last_event_sequence':state.last_event_sequence+1})
                    trace_event=ExecutionEvent(**scope.model_dump(),event_id=new_id(),sequence=next_state.last_event_sequence,
                        type=kind,run_id=run.run_id,timestamp=stamp,payload=details)
                    await self._write_state(conn,state,next_state,trace_event)
                    state=next_state
                    if kind=='OBSERVATION_CREATED': response_parents=[details['node_id']]
                # No provider or task scheduler. Analytical choice uses a scoped read above.
                stamp=stamp+timedelta(microseconds=1)
                blocks=analytical_response.blocks if analytical_response is not None else (TextBlock(content=continuation.acknowledgement),)
                if continuation.next_block: blocks=(*blocks,continuation.next_block)
                snapshot=Response(**scope.model_dump(),response_id=new_id(),run_id=run.run_id,origin='BACKEND',
                    created_at=stamp,blocks=blocks,interaction_refs=(continuation.next_block.interaction_id,) if continuation.next_block else ())
                assistant_content=analytical_response.content if analytical_response is not None else continuation.acknowledgement+('\n'+historical_text(continuation.next_block) if continuation.next_block else '')
                await conn.execute("""INSERT INTO niusha_v3.messages(customer_id,conversation_id,message_id,role,content,created_at,run_id,response_id)
                    VALUES (%s,%s,%s,'assistant',%s,%s,%s,%s)""",(*args,new_id(),assistant_content,stamp,run.run_id,snapshot.response_id))
                # Separate graph and terminal events keep response data out of graph details.
                next_state=state.model_copy(update={'version':state.version+1,'last_event_sequence':state.last_event_sequence+1})
                graph_event=ExecutionEvent(**scope.model_dump(),event_id=new_id(),sequence=next_state.last_event_sequence,
                    type='RESPONSE_VALIDATED',run_id=run.run_id,timestamp=stamp,payload={'node_id':'response',
                        'node_type':'RESPONSE','name':'response','parents':response_parents,'status':'PENDING','inference_count':0})
                await self._write_state(conn,state,next_state,graph_event)
                memory, memory_diff = current.memory, None
                if transaction_pending and analytical_response.displayed_rows:
                    from app.v3.application.state.persistence import resumed_display
                    memory, memory_diff = resumed_display(current, context, run, analytical_response, trace_events)
                final=next_state.model_copy(update={'version':next_state.version+1,
                    'last_event_sequence':next_state.last_event_sequence+1, 'memory':memory})
                terminal=ExecutionEvent(**scope.model_dump(),event_id=new_id(),sequence=final.last_event_sequence,
                    type='RUN_COMPLETED',run_id=run.run_id,timestamp=stamp,payload={'reason':reason,'response':snapshot.model_dump(mode='json'),
                        **({'memory_diff':memory_diff} if memory_diff else {})})
                await self._write_state(conn,next_state,final,terminal,message_added=True)
            return run

    async def rename(self,context,title,expected_version):
        scoped(context,'conversation.write')
        async with self.connection() as conn:
            conv=await self._get(conn,context.scope,lock=True)
            # Validate before writing and preserve all other metadata.
            Conversation.model_validate({**conv.model_dump(),'title':title})
            current=await self._state(conn,context.scope)
            if current.version!=expected_version:
                raise VersionConflict('STATE_VERSION_CONFLICT')
            state=ConversationState.model_validate({**current.model_dump(),'version':current.version+1,
                'last_event_sequence':current.last_event_sequence+1})
            event=ExecutionEvent(**context.scope.model_dump(),event_id=new_id(),sequence=state.last_event_sequence,
                                 type='CONVERSATION_RENAMED',timestamp=now())
            await self._write_state(conn,current,state,event)
            await conn.execute('UPDATE niusha_v3.conversations SET title=%s WHERE customer_id=%s AND conversation_id=%s',
                               (title,context.customer_id,context.conversation_id))
            return await self._get(conn,context.scope)


    async def delete(self, context, expected_version):
        """Hide a chat atomically; retain historical rows and audit. No active work deletion."""
        scoped(context, "conversation.write")
        scope = context.scope
        async with self.connection() as conn:
            conv = await self._get(conn, scope, lock=True)
            current = await self._state(conn, scope)
            if current.version != expected_version or current.active_run_ref:
                raise VersionConflict("STATE_VERSION_CONFLICT_OR_PENDING_WORK")
            if self.settings.banking_provider=='omidbank':
                # Read-only mode still has schema >=11, including financial_operations.
                # Disabling new writes must not hide an unresolved remote debit.
                if await (await conn.execute("SELECT 1 FROM niusha_v3.financial_operations WHERE customer_id=%s AND conversation_id=%s AND status IN ('DISPATCHING','UNKNOWN')", (scope.customer_id,scope.conversation_id))).fetchone():
                    raise VersionConflict('RECONCILIATION_REQUIRED')
            state = ConversationState.model_validate({**current.model_dump(),
                "version": current.version + 1,
                "last_event_sequence": current.last_event_sequence + 1, "pending_interaction_refs":()})
            event = ExecutionEvent(**scope.model_dump(), event_id=new_id(),
                sequence=state.last_event_sequence, type="CONVERSATION_DELETED", timestamp=now(),
                payload={"invalidated_interaction_refs":list(current.pending_interaction_refs)} if current.pending_interaction_refs else {})
            await self._write_state(conn, current, state, event)
            if self.settings.financial_workflows_enabled:
                await conn.execute("""UPDATE niusha_v3.financial_operations SET status='INVALIDATED',challenge=NULL,otp_digest=NULL,otp_expires_at=NULL,otp_attempts=0,
                    error_code='CONVERSATION_DELETED',updated_at=now() WHERE customer_id=%s AND conversation_id=%s
                    AND status IN ('WAITING_INPUT','AWAITING_CONFIRMATION')""",(scope.customer_id,scope.conversation_id))
            await conn.execute("""UPDATE niusha_v3.conversations SET status='DELETED'
                WHERE customer_id=%s AND conversation_id=%s""", (scope.customer_id, scope.conversation_id))
            return Conversation.model_validate({**conv.model_dump(), "status": "DELETED",
                "state_version": state.version, "updated_at": event.timestamp})

    async def events(self, context, *, after=0, limit=100, run_id=None):
        scoped(context, "conversation.read")
        self._limit(limit)
        if type(after) is not int or after < 0:
            raise ValueError("Invalid event sequence")
        async with self.connection() as conn:
            await self._get(conn, context.scope)
            args = (context.customer_id, context.conversation_id, after)
            sql = "SELECT * FROM niusha_v3.events WHERE customer_id=%s AND conversation_id=%s AND sequence>%s"
            if run_id is not None:
                await self._get_run(conn, context.scope, run_id)
                sql += " AND run_id=%s"
                args += (run_id,)
            rows = await (await conn.execute(sql + " ORDER BY sequence ASC LIMIT %s", (*args, limit))).fetchall()
        return [ExecutionEvent.model_validate(row) for row in rows]

    async def transition_run(self, context, run_id, *, expected_run_version,
                             expected_state_version, status, assistant_content=None,
                             termination_reason=None, memory=None, assistant_response=None, financial_plan=None, narration=None, failure_diagnostics=None):
        """Persist the run transition, accepted response snapshot and state together.

        M03 uses these primitives; actual scheduling and inference are not here.
        Waiting/interaction transitions are deferred to their own milestones.
        """
        scope = context.scope
        scoped(context, "conversation.write")
        status = RunStatus(status)
        terminal = status in {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED}
        if assistant_content is not None and (not terminal or not isinstance(assistant_content, str)
                or not assistant_content.strip() or len(assistant_content) > 16000 or "\x00" in assistant_content):
            raise ValueError("Invalid assistant content")
        if assistant_response is not None:
            assistant_response = Response.model_validate(assistant_response.model_dump())
            if (status != RunStatus.COMPLETED or assistant_content is None
                    or assistant_response.scope != scope or assistant_response.run_id != run_id):
                raise ValueError("Invalid assistant response scope or lifecycle")
        if status == RunStatus.COMPLETED and assistant_content is None:
            raise ValueError("Completed run needs an assistant message")
        if termination_reason is not None:
            TypeAdapter(Identifier).validate_python(termination_reason)
        if memory is not None and status != RunStatus.COMPLETED:
            raise ValueError("Memory can only commit with an accepted response")
        if not terminal and termination_reason is not None:
            raise ValueError("Nonterminal run cannot have a termination reason")
        async with self.connection() as conn:
            await self._get(conn, scope, lock=True)
            current = await self._state(conn, scope)
            run = await self._get_run(conn, scope, run_id)
            if (current.version != expected_state_version or run.version != expected_run_version
                    or current.active_run_ref != run_id):
                raise VersionConflict("RUN_OR_STATE_VERSION_CONFLICT")
            allowed = {RunStatus.QUEUED: {RunStatus.RUNNING, RunStatus.FAILED, RunStatus.CANCELLED},
                       RunStatus.RUNNING: {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED}}
            if status not in allowed.get(run.status, set()):
                raise VersionConflict("INVALID_RUN_TRANSITION")
            # A snapshot cannot link to arbitrary historical/foreign observations.
            # The renderer has already checked typed paths and presentation; the
            # repository independently checks that its references are durable here.
            observations = None
            if assistant_response is not None and assistant_response.binding_refs:
                rows=await (await conn.execute("""SELECT payload->'observation' AS observation FROM niusha_v3.events
                    WHERE customer_id=%s AND conversation_id=%s AND run_id=%s AND type='OBSERVATION_CREATED' ORDER BY sequence""",
                    (scope.customer_id,scope.conversation_id,run_id))).fetchall()
                observations=[r['observation'] for r in rows]
                # Durable trace payloads omit scope; restore it from the scoped SQL row.
                typed=[Observation.model_validate({**o,**scope.model_dump()}) for o in observations]
                valid={o.observation_id for o in typed if o.scope==scope and o.run_id==run_id}
                if not {ref.observation_id for ref in assistant_response.binding_refs} <= valid:
                    raise ValueError("Response evidence does not belong to run")
            memory_update = {}
            checkpoint_ref = run.checkpoint_ref
            memory_diff = None
            if memory is not None:
                memory = MemorySnapshot.model_validate(memory.model_dump())
                from app.v3.application.state.persistence import validate_commit, validate_evidence
                checkpoint_ref, memory_diff = validate_commit(current, run, memory)
                if memory.facts != current.memory.facts or memory.presentations != current.memory.presentations or memory.selection != current.memory.selection:
                    if observations is None:
                        rows=await (await conn.execute("""SELECT payload->'observation' AS observation FROM niusha_v3.events
                            WHERE customer_id=%s AND conversation_id=%s AND run_id=%s AND type='OBSERVATION_CREATED' ORDER BY sequence""",
                            (scope.customer_id,scope.conversation_id,run_id))).fetchall()
                        observations=[r['observation'] for r in rows]
                    validate_evidence(current,run,memory,observations)
                memory_update = {'memory':memory, 'open_task_refs':memory.open_refs}
            from app.v3.application.contracts import FinancialBlock
            if assistant_response is not None and any(isinstance(b,FinancialBlock) for b in assistant_response.blocks):
                raise ValueError('Financial blocks must be issued by backend preparation')
            financial_slots=None
            argument_diagnostics=[] if self.settings.capture and context.environment=="MOCK" else None
            if financial_plan is not None:
                from app.v3.application.workflows.presentation import historical_summary
                from app.v3.application.contracts import FinancialBlock, ResponseOrigin
                if (status!=RunStatus.COMPLETED or assistant_response is None or memory is not None
                        or assistant_response.interaction_refs or assistant_response.binding_refs or termination_reason!='FINANCIAL_PREPARATION'):
                    raise VersionConflict('INVALID_FINANCIAL_TRANSITION')
                row=await self._prepare_financial_draft(conn,context,current,run,financial_plan,argument_diagnostics=argument_diagnostics)
                assistant_content=historical_summary(row)
                assistant_response=Response.model_validate({**assistant_response.model_dump(),'origin':ResponseOrigin.WORKFLOW,
                    'blocks':(FinancialBlock(type='execution_status' if row['status']=='FAILED' else 'operation_summary',operation_id=row['operation_id'],revision=row['revision'],status=row['status'],content=assistant_content),)})
                if narration is not None:
                    try:
                        from app.v3.application.responses.narration import fingerprint, attach
                        if narration.fingerprint is not None and narration.fingerprint==fingerprint(row,financial_plan):
                            assistant_response,assistant_content=attach(assistant_response,assistant_content,narration.text)
                    except Exception:
                        # Optional presentation must not invalidate prepared state.
                        pass
                checkpoint_ref=row['operation_id']
                if row['plan']['kind']=='TRANSFER':
                    draft=row['plan']
                    financial_slots={'source_resolved':bool(draft.get('source_account_id')),
                        'destination_resolved':bool(draft.get('destination_account_id') or draft.get('destination_id')),
                        'source_card_resolved':bool(draft.get('source_card_id')),
                        'destination_card_resolved':bool(draft.get('destination_card_id')),
                        'amount_known':draft.get('amount') is not None,'unit_known':draft.get('unit') is not None,
                        'method_selected':draft.get('transfer_method') not in (None,'UNSELECTED'),
                        'missing_slots':list(row['quote'].get('missing',[])),'queued_steps':len(row.get('sequence_tail',[]))}
            pending_refs=assistant_response.interaction_refs if assistant_response is not None else ()
            if pending_refs:
                if current.pending_interaction_refs or memory is not None or termination_reason!='PENDING_INTERACTION':
                    raise VersionConflict('INVALID_INTERACTION_TRANSITION')
                interaction=next(b for b in assistant_response.blocks if isinstance(b,InteractionBlock))
                if interaction.expires_at<=now() or interaction.revision!=0:
                    raise VersionConflict('INVALID_INTERACTION_CHECKPOINT')
                checkpoint_ref=interaction.interaction_id
            updated = Run.model_validate({**run.model_dump(), "status": status, "version": run.version+1,
                                          "termination_reason": termination_reason, "checkpoint_ref":checkpoint_ref})
            result = await conn.execute("""UPDATE niusha_v3.runs SET status=%s,version=%s,data=%s
                WHERE customer_id=%s AND conversation_id=%s AND run_id=%s AND version=%s""",
                (status.value, updated.version, json_data(updated, ("customer_id", "conversation_id", "run_id",
                 "message_id", "status", "version", "created_at")), scope.customer_id, scope.conversation_id,
                 run_id, expected_run_version))
            if result.rowcount != 1:
                raise VersionConflict("RUN_VERSION_CONFLICT")
            stamp = max(now(), run.created_at + timedelta(microseconds=1))
            if assistant_content is not None:
                await conn.execute("""INSERT INTO niusha_v3.messages
                    (customer_id,conversation_id,message_id,role,content,created_at,run_id,response_id)
                    VALUES (%s,%s,%s,'assistant',%s,%s,%s,%s)""",
                    (scope.customer_id, scope.conversation_id, new_id(), assistant_content, stamp, run_id,
                     assistant_response.response_id if assistant_response else None))
            state = ConversationState.model_validate({**current.model_dump(), "version": current.version+1,
                "last_event_sequence": current.last_event_sequence+1,
                "active_run_ref": None if terminal else run_id,
                "execution_owner": None if terminal else ExecutionOwner.AGENT,
                "pending_interaction_refs":pending_refs if terminal else current.pending_interaction_refs, **memory_update})
            event = ExecutionEvent(**scope.model_dump(), event_id=new_id(), sequence=state.last_event_sequence,
                type="RUN_"+status.value, run_id=run_id, timestamp=stamp,
                payload={**({"reason": termination_reason} if termination_reason else {}),
                         **({"diagnostics":failure_diagnostics} if status==RunStatus.FAILED and failure_diagnostics else {}),
                         **({"memory_diff":memory_diff} if memory_diff else {}),
                         **({"financial_slots":financial_slots} if financial_slots is not None else {}),
                         **({"argument_grounding":argument_diagnostics} if argument_diagnostics else {}),
                         **({"response":assistant_response.model_dump(mode="json")} if assistant_response else {})})
            await self._write_state(conn, current, state, event, message_added=assistant_content is not None)
            return updated

    @asynccontextmanager
    async def agent_ownership(self):
        """Dedicated session lock prevents a second M03 startup from recovering live runs.

        Not a distributed lease or fencing protocol. No transaction is held during inference.
        """
        try:
            import psycopg
        except ImportError:
            raise StorageUnavailable("POSTGRES_DRIVER_UNAVAILABLE") from None
        try:
            async with await psycopg.AsyncConnection.connect(
                    self.settings.database_url.get_secret_value(), autocommit=True,
                    connect_timeout=self.settings.storage_timeout_seconds,
                    options=f"-c statement_timeout={self.settings.storage_timeout_seconds * 1000}") as conn:
                row = await (await conn.execute("SELECT pg_try_advisory_lock(684120303)")).fetchone()
                if not row or not row[0]:
                    raise StorageUnavailable("AGENT_ALREADY_RUNNING")
                yield conn
        except (psycopg.Error, OSError, TimeoutError):
            raise StorageUnavailable("AGENT_OWNERSHIP_UNAVAILABLE") from None

    async def recover_interrupted_runs(self):
        """Startup-only recovery for the approved single-process deployment.

        System-owned repair of durable state, not user impersonation or replay.
        No model call or financial operation is made.
        """
        async with self.connection() as conn:
            rows = await (await conn.execute("""SELECT customer_id,conversation_id,run_id FROM niusha_v3.runs
                WHERE status IN ('QUEUED','RUNNING') ORDER BY customer_id,conversation_id""")).fetchall()
            for row in rows:
                scope = ConversationScope(customer_id=row['customer_id'], conversation_id=row['conversation_id'])
                await self._get(conn, scope, lock=True)
                state = await self._state(conn, scope)
                run = await self._get_run(conn, scope, row['run_id'])
                if run.status not in {RunStatus.QUEUED, RunStatus.RUNNING}:
                    continue
                if state.active_run_ref != run.run_id:
                    raise StorageUnavailable('INCONSISTENT_ACTIVE_RUN')
                updated = run.model_copy(update={'status': RunStatus.FAILED, 'version': run.version+1,
                                               'termination_reason': 'SERVER_RESTART'})
                await conn.execute("""UPDATE niusha_v3.runs SET status='FAILED',version=%s,data=%s
                    WHERE customer_id=%s AND conversation_id=%s AND run_id=%s""",
                    (updated.version, json_data(updated, ('customer_id','conversation_id','run_id','message_id','status','version','created_at')),
                     scope.customer_id, scope.conversation_id, run.run_id))
                proposed = state.model_copy(update={'version': state.version+1, 'last_event_sequence': state.last_event_sequence+1,
                                                    'active_run_ref': None, 'execution_owner': None})
                event = ExecutionEvent(**scope.model_dump(), event_id=new_id(), sequence=proposed.last_event_sequence,
                    type='RUN_FAILED', run_id=run.run_id, timestamp=now(), payload={'reason':'SERVER_RESTART'})
                await self._write_state(conn, state, proposed, event)
