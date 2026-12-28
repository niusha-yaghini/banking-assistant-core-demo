"""Run-local guard for rejected read proposals; never log operand values."""
from app.v3.domain.queries.contracts import QueryArguments
from .argument_normalization import normalize_envelope, normalize_steps, decode_container, ArgumentNormalizationError
from .tool_validation import CallEnvelopeError
from ..data_access.tool_arguments import normalize_query_arguments

READS = {'query_banking', 'query_and_present', 'compute_banking', 'aggregate_and_present', 'count_and_present'}
_ERRORS = (ValueError, TypeError, KeyError, CallEnvelopeError, ArgumentNormalizationError)


def _queries(function):
    name = function.get('name')
    if name not in READS and name != 'execute_read_plan':
        return
    raw, _ = normalize_envelope(function.get('arguments'))
    if name == 'execute_read_plan':
        steps = normalize_steps(raw, []).get('steps')
        if isinstance(steps, list) and len(steps) <= 5:
            for step in steps:
                if isinstance(step, dict) and step.get('tool') in READS:
                    yield step.get('arguments')
    else:
        yield raw


def constraints(calls):
    result = []
    for call in calls:
        fn = call.get('function') if isinstance(call, dict) else None
        if not isinstance(fn, dict):
            continue
        try:
            for raw in _queries(fn):
                if not isinstance(raw, dict):
                    continue
                query = raw.get('query', raw)
                if not isinstance(query, dict) or not isinstance(query.get('entity'), str):
                    continue
                base = {k: query[k] for k in ('entity', 'include') if k in query}
                kept = {'entity': query['entity']}
                # A malformed sibling must not weaken a valid constraint.
                for key in ('period', 'filter', 'sort', 'limit'):
                    value = query.get(key)
                    if key == 'filter' and 'all_of' in query:
                        try:
                            items = decode_container(query['all_of'], ('all_of',), 'array', [])
                            if items:
                                value = items[0] if len(items) == 1 else {'op': 'AND', 'children': items}
                        except _ERRORS:
                            value = query['all_of']
                    if value is None or (key == 'sort' and value == []):
                        continue
                    try:
                        args = normalize_query_arguments({**base, key: value}, [])
                        typed = QueryArguments.model_validate(args)
                        kept[key] = typed.model_dump(mode='json', by_alias=True, exclude_none=True)[key]
                    except _ERRORS:
                        kept[key] = None  # still required, but may be corrected
                if len(kept) > 1:
                    result.append(kept)
        except _ERRORS:
            continue
    return result


def enforce(previous, calls):
    if not previous:
        return
    current = constraints(calls)
    for old in previous:
        if not any(all(k in new and (v is None or new[k] == v) for k, v in old.items()) for new in current):
            raise CallEnvelopeError('READ_REPAIR_CONSTRAINT_CHANGED')
