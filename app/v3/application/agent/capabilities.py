"""Backend-approved capability definitions and authorization contract."""
from dataclasses import dataclass
from typing import Callable, Literal, Awaitable
from ..contracts import Contract, JsonObject
from app.v3.domain.security.context import SecurityContext


class EmptyArguments(Contract):
    pass


class CapabilityMetadata(Contract):
    banking_available: bool
    mode: Literal['MOCK']
    social_chat: bool = True
    read_only: bool = True
    financial_execution: Literal[False] = False


@dataclass(frozen=True)
class Capability:
    name: str
    description: str
    arguments: type[Contract]
    execute: Callable[[SecurityContext, Contract], JsonObject | Awaitable[JsonObject]]
    effect: Literal['READ_ONLY'] = 'READ_ONLY'
    permissions: frozenset[str] = frozenset({'conversation.read'})
    version: int = 1
    source: str = 'capability-metadata'
    result_schema: type[Contract] | None = None
    reuse_seconds: int = 0
    trace_arguments: bool = False
    model_schema_adapter: Callable[[dict], dict] | None = None
    argument_normalizer: Callable[[dict, list], dict] | None = None

    resolved_arguments: type[Contract] | None = None
    reference_adapter: Callable | None = None
    node_type: Literal['DATA_QUERY','COMPUTATION','WORKFLOW'] = 'DATA_QUERY'
    fingerprint_adapter: Callable[[dict], dict] | None = None
    eager_schema: bool = False  # registry-owned initial hybrid profile metadata

    # Explicit opt-in for read-only semantic failures; never financial preparation.
    recoverable_statuses: frozenset[str] = frozenset()

    def native_schema(self):
        def compact(value):
            # Keep validation, defaults, descriptions and property names; drop
            # generated schema titles that consume native context without meaning.
            if isinstance(value, dict):
                return {k: ({name: compact(schema) for name,schema in v.items()}
                            if k in ('properties','$defs','patternProperties') and isinstance(v,dict) else compact(v))
                        for k,v in value.items() if k != 'title'}
            if isinstance(value, list): return [compact(v) for v in value]
            return value
        schema = self.arguments.model_json_schema()
        if self.model_schema_adapter is not None:
            schema = self.model_schema_adapter(schema)
        return {'type': 'function', 'function': {'name': self.name, 'description': self.description,
                                                 'parameters': compact(schema)}}

    def authorize(self, context, scope):
        context.require_access(scope, permissions=self.permissions)
        if context.environment != 'MOCK':
            from app.v3.domain.security.context import AccessDenied
            raise AccessDenied('ACCESS_DENIED')


def available_capabilities(context, arguments):
    # No account data, state mutation, external requests or model-controlled identity.
    return {'banking_available': False, 'mode': 'MOCK', 'social_chat': True}


def initial_capabilities():
    capability = Capability('available_capabilities', 'Return current supported non-financial assistant capabilities.',
                            EmptyArguments, available_capabilities, result_schema=CapabilityMetadata, eager_schema=True)
    return {capability.name: capability}
