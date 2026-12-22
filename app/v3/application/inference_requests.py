"""Pure request projections shared by transport and sanitized capture."""
import json
from .ports.llm import ProviderError


def chat_body(s, messages, tools, *, response_schema=None):
    """Shared exact request shape for provider and sanitized capture."""
    body = {'model': s.model, 'messages': messages, 'tools': tools, 'stream': s.llm_streaming,
            'think': s.llm_thinking,
            'keep_alive': '30m', 'options': {'num_ctx': s.num_ctx, 'num_predict': s.max_output_tokens,
            'temperature': 0.1 if tools else 0.7, 'top_p': 0.8, 'top_k': 20, 'seed': 42}}
    if response_schema is not None:
        if tools:
            raise ProviderError('INVALID_RESPONSE_FORMAT')
        body['format'] = response_schema
        body['options']['temperature'] = 0.0  # structured finalization only
    return body


def wire_messages(messages):
    result = []
    pending = []
    for i, message in enumerate(messages):
        role = message['role']
        if role == 'tool':
            if not pending or pending[0][0] != message.get('tool_name'):
                raise ProviderError('INVALID_RESPONSE_FORMAT')
            _, call_id = pending.pop(0)
            result.append({'role': 'tool', 'tool_call_id': call_id, 'content': message['content']})
            continue
        if pending or role not in ('system', 'user', 'assistant'):
            raise ProviderError('INVALID_RESPONSE_FORMAT')
        row = {'role': role, 'content': message.get('content', '')}
        if role == 'assistant' and message.get('tool_calls'):
            calls = []
            for j, call in enumerate(message['tool_calls']):
                fn = call['function']
                call_id = f'call_{i}_{j}'
                pending.append((fn['name'], call_id))
                calls.append({'id': call_id, 'type': 'function', 'function': {
                    'name': fn['name'], 'arguments': json.dumps(fn['arguments'], ensure_ascii=False, separators=(',', ':'), allow_nan=False)}})
            row['tool_calls'] = calls
        result.append(row)
    if pending:
        raise ProviderError('INVALID_RESPONSE_FORMAT')
    return result


def vllm_chat_body(s, messages, tools, *, response_schema=None):
    body = {'model': s.model, 'messages': wire_messages(messages), 'stream': False,
            'max_tokens': s.max_output_tokens, 'temperature': 0.7, 'top_p': 0.8, 'seed': 42}
    if tools:
        body.update(tools=tools, tool_choice='auto')
    if response_schema is not None:
        if tools:
            raise ProviderError('INVALID_RESPONSE_FORMAT')
        body['response_format'] = {'type': 'json_schema', 'json_schema': {
            'name': 'niusha_response', 'schema': response_schema, 'strict': True}}
        body['temperature'] = 0.0
    return body
