"""Constrained second opinion on a rejected workflow selection, before any reads."""
from dataclasses import replace
import json

from ..context.initial import context_bytes
from app.v3.application.ports.llm import ProviderError
from ..interactions.service import _strict_json


def review_request(messages, tools, budget):
    """Use only advertised schemas. Keep the native retry if the format won't fit."""
    names = [tool['function']['name'] for tool in tools]
    schema = {
        'type': 'object', 'additionalProperties': False,
        'properties': {
            'tool': {'type': 'string', 'enum': [*names, 'NO_TOOL']},
            'arguments': {'type': 'object', 'additionalProperties': True},
        },
        'required': ['tool', 'arguments'],
    }
    instruction = (
        '\nReview routing only. Express the call as a JSON tool choice and arguments object. '
        'Use NO_TOOL with {} only for general conversation or when no safe route exists. '
        'For incomplete requests select the workflow with all known slots. Copy every named '
        'participant in its original role. Keep all conditions, units and dependencies. '
        'Authorized functions: '
    )
    catalog = json.dumps(tools, ensure_ascii=False, separators=(',', ':'))
    system = messages[0]['content'] + instruction + catalog
    request = [dict(messages[0], content=system), *messages[1:]]
    size = context_bytes(request, []) + len(json.dumps({'format': schema}, separators=(',', ':')).encode())
    return (request, schema, size) if size <= budget else None


def review_proposal(reply, exposed, prior_text):
    """Normalize a single untrusted proposal for the ordinary call validation pipeline."""
    if reply.calls or len(reply.content) > 32000:
        raise ProviderError('INVALID_TOOL_CALL')
    try:
        choice = _strict_json(reply.content)
    except (ValueError, RecursionError):
        raise ProviderError('INVALID_TOOL_CALL') from None
    if not isinstance(choice, dict) or set(choice) != {'tool', 'arguments'}:
        raise ProviderError('INVALID_TOOL_CALL')
    name, args = choice['tool'], choice['arguments']
    if not isinstance(name, str) or not isinstance(args, dict):
        raise ProviderError('INVALID_TOOL_CALL')
    if name == 'NO_TOOL' and not args:
        # Never replay a rejected factual claim. Only previously validated prose
        # may be reconsidered by the normal response validator.
        return replace(reply, content=prior_text or 'لطفاً درخواست و شرایط آن را دقیق‌تر توضیح دهید.')
    if name not in exposed:
        raise ProviderError('INVALID_TOOL_CALL')
    return replace(reply, content='', calls=({'function': {'name': name, 'arguments': args}},))
