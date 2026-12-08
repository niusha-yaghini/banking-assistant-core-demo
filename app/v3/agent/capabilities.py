"""Temporary M03 capability boundary; full registry and observations are M04."""
from dataclasses import dataclass
from typing import Callable, Literal
from ..contracts import Contract, JsonObject
from ..security.context import SecurityContext


class EmptyArguments(Contract):
    pass


@dataclass(frozen=True)
class Capability:
    name: str
    description: str
    arguments: type[Contract]
    execute: Callable[[SecurityContext, Contract], JsonObject]
    effect: Literal['READ_ONLY'] = 'READ_ONLY'
    permissions: frozenset[str] = frozenset({'conversation.read'})

    def native_schema(self):
        return {'type': 'function', 'function': {'name': self.name, 'description': self.description,
                                                 'parameters': self.arguments.model_json_schema()}}

    def authorize(self, context, scope):
        context.require_access(scope, permissions=self.permissions)
        if context.environment != 'MOCK':
            from ..security.context import AccessDenied
            raise AccessDenied('ACCESS_DENIED')


def available_capabilities(context, arguments):
    # No account data, state mutation, external requests or model-controlled identity.
    return {'banking_available': False, 'mode': 'MOCK', 'social_chat': True}


def initial_capabilities():
    capability = Capability('available_capabilities', 'Return current supported non-financial assistant capabilities.',
                            EmptyArguments, available_capabilities)
    return {capability.name: capability}
