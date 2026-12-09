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
PROMPT = ('\nWORKFLOW-FIRST ROUTING: query_and_present for list/filter/sort/chart/top N; count_and_present for AND counts; aggregate_and_present for SUM/AVG/MIN/MAX/RANGE/groups. '
    'completion=final ends run; continue/discovery only for unmet goals. For compound reads discover execute_read_plan. '
    'Backend renders; never terminal reads for financial actions. Social answer directly. For charts select label then numeric field. '
    'Relative period={kind:LAST_N,amount:3,unit:MONTH}; Persian month={kind:JALALI_MONTH,month:8} (use requested values, omit unknown year). TODAY/YESTERDAY/PREVIOUS_MONTH/YEAR_TO_DATE use kind. Never guess dates. Exact catalog fields, enums, no repeated reads.')

# Compact, backend-derived field map avoids discovery for common read requests.
# Full relation/enum metadata remains available through the existing catalog.
def field_hint():
    return ' Fields (money suffix _rial or _toman): ' + '; '.join(
        name + ':' + ','.join(field for field, spec in entity.fields.items() if spec.displayable and not (field.endswith('_toman') and field[:-6]+'_rial' in entity.fields))
        for name, entity in CATALOG.items()) + '. Enum operands: ' + '; '.join(
        name + '.' + field + '=' + '|'.join(spec.values)
        for name, entity in CATALOG.items() for field, spec in entity.fields.items() if spec.values) + '. Relations: ' + '; '.join(
        name + ':' + ','.join(r + '->' + rel.target for r, rel in entity.relations.items())
        for name, entity in CATALOG.items() if entity.relations) + '.'

@dataclass(frozen=True)
class WorkflowSpec:
    name: str
    primitive: str
    description: str
    eager: bool = True

SPECS = (
    WorkflowSpec('query_and_present','query_banking','Terminal list/filter/sort; only for full goal.'),
    WorkflowSpec('aggregate_and_present','compute_banking','Terminal all-match calculation; not paginated.'),
    WorkflowSpec('count_and_present','compute_banking','Final AND count; use aggregate for OR/groups/continuation.'),
    WorkflowSpec('calculate_and_present','compute_values','Terminal arithmetic of scoped observed values or exact user operands.',False),
)


def shortcut_schema(name):
    from ..data_access.tool_arguments import period_schema
    s={'type':'string'}
    properties={'entity':{'type':'string','enum':list(CATALOG)},
        'all_of':{'type':'array','maxItems':8,'description':'AND; omit for all rows. Fields/enums as query_and_present.',
                  'items':{'type':'object','required':['field','op'],'additionalProperties':False,
                           'properties':{'field':s,'op':{'enum':['EQ','NE','GT','GTE','LT','LTE','BETWEEN','IN','IS_NULL']},
                                         'value':{'anyOf':[{'type':'integer'},s,{'type':'boolean'},{'type':'array','items':{'anyOf':[{'type':'integer'},s,{'type':'boolean'}]}}], 'description':'Omit for IS_NULL.'}}}},
        'include':{'type':'array','items':s,'maxItems':2},
        'period':period_schema()}
    return {'type':'object','additionalProperties':False,'required':['entity'],'properties':properties}


def compile_shortcut(name, data, changes):
    from ..agent.argument_normalization import decode_container, ArgumentNormalizationError
    allowed=set(shortcut_schema(name)['properties'])
    if set(data)-allowed or 'entity' not in data:
        raise ProviderError('INVALID_TOOL_CALL')
    q={k:data[k] for k in ('entity','include','period') if k in data}
    if 'all_of' in data:
        predicates=decode_container(data['all_of'],('all_of',),'array',changes)
        if len(predicates)>8 or any(type(p) is not dict or set(p)-{'field','op','value'} or p.get('op') not in ('EQ','NE','GT','GTE','LT','LTE','BETWEEN','IN','IS_NULL') for p in predicates):
            raise ArgumentNormalizationError(('all_of',),predicates,'invalid_shortcut_predicates')
        if predicates:
            q['filter']=predicates[0] if len(predicates)==1 else {'op':'AND','children':predicates}
    return {'query':q,'operation':'COUNT'}


def _wrap(cap, spec):
    arguments = create_model(spec.name+'Arguments', __base__=cap.arguments, presentation=(Presentation,'auto'), completion=(Completion,'final'))
    resolved = (create_model(spec.name+'Resolved', __base__=cap.resolved_arguments,
                             presentation=(Presentation,'auto'), completion=(Completion,'final')) if cap.resolved_arguments else None)
    def schema(_):
        value = cap.native_schema()['function']['parameters']
        if spec.name=='query_and_present':
            from ..data_access.tool_arguments import period_schema
            value['properties']['period']=period_schema()
        if spec.name=='aggregate_and_present':
            from ..computation.tools import workflow_analysis_native_schema
            value = workflow_analysis_native_schema(None)
        if spec.name=='count_and_present':
            # Compact public contracts compile to the same strict primitive.
            value = shortcut_schema(spec.name)
        value['properties']['presentation'] = {'type':'string','enum':['auto','table','list','bar','line','metric'],
            'description':'auto: metric for scalar, table for rows.'}
        value['properties']['completion']={'type':'string','enum':['final','continue'],
            'description':'final ends run; continue returns evidence.'}
        if spec.name=='count_and_present':
            value['properties'].pop('presentation')
            value['properties'].pop('completion')
        return value
    def normalize(raw, changes):
        data=dict(raw); display=data.pop('presentation','auto'); completion=data.pop('completion','final')
        if spec.name=='count_and_present':
            if display not in ('auto','metric') or completion!='final':
                raise ProviderError('INVALID_TOOL_CALL')
            data=compile_shortcut(spec.name,data,changes)
        if cap.argument_normalizer: data=cap.argument_normalizer(data,changes)
        # An installment table needs its parent loan to be intelligible. Join
        # the authoritative relation before querying, never guess from text or IDs.
        # Leave explicit chart projections and intermediate analysis untouched.
        if (spec.name=='query_and_present' and data.get('entity')=='installments'
                and completion=='final' and display in ('auto','table','list')):
            fields=data.get('fields')
            if fields is None:
                fields=['amount_toman','due_date','status']
            if type(fields) is list and 'loan.alias' not in fields:
                data['fields']=['loan.alias',*fields]
            includes=data.get('include',[])
            if type(includes) is list and 'loan' not in includes:
                data['include']=[*includes,'loan']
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
    description = spec.description if spec.name in ('query_and_present','count_and_present') else spec.description+' '+cap.description
    if spec.name=='query_and_present':
        description+=' Filter={field,op,value} or {op:AND/OR,children:[...]}. Sort ASC/DESC; limit for top N. Dotted fields require include. Preserve coverage and next_cursor.'
    return replace(cap,name=spec.name,description=description+(field_hint() if spec.name=='query_and_present' else ''),
        arguments=arguments,execute=execute,model_schema_adapter=schema,argument_normalizer=normalize,
        resolved_arguments=resolved,reference_adapter=references if resolved else None,
        fingerprint_adapter=fingerprint,eager_schema=spec.eager)


def registry_entries(available):
    workflows={spec.name:_wrap(available[spec.primitive],spec) for spec in SPECS if spec.primitive in available}
    if not workflows:
        return list(available.values()), frozenset()
    from .read_plan import capability
    plan=capability(workflows)
    if plan is not None:
        # Discoverable until real-model/context benchmark approves eager exposure.
        workflows[plan.name]=plan
    # First inference offers workflows, not competing primitive tools. Explicit
    # discovery is the escape hatch for genuinely unsupported/compound goals.
    return [replace(cap,eager_schema=False) for cap in available.values()] + list(workflows.values()), frozenset(n for n in workflows if n!='execute_read_plan')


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
            # A requested top-one is a valid single row even when more rows
            # match. Keep every selected displayable field, including identity.
            # Never mistake an arbitrary partial page for a scalar aggregate.
            single=(data['count']==1 and (data['page']['total_matches']==1 or
                (args.get('limit')==1 and bool(args.get('sort')) and not args.get('cursor'))))
            if single and numeric and len(fields)<=6:
                parts=[ReferencePart(ref=ref(('items',0,f)),display='metric') for f in fields]
            else:
                display='table'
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
                    'RANGE':'اختلاف بیشترین و کمترین مقدار','RATIO':'نسبت','ADD':'حاصل جمع','SUBTRACT':'حاصل تفریق','MULTIPLY':'حاصل ضرب',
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
