"""Registry integration; the Agent composes the same backend query capability."""
from ..agent.capabilities import Capability
from ..banking.fixtures import PERMISSION
from .catalog import QUERY_SOURCE
from .contracts import QueryArguments, QueryResult, DescribeArguments, DescribeResult
from .tool_arguments import query_native_schema, normalize_query_arguments


def semantic_capabilities(service):
    return [Capability('describe_banking_catalog',
        'Discover read-only banking entities; give entity for field names, units, filters and allowed relations.',
        DescribeArguments,service.catalog,permissions=PERMISSION,source='semantic-catalog-v1',
        result_schema=DescribeResult,reuse_seconds=30,trace_arguments=True),
        Capability('query_banking',
        'Scoped banking read. Only entity is required, e.g. {"entity":"accounts"}. Omit unused optional arguments. Select fields, filter (AND/OR), sort, include one-hop relations, transaction period, limit/cursor. '
        'Filter object example: {"field":"balance_toman","op":"GT","value":1000000} (example only). '
        'Use catalog field names; money is integer in the named field unit. Dotted fields require include. '
        'Page total_matches is only within coverage. For next page repeat query with page.next_cursor.',
        QueryArguments,service.query_for_agent,permissions=PERMISSION,source=QUERY_SOURCE,
        result_schema=QueryResult,reuse_seconds=30,trace_arguments=True,
        model_schema_adapter=query_native_schema,argument_normalizer=normalize_query_arguments)]
