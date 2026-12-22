"""Run-local guard for rejected read proposals; never log operand values."""
from .argument_normalization import normalize_envelope, ArgumentNormalizationError
from .tool_validation import CallEnvelopeError
from ..data_access.tool_arguments import normalize_query_arguments

READS={'query_banking','query_and_present','compute_banking','aggregate_and_present','count_and_present'}


def constraints(calls):
    result=[]
    for call in calls:
        f=call.get('function',{}) if isinstance(call,dict) else {}
        if not isinstance(f,dict) or f.get('name') not in READS: continue
        try:
            raw,_=normalize_envelope(f.get('arguments'))
            q=raw.get('query',raw)
            if not isinstance(q,dict): continue
            q={k:v for k,v in q.items() if k in ('entity','include','period','filter','all_of')}
            if q.get('period') is not None:
                from ..data_access.tool_arguments import normalize_period
                try: q['period']=normalize_period(q['period'],[])
                except ArgumentNormalizationError: pass
            if 'all_of' in q:
                children=q.pop('all_of')
                if isinstance(children,list) and children:
                    q['filter']=children[0] if len(children)==1 else {'op':'AND','children':children}
            if not any(q.get(k) is not None for k in ('period','filter')): continue
            try:
                q=normalize_query_arguments(q,[])
                from app.v3.domain.queries.contracts import QueryArguments
                QueryArguments.model_validate({k:v for k,v in q.items() if k!='period'})
            except (ValueError, TypeError, KeyError, CallEnvelopeError, ArgumentNormalizationError):
                # Malformed filters cannot safely be compared; require their
                # presence, and preserve independently parseable period.
                q={**q,'filter':q.get('filter'), '_malformed':True}
            result.append(q)
        except (ValueError, TypeError, KeyError, CallEnvelopeError, ArgumentNormalizationError):
            continue
    return result


def enforce(previous,calls):
    if not previous: return
    current=constraints(calls)
    for old in previous:
        if not any(new.get('entity')==old.get('entity') and
                   all((new.get(k) is not None if k=='filter' and old.get('_malformed') else new.get(k)==old[k]) for k in ('period','filter') if old.get(k) is not None)
                   for new in current):
            raise CallEnvelopeError('READ_REPAIR_CONSTRAINT_CHANGED')
