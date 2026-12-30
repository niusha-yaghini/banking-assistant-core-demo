"""Validate atomic memory commits independently of the model-facing proposal."""
from ..contracts import ConversationState, Observation, TaskStatus
from app.v3.application.ports.storage import VersionConflict
from app.v3.domain.security.synthetic_text import safe_text
from app.v3.domain.queries.catalog import BANK_DATA_SOURCES, COMPUTE_SOURCE


def validate_commit(current,run,memory):
    if current.scope!=run.scope or current.active_run_ref!=run.run_id or memory.version!=current.memory.version+1:
        raise VersionConflict('MEMORY_VERSION_CONFLICT')
    ConversationState.model_validate({**current.model_dump(),'memory':memory.model_dump(),'open_task_refs':memory.open_refs})
    old={r.task.task_id:r for r in current.memory.task_records}
    new={r.task.task_id:r for r in memory.task_records}
    if not old.keys()<=new.keys(): raise VersionConflict('MEMORY_TASK_REMOVAL')
    changes=[]; checkpoint=None
    for key,record in new.items():
        before=old.get(key)
        if record==before: continue
        t,o,c=record.task,record.operation,record.checkpoint
        if (c.run_id!=run.run_id or c.message_id!=run.message_id or record.source_message_id!=run.message_id
                or not safe_text(t.goal) or any(not isinstance(v,str) or not safe_text(v) for v in o.canonical_parameters.values())):
            raise VersionConflict('INVALID_TASK_COMMIT')
        if before is None:
            if t.version!=0 or o.revision!=0 or t.status!=TaskStatus.OPEN: raise VersionConflict('INVALID_TASK_CREATION')
        else:
            if (before.task.status not in (TaskStatus.OPEN,TaskStatus.WAITING_FOR_INPUT,TaskStatus.SUSPENDED)
                    or t.version!=before.task.version+1 or o.operation_id!=before.operation.operation_id
                    or t.created_at!=before.task.created_at or o.created_at!=before.operation.created_at
                    or c.checkpoint_id==before.checkpoint.checkpoint_id):
                raise VersionConflict('INVALID_TASK_REVISION')
            changed=(t.goal!=before.task.goal or o.canonical_parameters!=before.operation.canonical_parameters or record.dependencies!=before.dependencies)
            if o.revision!=before.operation.revision+int(changed): raise VersionConflict('INVALID_OPERATION_REVISION')
            if not changed and t.status==before.task.status: raise VersionConflict('NO_TASK_CHANGE')
        if (before is None or t.goal!=before.task.goal) and t.goal not in run.original_request:
            raise VersionConflict('UNVERIFIED_GOAL')
        prior_params=before.operation.canonical_parameters if before else {}
        if any(v!=prior_params.get(k) and v not in run.original_request for k,v in o.canonical_parameters.items()):
            raise VersionConflict('UNVERIFIED_PARAMETER')
        if before and t.status in (TaskStatus.COMPLETED,TaskStatus.OPEN) and t.status!=before.task.status and any(new[d].task.status!=TaskStatus.COMPLETED for d in record.dependencies):
            raise VersionConflict('UNMET_DEPENDENCY')
        changes.append({'task_id':key,'version':t.version,'status':t.status.value,'operation_revision':o.revision})
        checkpoint=c.checkpoint_id
    old_notes={n.note_id:n for n in current.memory.notes}; new_notes={n.note_id:n for n in memory.notes}
    added=set(new_notes)-set(old_notes); removed=set(old_notes)-set(new_notes)
    if any(new_notes[k]!=old_notes[k] for k in old_notes.keys()&new_notes.keys()): raise VersionConflict('NOTE_MUTATION')
    for k in added:
        note=new_notes[k]
        if note.source_run_id!=run.run_id or note.source_message_id!=run.message_id or note.text not in run.original_request:
            raise VersionConflict('INVALID_NOTE_PROVENANCE')
    if len(changes)+len(added)+len(removed)>1: raise VersionConflict('STATE_CHANGE_BUDGET')
    old_presentations={p.presentation_id:p for p in current.memory.presentations}
    for p in memory.presentations:
        before=old_presentations.get(p.presentation_id)
        if before is not None:
            if p!=before: raise VersionConflict('PRESENTATION_MUTATION')
        elif p.source_run_id!=run.run_id or p.source_message_id!=run.message_id or p.version!=memory.version:
            raise VersionConflict('INVALID_PRESENTATION_PROVENANCE')
    for f in memory.facts:
        if f not in current.memory.facts and (f.source_run_id!=run.run_id or f.source_message_id!=run.message_id):
            raise VersionConflict('INVALID_FACT_PROVENANCE')
        if f.alias is not None and not safe_text(f.alias): raise VersionConflict('INVALID_FACT_ALIAS')
    if memory.selection and memory.selection!=current.memory.selection:
        if memory.selection.source_run_id!=run.run_id or memory.selection.source_message_id!=run.message_id:
            raise VersionConflict('INVALID_SELECTION_PROVENANCE')
    return checkpoint, {'version':memory.version,'facts':len(memory.facts),'presentations':len(memory.presentations),
                        'notes':len(memory.notes),'notes_added':sorted(added),'notes_removed':sorted(removed),
                        'selection_changed':memory.selection!=current.memory.selection,
                        'tasks_changed':changes, 'checkpoint_ref':checkpoint}


def validate_evidence(current,run,memory,rows):
    """Current-run observations are immutable durable evidence of identities.

    Do not accept an arbitrary identifier from a caller even at the state-write
    boundary. Presentation order itself comes from the deterministic renderer.
    """
    from .memory import historical_row, MEMORY_SOURCE
    scope=run.scope.model_dump()
    observations={o.observation_id:o for o in (Observation.model_validate({**r,**scope}) for r in rows)}
    new_facts=[f for f in memory.facts if f not in current.memory.facts]
    old_presentations={p.presentation_id for p in current.memory.presentations}
    new_presentations=[p for p in memory.presentations if p.presentation_id not in old_presentations]
    all_rows=[*new_facts,*(row for p in new_presentations for row in p.rows)]
    for f in all_rows:
        try:
            obs=observations[f.observation_id]
            if obs.run_id!=run.run_id or obs.source not in BANK_DATA_SOURCES or obs.source==COMPUTE_SOURCE:
                raise ValueError()
            if f!=historical_row(scope,run,obs,f.row_index): raise ValueError()
        except (KeyError,IndexError,TypeError,ValueError):
            raise VersionConflict('INVALID_MEMORY_EVIDENCE') from None
    if memory.selection is not None and memory.selection!=current.memory.selection:
        s=memory.selection
        if not any(o.run_id==run.run_id and o.source==MEMORY_SOURCE and o.data.get('status')=='SUCCESS'
                and o.data.get('resolved_ordinal')==s.ordinal and any(p.get('presentation_id')==s.presentation_id for p in o.data.get('presentations',[]))
                for o in observations.values()):
            raise VersionConflict('INVALID_SELECTION_EVIDENCE')


def resumed_display(current, context, run, rendered, trace_events):
    """Bind a synchronous interaction's displayed identities to its own evidence.

    The backend run starts and ends in the same transaction. The working
    snapshot is run-bound for validation, never published as an active run.
    """
    from ..contracts import ExecutionOwner, RunStatus
    from .memory import MemorySession

    if (current.active_run_ref is not None or run.execution_owner != ExecutionOwner.BACKEND
            or run.status != RunStatus.COMPLETED or run.interaction_ref not in current.pending_interaction_refs):
        raise VersionConflict('MEMORY_SCOPE_OR_RUN_CONFLICT')
    working = current.model_copy(update={'active_run_ref': run.run_id, 'execution_owner': run.execution_owner})
    session = MemorySession(context, run, working)
    rows = [data['observation'] for kind, data in trace_events if kind == 'OBSERVATION_CREATED']
    observations = [Observation.model_validate({**row, **run.scope.model_dump()}) for row in rows]
    session.accept(rendered, {obs.observation_id: obs for obs in observations}, commit_proposals=False)
    if session.accepted is None:
        return current.memory, None
    _, diff = validate_commit(working, run, session.accepted)
    validate_evidence(working, run, session.accepted, rows)
    return session.accepted, diff
