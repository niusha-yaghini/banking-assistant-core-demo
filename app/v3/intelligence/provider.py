"""Independent native chat provider; no reasoning or raw payload logging."""
from dataclasses import dataclass
from typing import Protocol
import httpx


class ProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class Reply:
    content: str
    calls: tuple[dict, ...] = ()
    input_tokens: int = 0
    output_tokens: int = 0


class Provider(Protocol):
    async def infer(self, messages: list[dict], tools: list[dict]) -> Reply: ...


class OllamaProvider:
    def __init__(self, settings, transport=None):
        self.settings = settings
        self.transport = transport
        self._verified = False

    async def infer(self, messages, tools):
        s = self.settings
        body = {'model': s.model, 'messages': messages, 'tools': tools, 'stream': False,
                'keep_alive': '30m', 'options': {'num_ctx': s.num_ctx, 'num_predict': s.max_output_tokens,
                'temperature': 0.7, 'top_p': 0.8, 'top_k': 20, 'seed': 42}}
        try:
            async with httpx.AsyncClient(timeout=s.inference_timeout_seconds, trust_env=False,
                                         transport=self.transport) as client:
                if not self._verified:
                    metadata = await client.post(s.ollama_url.rstrip('/') + '/api/show', json={'model': s.model})
                    metadata.raise_for_status()
                    info = metadata.json()
                    if info.get('remote_host') or info.get('remote_model'):
                        raise ProviderError('REMOTE_MODEL_DENIED')
                    capabilities = info.get('capabilities')
                    if not isinstance(capabilities, list) or 'tools' not in capabilities:
                        raise ProviderError('NATIVE_TOOLS_UNAVAILABLE')
                    self._verified = True
                response = await client.post(s.ollama_url.rstrip('/') + '/api/chat', json=body)
                response.raise_for_status()
                data = response.json()
            if data.get('remote_host') or data.get('remote_model'):
                raise ProviderError('REMOTE_MODEL_DENIED')
            if data.get('done') is not True or data.get('done_reason') not in (None, 'stop'):
                raise ProviderError('INCOMPLETE_RESPONSE')
            message = data['message']
            if message.get('role') != 'assistant' or not isinstance(message.get('content', ''), str):
                raise ProviderError('INVALID_RESPONSE')
            calls = message.get('tool_calls', [])
            if not isinstance(calls, list) or any(not isinstance(c, dict) for c in calls):
                raise ProviderError('INVALID_TOOL_CALL')
            counts = [data.get(k, 0) for k in ('prompt_eval_count', 'eval_count')]
            if any(type(n) is not int or n < 0 for n in counts):
                raise ProviderError('INVALID_METRICS')
            return Reply(message.get('content', ''), tuple(calls), *counts)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            raise ProviderError('PROVIDER_UNAVAILABLE_OR_INVALID') from None


class MockProvider:
    """Explicit synthetic provider, not a fallback for real inference."""
    async def infer(self, messages, tools):
        if messages[-1]['role'] == 'tool':
            return Reply('این پاسخ آزمایشی است؛ هنوز داده یا عملیات بانکی در دسترس نیست.')
        return Reply('', ({'function': {'name': 'available_capabilities', 'arguments': {}}},))
