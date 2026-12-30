"""Constrained second opinion on a rejected workflow selection, before any reads."""
from dataclasses import replace
import json

from ..context.initial import context_bytes
from app.v3.application.ports.llm import ProviderError
from ..interactions.service import _strict_json


def routing_guidance(approved, prefs, workflow_first, financial_allowed, num_ctx):
    """Describe supported roles without embedding unavailable function names."""
    guidance = ''
    if workflow_first and num_ctx >= 32768:
        guidance += '\nMatch every requested operation, filter, order, and dependency before calling a tool.'
        if 'account_overview' in approved:
            guidance += ' account_overview has no sorting or filters. Use a query for these.'
        if financial_allowed:
            guidance += (' For a payment or transfer request, the preparation workflow itself checks balances, '
                         'resolves accounts and loans, and asks for missing values. Start it directly, without preliminary reads. '
                         'Use one preparation for the entire action, including ordered steps. Copy aliases with their prefixes. '
                         'Never turn a requested action into a report.')
    if prefs.disabled:
        guidance += '\nUse only enabled tools. Never substitute an unavailable action or propose it as text.'
    if prefs.retrieval_mode in ('on_demand_retrieval', 'pre_retrieval'):
        guidance += ('\nSelect by the requested output, then discover the smallest set of missing schemas. '
                     'Prefer a terminal workflow over separate raw tables.')
        for name, role in (('query_and_present', 'filter, sort, join and show linked fields in one table'),
                           ('aggregate_and_present', 'calculate a total or group across all matches'),
                           ('count_and_present', 'return only the number of matching rows')):
            if name in approved:
                guidance += f' {name}: {role}.'
    return guidance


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
    def fit(catalog):
        system = messages[0]['content'] + instruction + json.dumps(catalog, ensure_ascii=False, separators=(',', ':'))
        request = [dict(messages[0], content=system), *messages[1:]]
        size = context_bytes(request, []) + len(json.dumps({'format': schema}, separators=(',', ':')).encode())
        return (request, schema, size) if size <= budget else None

    complete = fit(tools)
    if complete or not all('parameters' in t['function'] for t in tools):
        return complete
    # Nested JSON escaping can put an otherwise valid full catalog over the
    # byte budget. Retain every authorized choice, its purpose, argument names
    # and required fields. Execution still validates the original contracts.
    index = {}
    for tool in tools:
        fn = tool['function']
        parameters = fn['parameters']
        index[fn['name']] = {
            'purpose': fn.get('description', ''),
            'arguments': {key: prop.get('enum', prop.get('type', 'value'))
                          for key, prop in parameters.get('properties', {}).items()},
            'required': parameters.get('required', []),
        }
    return fit(index)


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
