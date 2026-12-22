"""M11 durable workflow ledger, trusted event boundary and reconciliation.

All writes lock the conversation and then the owner bank row. Execution is a
local synthetic database transaction: balance, receipt, event and state commit
or roll back together. No remote effect or automatic retry is possible.
"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from secrets import token_hex, compare_digest
from ..contracts import ConversationState, ExecutionEvent, FinancialBlock, Response, ResponseOrigin, Run, RunStatus, ExecutionOwner
from app.v3.application.ports.storage import NotFound, VersionConflict, StorageUnavailable
from app.v3.domain.security.context import AccessDenied
from app.v3.application.ports.llm import ProviderError
from ..banking.provider import local_transactions
from app.v3.domain.financial.contracts import Plan, Prepare, Revision, Confirm, Cancel, DraftRevision, DraftDirectory, parse_plan, OtpRequest, TransferRequest
from app.v3.domain.financial.domain import authorize, digest, quote, apply, directory, Rejected, PENDING, TERMINAL, CONFIRM_PERMISSION

from app.v3.domain.financial.aliases import alias_key
from . import mock_otp, installment_funding
from app.v3.domain.calendar import jalali_display

TTL=timedelta(minutes=10)
MAX_OPERATIONS=1000
NOTICE='پیش‌نویس عملیات آماده بررسی است؛ هنوز هیچ عملیات مالی انجام نشده است.'
PROMPT=('\nMOCK financial proposals only, never execution. For one simple unconditional transfer by name use final JSON {\"kind\":\"financial_transfer_request\",\"source_alias\":\"account name\",\"target_alias\":\"account or synthetic destination name\",\"amount\":123,\"unit\":\"TOMAN\"}. Copy user values; omit unknowns. Backend resolves unique scoped aliases, previews, then requires explicit UI confirmation and demo OTP. Never ask for OTP in chat. For transfer, full installment payment or synthetic destination registration final JSON may be '
        '{"kind":"financial_proposal","plan":{"kind":"TRANSFER","source_account_id":"observed id","destination_account_id":"observed id","amount":123,"unit":"TOMAN"}}. '
        'Other kinds PAY_INSTALLMENT (source_account_id,installment_id), REGISTER_DESTINATION (alias,destination_kind:SYNTHETIC_ACCOUNT|SYNTHETIC_CARD). '
        'TRANSFER destination_id OR destination_account_id; omit unknowns. For revisions read list_financial_drafts then final {"kind":"financial_revision","operation_id":"observed id","revision":0,"changes":{"amount":123}} (null clears, omission keeps). Cancel via UI. Never invent amount/unit/ID, substitute source, discard conditions, or authorize. BATCH: members=[{plan: complete transfer or installment, condition?:{account_id,op:GT|GTE|EQ|NE|LT|LTE,amount_rial} or {entity,filter (catalog predicate/group),quantifier:EXISTS|NOT_EXISTS}}], or funding={source_account_ids (explicit order),destination_account_id or destination_id,amount,unit,reserve_rial,max_per_source_rial,max_sources}. Only explicit delegation; STOP_ON_FAILURE. Preserve conditions. Text confirmation is not authority.')

def parse_proposal(raw, *, allowed, context, run, observations=None):
    from ..interactions.service import _strict_json
    from app.v3.application.ports.llm import ProviderError
    from pydantic import ValidationError
    import re
    if not isinstance(raw,str): return None
    raw=raw.strip()
    if raw.startswith('```'):
        match=re.fullmatch(r'```(?:json)?[ \t]*\r?\n(.*?)\r?\n```',raw,re.S|re.I)
        if not match: return None
        raw=match[1]
    if not raw.startswith('{') or len(raw)>32000: return None
    try: data=_strict_json(raw)
    except (ValueError,RecursionError): return None
    if not isinstance(data,dict) or data.get('kind') not in ('financial_proposal','financial_revision','financial_transfer_request'): return None
    if not allowed: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    authorize(context); context.require_access(run.scope)
    try:
        from app.v3.domain.financial.contracts import Proposal
        if data['kind']=='financial_transfer_request':
            return TransferRequest.model_validate(data)
        if data['kind']=='financial_revision':
            rev=DraftRevision.model_validate(data)
            # Explicitly use fresh scoped directory evidence, not invented IDs.
            found=False
            for o in (observations or {}).values():
                if (o.source=='financial-draft-directory-v1' and o.tool_name=='list_financial_drafts'
                        and o.scope==run.scope and o.run_id==run.run_id and o.valid_until and o.valid_until>now()):
                    found=found or any(item.operation_id==rev.operation_id and item.revision==rev.revision for item in DraftDirectory.model_validate(o.data).items)
            if not found: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
            return rev
        plan=Proposal.model_validate(data).plan
        members=[plan] if isinstance(plan,Plan) else [m.plan for m in plan.members or []]
        if any(m.source_hint or m.target_hint or m.destination_reference or m.balance_condition for m in members): raise ValueError('UI-only destination fields')
        return plan
    except (ValidationError,ValueError): raise ProviderError('INVALID_FINANCIAL_PROPOSAL') from None

def now(): return datetime.now(timezone.utc)

def binding(context,operation_id,revision,plan,q,bank,state_version,expiry):
    from app.v3.domain.financial.contracts import persisted_plan
    return digest({'scope':context.scope.model_dump(),'operation_id':operation_id,'revision':revision,
                   'plan':persisted_plan(plan),'quote':q,'generation':bank['generation'],
                   'bank_revision':bank['bank_revision'],'state_version':state_version,'expires_at':expiry.astimezone(timezone.utc).isoformat()})

def public(row,bank,state,*,include_challenge=True,include_step=True):
    live=row['status']=='AWAITING_CONFIRMATION' and row['generation']==bank['generation'] and row['bank_revision']==bank['bank_revision'] and row['state_version']==state.version and not state.active_run_ref and row['expires_at']>now()
    # Never return challenges in snapshots, list or audit; only scoped live GET/event responses.
    result={k:row[k] for k in ('operation_id','revision','status','plan','quote','expires_at','receipt','error_code')}
    result.update(expected_version=state.version,confirmable=bool(live),synthetic=True,
                  needs_revision=row['status'] in PENDING and (row['bank_revision']!=bank['bank_revision'] or row['state_version']!=state.version or row['expires_at']<=now()),
                  generation_valid=row['generation']==bank['generation'])
    if (include_step and row['status']=='WAITING_INPUT' and result['generation_valid'] and row['plan']['kind'] in ('TRANSFER','PAY_INSTALLMENT') and not state.active_run_ref):
        from .stateful import next_step
        result['next_step']=next_step(row['plan'],bank['data'],bank['workflow_data'],state.customer_id,error=row.get('error_code'))
        if row['plan']['kind']=='TRANSFER':
            from .stateful import transfer_context
            result['draft_labels']=transfer_context(row,bank,state.customer_id)
    if (include_step and row['status'] in PENDING and result['generation_valid']
            and row['plan']['kind'] in ('TRANSFER','PAY_INSTALLMENT') and not state.active_run_ref):
        from .edit_controls import edit_controls
        result['edit_controls']=edit_controls(row['plan'],bank['data'],bank['workflow_data'],state.customer_id)
        if row['plan'].get('member_condition'): result['edit_controls']=[]
        if row['plan'].get('balance_condition'):
            result['edit_controls']=[c for c in result['edit_controls'] if c['slot'] not in ('source_account_id','source_card_id','amount','unit','transfer_method')]
    payment=installment_funding.payment_for(row.get('sequence_tail'))
    if include_step and payment and row['status'] in PENDING and result['generation_valid'] and not state.active_run_ref:
        info,reason=installment_funding.details(Plan.model_validate(row['plan']),payment,bank,state.customer_id)
        result['funding_summary']=info
        if reason: result['next_step']=installment_funding.recovery(Plan.model_validate(row['plan']),payment,bank,state.customer_id,reason)
        if 'edit_controls' in result:
            # Target, currency and shortfall are derived from the fixed payment dependency.
            result['edit_controls']=[c for c in result['edit_controls'] if c['slot'] not in ('amount','unit','destination','destination_card_id')]
            # A card may still be selected on the fixed destination account.
    if row['plan'].get('balance_condition'):
        c=row['quote'].get('balance_condition',{})
        result['goal_state']={'balance':'COMPLETED' if c else 'PENDING','condition':'MET' if c.get('matched') else 'NOT_MET' if c else 'PENDING',
            'preparation':row['status'],'execution':'COMPLETED' if row['status']=='SUCCEEDED' else 'SKIPPED' if row['status'] in TERMINAL else 'PENDING'}
    if row.get('sequence_tail'):
        from .ranked_installments import selection_view
        ranked=selection_view(row,bank,state.customer_id) if include_step and result['generation_valid'] and not state.active_run_ref and row['status']=='WAITING_INPUT' else None
        if ranked is not None and row['status']=='WAITING_INPUT':
            result['next_step']=ranked; result['edit_controls']=[]
        else: result['sequence_remaining']=len(row['sequence_tail'])
    if row.get('next_operation_id'): result['next_operation_id']=row['next_operation_id']
    if result.get('next_step') and row['expires_at']>now():
        from .fast_path import choice_token
        result['selection_token']=choice_token(row,result['next_step'])
    if live and include_challenge:
        result.update(digest=row['digest'],challenge=row['challenge'])
        if bank.get('remote'):
            result['otp_status']='NOT_ISSUED' if row['quote'].get('otp_required') else 'NOT_REQUIRED'
        else:
            result['otp_status']=mock_otp.state(row,now())
        if row.get('otp_expires_at'): result['otp_expires_at']=row['otp_expires_at']
    return result

class FinancialWorkflowService:
    def __init__(self,repo,bank=None):
        self.repo=repo
        self.bank=bank if bank is not None else local_transactions(repo)

    def _can_confirm(self,context):
        return CONFIRM_PERMISSION.issubset(context.permissions)

    def _enabled(self,context,*,confirm=False):
        if not self.repo.settings.financial_workflows_enabled: raise AccessDenied('ACCESS_DENIED')
        authorize(context,confirm=confirm)

    async def _locked(self,conn,context):
        await self.repo._get(conn,context.scope,lock=True)
        state=await self.repo._state(conn,context.scope)
        bank=await self.bank.load(conn,context,lock=True)
        if 'generation' not in bank: raise StorageUnavailable('FINANCIAL_SCHEMA_REQUIRED')
        return state,bank

    def _args(self,context): return (context.customer_id,context.conversation_id)

    async def _operation(self,conn,context,operation_id):
        row=await (await conn.execute('''SELECT * FROM niusha_v3.financial_operations
            WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s FOR UPDATE''',(*self._args(context),operation_id))).fetchone()
        if not row: raise NotFound('NOT_FOUND')
        return row

    async def _prior(self,conn,context,event_id,request_digest,action):
        row=await (await conn.execute('''SELECT operation_id,request_digest,action FROM niusha_v3.financial_events
            WHERE customer_id=%s AND conversation_id=%s AND client_event_id=%s''',(*self._args(context),event_id))).fetchone()
        if row:
            if row['request_digest']!=request_digest or row['action']!=action: raise VersionConflict('FINANCIAL_EVENT_CONFLICT')
            return await self._operation(conn,context,row['operation_id'])
        return None

    async def _event(self,conn,context,event_id,request_digest,action,row):
        from psycopg.types.json import Jsonb
        snapshot={k:row[k] for k in ('plan','quote','digest','generation','bank_revision','state_version','receipt','error_code')}
        snapshot['expires_at']=row['expires_at'].isoformat()
        await conn.execute('''INSERT INTO niusha_v3.financial_events
            (customer_id,conversation_id,client_event_id,operation_id,request_digest,action,result_status,revision,snapshot)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)''',(*self._args(context),event_id,row['operation_id'],request_digest,action,row['status'],row['revision'],Jsonb(snapshot)))

    async def _state_event(self,conn,context,state,row,action):
        updates={}
        if action=='RESET':
            updates['memory']=state.memory.model_copy(update={'version':state.memory.version+1,'presentations':(),'selection':None})
        proposed=ConversationState.model_validate({**state.model_dump(),**updates,'version':state.version+1,
            'last_event_sequence':state.last_event_sequence+1,'pending_interaction_refs':()})
        event=ExecutionEvent(**context.scope.model_dump(),event_id=uuid4().hex,sequence=proposed.last_event_sequence,
            type='FINANCIAL_'+action,timestamp=now(),payload={'operation_id':row['operation_id'],'revision':row['revision'],
                'status':row['status'],'error_code':row['error_code'],'synthetic':True})
        await self.repo._write_state(conn,state,proposed,event)
        return proposed

    async def _terminal_history(self,conn,context,state,row,action,next_row=None):
        """Commit a backend-owned run and receipt with the financial transaction.

        No model call, and no claim of success before the database commits.
        """
        from ..storage.postgres import json_data
        stamp=now(); args=self._args(context)
        user_text='تأیید عملیات' if action=='CONFIRM' else 'لغو عملیات'
        reason='FINANCIAL_'+row['status']
        run=Run(**context.scope.model_dump(),run_id=uuid4().hex,message_id=uuid4().hex,
            original_request=user_text,created_at=stamp,execution_owner=ExecutionOwner.WORKFLOW,
            checkpoint_ref=row['operation_id'],status=RunStatus.COMPLETED,version=1,termination_reason=reason)
        content=terminal_summary(row)
        block=FinancialBlock(type='receipt' if row['status'] in ('SUCCEEDED','PARTIAL','FAILED_BATCH') else 'execution_status',
            operation_id=row['operation_id'],revision=row['revision'],status=row['status'],content=content)
        blocks=(block,)
        if next_row is not None:
            next_content=historical_summary(next_row)
            if installment_funding.payment_for(row.get('sequence_tail')):
                next_content='عملیات دوم از دو عملیات — پرداخت قسط از حساب تأمین‌شده. '+next_content
            blocks+=(FinancialBlock(type='execution_status' if next_row['status']=='FAILED' else 'operation_summary',operation_id=next_row['operation_id'],revision=next_row['revision'],status=next_row['status'],content=next_content),)
            content+='\n'+next_content
        snapshot=Response(**context.scope.model_dump(),response_id=uuid4().hex,run_id=run.run_id,
            origin=ResponseOrigin.WORKFLOW,created_at=stamp,blocks=blocks)
        await conn.execute('''INSERT INTO niusha_v3.messages(customer_id,conversation_id,message_id,role,content,created_at,run_id)
            VALUES (%s,%s,%s,'user',%s,%s,%s)''',(*args,run.message_id,user_text,stamp,run.run_id))
        await conn.execute('''INSERT INTO niusha_v3.runs(customer_id,conversation_id,run_id,message_id,status,version,created_at,data)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)''',(*args,run.run_id,run.message_id,run.status.value,run.version,stamp,
                json_data(run,('customer_id','conversation_id','run_id','message_id','status','version','created_at'))))
        async def event(current,kind,payload,*,message=False):
            next_state=ConversationState.model_validate({**current.model_dump(),'version':current.version+1,'last_event_sequence':current.last_event_sequence+1,'pending_interaction_refs':()})
            record=ExecutionEvent(**context.scope.model_dump(),event_id=uuid4().hex,sequence=next_state.last_event_sequence,
                type=kind,run_id=run.run_id,timestamp=now(),payload=payload)
            await self.repo._write_state(conn,current,next_state,record,message_added=message)
            return next_state
        state=await event(state,'FINANCIAL_ACTION_ACCEPTED',{'node_id':'request','node_type':'USER_INTERACTION','name':'mock_financial_event','parents':[],'status':'SUCCESS','inference_count':0},message=True)
        parent='request'
        if row['plan']['kind']=='BATCH' and row['receipt'] is not None:
            for item,approved in zip(row['receipt']['items'],row['receipt']['quote']['items'],strict=True):
                node='member-'+str(item['index']+1)
                # This is a recorded outcome, not an invented tool invocation.
                # SUCCESS denotes recording; business_outcome is the actual effect.
                state=await event(state,'BATCH_MEMBER_RECORDED',{'node_id':node,'node_type':'WORKFLOW','name':'batch_member_result',
                    'parents':[parent],'status':'SUCCESS','member_index':item['index'],'business_outcome':item['status'],
                    'condition':approved['condition'] if item['status']!='NOT_EXECUTED' else None,
                    'error_code':item['error_code'],'inference_count':0})
                parent=node
        # The workflow node denotes successful processing of the trusted event,
        # not a successful debit. The separate business outcome is authoritative.
        state=await event(state,'FINANCIAL_OUTCOME_RECORDED',{'node_id':'workflow','node_type':'WORKFLOW','name':'mock_financial_outcome','parents':[parent],'status':'SUCCESS','business_outcome':row['status'],'inference_count':0})
        state=await event(state,'RESPONSE_VALIDATED',{'node_id':'response','node_type':'RESPONSE','name':'verified_financial_outcome','parents':['workflow'],'status':'PENDING','inference_count':0})
        await conn.execute('''INSERT INTO niusha_v3.messages(customer_id,conversation_id,message_id,role,content,created_at,run_id,response_id)
            VALUES (%s,%s,%s,'assistant',%s,%s,%s,%s)''',(*args,uuid4().hex,content,stamp+timedelta(microseconds=1),run.run_id,snapshot.response_id))
        return await event(state,'RUN_COMPLETED',{'reason':reason,'response':snapshot.model_dump(mode='json')},message=True)

    def _quote(self,plan,bank,context,sequence_tail=None):
        if sequence_tail and sequence_tail[0].get('ranked_candidates'):
            return {'missing':plan.missing()},'WAITING_INPUT',None
        payment=installment_funding.payment_for(sequence_tail)
        if payment:
            info,reason=installment_funding.details(plan,payment,bank,context.customer_id)
            if reason: return {'missing':plan.missing()},'WAITING_INPUT',reason
            if plan.unit!='IRR' or plan.scale is not None or plan.amount!=info['shortfall_rial']:
                return {'missing':plan.missing()},'WAITING_INPUT','FUNDING_DEPENDENCY_CHANGED'
        try:
            q,status=quote(plan,bank['data'],bank['workflow_data'],context.customer_id)
            return q,status,'CONDITION_NOT_MET' if status=='FAILED' and q.get('balance_condition') else None
        except Rejected as exc:
            q={'missing':plan.missing()}
            if isinstance(plan,Plan) and plan.balance_condition and plan.source_account_id:
                from app.v3.domain.financial.batch import condition_view
                q['balance_condition']=condition_view(plan.balance_condition,bank['data'],bank['workflow_data'],context.customer_id)
                return q,'FAILED',str(exc)
            return q,'WAITING_INPUT',str(exc)

    async def _prepare_quote(self,plan,bank,context,sequence_tail=None):
        return self._quote(plan,bank,context,sequence_tail)

    async def _revise(self,context,state,bank,row,changes):
        return self._revision(context,state,bank,row,changes)

    async def _create(self,conn,context,state,bank,plan,event_id,request_digest,action,sequence_tail=None):
        from psycopg.types.json import Jsonb
        # Bound per-chat storage; durable receipts are never discarded to make room.
        count=await (await conn.execute('SELECT count(*) AS n FROM niusha_v3.financial_operations WHERE customer_id=%s AND conversation_id=%s',self._args(context))).fetchone()
        if count['n']>=MAX_OPERATIONS: raise VersionConflict('FINANCIAL_OPERATION_LIMIT')
        operation_id=uuid4().hex; expiry=now()+TTL
        plan=complete_card_slots(plan,bank,context.customer_id)
        q,status,error=await self._prepare_quote(plan,bank,context,sequence_tail)
        challenge=token_hex(16) if status=='AWAITING_CONFIRMATION' else None
        d=binding(context,operation_id,0,plan,q,bank,state.version+1,expiry)
        row=await (await conn.execute('''INSERT INTO niusha_v3.financial_operations
            (customer_id,conversation_id,operation_id,revision,status,generation,bank_revision,state_version,plan,quote,digest,challenge,expires_at,error_code)
            VALUES (%s,%s,%s,0,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *''',
            (*self._args(context),operation_id,status,bank['generation'],bank['bank_revision'],state.version+1,
             Jsonb(plan.model_dump(mode='json')),Jsonb(q),d,challenge,expiry,error))).fetchone()
        if sequence_tail:
            row=await (await conn.execute('''UPDATE niusha_v3.financial_operations SET sequence_tail=%s
                WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s RETURNING *''',
                (Jsonb(sequence_tail),*self._args(context),operation_id))).fetchone()
        await self._event(conn,context,event_id,request_digest,action,row)
        return row

    def _revision(self,context,state,bank,row,changes):
        rev=row['revision']+1
        if rev>100: raise VersionConflict('REVISION_LIMIT')
        changes=dict(changes)
        if row['plan'].get('balance_condition'):
            fixed=['amount','unit','scale']
            if row['plan'].get('source_account_id'): fixed.append('source_account_id')
            if row['plan'].get('source_card_id'): fixed.append('source_card_id')
            if row['plan'].get('transfer_method') not in (None,'UNSELECTED'): fixed.append('transfer_method')
            if any(k in changes and changes[k]!=row['plan'].get(k) for k in fixed):
                raise VersionConflict('CONDITION_DEPENDENCY_CHANGED')
        if 'destination_reference' in changes: raise ValueError('Use structured destination input')
        if 'destination_input' in changes:
            from app.v3.domain.financial.recipient_resolution import destination_token
            old=Plan.model_validate(row['plan'])
            if old.kind!='TRANSFER' or not old.target_hint or old.destination_id or old.destination_account_id or old.destination_reference or set(changes)!={'destination_input'}:
                raise ValueError('Destination input not expected')
            changes={'destination_reference':(self.bank.destination(context,old.transfer_method,changes['destination_input'])
                                              if bank.get('remote') else destination_token(changes['destination_input'],old.transfer_method,context.customer_id))}
        values={**row['plan'],**changes}
        if (row['plan'].get('selection_due_date') and row['plan'].get('installment_id')
                and any(k in changes and changes[k]!=row['plan'].get(k) for k in ('loan_id','installment_id'))):
            # Editing an already chosen row starts a new explicit selection.
            values['selection_due_date']=None
        if values['kind']=='TRANSFER':
            if row['plan'].get('transfer_method') is not None and values.get('transfer_method') is None:
                values['transfer_method']='UNSELECTED'
            if 'transfer_method' in changes and values['transfer_method']!='INTERBANK':
                values['rail']=None
            if changes.get('source_account_id'):
                values['source_hint']=None
                if values.get('balance_condition'):
                    values['balance_condition']={**values['balance_condition'],'account_id':changes['source_account_id']}
            if changes.get('destination_id') or changes.get('destination_account_id'):
                values.update(target_hint=None,destination_reference=None)
            if 'target_hint' in changes and 'destination_reference' not in changes:
                values['destination_reference']=None
            if 'transfer_method' in changes and changes['transfer_method']!=row['plan'].get('transfer_method') and values.get('destination_reference'):
                values['destination_reference']=None
            if 'source_account_id' in changes and 'source_card_id' not in changes:
                values['source_card_id']=None
            if any(k in changes for k in ('destination_account_id','destination_id')) and 'destination_card_id' not in changes:
                values['destination_card_id']=None
        payment=installment_funding.payment_for(row.get('sequence_tail'))
        if payment:
            # Never let a revision silently break the dependency. Recompute the
            # amount under the locked bank snapshot, never reuse model arithmetic.
            if any(k in changes and changes[k]!=row['plan'].get(k) for k in ('amount','unit','scale','destination_account_id','destination_id','destination_reference','target_hint')):
                raise VersionConflict('FUNDING_DEPENDENCY_CHANGED')
            candidate=Plan.model_validate(values)
            info,_=installment_funding.details(candidate,payment,bank,context.customer_id)
            deficit=info['shortfall_rial']
            if 0<deficit<=10**12 and deficit%10==0:
                values.update(amount=deficit,unit='IRR',scale=None)
        plan=complete_card_slots(parse_plan(values),bank,context.customer_id); expiry=now()+TTL
        q,status,error=self._quote(plan,bank,context,row.get('sequence_tail'))
        challenge=token_hex(16) if status=='AWAITING_CONFIRMATION' else None
        new_digest=binding(context,row['operation_id'],rev,plan,q,bank,state.version+1,expiry)
        return plan,rev,expiry,q,status,error,challenge,new_digest

    def directory_capability(self):
        from ..agent.capabilities import Capability, EmptyArguments
        async def read(context,args):
            rows=(await self.list(context))['items']
            items=[{'operation_id':r['operation_id'],'revision':r['revision'],'kind':r['plan']['kind'],
                    'status':r['status'],'source_label':r['quote'].get('source_label'),'target_label':r['quote'].get('target_label')}
                   for r in rows if r['status'] in PENDING and r['generation_valid']][:12]
            return DraftDirectory(items=items).model_dump(mode='json')
        from app.v3.domain.financial.domain import PERMISSION
        return Capability('list_financial_drafts','Read scoped pending MOCK operation references for revision only; no authority or execution.',EmptyArguments,read,
            permissions=PERMISSION,source='financial-draft-directory-v1',result_schema=DraftDirectory,trace_arguments=False)

    async def active_transfer(self,context,run):
        """Only a unique live draft is offered for text continuation. No implicit selection."""
        self._enabled(context)
        async with self.repo.connection() as conn:
            if getattr(self.repo.settings,'banking_provider',None)=='omidbank':
                await self.repo._get(conn,context.scope,lock=True)
                state=await self.repo._state(conn,context.scope)
                bank={'generation':1}
            else:
                state,bank=await self._locked(conn,context)
            if state.active_run_ref!=run.run_id: raise VersionConflict('RUN_NOT_ACTIVE')
            rows=await (await conn.execute("""SELECT * FROM niusha_v3.financial_operations
                WHERE customer_id=%s AND conversation_id=%s AND generation=%s
                AND status IN ('WAITING_INPUT','AWAITING_CONFIRMATION') AND expires_at>now()
                ORDER BY created_at DESC LIMIT 2""",(*self._args(context),bank['generation']))).fetchall()
            if len(rows)!=1 or rows[0]['plan']['kind'] not in ('TRANSFER','PAY_INSTALLMENT'): return None
            from .stateful import transfer_context
            row=rows[0]
            if row.get('sequence_tail') and row['sequence_tail'][0].get('ranked_candidates'): return None
            if 'data' not in bank: bank=await self.bank.load(conn,context)
            return {'operation_id':row['operation_id'],'revision':row['revision'],
                    'summary':transfer_context(row,bank,context.customer_id)}

    async def resolve_text_choice(self,context,run):
        self._enabled(context)
        async with self.repo.connection() as conn:
            await self.repo._get(conn,context.scope,lock=True)
            state=await self.repo._state(conn,context.scope)
            if state.active_run_ref!=run.run_id: raise VersionConflict('RUN_NOT_ACTIVE')
            rows=await (await conn.execute("""SELECT * FROM niusha_v3.financial_operations
                WHERE customer_id=%s AND conversation_id=%s AND status IN ('WAITING_INPUT','AWAITING_CONFIRMATION')
                AND expires_at>now() LIMIT 2""",self._args(context))).fetchall()
            if len(rows)!=1 or rows[0]['status']!='WAITING_INPUT': return 'STALE',None
            bank=await self.bank.load(conn,context)
            return self._match_text_choice(rows[0],bank,state,run)

    @staticmethod
    def _match_text_choice(row,bank,state,run):
        from .fast_path import match
        if row['status']!='WAITING_INPUT' or row['expires_at']<=now() or row['generation']!=bank['generation']:
            return 'STALE',None
        view=public(row,bank,state.model_copy(update={'active_run_ref':None}),include_challenge=False)
        return match(row,view.get('next_step'),run.selection_token,run.original_request)

    async def preview_for_run(self,context,run,plan):
        state=await self.repo.state(context)
        async with self.repo.connection() as conn:
            return await self.prepare_for_run(conn,context,state,run,plan,preview=True)

    async def prepare_for_run(self,conn,context,state,run,plan,*,preview=False,argument_diagnostics=None):
        """Only called within the existing agent terminal transaction, no execution."""
        self._enabled(context)
        if state.active_run_ref!=run.run_id: raise VersionConflict('RUN_NOT_ACTIVE')
        bank=await self.bank.load(conn,context,lock=not preview)
        async def create(conn,context,state,bank,plan,event_id,request_digest,action,sequence_tail=None):
            if not preview:
                return await self._create(conn,context,state,bank,plan,event_id,request_digest,action,sequence_tail=sequence_tail)
            plan=complete_card_slots(plan,bank,context.customer_id)
            q,status,error=await self._prepare_quote(plan,bank,context,sequence_tail)
            return {'plan':plan.model_dump(mode='json'),'quote':q,'status':status,
                    'error_code':error,'sequence_tail':sequence_tail,'bank_revision':bank['bank_revision'],
                    'generation':bank['generation']}

        from .routing import InstallmentRequest, InstallmentContinuation, TransferContinuation, SequenceRequest, resolve_installment
        from app.v3.domain.financial.transfer_slots import ground_transfer, ground_named_transfer
        from .referenced_amount import ground_referenced_amount
        def diagnose(before,after,step_index=None):
            if argument_diagnostics is not None and context.environment=='MOCK':
                from ..observability.argument_stages import grounding_stage
                try:
                    argument_diagnostics.append(grounding_stage(before,after,
                        directory(bank['data'],bank['workflow_data'],context.customer_id),step_index))
                except Exception:
                    # Optional diagnostics must never block financial preparation.
                    argument_diagnostics.append({'step_index':step_index,'status':'UNAVAILABLE'})
        from .conditional_transfer import ConditionalTransferRequest, resolve as resolve_conditional
        if isinstance(plan,ConditionalTransferRequest):
            plan=resolve_conditional(plan,bank,context.customer_id,run.original_request)
            return await create(conn,context,state,bank,plan,'agent-'+run.run_id,digest(plan.model_dump(mode='json')),'AGENT_PREPARE')
        from .goal_tracking import conditional_money_clause
        if conditional_money_clause(run.original_request) and (isinstance(plan,(TransferRequest,SequenceRequest)) or isinstance(plan,Plan) and plan.kind=='TRANSFER'):
            # Structured legacy proposals must not silently discard the condition.
            raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
        if isinstance(plan,installment_funding.FundingRequest):
            first,tail=installment_funding.resolve(plan,bank,context.customer_id,run.original_request)
            return await create(conn,context,state,bank,first,'agent-'+run.run_id,digest(plan.model_dump(mode='json')),'AGENT_PREPARE',sequence_tail=tail)
        from .routing import RankedInstallments
        if isinstance(plan,RankedInstallments):
            from .ranked_installments import resolve
            first,tail=resolve(plan,bank,context.customer_id)
            return await create(conn,context,state,bank,first,'agent-'+run.run_id,digest(plan.model_dump(mode='json')),'AGENT_PREPARE',sequence_tail=tail)
        if isinstance(plan,SequenceRequest):
            # Freeze ordinal identities now, not after the first operation changes state.
            first,*tail=plan.steps
            resolved=[]
            multiple=sum(member.kind=='TRANSFER' for member in plan.steps)>1
            for step_index,member in enumerate(plan.steps):
                req=member.request()
                original=req
                if isinstance(req,TransferRequest):
                    req=ground_transfer(req,run.original_request,multiple_transfers=multiple)
                    req=ground_named_transfer(req,run.original_request,directory(bank['data'],bank['workflow_data'],context.customer_id),
                                              multiple_transfers=multiple,source_dependency=bool(member.source_from_previous))
                    diagnose(original,req,step_index)
                    p=resolve_transfer(req,bank,context.customer_id,require_method=True)
                else:
                    p=resolve_installment(req,bank,context.customer_id,memory=state.memory)
                resolved.append(p)
            # Tail entries contain only scoped resolved plans and an optional typed
            # reference to the immediately preceding *successful* operation.
            queued=[{'plan':p.model_dump(mode='json'),'source_from_previous':m.source_from_previous,
                     'installment_request':m.request().model_dump(mode='json') if m.kind=='PAY_INSTALLMENT' and m.row_number is None else None}
                    for m,p in zip(tail,resolved[1:],strict=True)]
            return await create(conn,context,state,bank,resolved[0],'agent-'+run.run_id,digest(plan.model_dump(mode='json')),'AGENT_PREPARE',sequence_tail=queued)
        if isinstance(plan,(TransferContinuation,InstallmentContinuation)):
            from .stateful import transfer_changes, installment_changes
            draft=await self._operation(conn,context,plan.operation_id)
            if (draft['status'] not in PENDING or draft['generation']!=bank['generation']
                    or draft['revision']!=plan.revision or draft['plan']['kind']!=('TRANSFER' if isinstance(plan,TransferContinuation) else 'PAY_INSTALLMENT') or draft['expires_at']<=now()):
                raise VersionConflict('STALE_OR_TERMINAL_OPERATION')
            if isinstance(plan,TransferContinuation):
                req=ground_transfer(plan,run.original_request,continuation=True)
                req=ground_named_transfer(req,run.original_request,directory(bank['data'],bank['workflow_data'],context.customer_id),allow_partial=True)
                req=ground_referenced_amount(req,run.original_request,directory(bank['data'],bank['workflow_data'],context.customer_id),continuation=True)
                diagnose(plan,req)
                changes=transfer_changes(req,bank,context.customer_id)
            else:
                changes=installment_changes(plan,Plan.model_validate(draft['plan']),bank,context.customer_id,state.memory)
            plan=DraftRevision(kind='financial_revision',operation_id=plan.operation_id,revision=plan.revision,changes=changes)
        elif isinstance(plan,TransferRequest):
            req=ground_transfer(plan,run.original_request)
            req=ground_named_transfer(req,run.original_request,directory(bank['data'],bank['workflow_data'],context.customer_id),allow_partial=True)
            req=ground_referenced_amount(req,run.original_request,directory(bank['data'],bank['workflow_data'],context.customer_id))
            from app.v3.domain.financial.recipient_resolution import unauthorized_source
            req=unauthorized_source(req,run.original_request,directory(bank['data'],bank['workflow_data'],context.customer_id))
            diagnose(plan,req)
            plan=resolve_transfer(req,bank,context.customer_id,require_method=True)
        elif isinstance(plan,Plan) and plan.kind=='TRANSFER':
            # Legacy structured proposals do not bypass the new slot gates.
            req=TransferRequest(kind='financial_transfer_request',amount=plan.amount,scale=plan.scale,unit=plan.unit,
                                transfer_method=None if plan.transfer_method=='UNSELECTED' else plan.transfer_method)
            req=ground_transfer(req,run.original_request)
            req=ground_referenced_amount(req,run.original_request,directory(bank['data'],bank['workflow_data'],context.customer_id))
            plan=Plan.model_validate({**plan.model_dump(),'amount':req.amount,'scale':req.scale,'unit':req.unit,
                                     'transfer_method':req.transfer_method or 'UNSELECTED'})
        if isinstance(plan,InstallmentRequest):
            plan=resolve_installment(plan,bank,context.customer_id,memory=state.memory)
        from .fast_path import TextChoice
        if isinstance(plan,TextChoice):
            if not self.repo.settings.interaction_fast_path_enabled: raise VersionConflict('FAST_PATH_DISABLED')
            row=await self._operation(conn,context,plan.operation_id)
            status,verified=self._match_text_choice(row,bank,state,run)
            if status!='RESOLVED' or verified!=plan: raise VersionConflict('STALE_TEXT_SELECTION')
            plan=DraftRevision(kind='financial_revision',operation_id=plan.operation_id,revision=plan.revision,changes=plan.changes)
        if isinstance(plan,DraftRevision):
            from psycopg.types.json import Jsonb
            if 'destination_input' in plan.changes or 'destination_reference' in plan.changes: raise ValueError('Destination input requires UI')
            proposal=plan; row=await self._operation(conn,context,proposal.operation_id)
            if 'ranked_selection' in proposal.changes or (row.get('sequence_tail') and row['sequence_tail'][0].get('ranked_candidates')): raise ValueError('Ranked selection requires UI')
            if row['status'] not in PENDING or row['generation']!=bank['generation'] or row['revision']!=proposal.revision:
                raise VersionConflict('STALE_OR_TERMINAL_OPERATION')
            plan,rev,expiry,q,status,error,challenge,new_digest=await self._revise(context,state,bank,row,proposal.changes)
            if preview:
                return {**row,'plan':plan.model_dump(mode='json'),'quote':q,'status':status,'error_code':error,
                        'bank_revision':bank['bank_revision'],'generation':bank['generation']}
            row=await (await conn.execute('''UPDATE niusha_v3.financial_operations SET revision=%s,status=%s,bank_revision=%s,state_version=%s,
                plan=%s,quote=%s,digest=%s,challenge=%s,expires_at=%s,error_code=%s,otp_digest=NULL,otp_expires_at=NULL,otp_attempts=0,updated_at=now()
                WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s RETURNING *''',
                (rev,status,bank['bank_revision'],state.version+1,Jsonb(plan.model_dump(mode='json')),Jsonb(q),new_digest,challenge,expiry,error,
                 *self._args(context),proposal.operation_id))).fetchone()
            await self._event(conn,context,'agent-'+run.run_id,digest(proposal.model_dump(mode='json')),'AGENT_REVISE',row)
            return row
        return await create(conn,context,state,bank,plan,'agent-'+run.run_id,digest(plan.model_dump(mode='json')),'AGENT_PREPARE')

    async def prepare(self,context,body):
        self._enabled(context); body=Prepare.model_validate(body.model_dump()); d=digest(body.model_dump(mode='json'))
        async with self.repo.connection() as conn:
            state,bank=await self._locked(conn,context)
            prior=await self._prior(conn,context,body.client_event_id,d,'PREPARE')
            if prior: return public(prior,bank,state,include_challenge=self._can_confirm(context))
            self._check_state(state,body.expected_version)
            row=await self._create(conn,context,state,bank,body.plan,body.client_event_id,d,'PREPARE')
            state=await self._state_event(conn,context,state,row,'PREPARED')
            return public(row,bank,state,include_challenge=self._can_confirm(context))

    def _check_state(self,state,expected):
        if state.version!=expected or state.active_run_ref: raise VersionConflict('STALE_OR_ACTIVE_RUN')

    async def list(self,context):
        self._enabled(context)
        async with self.repo.connection() as conn:
            state,bank=await self._locked(conn,context)
            rows=await (await conn.execute('''SELECT * FROM niusha_v3.financial_operations WHERE customer_id=%s AND conversation_id=%s
                ORDER BY created_at DESC,operation_id DESC LIMIT 100''',self._args(context))).fetchall()
            return {'items':[public(row,bank,state,include_challenge=False,include_step=False) for row in rows], 'expected_version':state.version}

    async def get(self,context,operation_id):
        # Lock waits for any in-flight local transaction. A successful GET is
        # authoritative reconciliation after transport loss; no implicit replay.
        self._enabled(context)
        async with self.repo.connection() as conn:
            state,bank=await self._locked(conn,context)
            return public(await self._operation(conn,context,operation_id),bank,state,include_challenge=self._can_confirm(context))

    async def options(self,context):
        self._enabled(context)
        async with self.repo.connection() as conn:
            state,bank=await self._locked(conn,context)
            rows=directory(bank['data'],bank['workflow_data'],context.customer_id)
            return {**rows,'expected_version':state.version,'synthetic':True}

    async def issue_otp(self,context,operation_id,body):
        """Issue once per exact preview; display only in a dedicated mock inbox."""
        self._enabled(context,confirm=True)
        body=OtpRequest.model_validate(body.model_dump())
        async with self.repo.connection() as conn:
            state,bank=await self._locked(conn,context)
            row=await self._operation(conn,context,operation_id)
            self._check_state(state,body.expected_version)
            result=public(row,bank,state)
            if (not result['confirmable'] or row['revision']!=body.revision
                    or not compare_digest(row['challenge'],body.challenge)
                    or not compare_digest(row['digest'],body.digest)):
                raise VersionConflict('INVALID_CONFIRMATION')
            if mock_otp.state(row,now())!='NOT_ISSUED':
                raise VersionConflict('OTP_ALREADY_ISSUED_REVISE')
            code,hashed,expiry=mock_otp.issue(row['challenge'],row['expires_at'],now())
            await conn.execute('''UPDATE niusha_v3.financial_operations SET otp_digest=%s,otp_expires_at=%s,otp_attempts=0
                WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s''',
                (hashed,expiry,*self._args(context),operation_id))
            return {'synthetic':True,'operation_id':operation_id,'revision':row['revision'],
                    'demo_code':code,'expires_at':expiry}

    async def change(self,context,operation_id,body,action):
        self._enabled(context,confirm=action=='CONFIRM')
        schema={'REVISE':Revision,'CONFIRM':Confirm,'CANCEL':Cancel}[action]
        body=schema.model_validate(body.model_dump()); d=digest({'operation_id':operation_id,'body':body.model_dump(mode='json')})
        from psycopg.types.json import Jsonb
        async with self.repo.connection() as conn:
            state,bank=await self._locked(conn,context)
            prior=await self._prior(conn,context,body.client_event_id,d,action)
            if prior: return public(prior,bank,state,include_challenge=self._can_confirm(context))
            row=await self._operation(conn,context,operation_id)
            self._check_state(state,body.expected_version)
            if row['revision']!=body.revision or row['status'] not in PENDING: raise VersionConflict('STALE_OR_TERMINAL_OPERATION')
            if row['generation']!=bank['generation']: raise VersionConflict('DATASET_GENERATION_CHANGED')
            status=row['status']; q=row['quote']; plan=parse_plan(row['plan']); expiry=row['expires_at']; rev=row['revision']; error=None; receipt=None
            challenge=None; new_digest=row['digest']; bank_rev=bank['bank_revision']
            if action=='REVISE':
                from .ranked_installments import select
                changes=body.changes
                if row.get('sequence_tail') and row['sequence_tail'][0].get('ranked_candidates'):
                    from .ranked_installments import selection_view
                    view=selection_view(row,bank,context.customer_id)
                    if view['slot']=='source_account_id':
                        if not any(changes==option['changes'] for option in view['options']):
                            raise ValueError('Invalid ranked payment source')
                    else:
                        changes,tail=select(row,bank,context.customer_id,changes)
                        row={**row,'sequence_tail':tail}
                        await conn.execute('UPDATE niusha_v3.financial_operations SET sequence_tail=%s WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s',(Jsonb(tail),*self._args(context),operation_id))
                elif 'ranked_selection' in changes: raise ValueError('Unexpected selection')
                plan,rev,expiry,q,status,error,challenge,new_digest=await self._revise(context,state,bank,row,changes)
            elif action=='CANCEL': status='CANCELLED'
            else:
                if (status!='AWAITING_CONFIRMATION' or row['challenge'] is None or not compare_digest(row['challenge'],body.challenge)
                        or not compare_digest(row['digest'],body.digest)):
                    raise VersionConflict('INVALID_CONFIRMATION')
                if expiry<=now(): status='EXPIRED'; error='CONFIRMATION_EXPIRED'
                elif row['bank_revision']!=bank_rev or row['state_version']!=state.version:
                    # An unrelated change invalidates exact quote, never silently
                    # reissues, substitutes or executes the old challenge.
                    raise VersionConflict('REQUOTE_REQUIRED')
                elif not compare_digest(row['digest'],binding(context,operation_id,rev,plan,q,bank,state.version,expiry)):
                    raise VersionConflict('INVALID_CONFIRMATION_BINDING')
                else:
                    otp_error=mock_otp.check(row,body.otp,now())
                    if otp_error:
                        if otp_error=='OTP_INVALID':
                            row=await (await conn.execute('''UPDATE niusha_v3.financial_operations SET otp_attempts=otp_attempts+1
                                WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s RETURNING *''',
                                (*self._args(context),operation_id))).fetchone()
                        return {**public(row,bank,state),'otp_error':otp_error}
                    try:
                        payment=installment_funding.payment_for(row.get('sequence_tail'))
                        if payment:
                            info,reason=installment_funding.details(plan,payment,bank,context.customer_id)
                            if reason or plan.unit!='IRR' or plan.scale is not None or plan.amount!=info['shortfall_rial']:
                                raise Rejected('FUNDING_DEPENDENCY_CHANGED')
                        data,metadata,receipt=apply(plan,q,bank['data'],bank['workflow_data'],context.customer_id,operation_id,now().date())
                    except Rejected as exc:
                        status='FAILED';error=str(exc)
                    else:
                        status=receipt['status'];bank_rev+=1
                        self._enabled(context,confirm=True)
                        await self.bank.commit_effect(conn,context,bank,data,metadata,bank_rev)
                        bank={**bank,'data':data,'workflow_data':metadata,'bank_revision':bank_rev}
            # Revisions and terminal outcomes consume old challenges atomically.
            row=await (await conn.execute('''UPDATE niusha_v3.financial_operations SET revision=%s,status=%s,bank_revision=%s,state_version=%s,
                plan=%s,quote=%s,digest=%s,challenge=%s,expires_at=%s,receipt=%s,error_code=%s,otp_digest=NULL,otp_expires_at=NULL,otp_attempts=0,updated_at=now()
                WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s RETURNING *''',
                (rev,status,bank_rev,state.version+1,Jsonb(plan.model_dump(mode='json')),Jsonb(q),new_digest,challenge,expiry,
                 Jsonb(receipt) if receipt is not None else None,error,*self._args(context),operation_id))).fetchone()
            await self._event(conn,context,body.client_event_id,d,action,row)
            state=await self._state_event(conn,context,state,row,action)
            if action in ('CONFIRM','CANCEL') and row['status'] in TERMINAL:
                next_row=None
                if action=='CONFIRM' and row['status']=='SUCCEEDED' and row.get('sequence_tail'):
                    first,*tail=row['sequence_tail']
                    # Terminal history has four state events for a single operation.
                    # Prepare next against that exact final version; it receives its own
                    # quote and challenge, but cannot execute until independently confirmed.
                    next_plan=resolve_queued_step(first,row,bank,context.customer_id)
                    next_row=await self._create(conn,context,state.model_copy(update={'version':state.version+3}),bank,next_plan,
                        uuid4().hex,digest(first),'PREPARE',sequence_tail=tail)
                    row=await (await conn.execute('''UPDATE niusha_v3.financial_operations SET next_operation_id=%s
                        WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s RETURNING *''',
                        (next_row['operation_id'],*self._args(context),operation_id))).fetchone()
                state=await self._terminal_history(conn,context,state,row,action,next_row)
                if next_row is not None and next_row['state_version']!=state.version: raise VersionConflict('SEQUENCE_VERSION_MISMATCH')
            return public(row,bank,state,include_challenge=self._can_confirm(context))

    async def reset_mock(self,context,expected_version):
        """Trusted scoped reset boundary exposed by M13; never an agent capability."""
        self._enabled(context);context.require_access(context.scope,permissions=frozenset({'mock_banking.reset'}))
        from psycopg.types.json import Jsonb
        async with self.repo.connection() as conn:
            state,bank=await self._locked(conn,context);self._check_state(state,expected_version)
            await self.bank.reset(conn,context,now().date())
            await conn.execute('''UPDATE niusha_v3.financial_operations SET status='INVALIDATED',challenge=NULL,otp_digest=NULL,otp_expires_at=NULL,otp_attempts=0,error_code='DATASET_RESET',updated_at=now()
                WHERE customer_id=%s AND status IN ('WAITING_INPUT','AWAITING_CONFIRMATION')''',(context.customer_id,))
            state=await self._state_event(conn,context,state,{'operation_id':'dataset','revision':bank['generation']+1,'status':'RESET','error_code':None},'RESET')
            return {'synthetic':True,'generation':bank['generation']+1,'expected_version':state.version}


def historical_summary(row):
    """Exact historical quote text; credentials/IDs/challenges are never embedded."""
    q=row['quote']
    if row['status']=='FAILED' and q.get('member_condition'):
        return 'شرط این مرحله برقرار نیست. این مرحله و مراحل بعدی اجرا نمی‌شوند. رسیدهای قبلی معتبرند.'
    if row['status']=='FAILED' and q.get('funds_condition'):
        c=q['funds_condition']
        return f"موجودی قابل برداشت {c['observed_rial']:,} ریال و مبلغ لازم {c['required_rial']:,} ریال است. این قسط پرداخت نشد."
    if row['status']=='FAILED' and not q.get('balance_condition'):
        if row.get('error_code')=='UNSUPPORTED_DESTINATION_REGISTRATION':
            return 'ثبت مستقل مقصد در این شبیه‌ساز پشتیبانی نمی‌شود.'
        return 'شرایط عملیات برقرار نیست. هیچ پرداختی انجام نشده است.'
    if q.get('balance_condition'):
        c=q['balance_condition']; symbol={'GT':'بیشتر از','GTE':'حداقل','LT':'کمتر از','LTE':'حداکثر','EQ':'برابر','NE':'نابرابر با'}[c['op']]
        msg=f"موجودی {c['account_label']}: {c['observed_rial']:,} ریال. شرط: {symbol} {c['amount_rial']:,} ریال. "
        if not c['matched']: return msg+'شرط برقرار نیست؛ انتقال انجام نمی‌شود.'
        if row['status']=='FAILED': return msg+'شرط برقرار است اما انتقال قابل آماده‌سازی نیست؛ هیچ انتقالی انجام نشده است.'
        return msg+'شرط برقرار است؛ انتقال در انتظار تکمیل و تأیید شماست. هنوز اجرا نشده است.'
    kinds={'TRANSFER':'انتقال وجه','PAY_INSTALLMENT':'پرداخت قسط','REGISTER_DESTINATION':'ثبت مقصد مصنوعی'}
    if row['plan']['kind']=='BATCH':
        if row['status']!='AWAITING_CONFIRMATION': return 'پیش‌نویس گروه نیاز به اصلاح دارد.'
        return f"پیش‌نمایش گروه شامل {len(q['items'])} عضو؛ مجموع برداشت برنامه‌ریزی‌شده {q['total_debit_rial']:,} ریال. ترتیب و شروط اعضا را بررسی کنید. هنوز اجرا نشده است."
    label=kinds[row['plan']['kind']]
    if installment_funding.payment_for(row.get('sequence_tail')) and row['status']!='AWAITING_CONFIRMATION':
        return 'عملیات اول از دو عملیات: تأمین کسری قسط. مبلغ از موجودی و مبلغ قسط محاسبه شده است؛ هنوز انتقال انجام نشده است.'
    if row['status']!='AWAITING_CONFIRMATION':
        if row['plan'].get('source_hint'): return 'مبدأ در میان حساب‌ها یا کارت‌های در اختیار شما نیست؛ انتقال از حساب شخص دیگر مجاز نیست.'
        return f'ابتدا {label} را تکمیل می‌کنیم.' if row.get('sequence_tail') else f'برای تکمیل {label}، اطلاعات باقی‌مانده را مشخص کنید.'
    amount=f"{q['amount_rial']:,} ریال"; fee=f"{q['fee_rial']:,} ریال"
    source=f"از {q['source_label']} " if q['source_label'] else ''
    due=f"، سررسید {jalali_display(q['installment_due_date'])}" if q['installment_due_date'] else ''
    return f"پیش‌نمایش {label} {source}به {q['target_label']}{due}؛ مبلغ {amount}، کارمزد {fee}. هنوز اجرا نشده است."


def terminal_summary(row):
    if row['status'] in ('UNKNOWN','DISPATCHING'):
        return 'نتیجه بانکی هنوز مشخص نیست. فقط وضعیت را استعلام کنید و درخواست را تکرار نکنید.'
    if row['plan']['kind']=='BATCH' and row['receipt'] is not None:
        r=row['receipt']; return f"نتیجه گروه: {r['executed_count']} عضو موفق، {r['skipped_count']} عضو رد شده به دلیل شرط. وضعیت {r['status']}. جزئیات اعضا در رسید قابل مشاهده است."
    if row['status']=='SUCCEEDED':
        receipt=row['receipt']; q=receipt['quote']
        source=f"از {q['source_label']} " if q['source_label'] else ''
        label={'TRANSFER':'انتقال وجه','PAY_INSTALLMENT':'پرداخت قسط','REGISTER_DESTINATION':'ثبت مقصد مصنوعی'}[row['plan']['kind']]
        due=f"، سررسید {jalali_display(q['installment_due_date'])}" if q['installment_due_date'] else ''
        progress=' این مرحله انجام شد ولی آماده‌سازی مرحله بعد متوقف شد.' if row.get('error_code')=='SEQUENCE_STOPPED' else ''
        return (f"رسید {label}: {source}به {q['target_label']}{due}؛ "
                f"مبلغ {q['amount_rial']:,} ریال، کارمزد {q['fee_rial']:,} ریال. "
                f"تاریخ {jalali_display(receipt['executed_date'])}.{progress}")
    labels={'FAILED':'ناموفق','CANCELLED':'لغو شده','EXPIRED':'منقضی شده','INVALIDATED':'نامعتبر شده'}
    return f"عملیات {labels[row['status']]} است. هیچ اثر مالی از این عملیات ثبت نشده است." + (
        ' مراحل بعدی اجرا نمی‌شوند و رسیدهای قبلی معتبرند.' if row.get('sequence_tail') else '')



def resolve_transfer(request,bank,customer_id,*,require_method=False):
    """Resolve a unique account/card reference; cards retain linked account identity."""
    from app.v3.domain.financial.transfer_slots import matching_aliases
    from app.v3.domain.financial.recipient_resolution import recipient_matches
    rows=directory(bank['data'],bank['workflow_data'],customer_id)
    accounts=rows['accounts']; cards=[r for r in rows['cards'] if r['status']=='ACTIVE']
    def endpoints(alias, *, source):
        prefix='source' if source else 'destination'
        found=[{prefix+'_account_id':r['account_id']} for r in matching_aliases(accounts,alias)]
        found.extend({prefix+'_account_id':r['account_id'],prefix+'_card_id':r['card_id']} for r in matching_aliases(cards,alias))
        if not source:
            found.extend({'destination_id':r['destination_id']} for r in recipient_matches(rows['destinations'],alias))
        return found[0] if len(found)==1 else {}
    src=endpoints(request.source_alias,source=True); dst=endpoints(request.target_alias,source=False)
    return Plan(kind='TRANSFER',amount=request.amount,unit=request.unit,scale=request.scale,
                transfer_method=request.transfer_method or ('UNSELECTED' if require_method else None),
                source_hint=request.source_alias if not src else None,
                target_hint=request.target_alias if not dst else None,
                **src,**dst)


def resolve_queued_step(entry, previous, bank, customer_id):
    """Backward-compatible durable queue; resolve dependent inputs after success."""
    if 'plan' not in entry: return Plan.model_validate(entry)
    plan=Plan.model_validate(entry['plan'])
    if entry.get('installment_request'):
        from .routing import InstallmentRequest, resolve_installment
        plan=resolve_installment(InstallmentRequest.model_validate(entry['installment_request']),bank,customer_id)
    ref=entry.get('source_from_previous')
    if ref and previous['status']=='SUCCEEDED':
        old=Plan.model_validate(previous['plan'])
        identity=old.source_account_id if ref=='SOURCE' else old.destination_account_id
        plan=Plan.model_validate({**plan.model_dump(),'source_account_id':identity,'source_card_id':None})
    return plan


def complete_card_slots(plan,bank,customer_id):
    if not isinstance(plan,Plan) or plan.kind!='TRANSFER' or plan.transfer_method!='CARD_TO_CARD': return plan
    rows=directory(bank['data'],bank['workflow_data'],customer_id)
    updates={}
    for account_key,card_key in (('source_account_id','source_card_id'),('destination_account_id','destination_card_id')):
        if not getattr(plan,account_key) or getattr(plan,card_key): continue
        candidates=[c for c in rows['cards'] if c['account_id']==getattr(plan,account_key) and c['status']=='ACTIVE']
        if len(candidates)==1: updates[card_key]=candidates[0]['card_id']
    return Plan.model_validate({**plan.model_dump(),**updates})
