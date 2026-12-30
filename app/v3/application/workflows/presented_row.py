"""Refresh one displayed identity. History supplies order, never current values."""
from dataclasses import replace
from typing import Literal

from pydantic import model_validator

from app.v3.domain.banking.access import PERMISSION
from app.v3.domain.queries.catalog import CATALOG, EntityName
from ..contracts import Contract, PositiveInt, TextBlock
from ..responses.binding import RenderedResponse
from ..state.memory import RecallArguments
from .informational import render_terminal

NAME = 'refresh_presented_row'
REQUIRES = ('recall_conversation', 'query_and_present')


class RowRequest(Contract):
    entity: EntityName
    ordinal: PositiveInt | None = None
    relative: Literal['FIRST', 'LAST', 'SAME', 'NEXT', 'PREVIOUS'] | None = None
    completion: Literal['final'] = 'final'

    def selector(self):
        return RecallArguments(action='RESOLVE', entity=self.entity, ordinal=self.ordinal, relative=self.relative)

    @model_validator(mode='after')
    def validate_selector(self):
        self.selector()
        return self


def capability(recall, entities, *, eager):
    def schema(_):
        return {'type': 'object', 'required': ['entity'], 'additionalProperties': False, 'properties': {
            'entity': {'enum': sorted(entities)}, 'ordinal': {'type': 'integer', 'minimum': 1},
            'relative': {'enum': ['FIRST', 'LAST', 'SAME', 'NEXT', 'PREVIOUS']}}}

    def resolve(context, args):
        return recall.execute(context, args.selector())

    return replace(recall, name=NAME, arguments=RowRequest, execute=resolve, permissions=recall.permissions | PERMISSION,
                   node_type='WORKFLOW', eager_schema=eager, argument_normalizer=None, model_schema_adapter=schema,
                   description='Refresh one row of the last displayed table in its original order. '
                               'Use 1-based ordinal OR relative to a previous selection.')


async def refresh(selection, executor, catalog, inference):
    data = selection.data
    if data['status'] != 'SUCCESS' or len(data['entities']) != 1 or not data['entities'][0].get('entity_id'):
        message = 'ردیف موردنظر مشخص نیست. لطفاً جدول و ردیف موردنظر را دقیق‌تر مشخص کنید.'
        return RenderedResponse(message, blocks=(TextBlock(content=message),),
                                observation_nodes=(selection.producer_node_id,), terminal_workflow=NAME)

    entity = data['entities'][0]['entity']
    # Use the ordinary reference resolver, including scope, expiry and DAG checks.
    ref = {'observation_id': selection.observation_id, 'path': ['entities', 0, 'entity_id']}
    call = executor.validate(catalog['query_and_present'], {
        'entity': entity, 'filter': {'field': CATALOG[entity].key, 'op': 'EQ', 'value': ref}})
    fresh, _ = (await executor.batch([call], inference))[0]
    rendered = render_terminal(call, fresh, executor.observations, executor.context, executor.run)
    # A detail view must not replace the source table for a later ordinal.
    return replace(rendered, terminal_workflow=NAME, displayed_rows=tuple(
        replace(display, collection=False) for display in rendered.displayed_rows))
