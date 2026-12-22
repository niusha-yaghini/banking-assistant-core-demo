"""Financial journal queries. The caller owns the transaction and lock order."""
from datetime import timedelta
from uuid import uuid4

from .conversations import json_data


class PostgresLedger:
    @staticmethod
    def _args(context):
        return context.customer_id, context.conversation_id

    def savepoint(self, conn):
        return conn.transaction()

    async def lock_operation(self, conn, context, operation_id):
        return await (await conn.execute('''SELECT * FROM niusha_v3.financial_operations
            WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s FOR UPDATE''',(*self._args(context),operation_id))).fetchone()

    async def prior_event(self, conn, context, event_id):
        return await (await conn.execute('''SELECT operation_id,request_digest,action FROM niusha_v3.financial_events
            WHERE customer_id=%s AND conversation_id=%s AND client_event_id=%s''',(*self._args(context),event_id))).fetchone()

    async def append_event(self, conn, context, *, event_id, request_digest, action, row, snapshot):
        from psycopg.types.json import Jsonb
        await conn.execute('''INSERT INTO niusha_v3.financial_events
            (customer_id,conversation_id,client_event_id,operation_id,request_digest,action,result_status,revision,snapshot)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)''',(*self._args(context),event_id,row['operation_id'],request_digest,action,row['status'],row['revision'],Jsonb(snapshot)))

    async def add_user_message(self, conn, context, run, user_text, stamp):
        await conn.execute('''INSERT INTO niusha_v3.messages(customer_id,conversation_id,message_id,role,content,created_at,run_id)
            VALUES (%s,%s,%s,'user',%s,%s,%s)''',(*self._args(context),run.message_id,user_text,stamp,run.run_id))

    async def add_run(self, conn, context, run, stamp):
        await conn.execute('''INSERT INTO niusha_v3.runs(customer_id,conversation_id,run_id,message_id,status,version,created_at,data)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)''',(*self._args(context),run.run_id,run.message_id,run.status.value,run.version,stamp,
                json_data(run,('customer_id','conversation_id','run_id','message_id','status','version','created_at'))))

    async def add_assistant_message(self, conn, context, run, snapshot, content, stamp):
        await conn.execute('''INSERT INTO niusha_v3.messages(customer_id,conversation_id,message_id,role,content,created_at,run_id,response_id)
            VALUES (%s,%s,%s,'assistant',%s,%s,%s,%s)''',(*self._args(context),uuid4().hex,content,stamp+timedelta(microseconds=1),run.run_id,snapshot.response_id))

    async def operation_count(self, conn, context):
        return await (await conn.execute('SELECT count(*) AS n FROM niusha_v3.financial_operations WHERE customer_id=%s AND conversation_id=%s',self._args(context))).fetchone()

    async def insert_operation(self, conn, context, *, operation_id, status, bank, state, plan, q, d, challenge, expiry, error):
        from psycopg.types.json import Jsonb
        return await (await conn.execute('''INSERT INTO niusha_v3.financial_operations
            (customer_id,conversation_id,operation_id,revision,status,generation,bank_revision,state_version,plan,quote,digest,challenge,expires_at,error_code)
            VALUES (%s,%s,%s,0,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *''',
            (*self._args(context),operation_id,status,bank['generation'],bank['bank_revision'],state.version+1,
             Jsonb(plan.model_dump(mode='json')),Jsonb(q),d,challenge,expiry,error))).fetchone()

    async def attach_sequence(self, conn, context, operation_id, sequence_tail):
        from psycopg.types.json import Jsonb
        return await (await conn.execute('''UPDATE niusha_v3.financial_operations SET sequence_tail=%s
                WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s RETURNING *''',
                (Jsonb(sequence_tail),*self._args(context),operation_id))).fetchone()

    async def active_drafts(self, conn, context, bank):
        return await (await conn.execute("""SELECT * FROM niusha_v3.financial_operations
                WHERE customer_id=%s AND conversation_id=%s AND generation=%s
                AND status IN ('WAITING_INPUT','AWAITING_CONFIRMATION') AND expires_at>now()
                ORDER BY created_at DESC LIMIT 2""",(*self._args(context),bank['generation']))).fetchall()

    async def pending_choices(self, conn, context):
        return await (await conn.execute("""SELECT * FROM niusha_v3.financial_operations
                WHERE customer_id=%s AND conversation_id=%s AND status IN ('WAITING_INPUT','AWAITING_CONFIRMATION')
                AND expires_at>now() LIMIT 2""",self._args(context))).fetchall()

    async def revise_draft(self, conn, context, *, proposal, rev, status, bank, state, plan, q, new_digest, challenge, expiry, error):
        from psycopg.types.json import Jsonb
        return await (await conn.execute('''UPDATE niusha_v3.financial_operations SET revision=%s,status=%s,bank_revision=%s,state_version=%s,
                plan=%s,quote=%s,digest=%s,challenge=%s,expires_at=%s,error_code=%s,otp_digest=NULL,otp_expires_at=NULL,otp_attempts=0,updated_at=now()
                WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s RETURNING *''',
                (rev,status,bank['bank_revision'],state.version+1,Jsonb(plan.model_dump(mode='json')),Jsonb(q),new_digest,challenge,expiry,error,
                 *self._args(context),proposal.operation_id))).fetchone()

    async def list_operations(self, conn, context):
        return await (await conn.execute('''SELECT * FROM niusha_v3.financial_operations WHERE customer_id=%s AND conversation_id=%s
                ORDER BY created_at DESC,operation_id DESC LIMIT 100''',self._args(context))).fetchall()

    async def set_otp(self, conn, context, operation_id, hashed, expiry):
        await conn.execute('''UPDATE niusha_v3.financial_operations SET otp_digest=%s,otp_expires_at=%s,otp_attempts=0
                WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s''',
                (hashed,expiry,*self._args(context),operation_id))

    async def replace_tail(self, conn, context, operation_id, tail):
        from psycopg.types.json import Jsonb
        await conn.execute('UPDATE niusha_v3.financial_operations SET sequence_tail=%s WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s',(Jsonb(tail),*self._args(context),operation_id))

    async def increment_otp_attempts(self, conn, context, operation_id):
        return await (await conn.execute('''UPDATE niusha_v3.financial_operations SET otp_attempts=otp_attempts+1
                                WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s RETURNING *''',
                                (*self._args(context),operation_id))).fetchone()

    async def finish_revision(self, conn, context, *, operation_id, rev, status, bank_rev, state, plan, q, new_digest, challenge, expiry, receipt, error):
        from psycopg.types.json import Jsonb
        return await (await conn.execute('''UPDATE niusha_v3.financial_operations SET revision=%s,status=%s,bank_revision=%s,state_version=%s,
                plan=%s,quote=%s,digest=%s,challenge=%s,expires_at=%s,receipt=%s,error_code=%s,otp_digest=NULL,otp_expires_at=NULL,otp_attempts=0,updated_at=now()
                WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s RETURNING *''',
                (rev,status,bank_rev,state.version+1,Jsonb(plan.model_dump(mode='json')),Jsonb(q),new_digest,challenge,expiry,
                 Jsonb(receipt) if receipt is not None else None,error,*self._args(context),operation_id))).fetchone()

    async def link_successor(self, conn, context, operation_id, next_row):
        return await (await conn.execute('''UPDATE niusha_v3.financial_operations SET next_operation_id=%s
                        WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s RETURNING *''',
                        (next_row['operation_id'],*self._args(context),operation_id))).fetchone()

    async def invalidate_owner(self, conn, context):
        await conn.execute('''UPDATE niusha_v3.financial_operations SET status='INVALIDATED',challenge=NULL,otp_digest=NULL,otp_expires_at=NULL,otp_attempts=0,error_code='DATASET_RESET',updated_at=now()
                WHERE customer_id=%s AND status IN ('WAITING_INPUT','AWAITING_CONFIRMATION')''',(context.customer_id,))

    async def list_remote_operations(self, conn, context):
        return await (await conn.execute("""
                SELECT * FROM niusha_v3.financial_operations WHERE customer_id=%s AND conversation_id=%s
                ORDER BY (status IN ('UNKNOWN','DISPATCHING')) DESC,created_at DESC LIMIT 100""",
                self._args(context))).fetchall()

    async def active_session(self, conn, context):
        return await (await conn.execute("""
            SELECT 1 FROM niusha_v3.bank_demo_sessions WHERE customer_id=%s AND token_hash=%s
            AND expires_at>clock_timestamp() FOR SHARE""",
            (context.customer_id, context.session_id.removeprefix('demo-session-')))).fetchone()

    async def invalidate_quote(self, conn, context, row):
        return await (await conn.execute("""
            UPDATE niusha_v3.financial_operations SET status='WAITING_INPUT',challenge=NULL,
            otp_digest=NULL,otp_expires_at=NULL,error_code='REQUOTE_REQUIRED',updated_at=now()
            WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s RETURNING *""",
            (*self._args(context), row['operation_id']))).fetchone()

    async def bind_remote_otp(self, conn, context, operation_id, row, expiry):
        await conn.execute("""UPDATE niusha_v3.financial_operations SET otp_digest=%s,
                otp_expires_at=%s WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s""",
                (row['digest'], expiry, *self._args(context), operation_id))

    async def lock_dispatch_owner(self, conn, context):
        await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (context.customer_id,))

    async def pending_dispatch(self, conn, context):
        return await (await conn.execute("""
                        SELECT 1 FROM niusha_v3.remote_dispatch WHERE customer_id=%s
                        AND status IN ('DISPATCHING','ACKNOWLEDGED','UNKNOWN') LIMIT 1""",
                        (context.customer_id,))).fetchone()

    async def consume_challenge(self, conn, context, operation_id):
        return await (await conn.execute("""
                        UPDATE niusha_v3.financial_operations SET status='DISPATCHING',challenge=NULL,
                        updated_at=now() WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s
                        RETURNING *""", (*self._args(context), operation_id))).fetchone()

    async def lock_dispatch(self, conn, key):
        return await (await conn.execute("""
            SELECT * FROM niusha_v3.remote_dispatch WHERE customer_id=%s AND conversation_id=%s
            AND operation_id=%s FOR UPDATE""", key)).fetchone()

    async def record_proof(self, conn, key, status, details):
        await conn.execute("""UPDATE niusha_v3.remote_dispatch SET status=%s,
            transaction_id=coalesce(%s,transaction_id),updated_at=now()
            WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s""",
            (status, details and details['transaction_id'], *key))

    async def settle_operation(self, conn, key, status, receipt, error):
        from psycopg.types.json import Jsonb
        return await (await conn.execute("""UPDATE niusha_v3.financial_operations
            SET status=%s,receipt=%s,error_code=%s,updated_at=now()
            WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s RETURNING *""",
            (status, Jsonb(receipt) if receipt else None, error, *key))).fetchone()

    async def finish_sequence(self, conn, key, following):
        return await (await conn.execute("""UPDATE niusha_v3.financial_operations
                SET next_operation_id=%s,error_code=%s WHERE customer_id=%s AND conversation_id=%s
                AND operation_id=%s RETURNING *""", (following and following['operation_id'],
                None if following else 'SEQUENCE_STOPPED', *key))).fetchone()

    async def reserve_dispatch(self, conn, key, fingerprint, operation, guard_digest):
        return await (await conn.execute("""
            INSERT INTO niusha_v3.remote_dispatch
            (customer_id,conversation_id,operation_id,request_digest,operation,status,guard_digest)
            VALUES (%s,%s,%s,%s,%s,'DISPATCHING',%s)
            ON CONFLICT DO NOTHING RETURNING operation_id""", (*key, fingerprint, operation, guard_digest))).fetchone()

    async def acknowledge_dispatch(self, conn, key, tid):
        await conn.execute("""UPDATE niusha_v3.remote_dispatch
                    SET status='ACKNOWLEDGED',transaction_id=%s,updated_at=now()
                    WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s
                    AND status IN ('DISPATCHING','UNKNOWN','ACKNOWLEDGED')
                    AND (transaction_id IS NULL OR transaction_id=%s)""", (tid, *key, tid))

    async def mark_unknown(self, conn, key):
        await conn.execute("""UPDATE niusha_v3.remote_dispatch
                    SET status='UNKNOWN',updated_at=now()
                    WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s
                    AND status='DISPATCHING' AND transaction_id IS NULL""", key)
