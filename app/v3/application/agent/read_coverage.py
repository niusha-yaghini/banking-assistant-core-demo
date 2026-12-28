"""Independent, non-executable description of the outputs of a banking read.

Only a native proposal may run. A second model pass sees the user's request,
not that proposal. It cannot select a tool, supply an ID or change a query.
"""
import json
from typing import Literal

from pydantic import Field, model_validator

from app.v3.domain.queries.catalog import (
    CATALOG, EntityName, INSTALLMENT_STATUS_GROUPS, field_spec, installment_status_field,
)
from app.v3.domain.types import Contract
from ..context.budget import context_bytes
from ..context.discovery import DISCOVERY_NAME
from ..interactions.service import _strict_json
from ..ports.llm import ProviderError
from ..workflows.informational import field_hint
from .repair_constraints import READS

PLAN = 'execute_read_plan'
OVERVIEW = 'account_overview'
TERMINALS = {'query_and_present', 'aggregate_and_present', 'count_and_present', PLAN, OVERVIEW}


class Category(Contract):
    field: str
    values: list[str] = Field(min_length=1, max_length=20)


class Order(Contract):
    field: str
    direction: Literal['ASC', 'DESC']


class Output(Contract):
    clause: str = Field(min_length=1, max_length=1000, exclude=True)
    entity: EntityName
    operation: Literal['ROWS', 'COUNT', 'SUM', 'MIN', 'MAX', 'AVG']
    field: str | None
    categories: list[Category] = Field(max_length=8)
    sort: list[Order] = Field(max_length=3)
    limit: int | None = Field(strict=True, ge=1, le=100)

    @model_validator(mode='before')
    @classmethod
    def local_fields(cls, data):
        if not isinstance(data, dict) or not isinstance(data.get('entity'), str):
            return data
        prefix = data['entity'] + '.'

        def unqualify(item):
            if isinstance(item, dict) and isinstance(item.get('field'), str):
                return {**item, 'field': item['field'].removeprefix(prefix)}
            return item

        result = dict(unqualify(data))
        for key in ('sort', 'categories'):
            if isinstance(data.get(key), list):
                result[key] = [unqualify(item) for item in data[key]]
        return result

    @model_validator(mode='after')
    def check_fields(self):
        relations = CATALOG[self.entity].relations

        def visible(name):
            try:
                spec = field_spec(self.entity, name, relations)
            except KeyError:
                raise ValueError('unknown field') from None
            if not spec.displayable:
                raise ValueError('internal field')
            return spec

        if self.operation not in ('ROWS', 'COUNT'):
            if not self.field or visible(self.field).kind not in ('money', 'integer', 'date'):
                raise ValueError('invalid aggregate')
        elif self.field is not None:
            raise ValueError('unexpected aggregate field')
        if self.operation != 'ROWS' and (self.sort or self.limit is not None):
            raise ValueError('non-row ordering')
        if len({c.field for c in self.categories}) != len(self.categories):
            raise ValueError('duplicate categories')
        for c in self.categories:
            if not set(c.values) <= set(visible(c.field).values):
                raise ValueError('unknown category')
        if len({s.field for s in self.sort}) != len(self.sort) or any(not visible(s.field).sortable for s in self.sort):
            raise ValueError('invalid ordering')
        return self


class Coverage(Contract):
    outputs: list[Output] = Field(max_length=5)


def review_request(messages, budget):
    schema = Coverage.model_json_schema()
    system = (
        'You are a Persian banking request analyst. Describe the LAST request only. Do not execute it.'
        ' Split it by requested result. For each output first copy its entire clause from the user, '
        'including qualifiers. Preserve every restriction separately for each output. '
        'ROWS = return records, including ranked records and the single winning record. '
        'COUNT = number of records. SUM = combined total across records. MIN/MAX/AVG return just a scalar. '
        'field is the aggregate measure, null for ROWS or COUNT. '
        'categories lists mandatory enum filters only, with all allowed values per restricted field. '
        'Use [] without restrictions. sort lists requested ordering keys in priority order. '
        'ASC is smallest first, DESC largest first. Use [] for unspecified order. '
        'limit is requested top/bottom N, 1 for the winning row or null if unspecified. '
        'A scalar has no order or limit. Use earlier messages only to resolve references. '
        'Always include every independent record list and every requested scalar. Omit actions and derived arithmetic.' + field_hint()
        + ' For money, preserve the requested unit when choosing the measure. Every _rial (ریال) field also has its _toman (تومان) counterpart.'
    )
    users = [m for m in messages if m['role'] == 'user'][-3:]
    overhead = len(json.dumps({'format': schema}, separators=(',', ':')).encode())
    while users:
        # Consecutive user messages may be merged by a chat template.
        # Delimit historical requests as data, never as extra tasks.
        request = [{'role': 'system', 'content': system}, *users]
        if len(users) > 1:
            request = [request[0], {'role': 'user', 'content': json.dumps({
                'previous_requests_for_reference_only': [m['content'] for m in users[:-1]],
                'current_request_to_extract': users[-1]['content']}, ensure_ascii=False)}]
        size = context_bytes(request, []) + overhead
        if size <= budget:
            return request, schema, size, len(users) - 1
        users.pop(0)
    raise ProviderError('CONTEXT_BUDGET')


def parse(reply, messages):
    if reply.calls or len(reply.content) > 12000:
        raise ProviderError('INVALID_RESPONSE')
    try:
        result = Coverage.model_validate(_strict_json(reply.content))
        users = [m['content'] for m in messages if m['role'] == 'user']
        current = [output for output in result.outputs
                   if output.clause in users[-1] or not any(output.clause in text for text in users[:-1])]
        if result.outputs and not current:
            raise ValueError('no current output')
        return Coverage(outputs=current)
    except (ValueError, RecursionError):
        raise ProviderError('INVALID_RESPONSE') from None


def compatible_tools(contract):
    """Narrow correction to schemas capable of the model's declared output shape."""
    if len(contract.outputs) > 1:
        return {PLAN}
    operation = contract.outputs[0].operation
    if operation == 'ROWS':
        return {'query_and_present'}
    if operation == 'COUNT':
        return {'count_and_present', 'aggregate_and_present'}
    return {'aggregate_and_present'}


def repair_tools(tools, contract):
    """Do not offer unrelated capabilities even through the discovery enum."""
    compatible = compatible_tools(contract)
    result = []
    for tool in tools:
        fn = tool['function']
        if fn['name'] in compatible:
            if fn['name'] == 'query_and_present':
                # Scope field guidance to the requested entity. Do not leave
                # unrelated enum examples in the corrective tool description.
                goal = contract.outputs[0]
                entity = CATALOG[goal.entity]
                fields = [k for k, v in entity.fields.items() if v.displayable]
                unrestricted = sorted(set(enum_domains(goal.entity)) - {c.field for c in goal.categories})
                description = (f'Return the requested {goal.operation} from {goal.entity}. '
                               f'Displayable fields: {", ".join(fields)}. Relations: {", ".join(entity.relations) or "none"}. '
                               'Use filter predicates only for explicit constraints. '
                               'Sort keys are field and direction. Use limit for the requested number of rows.')
                if unrestricted:
                    description += ' Do not filter on these unrestricted fields: ' + ', '.join(unrestricted) + '.'
                tool = dict(tool, function=dict(fn, description=description))
            result.append(tool)
        elif fn['name'] == DISCOVERY_NAME:
            missing = sorted(compatible.intersection(fn['parameters']['properties']['names']['items']['enum']))
            if missing:
                # Discovery generates a fresh schema on each request.
                fn['parameters']['properties']['names']['items']['enum'] = missing
                fn['description'] = 'Discover only missing read workflow schemas for this correction.'
                result.append(tool)
    return result


def within_scope(calls, exposed):
    def name(call):
        fn = call.get('function') if isinstance(call, dict) else None
        return fn.get('name') if isinstance(fn, dict) else None

    names = [name(call) for call in calls]
    if names == [DISCOVERY_NAME]:
        return DISCOVERY_NAME in exposed
    return all(isinstance(n, str) and n in TERMINALS and n in exposed for n in names)


def eligible(calls):
    # Dependent steps may contain unresolved references; leave these to
    # the existing plan executor, never inspect encoded or derived operands.
    from ..workflows.read_plan import observation_refs
    from ..workflows.read_contracts import references

    for call in calls:
        if call.capability.name == PLAN:
            ids = set()
            for step in call.arguments.steps:
                if observation_refs(references(step.arguments, ids)) or step.tool == 'calculate_and_present':
                    return False
                ids.add(step.id)
        for operation, _, _ in _outputs(call.capability.name, call.normalized):
            if operation not in ('ROWS', 'COUNT', 'SUM', 'MIN', 'MAX', 'AVG'):
                return False
    return bool(calls) and all(
        c.capability.name in READS | {PLAN, OVERVIEW} or
        (c.capability.name.startswith('list_') and c.capability.name[5:] in CATALOG)
        for c in calls
    )


def _outputs(name, args):
    if name == PLAN:
        for step in args['steps']:
            if step['id'] in args['outputs']:
                yield from _outputs(step['tool'], step['arguments'])
    elif name == OVERVIEW:
        if args.get('presentation') != 'metric':
            yield 'ROWS', None, {'entity': 'accounts'}
        if args.get('include_total', True):
            yield 'SUM', 'balance_rial', {'entity': 'accounts'}
    elif name in READS:
        yield args.get('operation', 'ROWS'), args.get('field'), args.get('query', args)
    elif name.startswith('list_'):
        yield 'ROWS', None, {'entity': name[5:]}


def _allowed(node, entity, field, domain):
    """Upper bound of the enum values admitted by every branch, including OR."""
    if not node:
        return domain
    if node.get('op') in ('AND', 'OR'):
        sets = [_allowed(child, entity, field, domain) for child in node['children']]
        return set.intersection(*sets) if node['op'] == 'AND' else set.union(*sets)
    if node.get('field') != field or node['op'] not in ('EQ', 'IN', 'NE'):
        return domain
    values = node['value'] if node['op'] == 'IN' else [node['value']]
    if not all(isinstance(v, str) for v in values):
        return domain
    if installment_status_field(entity, field, CATALOG[entity].relations):
        values = [item for value in values for item in INSTALLMENT_STATUS_GROUPS.get(value, (value,))]
    return domain - set(values) if node['op'] == 'NE' else set(values)


def enum_domains(name):
    entity = CATALOG[name]
    categorical = {name: set(spec.values) for name, spec in entity.fields.items() if spec.values}
    for relation, edge in entity.relations.items():
        categorical.update({relation + '.' + name: set(spec.values)
                            for name, spec in CATALOG[edge.target].fields.items() if spec.values})
    return categorical


def _matches(goal, output):
    operation, field, query = output
    if operation != goal.operation or query.get('entity') != goal.entity:
        return False
    if goal.field and goal.field != field:
        return False
    # Compare both ways. Narrowing an unrestricted request can change
    # the winner just as easily as omitting a filter can.
    requested = {c.field: set(c.values) for c in goal.categories}
    for key, domain in enum_domains(goal.entity).items():
        actual = _allowed(query.get('filter'), goal.entity, key, domain)
        if actual != requested.get(key, domain):
            return False
    if goal.sort:
        order = [(key['field'], key.get('direction', 'ASC')) for key in query.get('sort', [])]
        if order[:len(goal.sort)] != [(key.field, key.direction) for key in goal.sort]:
            return False
    return goal.limit is None or goal.limit == query.get('limit')


def preserved_scopes(calls):
    """Remember predicates outside the review vocabulary without logging operands."""
    def terms(node):
        if not node:
            return []
        if node.get('op') == 'AND':
            return [term for child in node['children'] for term in terms(child)]
        return [node]

    for call in calls:
        for _, _, query in _outputs(call.capability.name, call.normalized):
            entity = query.get('entity')
            protected = []
            for term in terms(query.get('filter')):
                # A disjunction is indivisible. A single enum restriction
                # can instead be corrected by the independent read contract.
                if term.get('field') and field_spec(entity, term['field'], CATALOG[entity].relations).values:
                    continue
                protected.append(term)
            if protected or query.get('period') or query.get('cursor'):
                yield entity, query.get('period'), query.get('cursor'), protected


def covers(contract, calls, scopes=()):
    if scopes:
        current = list(preserved_scopes(calls))
        if not all(any((e, p, c) == (entity, period, cursor) and all(t in predicates for t in terms)
                       for e, p, c, predicates in current)
                   for entity, period, cursor, terms in scopes):
            return False
    outputs = [out for c in calls for out in _outputs(c.capability.name, c.normalized)]

    def assign(required, remaining):
        if not required:
            return True
        return any(_matches(required[0], candidate) and assign(required[1:], remaining[:i] + remaining[i+1:])
                   for i, candidate in enumerate(remaining))

    return assign(contract.outputs, outputs)


def feedback(contract, approved):
    names = sorted(compatible_tools(contract).intersection(approved))
    hint = ''
    if 'count_and_present' in names:
        hint += ' count_and_present uses all_of for the filter predicates.'
    if PLAN in names:
        hint += (' For multiple outputs choose execute_read_plan. Use query_and_present steps for rows '
                 'and aggregate_and_present steps for scalars. List step IDs in outputs. '
                 'A row step uses entity, fields, filter and sort. A scalar step uses entity, operation and field. '
                 'Do not include operation on a row step.' + field_hint())
    return ('\nRead proposal rejected before execution. Replan the complete request. Required outputs: '
            + contract.model_dump_json(exclude_none=True)
            + '. Use a single terminal workflow. Apply exactly the listed enum predicates. '
              'An empty categories array means no categorical filter. Never invent a restriction. '
              'Keep all other predicates, scope, units and requested projections.' + hint + ' '
            + 'If a schema is missing, discover it first. Enabled read workflows: ' + ', '.join(names) + '.')
