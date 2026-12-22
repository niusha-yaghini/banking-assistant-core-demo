"""M08 context profiles and conservative, explicitly byte-based budgeting."""
import json
import unicodedata
from app.v3.application.ports.llm import ProviderError
from app.v3.domain.banking.access import PERMISSION
from .initial import context_bytes
from .semantic import fit_previews

PROFILE_VERSION = 'm08-context-v1'
# Chronological retains the approved baseline; experimental profiles are
# deliberately comparable without a separate model/summary inference.
HISTORY_LIMITS = {'chronological_adaptive': (100, 100), 'state_first': (12, 6),
                  'goal_first': (6, 4), 'minimal': (2, 0)}


def memory_hint(memory, context, run):
    if memory is None:
        return ''
    memory._access(context)
    if memory.run.scope != run.scope or memory.run.run_id != run.run_id:
        raise ProviderError('CONTEXT_SCOPE_MISMATCH')
    base = memory.base
    # Revalidate scope before any projection, even for internal callers.
    rows = [*base.facts, *base.presentations, *base.notes,
            *(r.task for r in base.task_records), *(r.operation for r in base.task_records)]
    if base.selection is not None:
        rows.append(base.selection)
    if any(row.scope != run.scope for row in rows):
        raise ProviderError('CONTEXT_SCOPE_MISMATCH')
    # Only structural metadata is placed in the system role. Historical goals,
    # user-entered notes, aliases and money require scoped on-demand recall.
    open_tasks = set(base.open_refs)
    records = sorted((r for r in base.task_records if r.task.task_id in open_tasks),
                     key=lambda r: r.updated_at, reverse=True)
    index = {'open_tasks': len(records), 'notes': len(base.notes)}
    if records:
        index['recent_tasks'] = [{'id': r.task.task_id, 'status': r.task.status.value,
                                  'version': r.task.version} for r in records[:2]]
    if PERMISSION.issubset(context.permissions):
        index.update(facts=len(base.facts), presentations=len(base.presentations),
                     selection_available=base.selection is not None)
        if base.presentations:
            index['recent_presentations'] = [{'entity': p.entity, 'rows': len(p.rows)}
                                             for p in base.presentations[-2:]]
    return '\nHistorical index (not live evidence): ' + json.dumps(index, separators=(',', ':')) + '. Retrieve relevant details via recall_conversation.'


def terms(text):
    # Generic lexical relevance for optional history only. No natural-language
    # intent classification, no tool selection, no authorization decisions.
    normalized=unicodedata.normalize('NFKC', text).casefold()
    return set(''.join(c if c.isalnum() else ' ' for c in normalized).split())


def prioritize_turns(turns, request, profile):
    """Return complete historical turns in priority order (newest first).

    Goal-first retains the latest turn, then ranks older turns by overlap with
    the exact current request. Results are emitted in chronological order.
    """
    order=list(range(len(turns)-1, -1, -1))
    if profile=='goal_first' and len(order)>1:
        query=terms(request)
        order[1:]=sorted(order[1:], key=lambda i: (len(query & terms(' '.join(m['content'] for m in turns[i]))), i), reverse=True)
    return order


def compact_duplicate_previews(messages):
    """Keep the latest copy of the same immutable observation's preview.

    Earlier native tool messages retain role, tool name and observation ID;
    the authoritative data and graph are never changed.
    """
    seen=set(); compacted=0
    for message in reversed(messages):
        if message.get('role')!='tool':
            continue
        envelope=json.loads(message['content'])
        oid=envelope.get('observation_id')
        if not oid or 'data' not in envelope:
            continue
        if oid in seen:
            message['content']=json.dumps({'observation_id':oid,'preview_omitted':True,
                'reason':'SAME_OBSERVATION_PREVIEW_IN_LATER_TOOL_MESSAGE'},separators=(',',':'))
            compacted+=1
        else:
            seen.add(oid)
    return compacted


def fit_context(messages, tools, settings, optional_history, iteration):
    """Retain system/current request and native assistant/tool groups intact.

    The UTF-8 byte count is a conservative proxy, not a tokenizer estimate.
    Reserve configured output capacity; fail closed if the mandatory core
    cannot fit. Existing full observations stay unchanged.
    """
    limit = settings.num_ctx - settings.max_output_tokens
    cap = HISTORY_LIMITS[settings.context_profile][0 if iteration==1 else 1]
    dropped = 0
    duplicate_previews=compact_duplicate_previews(messages) if settings.tool_catalog_mode=='hybrid' else 0
    while optional_history and (optional_history > cap or context_bytes(messages, tools) > limit):
        messages.pop(1)
        optional_history -= 1
        dropped += 1
    # Avoid leaving an orphan historical assistant turn at the prefix.
    while optional_history and messages[1]['role'] == 'assistant':
        messages.pop(1)
        optional_history -= 1
        dropped += 1
    trimmed = fit_previews(messages, tools, limit)
    size = context_bytes(messages, tools)
    if size > limit:
        raise ProviderError('CONTEXT_BUDGET')
    return optional_history, {'context_bytes': size, 'context_messages': len(messages),
        'history_trimmed': dropped, 'preview_rows_trimmed': trimmed, 'duplicate_previews_compacted':duplicate_previews,
        'context_profile': settings.context_profile, 'context_profile_version': PROFILE_VERSION,
        'context_budget_bytes_proxy': limit, 'output_reserved_tokens': settings.max_output_tokens,
        'context_budget_unit': 'UTF8_BYTES_PROXY', 'context_phase': 'INITIAL' if iteration == 1 else 'FOLLOW_UP'}
