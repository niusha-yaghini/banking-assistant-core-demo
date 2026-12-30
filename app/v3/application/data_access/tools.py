"""Registry integration; the Agent composes the same backend query capability."""
from ..agent.capabilities import Capability
from app.v3.domain.banking.access import PERMISSION
from app.v3.domain.queries.catalog import QUERY_SOURCE, CATALOG
from app.v3.domain.queries.contracts import QueryArguments, QueryResult, DescribeArguments, DescribeResult
from .tool_arguments import query_native_schema, normalize_query_arguments


def query_fingerprint(normalized, default_limit):
    """Normalize only defaults identical to SemanticBankingService._prepare.

    Cursor identity already uses the effective projection, limit and sort.
    Do not change filter order, operands, period, include or cursor: those can
    affect authorization, coverage and signed continuation identity.
    """
    spec=CATALOG[normalized['entity']]
    normalized.setdefault('fields',list(spec.fields))
    normalized.setdefault('limit',default_limit)
    if not normalized.get('sort'):
        normalized['sort']=[{'field':f,'direction':d} for f,d in spec.default_sort]
    return normalized


def semantic_capabilities(service):
    return [Capability('describe_banking_catalog',
        'Discover read-only banking entities; give entity for field names, units, filters and allowed relations.',
        DescribeArguments,service.catalog,permissions=PERMISSION,source='semantic-catalog-v1',
        result_schema=DescribeResult,reuse_seconds=30,trace_arguments=True),
        Capability('query_banking',
        'Scoped banking read. Only entity is required, e.g. {"entity":"accounts"}. Omit unused optional arguments. Select fields, filter (AND/OR), sort, include one-hop relations, period, limit/cursor. '
        'Filter object example: {"field":"balance_toman","op":"GT","value":1000000} (example only). '
        'Installment status filter: OUTSTANDING includes overdue; NOT_OVERDUE excludes overdue. Use catalog field names; money is integer in the named field unit. Dotted fields require include. '
        'Page total_matches is only within coverage. For next page repeat query with page.next_cursor.',
        QueryArguments,service.query_for_agent,permissions=PERMISSION,source=QUERY_SOURCE,
        result_schema=QueryResult,reuse_seconds=30,trace_arguments=True,
        eager_schema=True,fingerprint_adapter=lambda value: query_fingerprint(value,service.default_limit),model_schema_adapter=query_native_schema,argument_normalizer=normalize_query_arguments)]
