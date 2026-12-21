"""M14 read-only evaluation of recorded events; no provider or financial replay.

Metrics are observed, not inferred. Missing token counts stay unknown. The
replay projection is a safe timeline, not re-execution of a historical run.
"""
from datetime import datetime
from math import ceil

# Defense in depth for exported trace/history: never export live credentials,
# user-draft values, principal identity or financial challenge material.
PRIVATE_KEYS=frozenset({'customer_id','session_id','conversation_id','challenge','digest','request_digest',
    'client_event_id','event_fingerprint','draft_values','token','token_hash','authorization','password','secret',
    'otp','otp_digest','demo_code','pin','cvv','cvv2','api_key','thinking','reasoning','database_url'})


def redact(value):
    if isinstance(value,dict):
        return {k:redact(v) for k,v in value.items() if k.lower() not in PRIVATE_KEYS}
    if isinstance(value,list): return [redact(v) for v in value]
    if isinstance(value,tuple): return [redact(v) for v in value]
    return value


def number(value):
    return value if type(value) is int and 0<=value<=10**12 else None


def percentile(values, percent):
    if not values: return None
    ordered=sorted(values)
    return ordered[max(0,ceil(len(ordered)*percent/100)-1)]


def timestamp(value):
    try:
        t=datetime.fromisoformat(value)
        return t if t.tzinfo is not None else None
    except (ValueError,TypeError): return None


def elapsed(start,end):
    a,b=timestamp(start),timestamp(end)
    return round((b-a).total_seconds()*1000) if a and b and b>=a else None


# Only metrics/operational labels are included in the projection. Do not accept
# arbitrary payload keys, text, tool arguments or observations from an export.
METRIC_KEYS=('iteration','duration_ms','input_tokens','output_tokens','context_bytes','context_budget_bytes_proxy',
             'native_tool_schema_count','tool_calls','history_selected','history_trimmed','reuse_count','agent_elapsed_ms',
             'tool_proposals_consumed','preview_rows_trimmed','member_index','native_tool_schema_bytes','context_headroom_bytes_proxy',
             'provider_total_ms','provider_load_ms','provider_prefill_ms','provider_decode_ms')
TYPES=frozenset({'RUN_QUEUED','RUN_RUNNING','RUN_COMPLETED','RUN_FAILED','RUN_CANCELLED','GRAPH_STARTED',
    'INFERENCE_STARTED','INFERENCE_COMPLETED','INFERENCE_FAILED','TOOL_STARTED','TOOL_COMPLETED','TOOL_FAILED',
    'TOOL_REUSED','TOOL_REJECTED','OBSERVATION_CREATED','RESPONSE_VALIDATED','RESPONSE_REJECTED',
    'INTERACTION_ACCEPTED','FINANCIAL_ACTION_ACCEPTED','FINANCIAL_OUTCOME_RECORDED','BATCH_MEMBER_RECORDED','CONTEXT_BUDGET_REJECTED'})


def project_timeline(events):
    timeline=[]; previous=-1
    for event in events:
        seq=number(event.get('sequence'))
        if seq is None or seq<=previous: raise ValueError('Invalid event order')
        previous=seq
        kind=event.get('type')
        if kind not in TYPES: continue
        p=event.get('payload') or {}
        if not isinstance(p,dict): raise ValueError('Invalid event payload')
        metrics={k:v for k in METRIC_KEYS if (v:=number(p.get(k))) is not None}
        if kind=='RESPONSE_VALIDATED' and p.get('stop_reason')=='WORKFLOW_FINAL_RESPONSE':
            metrics['terminal_workflow']=1
        outcome=p.get('business_outcome')
        if outcome in ('SUCCEEDED','SKIPPED','FAILED','NOT_EXECUTED','CANCELLED','EXPIRED','INVALIDATED','PARTIAL','FAILED_BATCH'): metrics['business_outcome']=outcome
        timeline.append({'sequence':seq,'type':kind,'timestamp':event['timestamp'] if timestamp(event.get('timestamp')) else None,
                         'metrics':metrics})
    return timeline


def summarize(events):
    # Caller supplies one ordered, scoped run. Do not infer token totals from
    # estimated context bytes or combine incomplete token records as complete.
    rows=project_timeline(events)
    started=[r for r in rows if r['type']=='INFERENCE_STARTED']
    completed=[r for r in rows if r['type']=='INFERENCE_COMPLETED']
    failed=[r for r in rows if r['type']=='INFERENCE_FAILED']
    terminal=next((r for r in reversed(rows) if r['type'] in ('RUN_COMPLETED','RUN_FAILED','RUN_CANCELLED')),None)
    queued=next((r for r in rows if r['type']=='RUN_QUEUED'),None)
    running=next((r for r in rows if r['type']=='RUN_RUNNING'),None)
    def values(key, records): return [r['metrics'][key] for r in records if key in r['metrics']]
    def token_total(key):
        vals=values(key,completed)
        return sum(vals) if len(vals)==len(started)==len(completed) else None
    times=values('duration_ms',completed+failed)
    contexts=values('context_bytes',started)
    return {'event_count':len(events),'terminal_event':terminal['type'] if terminal else None,
            'workflow_terminal_count':sum(r['metrics'].get('terminal_workflow',0) for r in rows) if terminal and terminal['type']=='RUN_COMPLETED' else 0,
            'inference_count':len(started),'inference_completed':len(completed),'inference_failed':len(failed),
            'input_tokens':token_total('input_tokens'),'output_tokens':token_total('output_tokens'),
            'observed_inference_ms':sum(times),'inference_duration_samples':len(times),
            'inference_p50_ms':percentile(times,50),'inference_p95_ms':percentile(times,95),
            'context_bytes_peak':max(contexts,default=None),'context_bytes_unit':'UTF8_BYTES_PROXY',
            'tool_dispatches':sum(r['type']=='TOOL_STARTED' for r in rows),'tool_reuses':sum(r['type']=='TOOL_REUSED' for r in rows),
            'tool_rejections':sum(r['type']=='TOOL_REJECTED' for r in rows),
            'wall_ms':elapsed(rows[0]['timestamp'],terminal['timestamp']) if rows and terminal else None,
            'queue_ms':elapsed(queued['timestamp'],running['timestamp']) if queued and running else None}


def compare(samples):
    if not samples: raise ValueError('No samples')
    walls=[s['wall_ms'] for s in samples if s['wall_ms'] is not None]
    return {'run_count':len(samples),'completed_count':sum(s['terminal_event']=='RUN_COMPLETED' for s in samples),
            'zero_inference_count':sum(s['inference_count']==0 for s in samples),
            'one_inference_count':sum(s['inference_count']==1 for s in samples),
            'workflow_terminal_count':sum(s.get('workflow_terminal_count',0) for s in samples),
            'wall_samples':len(walls),'wall_p50_ms':percentile(walls,50),'wall_p95_ms':percentile(walls,95),
            'inference_count_total':sum(s['inference_count'] for s in samples),
            'tool_reuses_total':sum(s['tool_reuses'] for s in samples),
            'goal_correctness':'NOT_EVALUATED'}
