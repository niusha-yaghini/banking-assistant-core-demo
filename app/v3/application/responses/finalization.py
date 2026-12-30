"""Bounded structured repair of a rejected final proposal, never tool execution.

Only backend-owned instructions and already scoped native tool results are
resent. Rejected output, arbitrary model identifiers, and reasoning are not.
"""
import asyncio
import json
from copy import deepcopy
from dataclasses import replace
from time import monotonic

from .binding import BoundResponse, TextPart, ReferencePart, CollectionPart, _parse, render_response, validated_observation, _CURRENCY, _ROW_FIELDS, _SUMMARY_FIELDS, _COVERAGE_FIELDS, row_fields, _QUERY_PAGE_FIELDS, _QUERY_PERIODS
from app.v3.domain.security.synthetic_text import _decimal_text, structural_error
from app.v3.domain.queries.catalog import BANK_DATA_SOURCES, QUERY_SOURCE, COMPUTE_SOURCE
from app.v3.application.ports.llm import ProviderError
from app.v3.domain.security.context import AccessDenied
from ..observability.llm_capture import input_capture, output_capture
from ..context.initial import context_bytes, PROMPT_VERSION
from ..context.semantic import fit_previews
from .components import block

REPAIRABLE = frozenset({'UNVERIFIED_NUMERIC_VALUE', 'INVALID_RESPONSE_BINDING',
                        'INVALID_RESPONSE_FORMAT', 'EMPTY_RESPONSE', 'RESPONSE_LENGTH_EXCEEDED',
                        'SENSITIVE_CONTENT_DETECTED', 'REPEATED_TOOL_CALL', 'REDUNDANT_CAPABILITY_CALL'})


def diagnostics(content, error=None, *, attempt=0):
    """Shape-only diagnostics: don't persist rejected text, IDs or arbitrary keys."""
    raw = content.strip() if isinstance(content, str) else ''
    shape = ('EMPTY' if not raw else 'JSON_CANDIDATE' if raw.startswith(('{', '[', '```'))
             else 'TEXT_OR_MIXED')
    valid = None
    collections = None
    count = None
    literal_digits = None
    literal_currency = None
    if shape == 'JSON_CANDIDATE':
        try:
            parsed = _parse(raw)
            valid = parsed is not None
            if valid:
                count = sum(hasattr(part, 'ref') for part in parsed.parts)
                collections = sum(hasattr(part, 'select') for part in parsed.parts)
                literal = ' '.join(part.text for part in parsed.parts if isinstance(part, TextPart))
                normalized = _decimal_text(literal).replace('*', '').replace('`', '').replace('_', '')
                literal_digits = any(c.isdecimal() for c in normalized)
                literal_currency = bool(_CURRENCY.search(normalized))
        except ProviderError:
            valid = False
    stage = ('SCHEMA' if valid is False else 'LITERAL_POLICY' if valid and error=='UNVERIFIED_NUMERIC_VALUE'
             else 'BINDING_OR_LITERAL_POLICY' if valid else 'TEXT_VALIDATION') if error else 'ACCEPTED'
    return {'response_format':shape, 'schema_valid':valid, 'binding_count':count,
            'validation_stage':stage, 'error_code':error, 'repair_attempt':attempt,
            'literal_digits_present':literal_digits, 'literal_currency_present':literal_currency,
            'collection_count':collections,
            'rejected_content_retained':False if error else None}


def response_schema(observations, context, run):
    """Narrow the native JSON schema to actual same-run evidence identifiers.

    The constrained decoder is a convenience, never an authorization boundary.
    All paths and values still pass the existing deterministic renderer.
    """
    ids = []
    for key,obs in observations.items():
        if obs.source not in BANK_DATA_SOURCES:
            continue
        validated_observation(obs,context,run,expected_id=key)
        ids.append(obs.observation_id)
    if not ids:
        raise ProviderError('INVALID_RESPONSE_BINDING')
    schema = BoundResponse.model_json_schema()
    definition = schema['$defs']['ValueReference']
    definition['properties']['observation_id'] = {'type':'string','enum':sorted(set(ids))}
    allowed_fields = set()
    for obs in observations.values():
        if obs.source in BANK_DATA_SOURCES:
            allowed_fields |= row_fields(obs.data)
    fields = {'items','summary','coverage','count','as_of'} | _SUMMARY_FIELDS | _COVERAGE_FIELDS | allowed_fields
    if any(obs.source==QUERY_SOURCE for obs in observations.values()):
        fields |= {'page'} | _QUERY_PAGE_FIELDS | _QUERY_PERIODS
    if any(obs.source==COMPUTE_SOURCE for obs in observations.values()): fields.add('input_count')
    selection = schema['$defs']['RowSelection']['properties']
    selection['fields']['items'] = {'type':'string','enum':sorted(allowed_fields)}
    legacy_fields=set().union(*(row_fields(o.data) for o in observations.values() if o.source in ('mock-banking-v1','omidbank-simulator-v1')))
    numeric = sorted(f for f in legacy_fields if f.endswith(('_rial','_toman')))
    if numeric:
        schema['$defs']['RowFilter']['properties']['field'] = {'type':'string','enum':numeric}
    else:
        selection['where'] = {'type':'null','default':None}
    sortable = sorted(set(numeric) | (legacy_fields & {'date','due_date'}))
    if sortable:
        selection['sort_by']['anyOf'][0] = {'type':'string','enum':sortable}
    else:
        selection['sort_by'] = {'type':'null','default':None}
    definition['properties']['path'] = {'type':'array','minItems':1,'maxItems':3,
        'items':{'anyOf':[{'type':'string','enum':sorted(fields)}, {'type':'integer','minimum':0,'maximum':99}]}}
    definition['required'] = ['observation_id','path']
    def compact(node):
        if isinstance(node, dict):
            return {k:compact(v) for k,v in node.items() if k not in ('title','description')}
        if isinstance(node,list): return [compact(v) for v in node]
        return node
    return compact(schema)


def repair_messages(messages, error=None):
    result = deepcopy(messages)
    result[0]['content'] += (
        '\nاکنون فقط پاسخ نهایی ساختاریافته را تولید کن. '
        'پاسخ قبلی پذیرفته نشد. هیچ ابزاری در این مرحله قابل اجرا نیست. '
        'فقط از داده‌های معتبر پیام‌های tool همین اجرا برای پاسخ به درخواست اصلی استفاده کن. '
        'یک شیء JSON مطابق schema با kind برابر bound_response و parts تولید کن. '
        'حداقل یک ref معتبر لازم است. در text هیچ مبلغ یا واحد پول ننویس؛ شماره‌گذاری را به Backend بسپار. '
        'برای مجموعه فقط یک part با ref.path=["items"] و display و select بساز. در query_banking فقط فیلدهای صفحه را نمایش بده؛ فیلتر و مرتب‌سازی مجدد نکن. در فیلتر ابزار قدیمی operand عین عبارت مبلغ از درخواست کاربر است. '
        'شناسه observation_id را دقیقاً از نتیجه ابزار بردار؛ مسیر را از فیلد واقعی انتخاب کن. '
        'هیچ متن یا Markdown بیرون JSON ننویس. اگر داده کافی نیست kind=insufficient_data و parts=[] بده.'
        'یک ref می‌تواند به تنهایی پاسخ باشد؛ display=metric برچسب و واحد را در Backend اضافه می‌کند. '
        'برای نمودار از display=bar یا line و دقیقاً دو فیلد مجاز (برچسب سپس مقدار عددی) استفاده کن. '
        'هیچ عدد، تاریخ، واحد پول یا عنوان ساختگی برای مقدار در متن ننویس.')
    if error=='UNVERIFIED_NUMERIC_VALUE':
        result[0]['content']+=' خطای پاسخ قبلی: عدد یا واحد بدون Binding. تمام عددها و واحدها را فقط از ref بیاور؛ متن لازم نیست.'
    elif error=='INVALID_RESPONSE_BINDING':
        result[0]['content']+=' خطای پاسخ قبلی: ساختار یا مسیر نامعتبر. فقط از شناسه واقعی، نام فیلد موجود و مسیر مجاز استفاده کن.'
    return result


def can_repair(provider, settings, observations, iteration, run, error):
    return (settings.mock_banking_enabled and error in REPAIRABLE
            and callable(getattr(provider, 'finalize', None))
            and any(obs.source in BANK_DATA_SOURCES for obs in observations.values())
            and iteration < min(settings.max_iterations, run.budget.max_iterations))


_FALLBACK_NOTICE = 'پاسخ کامل تولیدشده تأیید نشد. فقط نتیجه معتبر زیر از داده‌های همین اجرا قابل ارائه است.'


def verified_fallback(content, observations, context, run, error):
    """One deterministic fallback; no new query, guessed refs or unsafe prose.

    On a literal-policy failure, require a parsed proposal with exactly one
    reference to the sole computation result, or a single collection, and validate it independently.
    For a malformed display selection, permit only a chart->table or
    progress->metric downgrade using the same valid reference and selection.
    Unauthorized/stale/cross-run/unknown refs never become fallback success.
    The result is explicitly partial; no proposed task/note is committed.
    """
    if error not in ('UNVERIFIED_NUMERIC_VALUE','INVALID_RESPONSE_BINDING'):
        return None
    try:
        parsed=_parse(content)
        if parsed is None or parsed.kind!='bound_response': return None
        refs=[p for p in parsed.parts if isinstance(p,(ReferencePart,CollectionPart))]
        if len(refs)!=1: return None
        part=refs[0]
        if error=='UNVERIFIED_NUMERIC_VALUE':
            # The rejected prose is never rendered or retained. Refuse sensitive
            # content even if another caller supplies the literal error code.
            literal=''.join(p.text if isinstance(p,TextPart) else ' value ' for p in parsed.parts)
            if structural_error(literal): return None
            if isinstance(part,CollectionPart):
                obs=observations.get(part.ref.observation_id)
                if obs is None or obs.source not in BANK_DATA_SOURCES or part.ref.path!=('items',): return None
                # Independently verify the original selection, including display,
                # scope, filters, sorting and allowed fields. Do not guess rows.
                label='داده‌های معتبر ثبت‌شده'
            else:
                computations=[o for o in observations.values() if o.source==COMPUTE_SOURCE]
                if (not isinstance(part,ReferencePart) or len(computations)!=1
                        or part.ref.observation_id!=computations[0].observation_id): return None
                data=computations[0].data
                if (data.get('count')!=1 or data.get('status')!='SUCCESS' or data.get('operation')=='ALLOCATE'
                        or part.ref.path not in tuple(('items',0,f) for f in ('result_toman','result_rial','result_count','result_ratio','result_comparison'))):
                    return None
                part=ReferencePart(ref=part.ref,display='metric')
                label='نتیجه محاسبه ثبت‌شده ('+data['operation']+')'
        elif isinstance(part,CollectionPart) and part.display in ('bar','line'):
            part=part.model_copy(update={'display':'table'});label='داده‌های معتبر به شکل جدول'
        elif isinstance(part,ReferencePart) and part.display=='progress':
            part=part.model_copy(update={'display':'metric'});label='مقدار معتبر بدون نوار پیشرفت'
        else: return None
        # No model prose or invalid display instructions are carried forward.
        safe=BoundResponse(kind='bound_response',parts=[TextPart(text=label,display='heading'),part])
        rendered=render_response(safe.model_dump_json(),observations,context,run,banking_enabled=True)
        content=_FALLBACK_NOTICE+'\n'+rendered.content
        if structural_error(content) or len(rendered.blocks)>=256: return None
        return replace(rendered, content=content,
                       blocks=(block('summary',content=_FALLBACK_NOTICE),*rendered.blocks),fallback=True)
    except (ProviderError,AccessDenied,ValueError,TypeError,KeyError):
        return None


_PARTIAL_READ_NOTICE='درخواست به‌طور کامل تکمیل نشد. فقط داده‌های معتبر همین اجرا در ادامه آمده‌اند؛ هیچ عملیات مالی انجام نشده است.'


def partial_reads(observations,context,run):
    """Present only scoped validated read evidence; never infer missing goals."""
    from .binding import RowSelection
    from ..contracts import ValueReference
    for obs in reversed(tuple(observations.values())):
        if obs.source not in BANK_DATA_SOURCES: continue
        try:
            data=validated_observation(obs,context,run,expected_id=obs.observation_id)
            if not data.get('items') or data.get('status')!='SUCCESS' or data.get('operation')=='ALLOCATE': continue
            fields=row_fields(data)
            available=set.intersection(*(set(r) for r in data['items']))
            ordered=data.get('fields') or sorted(fields)
            selected=[f for f in ordered if f in available and f in fields and not f.endswith('_id') and not (f.endswith('_toman') and f[:-6]+'_rial' in available)][:6]
            if not selected: continue
            part=CollectionPart(ref=ValueReference(observation_id=obs.observation_id,path=('items',)),display='table',select=RowSelection(fields=selected))
            proposal=BoundResponse(kind='bound_response',parts=[part])
            rendered=render_response(proposal.model_dump_json(),observations,context,run,banking_enabled=True)
            return replace(rendered,content=_PARTIAL_READ_NOTICE+'\n'+rendered.content,blocks=(block('summary',content=_PARTIAL_READ_NOTICE),*rendered.blocks),fallback=True,displayed_rows=())
        except (ProviderError,AccessDenied,ValueError,TypeError,KeyError): continue
    return None


async def repair(provider, settings, run, messages, observations, context, trace, record,
                 iteration, previous, error, *, memory=None, return_rendered=False):
    """One extra inference within the existing iteration and outer run budget."""
    context.require_access(run.scope, permissions=frozenset({'conversation.read'}))
    schema = response_schema(observations, context, run)
    request = repair_messages(messages,error)
    schema_bytes = len(json.dumps(schema, ensure_ascii=False).encode())
    limit = settings.num_ctx - settings.max_output_tokens
    current = max(i for i, message in enumerate(request) if message['role']=='user')
    dropped = 0
    size = context_bytes(request, []) + schema_bytes
    while current > 1 and size > limit:
        request.pop(1)
        current -= 1
        dropped += 1
        size = context_bytes(request, []) + schema_bytes
    preview_trimmed=fit_previews(request,[],limit-schema_bytes)
    size=context_bytes(request,[])+schema_bytes
    if size > limit:
        await record('CONTEXT_BUDGET_REJECTED',{'phase':'RESPONSE_REPAIR','iteration':iteration,'context_bytes':size,
            'context_budget_bytes_proxy':limit,'native_tool_schema_bytes':0,'error_code':'CONTEXT_BUDGET'})
        raise ProviderError('CONTEXT_BUDGET')
    node = f'inference-{iteration}'
    await trace.emit('INFERENCE_STARTED', {'node_id':node, 'node_type':'INFERENCE',
        'name':node, 'parents':[previous], 'status':'RUNNING', 'iteration':iteration,
        'phase':'RESPONSE_REPAIR', 'repair_attempt':1, 'repair_reason':error,
        'repair_of':f'response-attempt-{iteration-1}', 'context_bytes':size,
        'context_messages':len(request), 'history_trimmed':dropped, 'preview_rows_trimmed':preview_trimmed, 'prompt_version':PROMPT_VERSION,
        'context_profile':settings.context_profile,'tool_catalog_mode':settings.tool_catalog_mode,
        'context_budget_unit':'UTF8_BYTES_PROXY','context_budget_bytes_proxy':limit,'context_headroom_bytes_proxy':limit-size,
        'output_reserved_tokens':settings.max_output_tokens,'native_tool_schema_count':0})
    if settings.capture:
        await record('LLM_INPUT_CAPTURED', {'iteration':iteration,
            'capture':input_capture(settings, request, [], response_schema=schema)})
    started = monotonic()
    try:
        reply = await asyncio.wait_for(provider.finalize(request, schema), settings.inference_timeout_seconds)
    except (Exception, asyncio.CancelledError) as exc:
        cancelled = isinstance(exc, asyncio.CancelledError)
        code = ('INFERENCE_CANCELLED' if cancelled else 'INFERENCE_OR_RUN_TIMEOUT'
                if isinstance(exc, TimeoutError) else 'RESPONSE_REPAIR_FAILED')
        await trace.emit('INFERENCE_FAILED', {'node_id':node, 'status':'CANCELLED' if cancelled else 'FAILED',
            'iteration':iteration, 'duration_ms':int((monotonic()-started)*1000), 'error_code':code,
            **(getattr(exc,'provider_metrics',{}) if isinstance(exc,ProviderError) else {})})
        if settings.capture:
            await record('LLM_OUTPUT_CAPTURED', {'iteration':iteration, 'capture':{
                'validation':{'status':'REJECTED','error_code':code},
                'response_diagnostics':{'repair_attempt':1,'validation_stage':'PROVIDER'}}})
        if cancelled or isinstance(exc, TimeoutError):
            raise
        raise ProviderError(code) from None
    await trace.emit('INFERENCE_COMPLETED', {'node_id':node, 'status':'SUCCESS', 'iteration':iteration,
        'duration_ms':int((monotonic()-started)*1000), 'input_tokens':reply.input_tokens,
        'output_tokens':reply.output_tokens, 'tool_calls':len(reply.calls),**reply.provider_metrics})
    try:
        if reply.calls or _parse(reply.content) is None:
            raise ProviderError('INVALID_RESPONSE_BINDING')
        rendered = render_response(reply.content, observations, context, run, banking_enabled=True)
        if rendered.proposal is None:
            raise ProviderError('INVALID_RESPONSE_BINDING')
    except (ProviderError, AccessDenied) as exc:
        code = str(exc) if isinstance(exc, ProviderError) else 'ACCESS_DENIED'
        if settings.capture:
            await record('LLM_OUTPUT_CAPTURED', {'iteration':iteration,'capture':output_capture(
                reply,error=code,diagnostics=diagnostics(reply.content,code,attempt=1))})
        rendered = None if reply.calls else verified_fallback(reply.content,observations,context,run,code)
        await trace.emit('RESPONSE_REJECTED', {'node_id':f'response-attempt-{iteration}' if rendered else 'response','node_type':'RESPONSE','name':f'response-attempt-{iteration}' if rendered else 'response',
            'parents':[node],'status':'FAILED','error_code':code,'repair_attempt':1,'fallback_scheduled':bool(rendered)})
        if rendered is None: raise ProviderError(code) from None
        await trace.emit('RESPONSE_VALIDATED', {'node_id':'response','node_type':'RESPONSE','name':'response',
            'parents':[node,*rendered.observation_nodes], 'data_parents':list(rendered.observation_nodes),
            'status':'PENDING','response_mode':rendered.mode,'binding_count':rendered.binding_count,
            'component_count':len(rendered.blocks),'component_version':1,'repair_attempt':1,
            'stop_reason':'VERIFIED_EVIDENCE_FALLBACK','fallback_reason':code})
        if memory is not None: memory.accept(rendered,observations,commit_proposals=False)
        return rendered if return_rendered else rendered.content
    if settings.capture:
        await record('LLM_OUTPUT_CAPTURED', {'iteration':iteration,'capture':output_capture(
            reply,rendered=rendered,diagnostics=diagnostics(reply.content,attempt=1))})
    await trace.emit('RESPONSE_VALIDATED', {'node_id':'response','node_type':'RESPONSE','name':'response',
        'parents':[node,*rendered.observation_nodes], 'data_parents':list(rendered.observation_nodes),
        'status':'PENDING','response_mode':rendered.mode,'binding_count':rendered.binding_count,'component_count':len(rendered.blocks),'component_version':1,'repair_attempt':1,'stop_reason':'FINAL_RESPONSE_ACCEPTED'})
    if memory is not None: memory.accept(rendered,observations)
    return rendered if return_rendered else rendered.content
