"""Model-facing semantic query adapter; API/internal QueryArguments stays strict."""
from copy import deepcopy
import re
from ..agent.argument_normalization import (
    ArgumentNormalizationError, decode_container, check_budget, shape,
)
from app.v3.domain.queries.catalog import CATALOG, field_spec, installment_status_field, INSTALLMENT_STATUS_GROUPS

PREDICATE_OPS = ('EQ', 'NE', 'GT', 'GTE', 'LT', 'LTE', 'IN', 'BETWEEN', 'IS_NULL', 'IN_PERIOD')
GROUP_OPS = ('AND', 'OR')
INTEGER = re.compile(r'(?:0|[1-9][0-9]{0,18})\Z', re.ASCII)


def period_schema():
    return {'type':'object','additionalProperties':False,'description':'kind or ISO from/to; never both.',
        'properties':{'kind':{'enum':['TODAY','YESTERDAY','LAST_N','JALALI_MONTH','PREVIOUS_MONTH','CURRENT_MONTH','NEXT_MONTH','CURRENT_WEEK','PREVIOUS_WEEK','YEAR_TO_DATE']},
        'amount':{'type':'integer'},'unit':{'enum':['DAY','WEEK','MONTH']},'month':{'type':'integer'},'year':{'type':'integer'},
        'from':{'type':'string'},'to':{'type':'string'}}}


def query_native_schema(schema):
    """Compact model-only schema; backend validation is unchanged.

    M06 adds computation capabilities, so avoid repeating generated bounds and
    deeply nested unions in the model prompt. Keep the actual shapes, enums and
    reference locations. Every real call still uses QueryArguments.
    """
    s={'type':'string'}; integer={'type':'integer'}; ref={'$ref':'#/$defs/ValueReference'}
    primitives=[integer,s,{'type':'boolean'},ref]
    return {'type':'object','additionalProperties':False,'required':['entity'],
        '$defs':{'Operand':{'anyOf':primitives},'ValueReference':{'type':'object','required':['observation_id'],'additionalProperties':False,
            'properties':{'observation_id':s,'path':{'type':'array','items':{'anyOf':[s,integer]}}}}},
        'properties':{
            'entity':schema['properties']['entity'],
            'fields':{'type':'array','items':s,'maxItems':12},
            'include':{'type':'array','items':s,'maxItems':2},
            'filter':{'type':'object','required':['op'],'additionalProperties':False,
                'properties':{'field':s,'op':{'enum':[*PREDICATE_OPS,*GROUP_OPS]},
                    'value':{'anyOf':[{'$ref':'#/$defs/Operand'},{'type':'array','items':{'$ref':'#/$defs/Operand'}},{'type':'null'}]},
                    'children':{'type':'array','maxItems':8,'items':{'$ref':'#/properties/filter'}}}},
            'sort':{'type':'array','maxItems':3,'items':{'type':'object','required':['field'],
                'additionalProperties':False,'properties':{'field':s,'direction':{'enum':['ASC','DESC']}}}},
            'period':{'type':'object','additionalProperties':False,'properties':{'from':s,'to':s,'kind':{'type':'string'},'amount':integer,'unit':s,'month':integer,'year':integer}},
            'limit':{'type':'integer','minimum':1,'maximum':100},
            'cursor':{'anyOf':[s,ref]}}}


def normalize_period(raw, changes, path=('period',)):
    if raw is None: return raw
    value=dict(decode_container(raw,path,'object',changes))
    aliases={'THIS_MONTH':'CURRENT_MONTH','THIS_WEEK':'CURRENT_WEEK','LAST_MONTH':'PREVIOUS_MONTH','LAST_WEEK':'PREVIOUS_WEEK'}
    kind=value.get('kind')
    if isinstance(kind,str) and kind.upper() in aliases:
        value['kind']=aliases[kind.upper()]
        changes.append({'path':[*path,'kind'],'operation':'canonical_period_alias','received_type':'string','normalized_type':'string'})
    return value


def normalize_query_arguments(raw, changes):
    result = dict(raw)

    def mark(path, operation, old, new):
        changes.append({'path': list(path), 'operation': operation,
                        'received_type': shape(old), 'normalized_type': shape(new)})

    # Only declared container positions are decoded, never arbitrary strings.
    for key in ('fields', 'include'):
        if key in result and result[key] is not None:
            result[key] = decode_container(result[key], (key,), 'array', changes)
    # An explicit join may use its target entity instead of its relation
    # name. Resolve only a unique, authorized one-hop edge, never add a join.
    entity = result.get('entity')
    aliases = {}
    if isinstance(entity, str) and entity in CATALOG and result.get('include'):
        relations = CATALOG[entity].relations
        includes = list(result['include'])
        for index, target in enumerate(includes):
            if not isinstance(target, str) or target in relations:
                continue
            matches = [name for name, edge in relations.items() if edge.target == target]
            if len(matches) == 1:
                aliases[target] = includes[index] = matches[0]
                mark(('include', index), 'resolve_unique_relation', target, matches[0])
        result['include'] = includes

    def qualified(field, path):
        if aliases and isinstance(field, str):
            prefix, dot, suffix = field.partition('.')
            if dot and prefix in aliases:
                canonical = aliases[prefix] + dot + suffix
                mark(path, 'resolve_unique_relation', field, canonical)
                return canonical
        return field

    if aliases and result.get('fields'):
        result['fields'] = [qualified(f, ('fields', i)) for i, f in enumerate(result['fields'])]
    if result.get('period') is not None:
        result['period'] = normalize_period(result['period'], changes)
    if 'sort' in result and result['sort'] is not None:
        sort = decode_container(result['sort'], ('sort',), 'object|array', changes)
        if type(sort) is dict:
            mark(('sort',), 'wrap_single_sort', sort, [sort])
            sort = [sort]
        if len(sort) > 3:
            raise ArgumentNormalizationError(('sort',), sort, 'sort_limit_exceeded')
        result['sort'] = []
        for i, item in enumerate(sort):
            path = ('sort', i)
            item = dict(decode_container(item, path, 'object', changes))
            if 'field' in item:
                item['field'] = qualified(item['field'], path + ('field',))
            direction = item.get('direction')
            if type(direction) is str and direction.isascii() and direction.upper() in ('ASC', 'DESC') and direction != direction.upper():
                mark(path + ('direction',), 'canonical_enum_case', direction, direction.upper())
                item['direction'] = direction.upper()
            result['sort'].append(item)

    def canonical_operand(field, value, path):
        # Canonical enum case only; do not coerce text fields or localized amounts, decimal fractions,
        # signs, scientific notation, arbitrary units, or boolean values.
        if type(value) is not str:
            return value
        entity = result.get('entity')
        includes = result.get('include', [])
        if type(entity) is not str or type(field) is not str or type(includes) is not list:
            return value
        try:
            spec = field_spec(entity, field, includes)
        except (KeyError, TypeError):
            return value
        if (installment_status_field(entity,field,includes) and value.isascii()
                and value.upper() in ('UNPAID',*INSTALLMENT_STATUS_GROUPS)):
            candidate='OUTSTANDING' if value.upper()=='UNPAID' else value.upper()
            if candidate!=value: mark(path,'semantic_installment_status',value,candidate)
            return candidate
        if spec.kind == 'enum' and value.isascii():
            matches=[v for v in spec.values if v.casefold()==value.casefold()]
            if len(matches)==1 and value!=matches[0]:
                mark(path,'canonical_enum_case',value,matches[0]); return matches[0]
        if spec.kind not in ('integer', 'money') or INTEGER.fullmatch(value) is None:
            return value
        number = int(value)
        if number > 9_223_372_036_854_775_807:
            return value
        mark(path, 'exact_integer_representation', value, number)
        return number

    def filter_node(value, path, depth=1):
        if depth > 4:
            raise ArgumentNormalizationError(path, value, 'filter_depth_exceeded')
        node = decode_container(value, path, 'object|array', changes)
        if type(node) is list:
            # A single condition is equivalent to the condition itself. For
            # multiple conditions AND vs OR must be explicit, never guessed.
            if len(node) != 1 or type(node[0]) is not dict:
                raise ArgumentNormalizationError(path, node, 'ambiguous_filter_array', 'object')
            mark(path, 'unwrap_single_filter', node, node[0])
            node = node[0]
        node = dict(node)
        if 'field' in node:
            node['field'] = qualified(node['field'], path + ('field',))
        op = node.get('op')
        if type(op) is str and op.isascii() and op.upper() in (*PREDICATE_OPS, *GROUP_OPS):
            if op != op.upper():
                mark(path + ('op',), 'canonical_enum_case', op, op.upper())
                node['op'] = op = op.upper()
        if 'children' in node:
            children = decode_container(node['children'], path + ('children',), 'array', changes)
            if not 1 <= len(children) <= 8:
                raise ArgumentNormalizationError(path + ('children',), children, 'filter_children_limit')
            node['children'] = [filter_node(child, path + ('children', i), depth + 1)
                                for i, child in enumerate(children)]
        if 'value' in node:
            operand = node['value']
            # IN/BETWEEN/IN_PERIOD explicitly require a list, unlike EQ text.
            if op in ('IN', 'BETWEEN', 'IN_PERIOD'):
                # A single exact enum member is equivalent to singleton IN.
                # Never split free text or guess multiple operands/range endpoints.
                if op=='IN' and type(operand) is str:
                    try:
                        spec=field_spec(result.get('entity'),node.get('field'),result.get('include',[]))
                    except (KeyError,TypeError):
                        spec=None
                    candidate=canonical_operand(node.get('field'),operand,path+('value',))
                    if spec is not None and spec.kind=='enum' and (candidate in spec.values or (installment_status_field(result['entity'],node['field'],result.get('include',[])) and candidate in INSTALLMENT_STATUS_GROUPS)):
                        mark(path+('value',),'wrap_single_enum_operand',operand,[candidate])
                        operand=[candidate]
                operand = decode_container(operand, path + ('value',), 'array', changes)
            if type(operand) is list:
                if len(operand) > 20:
                    raise ArgumentNormalizationError(path + ('value',), operand, 'operand_limit_exceeded')
                node['value'] = [canonical_operand(node.get('field'), v, path + ('value', i))
                                 for i, v in enumerate(operand)]
            else:
                node['value'] = canonical_operand(node.get('field'), operand, path + ('value',))
        return node

    if result.get('filter') is not None:
        result['filter'] = filter_node(result['filter'], ('filter',))
    check_budget(result)
    return result
