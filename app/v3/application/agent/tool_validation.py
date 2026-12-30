"""Bounded diagnostics for rejected calls. Never retain model-supplied values."""
from app.v3.application.ports.llm import ProviderError
from .argument_normalization import shape


class CallEnvelopeError(ProviderError):
    """Fixed structural reason, without retaining untrusted call contents."""
    def __init__(self, reason):
        super().__init__('INVALID_TOOL_CALL')
        self.details={'stage':'CALL_ENVELOPE','issues':[{'path':[],'type':'batch_constraint','reason':reason}]}


class ToolArgumentError(ProviderError):
    def __init__(self, schema, error, stage, normalization=()):
        super().__init__('INVALID_TOOL_CALL')
        # Only names from backend-owned schema and bounded numeric indices.
        names = set()
        def visit(node):
            if isinstance(node, dict):
                names.update(node.get('properties', {}).keys())
                names.update(node.get('$defs', {}).keys())
                for value in node.values():
                    visit(value)
            elif isinstance(node, list):
                for value in node:
                    visit(value)
        visit(schema)
        # Root model validators use fixed backend messages. Translate only an
        # explicit allowlist to stable codes, never serialize exception text.
        reasons = {
            'Distinct measures required': 'DISTINCT_MEASURES_REQUIRED',
            'Conflicting source reference': 'SOURCE_ALIAS_AND_DEPENDENCY',
            'Previous step has no destination account': 'MISSING_DESTINATION_DEPENDENCY',
            'First step has no predecessor': 'FIRST_STEP_DEPENDENCY',
            'Invalid plan outputs': 'INVALID_OUTPUT_STEP_IDS',
            'Duplicate plan step': 'DUPLICATE_STEP_ID',
            'Invalid plan dependency': 'INVALID_STEP_REFERENCE',
            'Invalid include': 'INVALID_INCLUDE',
            'Invalid computation unit': 'INVALID_COMPUTATION_UNIT',
            'Analysis cannot aggregate a page; omit limit/cursor': 'ANALYSIS_PAGE_NOT_ALLOWED',
            'Numeric field required': 'NUMERIC_FIELD_REQUIRED',
            'Metric must be a numeric base-entity field': 'INVALID_METRIC_FIELD',
            'RATIO requires other_field': 'RATIO_FIELD_REQUIRED',
            'Period is not supported for entity': 'PERIOD_NOT_SUPPORTED',
            'Unknown query field': 'UNKNOWN_QUERY_FIELD',
            'Duplicate fields': 'DUPLICATE_FIELDS',
            'Duplicate sort field': 'DUPLICATE_SORT_FIELD',
            'Invalid sort field': 'INVALID_SORT_FIELD',
            'Invalid operator': 'INVALID_OPERATOR',
            'Invalid operand type': 'INVALID_OPERAND_TYPE',
            'Invalid range': 'INVALID_RANGE',
            'Invalid period': 'INVALID_PERIOD',
            'Filter depth exceeded': 'FILTER_DEPTH_EXCEEDED',
            'Filter complexity exceeded': 'FILTER_COMPLEXITY_EXCEEDED',
            'IS_NULL takes no operand': 'UNEXPECTED_OPERAND',
            'Invalid list operand': 'INVALID_LIST_OPERAND',
            'Invalid scalar operand': 'INVALID_SCALAR_OPERAND',
        }
        issues = []
        for issue in error.errors(include_input=True, include_context=True, include_url=False)[:8]:
            item = {'path': [p if (isinstance(p, str) and p in names) or (type(p) is int and 0 <= p <= 100) else '[unknown]' for p in issue['loc'][:12]],
                    'type': issue['type']}
            if issue['type'] in {'model_type','model_attributes_type','dict_type','list_type','int_type','string_type','bool_type'}:
                item['received_type'] = shape(issue.get('input'))
            reason = reasons.get(str(issue.get('ctx', {}).get('error', '')))
            if reason:
                item['reason'] = reason
            issues.append(item)
        self.details = {'stage': stage, 'issues': issues}
        if normalization:
            self.details['argument_normalization'] = list(normalization[:24])



def repair_feedback(name, details):
    import json
    hint = (' For the query capability use filter as an object, e.g. '
            '{"field":"balance_toman","op":"GT","value":1000000}. '
            'For combined filters use {"op":"AND","children":[...]} or OR. '
            'Do not quote the object, omit a requested filter, or copy example amounts unless requested.'
            if name in ('query_banking','query_and_present') else
            ' compute_banking uses query:{entity,filter,include,period,sort}, operation, field/group_by as appropriate. For AND/OR use children, exact enum values from catalog (e.g. ACTIVE); COUNT omits field. Omit limit/cursor. For ALLOCATE ground target_rial in allocation_target_phrase exactly from the user; constraints are hypothetical only.' if name in ('compute_banking','aggregate_and_present') else
            ' compute_values needs left observation_id/path and right another reference or exact user phrase/unit; use compatible units.' if name in ('compute_values','calculate_and_present') else '')
    if name == 'compare_financial_totals':
        hint += (' Two distinct measures are required. For a single total, discover or use an aggregate '
                 'workflow with the requested scope. Never introduce a comparison that was not requested.')
    if name == 'prepare_sequence':
        hint += (' Each step must match its kind. Only PAY_INSTALLMENT accepts row_number. '
                 'Use source_alias OR source_from_previous. For an explicit dependency omit source_alias, '
                 'preserve the previous role and copy the exact amount_phrase for each transfer.')
    if details.get('stage')=='READ_PLAN':
        hint+=' Use distinct short ASCII IDs. Copy each displayed step id exactly into outputs once. References require an earlier step id and a path. Never use descriptions or generated labels as references.'
    if any(i.get('reason')=='INVALID_INCLUDE' for i in details.get('issues',[])):
        from app.v3.domain.queries.catalog import CATALOG
        hint+=' Valid relation names by entity: '+ '; '.join(n+': '+', '.join(v.relations) for n,v in CATALOG.items() if v.relations)+'. Do not invent include names.'
    if any('period' in i.get('path',[]) or i.get('reason')=='PERIOD_NOT_SUPPORTED' for i in details.get('issues',[])):
        hint+=' This month = {kind:CURRENT_MONTH}; a named Jalali month = {kind:JALALI_MONTH,month:N}; never mix kind with from/to.'
    if any(i.get('expected_type')=='array' or i.get('reason')=='INVALID_LIST_OPERAND' for i in details.get('issues',[])):
        hint+=' IN requires a JSON array of exact operands; BETWEEN/IN_PERIOD require two endpoints. EQ/NE use a scalar. Never send comma-separated text as an array.'
    if details.get('stage')=='CALL_ENVELOPE':
        hint=' Terminal final workflows, read plans and financial proposals must be the sole call. For intermediate reads use completion=continue, then finalize; for a compound goal choose one sufficient workflow or discover execute_read_plan. Preserve requested filters, account scope, result granularity and presentation. Do not replace a requested breakdown with a total.'
    return ('Backend validation rejected the entire previous tool batch; NO calls in that batch ran. '
            'Replan the original user request using the provided tool schemas and existing observations. '
            'Preserve each filter, period, ordering and result limit. Submit the complete corrected batch or one sufficient workflow. '
            'Do not invent fields, identifiers, filters or values. For unknown banking fields use describe_banking_catalog first. '
            'If no valid query is possible, ask for clarification or state the limitation. '
            'Validation diagnostics (no argument values): ' + json.dumps({'tool':name, **details}, ensure_ascii=True) + hint)
