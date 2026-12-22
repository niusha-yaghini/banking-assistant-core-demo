"""Opt-in scoped, bounded MOCK diagnostics; never store provider thinking/raw errors."""
import json
import re
from copy import deepcopy
from ..intelligence.provider import chat_body
from ..intelligence.vllm import vllm_chat_body
from app.v3.domain.security.synthetic_text import safe_text, structural_error, _LONG, _decimal_text, _guard_text

CAPTURE_EVENTS = frozenset({'LLM_INPUT_CAPTURED','LLM_OUTPUT_CAPTURED'})
MAX_CAPTURE_BYTES = 100_000


def bounded(value):
    if len(json.dumps(value,ensure_ascii=False,allow_nan=False).encode())>MAX_CAPTURE_BYTES:
        return {'capture_status':'OMITTED_SIZE_LIMIT'}
    return value


def input_capture(settings,messages,tools, *, response_schema=None):
    # System prompt and tool schemas are backend-owned. Tool turns are constructed
    # exclusively from authorized validated results/calls. Historical free text
    # is redacted conservatively; never copy arbitrary provider metadata.
    builder=vllm_chat_body if settings.intelligence_provider=='vllm' else chat_body
    body=deepcopy(builder(settings,messages,tools,response_schema=response_schema))
    if settings.intelligence_provider=='mock':
        body={k:body[k] for k in ('messages','tools','format') if k in body}
    for message in body['messages']:
        if message['role'] in ('user','assistant') and message.get('content'):
            content=message['content']
            if structural_error(content): message['content']='[REDACTED]'
            elif not safe_text(content): message['content']=_LONG.sub('[REDACTED_NUMBER]',_guard_text(content))
    return bounded({'provider':settings.intelligence_provider,'request':body,'sanitized':True})


def output_capture(reply, *, error=None, validated_calls=(), rendered=None, diagnostics=None):
    # Never persist arbitrary rejected tool args, thinking, or sensitive text.
    # Accepted final text passed the response policy; mixed/tool-turn free text
    # is deliberately omitted because it is not used by the runtime.
    content_status='VISIBLE' if reply.content else 'EMPTY'
    if reply.calls:
        content='[OMITTED_TOOL_TURN_TEXT]' if reply.content else ''
        if reply.content: content_status='OMITTED_TOOL_TURN_TEXT'
    elif (error=='UNVERIFIED_NUMERIC_VALUE' and isinstance(reply.content,str)
          and not reply.content.lstrip().startswith(('{','[','```')) and not structural_error(reply.content)):
        content=re.sub(r'\d+', '[NUMBER]', _decimal_text(reply.content))
        content_status='REDACTED_NUMERIC'
    elif error:
        content='[REDACTED_REJECTED_RESPONSE]' if reply.content else ''
        if reply.content: content_status='REDACTED_REJECTED_RESPONSE'
    elif rendered is not None and rendered.financial_plan is not None:
        content=rendered.content
        content_status='VALIDATED_FINANCIAL_PROPOSAL'
    elif rendered is not None and rendered.interaction_refs:
        content=rendered.content
        content_status='VALIDATED_INTERACTION'
    else:
        content=reply.content
    result={'message':{'role':'assistant','content':content,'tool_calls':list(validated_calls)},
        'input_tokens':reply.input_tokens,'output_tokens':reply.output_tokens,'tool_call_count':len(reply.calls),
        'finish_reason':reply.finish_reason if reply.finish_reason in ('stop','tool_calls',None) else None,
        'content_status':content_status,'reasoning_present':reply.reasoning_present,'visible_content_present':isinstance(reply.content,str) and bool(reply.content.strip()),
        'validation':{'status':'REJECTED' if error else 'ACCEPTED','error_code':error},'sanitized':True}
    # Only bounded technical timings; never retain raw chunks or reasoning.
    timings = {key: value for key, value in reply.provider_metrics.items()
               if key in ('provider_ttft_ms', 'provider_total_ms', 'provider_load_ms',
                          'provider_prefill_ms', 'provider_decode_ms')
               and type(value) is int and 0 <= value <= 2**63-1}
    if timings:
        result['provider_metrics'] = timings
    if not error and rendered is not None and rendered.proposal is not None:
        # Only the already validated proposal and deterministic display text.
        result['response_binding']={'proposal':rendered.proposal,'rendered_content':rendered.content,
                                    'binding_count':rendered.binding_count, 'response_mode':rendered.mode}
    if diagnostics is not None:
        result['response_diagnostics']=diagnostics
    return bounded(result)
