"""M07 conversation-local memory and pure, revision-aware task proposals.

The durable source is ConversationState. A MemorySession is a per-run working
copy; only accepted responses may commit its changes. No historical bank value
or permission is stored as current evidence.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import uuid4
from pydantic import Field, model_validator
from ..contracts import (Contract, Identifier, NonNegativeInt, PositiveInt, MemorySnapshot,
    HistoricalEntity, PresentedCollection, TaskRecord, TaskCheckpoint, Task, TaskStatus,
    Operation, OperationStatus, ConversationNote, PresentationSelection)
from app.v3.domain.queries.catalog import CATALOG, COMPUTE_SOURCE, BANK_DATA_SOURCES, EntityName
from app.v3.domain.banking.access import PERMISSION
from app.v3.domain.security.synthetic_text import safe_text
from app.v3.application.ports.llm import ProviderError
from app.v3.application.ports.storage import VersionConflict
from ..agent.capabilities import Capability

MEMORY_SOURCE = 'conversation-memory-v1'
PROPOSAL_SOURCE = 'conversation-task-proposal-v1'
NOTE_SOURCE = 'conversation-note-proposal-v1'
OPEN = {TaskStatus.OPEN, TaskStatus.WAITING_FOR_INPUT, TaskStatus.SUSPENDED}
ParamKey = Literal['subject','scope','period','amount','unit','filter','sort','limit','constraint','method','destination']
Span = Annotated[str, Field(strict=True, min_length=1, max_length=256)]


class Delta(Contract):
    field: ParamKey
    op: Literal['SET','CLEAR','KEEP']
    value: Span | None = None

    @model_validator(mode='after')
    def value_required(self):
        if (self.op == 'SET') != (self.value is not None):
            raise ValueError('SET requires a value; CLEAR/KEEP forbid one')
        return self


class TaskChange(Contract):
    action: Literal['CREATE','REVISE','SUSPEND','WAIT','RESUME','COMPLETE','CANCEL']
    task_id: Identifier | None = None
    expected_version: NonNegativeInt | None = None
    goal: Span | None = None
    checkpoint_id: Identifier | None = None
    delta: Annotated[tuple[Delta, ...], Field(max_length=11)] = ()
    dependencies: Annotated[tuple[Identifier, ...], Field(max_length=8)] | None = None

    @model_validator(mode='after')
    def shape(self):
        if self.action == 'CREATE':
            if self.task_id is not None or self.expected_version is not None or self.goal is None:
                raise ValueError('CREATE requires a goal; backend issues identity')
        elif self.task_id is None or self.expected_version is None:
            raise ValueError('Existing task identity and version required')
        if self.action not in ('CREATE','REVISE') and (self.goal is not None or self.delta or self.dependencies is not None):
            raise ValueError('Only CREATE/REVISE may change parameters')
        if (self.action=='RESUME') != (self.checkpoint_id is not None):
            raise ValueError('RESUME requires the current checkpoint ID')
        if len({d.field for d in self.delta}) != len(self.delta):
            raise ValueError('Duplicate delta')
        return self


class RecallArguments(Contract):
    action: Literal['FACTS','PRESENTATIONS','RESOLVE','TASKS','NOTES']
    entity: EntityName | None = None
    presentation_id: Identifier | None = None
    ordinal: Annotated[int, Field(strict=True, ge=1, le=100)] | None = None
    relative: Literal['FIRST','LAST','PREVIOUS','NEXT','SAME'] | None = None
    anchor: Annotated[int, Field(strict=True, ge=1, le=100)] | None = None
    task_id: Identifier | None = None
    offset: Annotated[int,Field(strict=True,ge=0,le=100)] = 0

    @model_validator(mode='after')
    def shape(self):
        if self.action == 'RESOLVE':
            if self.offset: raise ValueError('RESOLVE does not page')
            if (self.ordinal is None) == (self.relative is None):
                raise ValueError('Choose ordinal or relative')
            if self.anchor is not None and self.relative not in ('PREVIOUS','NEXT'):
                raise ValueError('Anchor is only for a relative neighbor')
            if self.task_id is not None: raise ValueError('Unexpected task')
        elif any(v is not None for v in (self.ordinal,self.relative,self.anchor)):
            raise ValueError('Unexpected ordinal')
        if self.action == 'NOTES' and (self.entity is not None or self.presentation_id is not None):
            raise ValueError('Unexpected selector')
        if self.action == 'TASKS':
            if self.entity is not None or self.presentation_id is not None:
                raise ValueError('Unexpected entity')
        elif self.task_id is not None:
            raise ValueError('Unexpected task')
        if self.action == 'FACTS' and self.presentation_id is not None:
            raise ValueError('Unexpected presentation')
        return self


class RecalledEntity(Contract):
    entity: Identifier
    entity_id: Identifier | None = None
    alias: str | None = None
    source_run_id: Identifier
    source_message_id: Identifier
    observation_id: Identifier
    row_index: NonNegativeInt


class PresentationInfo(Contract):
    presentation_id: Identifier
    entity: Identifier
    version: PositiveInt
    source_run_id: Identifier
    count: NonNegativeInt


class TaskInfo(Contract):
    task_id: Identifier
    goal: str
    status: TaskStatus
    version: NonNegativeInt
    operation_revision: NonNegativeInt
    parameters: dict[ParamKey, Span]
    dependencies: tuple[Identifier,...]
    checkpoint_id: Identifier
    ready: bool
    details_complete: bool = True


class NoteChange(Contract):
    action: Literal['ADD','REMOVE']
    kind: Literal['PREFERENCE','CONSTRAINT','USER_NOTE'] | None = None
    text: Span | None = None
    note_id: Identifier | None = None

    @model_validator(mode='after')
    def shape(self):
        if self.action=='ADD':
            if self.kind is None or self.text is None or self.note_id is not None:
                raise ValueError('ADD requires kind and exact text')
        elif self.note_id is None or self.kind is not None or self.text is not None:
            raise ValueError('REMOVE requires note ID only')
        return self


class NoteInfo(Contract):
    note_id: Identifier
    kind: Literal['PREFERENCE','CONSTRAINT','USER_NOTE']
    text: Span
    source_message_id: Identifier
    source_run_id: Identifier


class NoteProposalResult(Contract):
    source: Literal[NOTE_SOURCE] = NOTE_SOURCE
    status: Literal['PROPOSED'] = 'PROPOSED'
    action: Literal['ADD','REMOVE']
    note_id: Identifier
    committed: Literal[False] = False


class RecallResult(Contract):
    source: Literal[MEMORY_SOURCE] = MEMORY_SOURCE
    status: Literal['SUCCESS','EMPTY','AMBIGUOUS','UNRESOLVED']
    historical_only: Literal[True] = True
    entities: tuple[RecalledEntity,...] = ()
    presentations: tuple[PresentationInfo,...] = ()
    tasks: tuple[TaskInfo,...] = ()
    notes: tuple[NoteInfo,...] = ()
    resolved_ordinal: PositiveInt | None = None
    next_offset: NonNegativeInt | None = None


class ProposalResult(Contract):
    source: Literal[PROPOSAL_SOURCE] = PROPOSAL_SOURCE
    status: Literal['PROPOSED'] = 'PROPOSED'
    task: TaskInfo
    committed: Literal[False] = False


@dataclass(frozen=True)
class DisplayedRows:
    observation_id: str
    indices: tuple[int,...]
    fields: tuple[str,...]
    collection: bool


def _task_info(r, records, *, details=True):
    return TaskInfo(task_id=r.task.task_id,goal=r.task.goal,status=r.task.status,version=r.task.version,
        operation_revision=r.operation.revision,parameters=r.operation.canonical_parameters if details else {},dependencies=r.dependencies,details_complete=details,
        checkpoint_id=r.checkpoint.checkpoint_id,ready=all(any(t.task.task_id==d and t.task.status==TaskStatus.COMPLETED for t in records) for d in r.dependencies))


def _public_entity(r):
    return RecalledEntity.model_validate(r.model_dump(exclude={'customer_id','conversation_id','schema_version'}))


def historical_row(scope, run, obs, i):
    data=obs.data; spec=CATALOG[data['entity']]
    row=data['items'][i]
    alias=row.get('alias'); alias=alias if isinstance(alias,str) and len(alias)<=160 and safe_text(alias) else None
    entity_id=row.get(spec.key)
    if entity_id is None and data.get('row_identity_refs') is not None:
        entity_id=data['row_identity_refs'][i]
    return HistoricalEntity(**scope,entity=data['entity'],entity_id=entity_id,alias=alias,
        source_run_id=run.run_id,source_message_id=run.message_id,observation_id=obs.observation_id,row_index=i)


def _presentation_info(p):
    return PresentationInfo(presentation_id=p.presentation_id,entity=p.entity,version=p.version,
        source_run_id=p.source_run_id,count=len(p.rows))


def _checked_scope(context, run):
    context.require_access(run.scope, permissions=frozenset({'conversation.read','conversation.write'}))
    if context.environment != 'MOCK': raise ProviderError('ACCESS_DENIED')


class MemorySession:
    def __init__(self, context, run, state):
        _checked_scope(context,run)
        if state.scope != run.scope or state.active_run_ref != run.run_id:
            raise VersionConflict('MEMORY_SCOPE_OR_RUN_CONFLICT')
        self.context=context; self.run=run
        self.base=MemorySnapshot.model_validate(state.memory.model_dump())
        self.records=list(self.base.task_records)
        self.notes=list(self.base.notes)
        self.note_proposal=False
        self.selections=set()
        self.proposal=None
        self.accepted=None

    def _access(self,context):
        _checked_scope(context,self.run)
        if context.scope != self.context.scope:
            raise ProviderError('ACCESS_DENIED')

    def recall(self,context,args):
        self._access(context)
        if args.action not in ('TASKS','NOTES'):
            context.require_access(self.run.scope,permissions=PERMISSION)
        facts=[f for f in reversed(self.base.facts) if not args.entity or f.entity==args.entity]
        presentations=[p for p in reversed(self.base.presentations) if (not args.entity or p.entity==args.entity)
                       and (not args.presentation_id or p.presentation_id==args.presentation_id)]
        def page(items,limit=4):
            selected=items[args.offset:args.offset+limit]
            return selected,args.offset+len(selected) if args.offset+len(selected)<len(items) else None
        if args.action=='FACTS':
            selected,nxt=page(facts)
            return RecallResult(status='SUCCESS' if selected else 'EMPTY',entities=tuple(_public_entity(f) for f in selected),next_offset=nxt)
        if args.action=='NOTES':
            selected,nxt=page(list(reversed(self.notes)),3)
            notes=tuple(NoteInfo.model_validate(n.model_dump(exclude={'customer_id','conversation_id','schema_version','created_at'})) for n in selected)
            return RecallResult(status='SUCCESS' if notes else 'EMPTY',notes=notes,next_offset=nxt)
        if args.action=='TASKS':
            records=[r for r in reversed(self.records) if not args.task_id or r.task.task_id==args.task_id]
            selected,nxt=page(records,4)
            return RecallResult(status='SUCCESS' if selected else 'EMPTY',tasks=tuple(_task_info(r,self.records,details=args.task_id is not None) for r in selected),next_offset=nxt)
        if args.action=='PRESENTATIONS':
            selected,nxt=page(presentations,6)
            return RecallResult(status='SUCCESS' if selected else 'EMPTY',presentations=tuple(_presentation_info(p) for p in selected),next_offset=nxt)
        # A relative selection may refer to the last accepted anchor. Never
        # invent one from raw row order or switch to an unrelated collection.
        anchor=args.anchor
        if args.relative in ('SAME','PREVIOUS','NEXT') and anchor is None:
            previous=self.base.selection
            if previous is None: return RecallResult(status='UNRESOLVED')
            presentations=[p for p in presentations if p.presentation_id==previous.presentation_id]
            if not presentations: return RecallResult(status='UNRESOLVED')
            anchor=previous.ordinal
        if not presentations:
            return RecallResult(status='EMPTY')
        # Never choose between multiple collections in the same presentation turn.
        latest=[p for p in presentations if p.source_run_id==presentations[0].source_run_id]
        if len(latest)>1 and not args.presentation_id:
            return RecallResult(status='AMBIGUOUS',presentations=tuple(_presentation_info(p) for p in latest))
        p=presentations[0]
        ordinal=args.ordinal
        if args.relative=='FIRST': ordinal=1
        elif args.relative=='LAST': ordinal=len(p.rows)
        elif args.relative=='SAME': ordinal=anchor
        elif args.relative=='PREVIOUS': ordinal=anchor-1
        elif args.relative=='NEXT': ordinal=anchor+1
        if not ordinal or not 1<=ordinal<=len(p.rows) or (anchor is not None and anchor>len(p.rows)):
            return RecallResult(status='UNRESOLVED',presentations=(_presentation_info(p),))
        row=p.rows[ordinal-1]
        if not (row.entity_id or row.alias): return RecallResult(status='UNRESOLVED',presentations=(_presentation_info(p),))
        self.selections.add((p.presentation_id,ordinal))
        return RecallResult(status='SUCCESS',entities=(_public_entity(row),),presentations=(_presentation_info(p),),resolved_ordinal=ordinal)

    def _span(self,value):
        if value is not None and (not safe_text(value) or not value.strip() or value not in self.run.original_request):
            raise ProviderError('INVALID_TOOL_CALL')

    def validate_change(self,args):
        self._span(args.goal)
        for d in args.delta: self._span(d.value)
        known={r.task.task_id:r for r in self.records}
        if args.task_id is not None and args.task_id not in known:
            raise ProviderError('INVALID_REFERENCE')
        if args.checkpoint_id is not None and args.checkpoint_id!=known[args.task_id].checkpoint.checkpoint_id:
            raise ProviderError('INVALID_REFERENCE')
        if any(d not in known for d in (args.dependencies or ())):
            raise ProviderError('INVALID_REFERENCE')

    def propose(self,context,args):
        self._access(context)
        self.validate_change(args)
        if self.proposal is not None or self.note_proposal:
            raise ProviderError('INVALID_TOOL_CALL')
        now=datetime.now(timezone.utc); scope=self.run.scope.model_dump()
        known={r.task.task_id:r for r in self.records}
        if args.action=='CREATE':
            if len(self.records)>=24: raise ProviderError('INVALID_TOOL_CALL')
            task_id,op_id=uuid4().hex,uuid4().hex
            task=Task(**scope,task_id=task_id,goal=args.goal,created_at=now,operation_refs=(op_id,))
            operation=Operation(**scope,operation_id=op_id,task_id=task_id,kind='read_only_task',created_at=now)
            deps=args.dependencies or (); previous=None
        else:
            previous=known[args.task_id]; task=previous.task; operation=previous.operation
            if task.version!=args.expected_version or task.status not in OPEN:
                raise ProviderError('INVALID_TOOL_CALL')
            deps=previous.dependencies if args.dependencies is None else args.dependencies
        params=dict(operation.canonical_parameters)
        for d in args.delta:
            if d.op=='SET': params[d.field]=d.value
            elif d.op=='CLEAR': params.pop(d.field,None)
        goal=args.goal if args.goal is not None else task.goal
        effective=(params!=operation.canonical_parameters or goal!=task.goal or (previous is not None and deps!=previous.dependencies))
        status=task.status
        if args.action=='WAIT': status=TaskStatus.WAITING_FOR_INPUT
        elif args.action=='SUSPEND': status=TaskStatus.SUSPENDED
        elif args.action=='RESUME': status=TaskStatus.OPEN
        elif args.action=='COMPLETE': status=TaskStatus.COMPLETED
        elif args.action=='CANCEL': status=TaskStatus.CANCELLED
        if args.action in ('RESUME','COMPLETE') and any(known[d].task.status!=TaskStatus.COMPLETED for d in deps):
            raise ProviderError('INVALID_TOOL_CALL')
        if previous is not None and not effective and status==task.status:
            raise ProviderError('INVALID_TOOL_CALL')
        op_status={TaskStatus.OPEN:OperationStatus.DRAFT,TaskStatus.WAITING_FOR_INPUT:OperationStatus.WAITING_INPUT,
            TaskStatus.SUSPENDED:OperationStatus.WAITING_INPUT,TaskStatus.COMPLETED:OperationStatus.SUCCEEDED,
            TaskStatus.CANCELLED:OperationStatus.CANCELLED}[status]
        task=Task.model_validate({**task.model_dump(),'goal':goal,'status':status,'version':task.version+int(previous is not None)})
        operation=Operation.model_validate({**operation.model_dump(),'canonical_parameters':params,'derived_parameters':{},
            'status':op_status,'revision':operation.revision+int(previous is not None and effective)})
        checkpoint=TaskCheckpoint(**scope,checkpoint_id=uuid4().hex,run_id=self.run.run_id,message_id=self.run.message_id,
            task_id=task.task_id,operation_id=operation.operation_id,task_version=task.version,
            operation_revision=operation.revision,created_at=now)
        record=TaskRecord(task=task,operation=operation,dependencies=deps,source_message_id=self.run.message_id,
            updated_at=now,checkpoint=checkpoint)
        records=[r for r in self.records if r.task.task_id!=task.task_id]+[record]
        # Validate full dependency graph before staging; no partial update.
        try: MemorySnapshot.model_validate({**self.base.model_dump(),'task_records':records})
        except ValueError: raise ProviderError('INVALID_TOOL_CALL') from None
        self.records=records; self.proposal=record
        return ProposalResult(task=_task_info(record,self.records))

    def validate_note(self,args):
        self._span(args.text)
        if args.note_id is not None and args.note_id not in {n.note_id for n in self.notes}:
            raise ProviderError('INVALID_REFERENCE')

    def propose_note(self,context,args):
        self._access(context); self.validate_note(args)
        if self.proposal is not None or self.note_proposal:
            raise ProviderError('INVALID_TOOL_CALL')
        if args.action=='ADD':
            if len(self.notes)>=24 or any(n.kind==args.kind and n.text==args.text for n in self.notes):
                raise ProviderError('INVALID_TOOL_CALL')
            note=ConversationNote(**self.run.scope.model_dump(),note_id=uuid4().hex,kind=args.kind,text=args.text,
                source_run_id=self.run.run_id,source_message_id=self.run.message_id,created_at=datetime.now(timezone.utc))
            self.notes.append(note); note_id=note.note_id
        else:
            note_id=args.note_id; self.notes=[n for n in self.notes if n.note_id!=note_id]
        self.note_proposal=True
        return NoteProposalResult(action=args.action,note_id=note_id)

    def accept(self,rendered,observations, *, commit_proposals=True):
        self._access(self.context)
        facts=list(self.base.facts); presentations=list(self.base.presentations)
        scope=self.run.scope.model_dump(); version=self.base.version+1
        for display in rendered.displayed_rows:
            obs=observations[display.observation_id]
            self.context.require_access(obs.scope,permissions=PERMISSION)
            if obs.run_id!=self.run.run_id or obs.source not in BANK_DATA_SOURCES or obs.source==COMPUTE_SOURCE:
                continue
            data=obs.data; spec=CATALOG[data['entity']]
            if spec.key is None: continue
            rows=[]
            for i in display.indices:
                item=historical_row(scope,self.run,obs,i)
                rows.append(item)
                if item.entity_id or item.alias:
                    facts=[f for f in facts if not (f.entity==item.entity and (f.entity_id==item.entity_id if item.entity_id else f.entity_id is None and f.alias==item.alias))]
                    facts.append(item)
            if display.collection and rows:
                presentations.append(PresentedCollection(**scope,presentation_id=uuid4().hex,source_run_id=self.run.run_id,
                    source_message_id=self.run.message_id,observation_id=obs.observation_id,entity=data['entity'],rows=tuple(rows),
                    fields=display.fields,version=version,created_at=datetime.now(timezone.utc)))
        selection=self.base.selection
        if self.selections and commit_proposals:
            selection=None
            if len(self.selections)==1:
                presentation_id,ordinal=next(iter(self.selections))
                selection=PresentationSelection(**scope,presentation_id=presentation_id,ordinal=ordinal,
                    source_run_id=self.run.run_id,source_message_id=self.run.message_id)
        presentations=presentations[-12:]
        while sum(len(p.rows) for p in presentations)>300: presentations.pop(0)
        if selection and not any(p.presentation_id==selection.presentation_id for p in presentations): selection=None
        if facts!=list(self.base.facts) or presentations!=list(self.base.presentations) or (commit_proposals and (self.proposal is not None or self.note_proposal)) or selection!=self.base.selection:
            self.accepted=MemorySnapshot(version=version,facts=tuple(facts[-64:]),notes=tuple(self.notes) if commit_proposals else self.base.notes,presentations=tuple(presentations),task_records=tuple(self.records) if commit_proposals else self.base.task_records,selection=selection)

    def capabilities(self):
        def recall(context,args): return self.recall(context,args).model_dump(mode='json',exclude_none=True)
        def propose(context,args): return self.propose(context,args).model_dump(mode='json',exclude_none=True)
        def note(context,args): return self.propose_note(context,args).model_dump(mode='json',exclude_none=True)
        # Reject unobserved identifiers and unsafe spans *before* tool traces/capture.
        def normalize_recall(raw,changes):
            for key, allowed in [('presentation_id',{p.presentation_id for p in self.base.presentations}),('task_id',{r.task.task_id for r in self.records})]:
                if key in raw and raw[key] is not None and (not isinstance(raw[key],str) or raw[key] not in allowed):
                    raise ProviderError('INVALID_REFERENCE')
            return raw
        def normalize_proposal(raw,changes):
            # Let standard validation own malformed shapes. Valid shapes get
            # checked against trusted user spans and known IDs here.
            try: args=TaskChange.model_validate(raw)
            except ValueError: return raw
            self.validate_change(args)
            return raw
        result=[Capability('propose_task_change','Stage explicit multi-turn task; no banking action. Exact user spans for goal/SET. Existing task ID/version required. Commit on acceptance.',TaskChange,propose,
            permissions=frozenset({'conversation.read','conversation.write'}),source=PROPOSAL_SOURCE,result_schema=ProposalResult,
            argument_normalizer=normalize_proposal,model_schema_adapter=task_schema)]
        def normalize_note(raw,changes):
            try: args=NoteChange.model_validate(raw)
            except ValueError: return raw
            self.validate_note(args); return raw
        result.append(Capability('propose_memory_note','Explicit same-chat note: ADD exact user span; REMOVE known note ID.',NoteChange,note,
            permissions=frozenset({'conversation.read','conversation.write'}),source=NOTE_SOURCE,result_schema=NoteProposalResult,
            argument_normalizer=normalize_note,model_schema_adapter=note_schema))
        if self.base.facts or self.base.presentations or self.records or self.notes:
            result.append(Capability('recall_conversation','Same-chat history only. Page via next_offset; task_id for detail. RESOLVE: 1-based ordinal or relative to accepted selection/anchor. Fresh banking reads required.',RecallArguments,recall,
                source=MEMORY_SOURCE,result_schema=RecallResult,eager_schema=True,argument_normalizer=normalize_recall,model_schema_adapter=recall_schema))
        return result


def task_schema(_):
    s={'type':'string'}
    return {'type':'object','required':['action'],'additionalProperties':False,'properties':{
        'action':{'enum':['CREATE','REVISE','SUSPEND','WAIT','RESUME','COMPLETE','CANCEL']},'task_id':s,
        'expected_version':{'type':'integer'},'goal':s,'checkpoint_id':s,'dependencies':{'type':'array','items':s},
        'delta':{'type':'array','items':{'type':'object','required':['field','op'],'additionalProperties':False,'properties':{
            'field':{'enum':['subject','scope','period','amount','unit','filter','sort','limit','constraint','method','destination']},
            'op':{'enum':['SET','CLEAR','KEEP']},'value':s}}}}}


def recall_schema(_):
    s={'type':'string'}
    return {'type':'object','required':['action'],'additionalProperties':False,'properties':{
        'action':{'enum':['FACTS','PRESENTATIONS','RESOLVE','TASKS','NOTES']},'entity':s,'presentation_id':s,'task_id':s,
        'offset':{'type':'integer'},'ordinal':{'type':'integer'},'relative':{'enum':['FIRST','LAST','PREVIOUS','NEXT','SAME']},'anchor':{'type':'integer'}}}


def note_schema(_):
    s={'type':'string'}
    return {'type':'object','required':['action'],'additionalProperties':False,'properties':{
        'action':{'enum':['ADD','REMOVE']},'kind':{'enum':['PREFERENCE','CONSTRAINT','USER_NOTE']},'text':s,'note_id':s}}
