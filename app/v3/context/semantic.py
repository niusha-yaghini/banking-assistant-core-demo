"""M05 inline semantic previews; full observations remain immutable and scoped."""
import json
from .initial import context_bytes
from app.v3.domain.queries.catalog import QUERY_SOURCE, COMPUTE_SOURCE


def compact_catalog(data):
    # Full field documentation stays in the catalog endpoint and observation.
    # Inline discovery preserves field names, types, units, enums, allowed ops,
    # relation targets and visibility. Do not copy redundant localized labels.
    entities=[]
    for e in data['entities']:
        item={k:v for k,v in e.items() if k!='fields'}
        if 'fields' in e:
            item['fields']={f['name']:{k:v for k,v in f.items()
                if k not in ('name','label','sortable') and v is not None and v!=[]}
                for f in e['fields']}
        entities.append(item)
    return {**data,'entities':entities}


def model_data(data,settings):
    source=data.get('source')
    if source=='semantic-catalog-v1': return compact_catalog(data)
    if source=='conversation-memory-v1':
        # Preserve reference paths and selection semantics; provenance remains in
        # the immutable observation, not duplicated in the model's inline view.
        visible={k:v for k,v in data.items() if v is not None and v!=[]}
        if 'entities' in visible:
            visible['entities']=[{k:v for k,v in row.items() if k not in
                ('source_run_id','source_message_id','observation_id')} for row in visible['entities']]
        return visible
    if source in ('mock-banking-v1','omidbank-simulator-v1') and settings.tool_catalog_mode=='hybrid':
        preview=data['items'][:settings.query_inline_rows]
        return {**data,'items':preview,'inline_count':len(preview),'page_rows_omitted':len(data['items'])-len(preview)}
    if source not in (QUERY_SOURCE,COMPUTE_SOURCE): return data
    preview=data['items'][:settings.query_inline_rows]
    # Exact ratio fractions stay in authoritative observations; the model sees
    # presentation values and references, never has to do rational arithmetic.
    visible={k:v for k,v in data.items() if k not in ('exact_ratios','row_identity_refs')}
    return {**visible,'items':preview,'inline_count':len(preview),
            'page_rows_omitted':len(data['items'])-len(preview)}


def fit_previews(messages,tools,limit):
    """Shrink only explicitly marked inline pages, oldest first, to fit bytes.

    Never remove current request, fields, coverage, cursor, or native role
    groups. The newest page retains at least one row if it was nonempty.
    Full persisted page remains available via the same Observation ID.
    """
    if context_bytes(messages,tools)<=limit: return 0
    candidates=[]
    for message in messages:
        if message.get('role')!='tool': continue
        envelope=json.loads(message['content']); data=envelope.get('data',{})
        if data.get('source') in (QUERY_SOURCE,COMPUTE_SOURCE,'mock-banking-v1','omidbank-simulator-v1') and 'inline_count' in data:
            candidates.append((message,envelope))
    trimmed=0
    for i,(message,envelope) in enumerate(candidates):
        data=envelope['data']; floor=1 if i==len(candidates)-1 else 0
        while len(data['items'])>floor and context_bytes(messages,tools)>limit:
            data['items'].pop(); trimmed+=1
            data['inline_count']=len(data['items']); data['page_rows_omitted']=data['count']-data['inline_count']
            message['content']=json.dumps(envelope,ensure_ascii=False,separators=(',',':'))
    return trimmed
