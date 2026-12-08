"""Bounded model-driven loop, with a temporary non-banking capability."""
import asyncio
import json
from time import monotonic
from pydantic import ValidationError
from ..intelligence.provider import ProviderError
from ..context.initial import context_messages, context_bytes, PROMPT_VERSION
from ..security.synthetic_text import safe_text
from .capabilities import initial_capabilities


async def execute(provider, settings, run, history, record, context, capabilities=None):
    context.require_access(run.scope, permissions=frozenset({'conversation.read'}))
    if context.environment != 'MOCK':
        raise ProviderError('CONTEXT_SCOPE_MISMATCH')
    catalog = initial_capabilities() if capabilities is None else capabilities
    tools = [cap.native_schema() for cap in catalog.values()]
    messages = context_messages(history, run, settings, tools)
    seen = set()
    count = 0
    for iteration in range(1, min(settings.max_iterations, run.budget.max_iterations) + 1):
        size = context_bytes(messages, tools)
        if size > settings.num_ctx - settings.max_output_tokens:
            raise ProviderError('CONTEXT_BUDGET')
        await record('INFERENCE_STARTED', {'iteration': iteration, 'context_bytes': size,
                     'context_messages': len(messages), 'prompt_version': PROMPT_VERSION})
        started = monotonic()
        try:
            reply = await asyncio.wait_for(provider.infer(messages, tools), settings.inference_timeout_seconds)
        except (ProviderError, TimeoutError):
            await record('INFERENCE_FAILED', {'iteration': iteration, 'duration_ms': int((monotonic()-started)*1000)})
            raise
        await record('INFERENCE_COMPLETED', {'iteration': iteration, 'duration_ms': int((monotonic()-started)*1000),
                     'input_tokens': reply.input_tokens, 'output_tokens': reply.output_tokens, 'tool_calls': len(reply.calls)})
        if not reply.calls:
            if not safe_text(reply.content):
                raise ProviderError('UNSAFE_OR_EMPTY_RESPONSE')
            return reply.content
        if count + len(reply.calls) > min(settings.max_tool_calls, run.budget.max_tool_calls):
            raise ProviderError('TOOL_BUDGET')
        # Validate and authorize the complete batch before dispatch. No model-supplied scope.
        validated = []
        fingerprints = set()
        for call in reply.calls:
            function = call.get('function') if isinstance(call, dict) else None
            if not isinstance(function, dict) or not isinstance(function.get('name'), str) or not isinstance(function.get('arguments'), dict):
                raise ProviderError('INVALID_TOOL_CALL')
            capability = catalog.get(function['name'])
            if capability is None:
                raise ProviderError('INVALID_TOOL_CALL')
            capability.authorize(context, run.scope)
            try:
                args = capability.arguments.model_validate(function['arguments'])
            except ValidationError:
                raise ProviderError('INVALID_TOOL_CALL') from None
            normalized = args.model_dump(mode='json')
            fingerprint = (capability.name, json.dumps(normalized, sort_keys=True))
            if fingerprint in seen or fingerprint in fingerprints:
                raise ProviderError('REPEATED_TOOL_CALL')
            fingerprints.add(fingerprint)
            validated.append((capability, args, normalized))
        seen.update(fingerprints)
        count += len(validated)
        messages.append({'role': 'assistant', 'content': '', 'tool_calls': [
            {'function': {'name': cap.name, 'arguments': normalized}} for cap, _, normalized in validated]})
        for capability, args, _ in validated:
            capability.authorize(context, run.scope)
            result = capability.execute(context, args)
            await record('TOOL_COMPLETED', {'name': capability.name, 'status': 'SUCCESS'})
            messages.append({'role': 'tool', 'tool_name': capability.name, 'content': json.dumps(result)})
    raise ProviderError('ITERATION_BUDGET')
