"""Generic registered capabilities, shared with the direct analytical API."""
from ..agent.capabilities import Capability
from ..agent.argument_normalization import decode_container
from ..banking.fixtures import PERMISSION
from ..data_access.catalog import CATALOG
from ..data_access.tool_arguments import normalize_query_arguments, query_native_schema, period_schema
from ..data_access.contracts import QueryArguments
from .contracts import AnalysisArguments, ArithmeticArguments, ResolvedArithmetic, ComputationResult, SOURCE
from .engine import ComputationService, calculate
from .references import resolve_arithmetic, resolve_analysis


def analysis_native_schema(_schema):
    # The complete query schema is already advertised by query_banking. Avoid
    # duplicating its recursive definitions in every context; the strict backend
    # contract still validates every property, operand, relation and bound.
    s={'type':'string'}; string_array={'type':'array','items':s}
    fields={'entity':{'type':'string','description':'Entity from query_banking catalog'},'fields':string_array,'include':string_array,
            'filter':{'type':'object','description':'query_banking predicate/group'},
            'sort':{'type':'array','items':{'type':'object','required':['field'],'properties':{'field':s,'direction':{'enum':['ASC','DESC']}}}},
            'period':{'type':'object','required':['from','to'],'properties':{'from':s,'to':s}}}
    return {'type':'object','additionalProperties':False,'required':['query','operation'],'properties':{
        'query':{'type':'object','required':['entity'],'additionalProperties':False,'properties':fields},
        'operation':{'enum':['COUNT','SUM','MIN','MAX','AVG','RANGE','CUMSUM','RATIO','ALLOCATE']},
        'field':s,'other_field':s,'group_by':string_array,'allocation_target_phrase':s,
        'sign':{'type':'object','required':['field','positive','negative'],'properties':{'field':s,'positive':s,'negative':s}},
        'allocation':{'type':'object','required':['target_rial','fee_per_source_rial','reserve_per_source_rial','max_per_source_rial','max_sources'],
                      'properties':{k:{'type':'integer'} for k in ('target_rial','fee_per_source_rial','reserve_per_source_rial','max_per_source_rial','max_sources')}}}}


def workflow_analysis_native_schema(_schema):
    # A nested query needs its own real predicate contract, not an opaque object.
    # Keep references rooted at the enclosing tool schema.
    s={'type':'string'}; string_array={'type':'array','items':s}
    query=query_native_schema(QueryArguments.model_json_schema())
    query['properties']['period']=period_schema()
    definitions=query.pop('$defs')
    predicate=query['properties']['filter']
    predicate['properties']['children']['items']={'$ref':'#/$defs/Filter'}
    definitions['Filter']=predicate
    query['properties']['filter']={'$ref':'#/$defs/Filter'}
    for key in ('limit','cursor'): query['properties'].pop(key)
    return {'type':'object','additionalProperties':False,'required':['query','operation'],'$defs':definitions,'properties':{
        'query':query,
        'operation':{'enum':['COUNT','SUM','MIN','MAX','AVG','RANGE','CUMSUM','RATIO','ALLOCATE']},
        'field':s,'other_field':s,'group_by':string_array,'allocation_target_phrase':s,
        'sign':{'type':'object','required':['field','positive','negative'],'properties':{'field':s,'positive':s,'negative':s}},
        'allocation':{'type':'object','required':['target_rial','fee_per_source_rial','reserve_per_source_rial','max_per_source_rial','max_sources'],
                      'properties':{k:{'type':'integer'} for k in ('target_rial','fee_per_source_rial','reserve_per_source_rial','max_per_source_rial','max_sources')}}}}


# Only the model-facing aggregate wrapper is flattened. API and primitive
# compute_banking retain their existing typed nested contract.
_QUERY_KEYS=frozenset(('entity','fields','include','filter','sort','period'))


def compact_workflow_analysis_schema():
    schema=workflow_analysis_native_schema(None)
    q=schema['properties'].pop('query')['properties']
    # A compact native grammar advertises the same typed arguments. The shared
    # backend QueryArguments validator (including nested operands and refs)
    # is unchanged; the duplicated full recursive schema is not needed here.
    filt=schema.pop('$defs')['Filter']
    scalar=[{'type':kind} for kind in ('integer','string','boolean','object')]
    filt['properties']['value']={'anyOf':[*scalar,{'type':'array','items':{'anyOf':scalar}},{'type':'null'}]}
    filt['properties']['children']['items']={'$ref':'#/properties/filter'}
    q['filter']=filt
    q['entity']={'type':'string','enum':list(CATALOG)}
    q['period'].pop('description',None)
    schema['properties']={**q,**schema['properties']}
    schema['required']=['entity','operation']
    return schema


def normalize_workflow_analysis(raw,changes):
    from ..agent.argument_normalization import ArgumentNormalizationError
    out=dict(raw)
    flat=_QUERY_KEYS & out.keys()
    if flat and 'query' in out:
        # Never discard duplicate or conflicting constraints, even if equal.
        raise ArgumentNormalizationError(('query',),out['query'],'mixed_query_forms')
    if flat:
        out['query']={key:out.pop(key) for key in sorted(flat)}
        changes.append({'path':['query'],'operation':'nest_flat_query_fields',
                        'received_type':'object','normalized_type':'object'})
    return out


def arithmetic_native_schema(_schema):
    s={'type':'string'}; ref={'observation_id':s,'path':{'type':'array','items':{'anyOf':[s,{'type':'integer'}]}}}
    return {'type':'object','additionalProperties':False,'required':['operation','left','right'],'properties':{
        'operation':{'enum':['ADD','SUBTRACT','MULTIPLY','DIVIDE','COMPARE']},
        'left':{'type':'object','required':['observation_id','path'],'properties':ref},
        'right':{'type':'object','description':'Same observation_id/path reference OR exact user phrase + unit.',
                 'properties':{**ref,'phrase':s,'unit':{'enum':['IRR','TOMAN','COUNT','PERCENT']}}}}}


def normalize_analysis(raw,changes):
    out=dict(raw)
    if 'query' in out:
        q=decode_container(out['query'],('query',),'object',changes)
        local=[]; out['query']=normalize_query_arguments(q,local)
        changes.extend({**x,'path':['query',*x['path']]} for x in local)
    for key in ('sign','allocation','group_by'):
        if key in out and out[key] is not None:
            out[key]=decode_container(out[key],(key,),'array' if key=='group_by' else 'object',changes)
    return out


def normalize_arithmetic(raw,changes):
    out=dict(raw)
    for key in ('left','right'):
        if key in out: out[key]=decode_container(out[key],(key,),'object',changes)
    return out


def analysis_fingerprint(normalized):
    """Only remove proven result-invariant ordering from scalar aggregates.

    Grouped output order, cumulative order and allocation priority are observable
    and therefore never collapsed. Preserve all filters, units, fields and scope.
    """
    if normalized['operation'] in ('COUNT','SUM','MIN','MAX','AVG','RANGE','RATIO') and not normalized.get('group_by'):
        normalized['query']['sort']=[]
    return normalized


def computation_capabilities(semantic,service=None):
    service=service or ComputationService(semantic)
    return [Capability('compute_banking',
        'All matching rows before paging. Query like query_banking, no limit/cursor. RATIO=sum(field)/sum(other_field); sign applies enum polarity. ALLOCATE on balances with exact user allocation_target_phrase and hypothetical constraints. IRR exact; never execute.',
        AnalysisArguments,service.compute,permissions=PERMISSION,source=SOURCE,result_schema=ComputationResult,
        reuse_seconds=30,trace_arguments=True,eager_schema=True,fingerprint_adapter=analysis_fingerprint,model_schema_adapter=analysis_native_schema,argument_normalizer=normalize_analysis,resolved_arguments=AnalysisArguments,reference_adapter=resolve_analysis,node_type='COMPUTATION'),
        Capability('compute_values',
        'Typed arithmetic: left/right observation refs, or right exact user phrase+unit. Use authoritative rial. ADD/SUBTRACT/COMPARE same units; MULTIPLY/DIVIDE compatible dimensions.',
        ArithmeticArguments,calculate,permissions=PERMISSION,source=SOURCE,result_schema=ComputationResult,reuse_seconds=30,
        trace_arguments=True,model_schema_adapter=arithmetic_native_schema,argument_normalizer=normalize_arithmetic,
        resolved_arguments=ResolvedArithmetic,reference_adapter=resolve_arithmetic,node_type='COMPUTATION')]
