"""M08 progressive, run-local capability discovery. No intent classification."""
from typing import Annotated, Literal
from pydantic import Field
from ..contracts import Contract, Identifier
from ..agent.capabilities import Capability
from ..intelligence.provider import ProviderError

DISCOVERY_NAME = 'discover_capabilities'
DISCOVERY_SOURCE = 'capability-discovery-v1'
DISCOVERY_VERSION = 'm08-discovery-v1'


class DiscoveryArguments(Contract):
    names: Annotated[list[Identifier], Field(min_length=1, max_length=16)]


class DiscoveryResult(Contract):
    source: Literal['capability-discovery-v1'] = DISCOVERY_SOURCE
    names: Annotated[list[Identifier], Field(min_length=1, max_length=16)]


class DiscoverySession:
    def __init__(self, catalog, context, run, mode):
        self.catalog = catalog
        self.context = context
        self.run = run
        self.mode = mode
        for cap in catalog.values():
            cap.authorize(context, run.scope)
        self.schemas = {name: cap.native_schema() for name, cap in catalog.items()}
        self.selected = set(catalog) if mode == 'full' else {
            name for name, cap in catalog.items() if cap.eager_schema}
        self.fallback_used = False
        self.discovered = set()
        if DISCOVERY_NAME in catalog:
            raise ValueError('Reserved discovery capability name')

    def _authorize_names(self, names, context=None):
        context = context if context is not None else self.context
        context.require_access(self.run.scope, permissions=frozenset({'conversation.read'}))
        if len(set(names)) != len(names) or any(n not in self.catalog for n in names):
            raise ProviderError('INVALID_TOOL_CALL')
        for name in names:
            self.catalog[name].authorize(context, self.run.scope)

    def capability(self):
        def validate(raw, changes):
            # Validate known names before any sibling is dispatched.
            try:
                args = DiscoveryArguments.model_validate(raw)
            except ValueError:
                return raw
            self._authorize_names(args.names)
            if any(n in self.selected for n in args.names):
                raise ProviderError('INVALID_TOOL_CALL')
            return raw

        def read(context, args):
            context.require_access(self.run.scope, permissions=frozenset({'conversation.read'}))
            self._authorize_names(args.names, context)
            return DiscoveryResult(names=args.names).model_dump(mode='json')

        def schema(value):
            value['properties']['names']['items'] = {'type': 'string', 'enum': sorted(set(self.catalog)-self.selected)}
            return value

        return Capability(DISCOVERY_NAME, 'Load native schemas for named capabilities in the authorized directory. Use only names not yet exposed; schemas appear on the next inference. Discover only tools needed for the goal.',
                          DiscoveryArguments, read, source=DISCOVERY_SOURCE, result_schema=DiscoveryResult,
                          argument_normalizer=validate, model_schema_adapter=schema, trace_arguments=False)

    def directory(self, *, compact=False):
        if self.mode != 'hybrid':
            return ''
        # Registry-owned metadata only. Never interpolate user or tool text.
        if compact:
            names=sorted(set(self.catalog)-self.selected)
            return ('\nFor uncovered goals discover only required capabilities: '+', '.join(names)+'.') if names else ''
        entries = '\n'.join(f'{n} (v{c.version}): {c.description[:120]}' for n,c in self.catalog.items() if n not in self.selected)
        return ('\nAuthorized capability directory (names without native schema):\n' + entries +
                '\nUse discover_capabilities to load required missing schemas; then call them. '
                'A directory entry alone is not a native tool schema. Do not discover already exposed tools.') if entries else ''

    def tools(self, *, omit=()):
        self.context.require_access(self.run.scope, permissions=frozenset({'conversation.read'}))
        tools = []
        for name in self.catalog:
            if name in self.selected and name not in omit:
                self.catalog[name].authorize(self.context, self.run.scope)
                tools.append(self.schemas[name])
        if self.mode == 'hybrid' and set(self.catalog) - self.selected:
            tools.append(self.capability().native_schema())
        return tools

    def accept(self, results):
        for observation, _ in results:
            if observation.source != DISCOVERY_SOURCE or observation.tool_name != DISCOVERY_NAME:
                continue
            if observation.scope != self.run.scope or observation.run_id != self.run.run_id:
                raise ProviderError('INVALID_REFERENCE')
            names = DiscoveryResult.model_validate(observation.data).names
            self._authorize_names(names)
            self.selected.update(names)
            self.discovered.update(names)

    def expand_once(self, names):
        # Recovery for models that try a known but unadvertised capability.
        # Never execute the rejected batch; no unknown/unauthorized expansion.
        if self.mode != 'hybrid' or self.fallback_used or not names:
            return False
        self._authorize_names(names)
        self.fallback_used = True
        self.selected.update(names)
        self.discovered.update(names)
        return True
