"""Read-only synthetic smoke test; no database or raw model output."""
import asyncio
import os
from pathlib import Path
from dotenv import dotenv_values
from app.v3.infrastructure.settings import V3Settings
from app.v3.infrastructure.llm.vllm import VLLMProvider
from app.v3.infrastructure.llm.provider import ProviderError
from app.v3.application.agent.argument_normalization import normalize_envelope


async def check(settings):
    provider = VLLMProvider(settings)
    reply = await provider.infer([{'role': 'user', 'content': 'سلام. فقط سلام بگو.'}], [])
    if not reply.content.strip() or reply.calls:
        raise ProviderError('PLAIN_CHAT_FAILED')
    print(f'PASS plain chat | input={reply.input_tokens} output={reply.output_tokens}', flush=True)
    tools = [{'type': 'function', 'function': {'name': 'get_demo_status', 'description': 'Return synthetic demo status.',
               'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False}}}]
    messages = [{'role': 'system', 'content': 'When asked for demo status, call get_demo_status. After its result, answer in Persian.'},
                {'role': 'user', 'content': 'وضعیت نمونه را با ابزار get_demo_status بررسی کن.'}]
    reply = await provider.infer(messages, tools)
    if len(reply.calls) != 1 or reply.calls[0]['function']['name'] != 'get_demo_status':
        raise ProviderError('AUTO_TOOL_SELECTION_FAILED')
    args, _ = normalize_envelope(reply.calls[0]['function']['arguments'])
    if args:
        raise ProviderError('INVALID_TOOL_CALL')
    print('PASS native automatic tool calling', flush=True)
    messages += [{'role': 'assistant', 'content': '', 'tool_calls': [{'function': {'name': 'get_demo_status', 'arguments': {}}}]},
                 {'role': 'tool', 'tool_name': 'get_demo_status', 'content': '{"status":"ready"}'}]
    reply = await provider.infer(messages, tools)
    if not reply.content.strip() or reply.calls:
        raise ProviderError('TOOL_CONTINUATION_FAILED')
    print('PASS tool result continuation', flush=True)
    schema = {'type': 'object', 'properties': {'status': {'type': 'string', 'enum': ['ready']}}, 'required': ['status'], 'additionalProperties': False}
    reply = await provider.finalize([{'role':'user','content':'Return JSON with status ready.'}], schema)
    import json
    if json.loads(reply.content) != {'status': 'ready'} or reply.calls:
        raise ProviderError('STRUCTURED_OUTPUT_FAILED')
    print('PASS JSON schema finalization', flush=True)


def main():
    try:
        env = {**dotenv_values(Path(__file__).resolve().parents[1] / '.env', interpolate=False), **os.environ}
        settings = V3Settings.from_environment(env)
        if not settings.enabled or settings.intelligence_provider != 'vllm':
            raise ProviderError('ENABLE_V3_AND_SELECT_VLLM')
        asyncio.run(check(settings))
    except ProviderError as exc:
        # Provider errors are fixed codes; do not print raw server responses.
        print(f'FAIL {str(exc)}')
        return 1
    except (ValueError, KeyError, TypeError):
        print('FAIL INVALID_CONFIGURATION_OR_STRUCTURED_OUTPUT')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
