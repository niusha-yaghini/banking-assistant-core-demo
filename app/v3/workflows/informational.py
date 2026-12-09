"""Model-selected terminal read workflows over existing approved primitives."""
from dataclasses import dataclass, replace
from typing import Literal
from pydantic import create_model
from ..data_access.catalog import QUERY_SOURCE, COMPUTE_SOURCE, field_label, CATALOG
from ..responses.binding import (BoundResponse, CollectionPart, ReferencePart,
    RowSelection, TextPart, row_fields, render_response, validated_observation)
from ..contracts import ValueReference
from ..intelligence.provider import ProviderError

Presentation = Literal['auto','table','list','bar','line','metric']
Completion = Literal['final','continue']
PROMPT = ('\nWORKFLOW-FIRST ROUTING: Decide whether a registered backend workflow completes the entire request. '
    'For listing, existence checks, filtering, sorting or a chart, call query_and_present once with completion=final. '
    'For sums/counts/averages/min/max use aggregate_and_present with completion=final. '
    'The backend executes the API, validates evidence, renders the answer and ends the run; do not generate a second answer. '
    'Use completion=continue or discover_capabilities ONLY if a concrete unmet goal requires further reasoning or tools. '
    'For independent social requests answer directly; for ambiguity ask a clarification. '
    'Never use terminal reads for financial actions or task changes. Use visible fields in requested order; for charts use label then numeric field. '
    'Do not invent fields or repeat satisfied queries.')

# Compact, backend-derived field map avoids discovery for common read requests.
# Full relation/enum metadata remains available through the existing catalog.
def field_hint():
    return ' Entity fields (exact names; amounts use named unit): ' + '; '.join(
        name + ':' + ','.join(field for field, spec in entity.fields.items() if spec.displayable)
        for name, entity in CATALOG.items()) + '.'

@dataclass(frozen=True)
class WorkflowSpec:
    name: str
    primitive: str
    description: str
    eager: bool = True

SPECS = (
    WorkflowSpec('query_and_present','query_banking','Terminal read-only list/filter/sort. Renders directly; use only for entire goal.'),
    WorkflowSpec('aggregate_and_present','compute_banking','Terminal all-match calculation, not a page. Renders directly; use only for entire goal.'),
    WorkflowSpec('calculate_and_present','compute_values','Terminal arithmetic of scoped observed values or exact user operands.',False),
)


def _wrap(cap, spec):
    arguments = create_model(spec.name+'Arguments', __base__=cap.arguments, presentation=(Presentation,'auto'), completion=(Completion,'final'))
    resolved = (create_model(spec.name+'Resolved', __base__=cap.resolved_arguments,
                             presentation=(Presentation,'auto'), completion=(Completion,'final')) if cap.resolved_arguments else None)
    def schema(_):
        value = cap.native_schema()['function']['parameters']
        value['properties']['presentation'] = {'type':'string','enum':['auto','table','list','bar','line','metric'],
            'description':'auto selects metric for scalar calculation or table for collection.'}
        value['properties']['completion']={'type':'string','enum':['final','continue'],
            'description':'final ends the run; continue returns evidence for further analysis or parallel reads.'}
        return value
    def normalize(raw, changes):
        data=dict(raw); display=data.pop('presentation','auto'); completion=data.pop('completion','final')
        if cap.argument_normalizer: data=cap.argument_normalizer(data,changes)
        return {**data,'presentation':display,'completion':completion}
    def references(proposed, observations, context, run, parents):
        raw=dict(proposed); display=raw.pop('presentation'); completion=raw.pop('completion')
        return {**cap.reference_adapter(raw,observations,context,run,parents),'presentation':display,'completion':completion}
    def fingerprint(value):
        value.pop('presentation'); value.pop('completion')
        # Identical data plans have identical observations, regardless of display.
        return cap.fingerprint_adapter(value) if cap.fingerprint_adapter else value
    def execute(context,args):
        model=cap.resolved_arguments or cap.arguments
        return cap.execute(context,model.model_validate(args.model_dump(mode='json',by_alias=True,exclude={'presentation','completion'},exclude_none=True)))
    return replace(cap,name=spec.name,description=spec.description+' '+cap.description+(field_hint() if spec.name=='query_and_present' else ''),
        arguments=arguments,execute=execute,model_schema_adapter=schema,argument_normalizer=normalize,
        resolved_arguments=resolved,reference_adapter=references if resolved else None,
        fingerprint_adapter=fingerprint,eager_schema=spec.eager)


def registry_entries(available):
    workflows={spec.name:_wrap(available[spec.primitive],spec) for spec in SPECS if spec.primitive in available}
    if not workflows:
        return list(available.values()), frozenset()
    # First inference offers workflows, not competing primitive tools. Explicit
    # discovery is the escape hatch for genuinely unsupported/compound goals.
    return [replace(cap,eager_schema=False) for cap in available.values()] + list(workflows.values()), frozenset(workflows)


def _default_fields(data, *, explicit=False, rial=False):
    allowed=row_fields(data)
    fields=[f for f in data['fields'] if f in allowed]
    if not explicit:
        suffix='_toman' if rial else '_rial'
        other='_rial' if rial else '_toman'
        fields=[f for f in fields if not (f.endswith(suffix) and f[:-len(suffix)]+other in fields)]
    return fields


def render_terminal(call, observation, observations, context, run):
    """Construct a normal bound response; M09 independently checks all refs."""
    data=validated_observation(observation,context,run,expected_id=observation.observation_id)
    if data['source'] not in (QUERY_SOURCE,COMPUTE_SOURCE): raise ProviderError('INVALID_RESPONSE_BINDING')
    args=call.normalized; display=args['presentation']
    def ref(path): return ValueReference(observation_id=observation.observation_id,path=path)
    parts=[]
    if data['source']==QUERY_SOURCE:
        fields=_default_fields(data,explicit=args.get('fields') is not None)
        if args.get('fields') is not None and any(f not in row_fields(data) for f in args['fields']):
            raise ProviderError('INVALID_RESPONSE_BINDING')
        if display=='metric' and data['count']:
            from ..responses.binding import _numeric_field
            numeric=[f for f in fields if _numeric_field(data,f)]
            if data['count']!=1 or len(numeric)!=1 or set(fields)-{numeric[0],'alias'} or data['page']['total_matches']!=1:
                raise ProviderError('INVALID_RESPONSE_BINDING')
            parts=[ReferencePart(ref=ref(('items',0,numeric[0])),display='metric')]
        elif display=='metric': display='table'
    else:
        rial=str(args.get('field','')).endswith('_rial')
        fields=_default_fields(data,explicit=True)
        if 'result_rial' in fields and 'result_toman' in fields:
            fields.remove('result_toman' if rial else 'result_rial')
        metric=next((f for f in ('result_toman','result_rial','result_count','result_ratio','result_comparison') if f in fields),None)
        scalar=(data['count']==1 and metric is not None and len(fields)==1 and data['operation']!='ALLOCATE')
        if display=='metric' and not data['count']: display='table'
        if display=='metric' and not scalar: raise ProviderError('INVALID_RESPONSE_BINDING')
        if scalar and display in ('auto','metric'):
            labels={'SUM':'مجموع','COUNT':'تعداد','AVG':'میانگین','MIN':'کمترین مقدار','MAX':'بیشترین مقدار',
                    'RATIO':'نسبت','ADD':'حاصل جمع','SUBTRACT':'حاصل تفریق','MULTIPLY':'حاصل ضرب',
                    'DIVIDE':'حاصل تقسیم','COMPARE':'نتیجه مقایسه'}
            label=labels.get(data['operation'],'نتیجه محاسبه')
            if args.get('field') and data['entity']!='derived':
                label+=' '+field_label(data['entity'],args['field'])
            parts=[TextPart(text=label,display='heading'),
                   ReferencePart(ref=ref(('items',0,metric)),display='metric')]
    if not parts:
        if not fields or len(fields)>6 or display=='metric': raise ProviderError('INVALID_RESPONSE_BINDING')
        if display in ('bar','line') and len(fields)!=2: raise ProviderError('INVALID_RESPONSE_BINDING')
        parts=[CollectionPart(ref=ref(('items',)),display='table' if display=='auto' else display,
                              select=RowSelection(fields=fields))]
    proposal=BoundResponse(kind='bound_response',parts=parts)
    rendered=render_response(proposal.model_dump_json(),observations,context,run,banking_enabled=True)
    return replace(rendered,terminal_workflow=call.capability.name)
