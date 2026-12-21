"""Independent native chat provider; no reasoning or raw payload logging."""
from dataclasses import dataclass, field
from typing import Protocol
import httpx
import json
import time
import asyncio


class ProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class Reply:
    content: str
    calls: tuple[dict, ...] = ()
    input_tokens: int | None = None
    output_tokens: int | None = None
    # Technical metadata only; never retain the thinking text itself.
    finish_reason: str | None = field(default=None, compare=False)
    reasoning_present: bool = field(default=False, compare=False)
    provider_metrics: dict = field(default_factory=dict, compare=False)


def token_counts(data, input_key, output_key):
    """Absent usage is unknown. Preserve validation for provider-supplied counts."""
    if not isinstance(data, dict):
        raise ProviderError('INVALID_METRICS')
    for key in (input_key, output_key):
        if key in data and (type(data[key]) is not int or data[key] < 0):
            raise ProviderError('INVALID_METRICS')
    return data.get(input_key), data.get(output_key)


def ollama_metrics(data):
    """Only allowlisted, bounded numeric timing metadata; never raw output."""
    metrics={}
    for source,target in (('total_duration','provider_total_ms'),('load_duration','provider_load_ms'),
                          ('prompt_eval_duration','provider_prefill_ms'),('eval_duration','provider_decode_ms')):
        value=data.get(source)
        if type(value) is int and 0<=value<=2**63-1:
            metrics[target]=value//1_000_000
    reason=data.get('done_reason')
    if reason in ('stop','length'):
        metrics['provider_finish_reason']=reason
    return metrics


class Provider(Protocol):
    async def infer(self, messages: list[dict], tools: list[dict]) -> Reply: ...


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


class OllamaProvider:
    def __init__(self, settings, transport=None):
        self.settings = settings
        self.transport = transport
        self._verified = False

    async def infer(self, messages, tools):
        return await self._request(messages, tools)

    async def repair_tools(self, messages, tools):
        """Native tool retry; validated and budgeted by the agent, not the provider."""
        return await self.infer(messages, tools)

    async def review_workflow(self, messages, response_schema):
        """Offer structured routing only on the bounded pre-dispatch review."""
        return await self._request(messages, [], response_schema=response_schema)

    async def finalize(self, messages, response_schema):
        """Separate structured generation; native tools are never offered here."""
        return await self._request(messages, [], response_schema=response_schema)

    async def narrate(self, messages):
        return await self._request(messages, [], narration=True)

    async def _read_stream(self, response, started):
        """Collect native Ollama NDJSON; never expose partial tool calls or thinking."""
        content, calls = [], []
        reasoning_present = False
        ttft = None
        last = {}
        async for line in response.aiter_lines():
            if not line.strip():
                continue
            chunk = json.loads(line)
            if not isinstance(chunk, dict) or chunk.get('error'):
                raise ProviderError('PROVIDER_UNAVAILABLE_OR_INVALID')
            if chunk.get('remote_host') or chunk.get('remote_model'):
                raise ProviderError('REMOTE_MODEL_DENIED')
            last = chunk
            message = chunk.get('message')
            if message is not None:
                if (not isinstance(message, dict) or message.get('role') != 'assistant'
                        or not isinstance(message.get('content', ''), str)):
                    raise ProviderError('INVALID_RESPONSE')
                text = message.get('content', '')
                batch = message.get('tool_calls', [])
                if not isinstance(batch, list) or any(not isinstance(c, dict) for c in batch):
                    raise ProviderError('INVALID_TOOL_CALL')
                thinking = message.get('thinking')
                if ttft is None and (text or batch or (isinstance(thinking, str) and thinking)):
                    ttft = int((time.monotonic() - started) * 1000)
                reasoning_present |= isinstance(thinking, str) and bool(thinking.strip())
                content.append(text)
                # Native Ollama sends complete tool-call objects, not OpenAI SSE deltas.
                calls.extend(batch)
            if chunk.get('done') is True:
                break
        metrics = ollama_metrics(last)
        if ttft is not None:
            metrics['provider_ttft_ms'] = ttft
        if last.get('done') is not True or last.get('done_reason') not in (None, 'stop'):
            error = ProviderError('INCOMPLETE_RESPONSE')
            error.provider_metrics = metrics
            raise error
        if not content:
            raise ProviderError('INVALID_RESPONSE')
        data = {k: last[k] for k in ('done', 'done_reason', 'prompt_eval_count', 'eval_count',
                'total_duration', 'load_duration', 'prompt_eval_duration', 'eval_duration') if k in last}
        data['message'] = {'role': 'assistant', 'content': ''.join(content), 'tool_calls': calls}
        return data, reasoning_present, metrics

    async def _request(self, messages, tools, *, response_schema=None, narration=False):
        s = self.settings
        body = chat_body(s, messages, tools, response_schema=response_schema)
        if narration:
            body['options'].update(num_predict=s.narration_max_tokens, temperature=s.narration_temperature)
            body['think'] = False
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
                url = s.ollama_url.rstrip('/') + '/api/chat'
                streamed_reasoning = False
                stream_metrics = {}
                if body['stream']:
                    started = time.monotonic()
                    async with asyncio.timeout(s.inference_timeout_seconds):
                        async with client.stream('POST', url, json=body) as response:
                            response.raise_for_status()
                            data, streamed_reasoning, stream_metrics = await self._read_stream(response, started)
                else:
                    response = await client.post(url, json=body)
                    response.raise_for_status()
                    data = response.json()
            if data.get('remote_host') or data.get('remote_model'):
                raise ProviderError('REMOTE_MODEL_DENIED')
            if data.get('done') is not True or data.get('done_reason') not in (None, 'stop'):
                error=ProviderError('INCOMPLETE_RESPONSE')
                error.provider_metrics=ollama_metrics(data)
                raise error
            message = data['message']
            if message.get('role') != 'assistant' or not isinstance(message.get('content', ''), str):
                raise ProviderError('INVALID_RESPONSE')
            calls = message.get('tool_calls', [])
            if not isinstance(calls, list) or any(not isinstance(c, dict) for c in calls):
                raise ProviderError('INVALID_TOOL_CALL')
            counts = token_counts(data, 'prompt_eval_count', 'eval_count')
            return Reply(message.get('content', ''), tuple(calls), *counts,
                         finish_reason=data.get('done_reason'),
                         reasoning_present=streamed_reasoning or (isinstance(message.get('thinking'),str) and bool(message['thinking'].strip())),
                         provider_metrics={**ollama_metrics(data), **stream_metrics})
        except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError, AttributeError):
            raise ProviderError('PROVIDER_UNAVAILABLE_OR_INVALID') from None


class MockProvider:
    """Explicit synthetic provider, not a fallback for real inference."""
    async def infer(self, messages, tools):
        # Deterministic acceptance fixture, not natural-language intent routing.
        # In banking mode exercise parallel reads and an explicit dependency.
        names={tool['function']['name'] for tool in tools}
        def call(name,arguments=None):
            return {'function':{'name':name,'arguments':arguments or {}}}
        # Fixed acceptance scenario, not natural-language intent routing.
        if 'query_and_present' in names and messages[-1]['role']=='user':
            return Reply('',(call('query_and_present',{'entity':'accounts','fields':['alias','balance_toman'],'completion':'final'}),))
        required={'list_accounts','list_loans','list_installments'}
        if 'discover_capabilities' in names and 'list_accounts' in names and not required.issubset(names):
            return Reply('',(call('discover_capabilities',{'names':sorted(required-names)}),))
        if required.issubset(names):
            if messages[-1]['role']!='tool' or messages[-1].get('tool_name')=='discover_capabilities':
                return Reply('',(call('list_accounts'),call('list_loans')))
            if messages[-1].get('tool_name')=='list_loans':
                data=json.loads(messages[-1]['content'])
                return Reply('',(call('list_installments',{'loan_id':{'observation_id':data['observation_id'],'path':['items',0,'loan_id']}}),))
            # Exercise the actual final-response renderer using the observed ID,
            # not a literal balance or a question-specific production route.
            accounts=next((json.loads(m['content']) for m in messages
                           if m['role']=='tool' and m.get('tool_name')=='list_accounts'),None)
            if accounts:
                return Reply(json.dumps({'kind':'bound_response','parts':[
                    {'text':'این اجرای آزمایشی Mock Provider است. مجموع موجودی حساب‌ها '},
                    {'ref':{'observation_id':accounts['observation_id'],'path':['summary','total_balance_toman']}},
                    {'text':' است. ابزارهای خواندنی و گراف وابستگی بررسی شدند. هیچ عملیات مالی انجام نشده است.'}
                ]},ensure_ascii=False))
            return Reply('این اجرای آزمایشی Mock Provider است. ابزارهای خواندنی و گراف وابستگی بررسی شدند. هیچ عملیات مالی انجام نشده است.')
        if messages[-1]['role']=='tool':
            return Reply('این پاسخ آزمایشی Mock Provider است؛ عملیات مالی انجام نمی‌شود.')
        return Reply('',(call('available_capabilities'),))
