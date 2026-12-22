"""Bounded, lossless transport normalization before strict tool validation.

Decode only explicitly structured locations. Never interpret natural language,
remove a supplied condition, or infer missing business arguments.
"""
import json
from math import isfinite
from app.v3.application.ports.llm import ProviderError

MAX_ARGUMENT_BYTES = 32_768
MAX_NODES = 4096
MAX_DEPTH = 32


def shape(value):
    return {dict: 'object', list: 'array', str: 'string', int: 'integer',
            float: 'number', bool: 'boolean', type(None): 'null'}.get(type(value), 'other')


class ArgumentNormalizationError(ProviderError):
    """Paths and codes are backend-owned; never include rejected values."""
    def __init__(self, path, value, reason, expected=None, *, decoded_type=None):
        super().__init__('INVALID_TOOL_CALL')
        issue = {'path': list(path), 'type': reason, 'received_type': shape(value)}
        if expected is not None:
            issue['expected_type'] = expected
        if decoded_type is not None:
            issue['decoded_type'] = decoded_type
        self.details = {'stage': 'ARGUMENT_NORMALIZATION', 'issues': [issue]}


def check_budget(value, path=()):
    # Iterative checks before Pydantic recursion. Also bound already-parsed objects.
    remaining = MAX_ARGUMENT_BYTES
    nodes = 0
    stack = [(value, 0)]
    while stack:
        item, depth = stack.pop()
        nodes += 1
        if nodes > MAX_NODES or depth > MAX_DEPTH:
            raise ArgumentNormalizationError(path, value, 'argument_complexity_exceeded')
        kind = type(item)
        if kind is str:
            try:
                remaining -= len(item.encode('utf-8'))
            except UnicodeError:
                raise ArgumentNormalizationError(path, value, 'invalid_unicode') from None
        elif kind is dict:
            if len(item) > MAX_NODES or any(type(k) is not str for k in item):
                raise ArgumentNormalizationError(path, value, 'invalid_object_keys')
            stack.extend((v, depth + 1) for v in item.values())
            stack.extend((k, depth + 1) for k in item)
        elif kind is list:
            if len(item) > MAX_NODES:
                raise ArgumentNormalizationError(path, value, 'argument_complexity_exceeded')
            stack.extend((v, depth + 1) for v in item)
        elif kind is int:
            if item.bit_length() > 64:
                raise ArgumentNormalizationError(path, value, 'integer_out_of_transport_range')
        elif kind is float:
            if not isfinite(item):
                raise ArgumentNormalizationError(path, value, 'non_finite_number')
        elif kind not in (bool, type(None)):
            raise ArgumentNormalizationError(path, value, 'unsupported_argument_type')
        remaining -= 1
        if remaining < 0:
            raise ArgumentNormalizationError(path, value, 'argument_size_exceeded')


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate key')
        result[key] = value
    return result


def _no_constant(_value):
    raise ValueError('non-finite constant')


def decode_container(value, path, expected, changes):
    """Decode exactly one JSON layer at a location whose type is unambiguous."""
    original = value
    if type(value) is str:
        check_budget(value, path)
        try:
            value = json.loads(value, object_pairs_hook=_unique_pairs,
                               parse_constant=_no_constant)
        except (ValueError, RecursionError, OverflowError):
            raise ArgumentNormalizationError(path, original, 'invalid_encoded_json', expected) from None
        check_budget(value, path)
        changes.append({'path': list(path), 'operation': 'decode_json', 'received_type': 'string',
                        'normalized_type': shape(value)})
    if shape(value) not in expected.split('|'):
        # Do not silently coerce scalars, absent values, or ambiguous collections.
        raise ArgumentNormalizationError(path, original, 'container_type', expected,
                                         decoded_type=shape(value) if type(original) is str else None)
    return value


def normalize_envelope(raw):
    changes = []
    check_budget(raw)
    return decode_container(raw, (), 'object', changes), changes


def normalize_steps(raw, changes):
    """Ollama may encode an array in a string. Never infer missing step data."""
    if isinstance(raw.get('steps'), str):
        return {**raw, 'steps': decode_container(raw['steps'], ('steps',), 'array', changes)}
    return raw
