"""Model-facing semantic query adapter; API/internal QueryArguments stays strict."""
from copy import deepcopy
import re
from ..agent.argument_normalization import (
    ArgumentNormalizationError, decode_container, check_budget, shape,
)
from .catalog import field_spec

PREDICATE_OPS = ('EQ', 'NE', 'GT', 'GTE', 'LT', 'LTE', 'IN', 'BETWEEN', 'IS_NULL', 'IN_PERIOD')
GROUP_OPS = ('AND', 'OR')
INTEGER = re.compile(r'(?:0|[1-9][0-9]{0,18})\Z', re.ASCII)


def query_native_schema(schema):
    """One visible filter object instead of an opaque Predicate|Group union.

    This is guidance, not authority: the original typed query model enforces
    mutually exclusive predicate/group shapes, semantics and depth.
    """
    schema = deepcopy(schema)
    defs = schema['$defs']
    predicate = defs.pop('Predicate')['properties']
    group = defs.pop('Group')['properties']
    node = {'type': 'object', 'additionalProperties': False, 'required': ['op'],
            'description': 'Predicate: field/op/value. Group: AND or OR with children.',
            'properties': {
                'field': predicate['field'],
                'op': {'type': 'string', 'enum': [*PREDICATE_OPS, *GROUP_OPS]},
                'value': predicate['value'],
                'children': {**group['children'], 'items': {'$ref': '#/properties/filter'}},
            }}
    schema['properties']['filter'] = node
    # Inlining the small object schemas makes their structure visible to native
    # tool templates without making the internal validation model less strict.
    schema['properties']['sort']['items'] = deepcopy(defs.pop('SortKey'))
    schema['properties']['period'] = defs.pop('Period')
    return schema


def normalize_query_arguments(raw, changes):
    result = dict(raw)

    def mark(path, operation, old, new):
        changes.append({'path': list(path), 'operation': operation,
                        'received_type': shape(old), 'normalized_type': shape(new)})

    # Only declared container positions are decoded, never arbitrary strings.
    for key in ('fields', 'include'):
        if key in result and result[key] is not None:
            result[key] = decode_container(result[key], (key,), 'array', changes)
    if result.get('period') is not None:
        result['period'] = decode_container(result['period'], ('period',), 'object', changes)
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
            direction = item.get('direction')
            if type(direction) is str and direction.isascii() and direction.upper() in ('ASC', 'DESC') and direction != direction.upper():
                mark(path + ('direction',), 'canonical_enum_case', direction, direction.upper())
                item['direction'] = direction.upper()
            result['sort'].append(item)

    def integer_operand(field, value, path):
        # Do not coerce text fields or localized amounts, decimal fractions,
        # signs, scientific notation, arbitrary units, or boolean values.
        if type(value) is not str or INTEGER.fullmatch(value) is None:
            return value
        entity = result.get('entity')
        includes = result.get('include', [])
        if type(entity) is not str or type(field) is not str or type(includes) is not list:
            return value
        try:
            spec = field_spec(entity, field, includes)
        except (KeyError, TypeError):
            return value
        if spec.kind not in ('integer', 'money'):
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
                operand = decode_container(operand, path + ('value',), 'array', changes)
            if type(operand) is list:
                if len(operand) > 20:
                    raise ArgumentNormalizationError(path + ('value',), operand, 'operand_limit_exceeded')
                node['value'] = [integer_operand(node.get('field'), v, path + ('value', i))
                                 for i, v in enumerate(operand)]
            else:
                node['value'] = integer_operand(node.get('field'), operand, path + ('value',))
        return node

    if result.get('filter') is not None:
        result['filter'] = filter_node(result['filter'], ('filter',))
    check_budget(result)
    return result
