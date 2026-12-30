"""Private OpenAI-compatible vLLM adapter for the V3 MOCK runtime.

The agent's canonical messages remain provider independent. Reconstruct wire
IDs from each validated batch and its ordered observations; do not persist
provider reasoning, headers, or raw errors.
"""
import json
import httpx
from app.v3.application.inference_requests import wire_messages, vllm_chat_body
from app.v3.application.ports.llm import ProviderError, Reply
from .provider import token_counts


class VLLMProvider:
    def __init__(self, settings, transport=None):
        self.settings = settings
        self.transport = transport
        self._verified = False

    async def infer(self, messages, tools):
        return await self._request(messages, tools)

    async def repair_tools(self, messages, tools):
        return await self.infer(messages, tools)

    async def review_read(self, messages, response_schema):
        """Extract read constraints without exposing tools or customer data."""
        return await self._request(messages, [], response_schema=response_schema)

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
            counts = token_counts(usage, 'prompt_tokens', 'completion_tokens')
            thinking = any(isinstance(msg.get(k), str) and bool(msg[k].strip()) for k in ('reasoning', 'reasoning_content'))
            return Reply(content, tuple(normalized), *counts, finish_reason=reason, reasoning_present=thinking,
                         provider_metrics={'provider_finish_reason': reason})
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, IndexError):
            raise ProviderError('PROVIDER_UNAVAILABLE_OR_INVALID') from None
