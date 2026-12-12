"""Private OpenAI-compatible vLLM adapter for the V3 MOCK runtime.

The agent's canonical messages remain provider independent. Reconstruct wire
IDs from each validated batch and its ordered observations; do not persist
provider reasoning, headers, or raw errors.
"""
import json
import httpx
from .provider import ProviderError, Reply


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


class VLLMProvider:
    def __init__(self, settings, transport=None):
        self.settings = settings
        self.transport = transport
        self._verified = False

    async def infer(self, messages, tools):
        return await self._request(messages, tools)

    async def repair_tools(self, messages, tools):
        return await self.infer(messages, tools)

    async def finalize(self, messages, response_schema):
        return await self._request(messages, [], response_schema=response_schema)

    async def narrate(self, messages):
        return await self._request(messages, [], narration=True)

    async def _request(self, messages, tools, *, response_schema=None, narration=False):
        s = self.settings
        base = s.vllm_url.rstrip('/')
        if not base.endswith('/v1'):
            base += '/v1'
        headers = {'Authorization': 'Bearer ' + s.vllm_api_key.get_secret_value()} if s.vllm_api_key else {}
        body = vllm_chat_body(s, messages, tools, response_schema=response_schema)
        if narration:
            body.update(max_tokens=s.narration_max_tokens, temperature=s.narration_temperature)
        try:
            async with httpx.AsyncClient(timeout=s.inference_timeout_seconds, trust_env=False,
                                         follow_redirects=False, headers=headers, transport=self.transport) as client:
                if not self._verified:
                    response = await client.get(base + '/models')
                    response.raise_for_status()
                    models = response.json()['data']
                    selected = next((m for m in models if m.get('id') == s.model), None)
                    if selected is None:
                        raise ProviderError('PROVIDER_UNAVAILABLE_OR_INVALID')
                    limit = selected.get('max_model_len')
                    if type(limit) is int and s.num_ctx > limit:
                        raise ProviderError('CONTEXT_BUDGET')
                    self._verified = True
                response = await client.post(base + '/chat/completions', json=body)
                response.raise_for_status()
                data = response.json()
            if data.get('model') != s.model:
                raise ProviderError('INVALID_RESPONSE')
            choices = data['choices']
            if not isinstance(choices, list) or len(choices) != 1:
                raise ProviderError('INVALID_RESPONSE')
            choice = choices[0]
            reason = choice.get('finish_reason')
            if reason not in ('stop', 'tool_calls'):
                error = ProviderError('INCOMPLETE_RESPONSE')
                error.provider_metrics = {'provider_finish_reason': reason} if reason in ('length', 'content_filter') else {}
                raise error
            msg = choice['message']
            content = msg.get('content')
            if content is None:
                content = ''
            if msg.get('role') != 'assistant' or not isinstance(content, str):
                raise ProviderError('INVALID_RESPONSE')
            # An incorrectly configured parser must not expose raw reasoning or
            # tool markup as a normal user-facing answer.
            if any(tag in content.lower() for tag in ('<think>', '</think>', '<tool_call>', '</tool_call>')):
                raise ProviderError('INVALID_RESPONSE')
            calls = msg.get('tool_calls') or []
            if not isinstance(calls, list) or (reason == 'tool_calls' and not calls) or (calls and not tools):
                raise ProviderError('INVALID_TOOL_CALL')
            normalized = []
            for call in calls:
                fn = call['function']
                if call.get('type') != 'function' or not isinstance(fn.get('name'), str) or not isinstance(fn.get('arguments'), str):
                    raise ProviderError('INVALID_TOOL_CALL')
                # Canonical validation decodes JSON strings with the existing
                # bounded, strict normalizer, including duplicate-key rejection.
                normalized.append({'function': {'name': fn['name'], 'arguments': fn['arguments']}})
            usage = data.get('usage') or {}
            counts = [usage.get(k, 0) for k in ('prompt_tokens', 'completion_tokens')]
            if any(type(n) is not int or n < 0 for n in counts):
                raise ProviderError('INVALID_METRICS')
            thinking = any(isinstance(msg.get(k), str) and bool(msg[k].strip()) for k in ('reasoning', 'reasoning_content'))
            return Reply(content, tuple(normalized), *counts, finish_reason=reason, reasoning_present=thinking,
                         provider_metrics={'provider_finish_reason': reason})
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, IndexError):
            raise ProviderError('PROVIDER_UNAVAILABLE_OR_INVALID') from None
