"""M08 progressive, run-local capability discovery. No intent classification."""
from typing import Annotated, Literal
from pydantic import Field
from ..contracts import Contract, Identifier
from ..agent.capabilities import Capability
from ..preferences import AgentPreferences
from .retrieval import compact_tool, field_labels, shortlist
from app.v3.application.ports.llm import ProviderError

DISCOVERY_NAME = 'discover_capabilities'
DISCOVERY_SOURCE = 'capability-discovery-v1'
DISCOVERY_VERSION = 'm08-discovery-v1'


class DiscoveryArguments(Contract):
    names: Annotated[list[Identifier], Field(min_length=1, max_length=16)]


class DiscoveryResult(Contract):
    source: Literal['capability-discovery-v1'] = DISCOVERY_SOURCE
    names: Annotated[list[Identifier], Field(min_length=1, max_length=16)]


class DiscoverySession:
    def __init__(self, catalog, context, run, mode, *, preferences=AgentPreferences(), titles=None):
        self.catalog = catalog
        self.context = context
        self.run = run
        selection = preferences.retrieval_mode
        self.mode = mode if selection == "default" else "full" if selection == "full_catalog" else "hybrid"
        self.strategy = mode if selection == "default" else selection
        self.pinned = set()
        self.candidates = []
        self.titles = titles or {}
        for cap in catalog.values():
            cap.authorize(context, run.scope)
        self.schemas = {name: cap.native_schema() for name, cap in catalog.items()}
        self.selected = set(catalog) if self.mode == 'full' else {
            name for name, cap in catalog.items() if cap.eager_schema}
        if selection == "full_catalog":
            self.schemas = {name: compact_tool(schema) for name, schema in self.schemas.items()}
        if selection in ("on_demand_retrieval", "pre_retrieval"):
            self.pinned = set(preferences.pinned).intersection(catalog)
            self.pinned.update(n for n in catalog if n.startswith("continue_"))
            if selection == "pre_retrieval":
                optional = {k: v for k, v in catalog.items() if k not in self.pinned}
                self.candidates = shortlist(optional, titles or {}, run.original_request, preferences.top_k)
            self.selected = self.pinned.union(self.candidates)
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
            # Normalize a single registry name or a serialized JSON array.
            # No tokenization, fuzzy matching or expansion of unknown names.
            value = raw.get('names')
            if isinstance(value, str):
                if value in self.catalog:
                    changes.append({'path':['names'], 'operation':'singleton_array',
                                    'received_type':'string', 'normalized_type':'array'})
                    raw = {**raw, 'names': [value]}
                elif value.lstrip().startswith('['):
                    from ..agent.argument_normalization import decode_container
                    raw = {**raw, 'names': decode_container(value, ('names',), 'array', changes)}
            # Validate known names before any sibling is dispatched.
            try:
                args = DiscoveryArguments.model_validate(raw)
            except ValueError:
                return raw
            self._authorize_names(args.names)
            # Authorize the complete request first. A model can repeat a pinned
            # or retrieved name along with a new one. Load only the missing set.
            missing = [name for name in args.names if name not in self.selected]
            if missing:
                return {**raw, 'names': missing}
            # A pre-retrieved suggestion may be explicitly selected for
            # retention. Never repeatedly discover it or promote hidden tools.
            if not set(args.names) <= set(self.candidates) - self.discovered:
                raise ProviderError('INVALID_TOOL_CALL')
            return raw

        def read(context, args):
            context.require_access(self.run.scope, permissions=frozenset({'conversation.read'}))
            self._authorize_names(args.names, context)
            return DiscoveryResult(names=args.names).model_dump(mode='json')

        def schema(value):
            value['properties']['names']['items'] = {'type': 'string', 'enum': sorted(set(self.catalog)-self.selected)}
            return value

        description = 'Load only needed authorized tool schemas by name for the next inference.'
        if self.strategy in ('on_demand_retrieval', 'pre_retrieval'):
            # Registry-owned labels only. A name in this index never grants access.
            labels = [f'{name}={self.titles[name]}' for name in self.catalog
                      if name not in self.selected and name in self.titles]
            if labels:
                description += ' ' + ' | '.join(labels)
            if 'aggregate_and_present' in self.catalog and 'aggregate_and_present' not in self.selected:
                description += ' | aggregate_and_present supports ' + field_labels('aggregate_and_present')
        return Capability(DISCOVERY_NAME, description,
                          DiscoveryArguments, read, source=DISCOVERY_SOURCE, result_schema=DiscoveryResult,
                          argument_normalizer=validate, model_schema_adapter=schema, trace_arguments=False)

    def directory(self, *, compact=False):
        if self.mode != 'hybrid':
            return ''
        # Registry-owned metadata only. Never interpolate user or tool text.
        if compact:
            if not set(self.catalog) - self.selected:
                return ''
            guide = '\nFor uncovered goals, discover only required names from the discovery tool enum.'
            if self.strategy == 'on_demand_retrieval':
                guide += ('\nبرای کشف ابزار، اول نوع خروجی را تشخیص بده و سپس دادهٔ موردنیاز آن را مشخص کن. '
                          'ابزار عمومی محاسبه را برای نتیجهٔ عددی، ابزار جستجو را برای سطرها و ارتباط میان آن‌ها')
                if any(name.startswith('prepare_') for name in self.catalog):
                    guide += ' و گردش کار مالی را برای انجام عملیات'
                guide += ' انتخاب کن. اگر ابزار فعلی تمام خواسته را پوشش نمی‌دهد، ابزار دیگری را کشف کن.'
            return guide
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
        if self.mode == 'hybrid' and DISCOVERY_NAME not in omit and set(self.catalog) - self.selected:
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
