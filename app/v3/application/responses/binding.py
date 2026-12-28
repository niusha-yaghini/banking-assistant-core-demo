"""M09 typed binding and informational response rendering.

The model may arrange prose and select approved scalar observation fields. It
cannot supply a value, a currency conversion, an executable expression, a
customer identifier, or an arbitrary path. A binding presents the immutable
snapshot read in this run; it is not permission to reuse expired data for a
new tool call or financial operation.
"""
import json
import re
import operator
from dataclasses import dataclass
from datetime import datetime, timezone
from app.v3.domain.calendar import jalali_display
from typing import Annotated, Literal

from pydantic import Field, ValidationError, model_validator

from .operands import monetary_operand
from .components import block, chart, progress
from ..state.memory import DisplayedRows
from app.v3.domain.banking.contracts import validate_result
from app.v3.domain.queries.catalog import QUERY_SOURCE, COMPUTE_SOURCE, BANK_DATA_SOURCES, visible_fields, field_label, field_spec, CATALOG
from app.v3.domain.queries.contracts import validate_query_result
from ..computation.contracts import validate_result as validate_compute_result, METRIC_FIELDS
from app.v3.domain.banking.access import PERMISSION
from ..contracts import Contract, ValueReference, ResponseBlock
from app.v3.application.ports.llm import ProviderError
from app.v3.domain.security.context import AccessDenied
from app.v3.domain.security.synthetic_text import structural_error, response_error, safe_text, _decimal_text


class TextPart(Contract):
    text: Annotated[str, Field(strict=True, min_length=1, max_length=4000)]
    display: Literal['text', 'heading', 'summary'] = 'text'

    @model_validator(mode='after')
    def nonblank_block(self):
        if self.display!='text' and not self.text.strip():
            raise ValueError('Blank component')
        return self


class ReferencePart(Contract):
    ref: ValueReference
    display: Literal['inline', 'metric', 'progress'] = 'inline'


class DividerPart(Contract):
    display: Literal['divider']


class RowFilter(Contract):
    field: str
    op: Literal['gt', 'ge', 'lt', 'le', 'eq']
    operand: Annotated[str, Field(strict=True, min_length=1, max_length=128)]


class RowSelection(Contract):
    fields: Annotated[list[str], Field(min_length=1, max_length=6)]
    where: RowFilter | None = None
    sort_by: str | None = None
    descending: Annotated[bool, Field(strict=True)] = False
    limit: Annotated[int, Field(strict=True, ge=1, le=100)] = 100


class CollectionPart(Contract):
    ref: ValueReference
    display: Literal['list', 'table', 'key_value', 'collapsible', 'bar', 'line']
    select: RowSelection


class BoundResponse(Contract):
    kind: Literal['bound_response', 'insufficient_data']
    parts: Annotated[list[TextPart | ReferencePart | CollectionPart | DividerPart], Field(max_length=120)]

    @model_validator(mode='after')
    def valid_parts(self):
        if (self.kind == 'bound_response') != bool(self.parts):
            raise ValueError('Invalid response parts')
        return self


@dataclass(frozen=True)
class RenderedResponse:
    content: str
    proposal: dict | None = None
    observation_nodes: tuple[str, ...] = ()
    binding_count: int = 0
    displayed_rows: tuple[DisplayedRows, ...] = ()
    blocks: tuple[ResponseBlock, ...] = ()
    fallback: bool = False
    financial_plan: object | None = None
    terminal_workflow: str | None = None

    @property
    def interaction_refs(self):
        return tuple(b.interaction_id for b in self.blocks if b.type == "interaction")

    @property
    def binding_refs(self):
        if self.proposal is None: return ()
        return tuple(ValueReference.model_validate(part['ref']) for part in self.proposal['parts'] if 'ref' in part)

    @property
    def mode(self):
        if self.financial_plan is not None:
            return 'FINANCIAL_PROPOSAL'
        if self.fallback:
            return 'VERIFIED_EVIDENCE_FALLBACK'
        if self.interaction_refs:
            return 'INTERACTION'
        if self.proposal is None:
            return 'TEXT'
        return 'INSUFFICIENT_DATA' if self.proposal['kind']=='insufficient_data' else 'DATA_BINDING'


# Presentation policy for the approved M04 read contracts. In M09 this can
# become registry metadata; nothing here dispatches on user request/intent.
_ROW_FIELDS = {
    'customer': {'name'},
    'accounts': {'alias', 'balance_rial', 'balance_toman', 'status'},
    'cards': {'alias', 'masked_reference', 'status'},
    'transactions': {'date', 'direction', 'amount_rial', 'amount_toman'},
    'loans': {'alias', 'remaining_debt_rial', 'remaining_debt_toman'},
    'installments': {'amount_rial', 'amount_toman', 'due_date', 'status'},
}
_SUMMARY_FIELDS = {'total_balance_rial', 'total_balance_toman'}
_COVERAGE_FIELDS = {'from', 'to', 'complete', 'note'}
_QUERY_PAGE_FIELDS = {'limit', 'offset', 'total_matches', 'has_more'}
_QUERY_PERIODS = {'requested', 'accessible', 'effective'}

def row_fields(data):
    if data.get('source') == COMPUTE_SOURCE:
        return set(data['fields'])
    if data.get('source') == QUERY_SOURCE:
        return visible_fields(data['entity'], data['fields'])
    return _ROW_FIELDS[data['entity']]

def header(data, field):
    if data.get('source') == COMPUTE_SOURCE:
        labels={'result_rial':'نتیجه (ریال)','result_toman':'نتیجه (تومان)','result_count':'نتیجه عددی','result_ratio':'نسبت','result_comparison':'مقایسه','capacity_rial':'ظرفیت (ریال)','fee_rial':'کارمزد فرضی (ریال)'}
        return labels[field] if field in labels else field_label(data['entity'],field)
    return field_label(data['entity'],field) if data.get('source')==QUERY_SOURCE else _HEADERS[field]

_LABELS = {'ACTIVE': 'فعال', 'INACTIVE': 'غیرفعال', 'PAID': 'پرداخت‌شده', 'OVERDUE': 'معوق',
           'UNPAID': 'پرداخت‌نشده', 'CREDIT': 'واریز', 'DEBIT': 'برداشت',
           'SALARY':'حقوق','DEPOSIT':'سپرده‌گذاری','TRANSFER':'انتقال','PURCHASE':'خرید','BILL':'قبض','INSTALLMENT':'قسط','UNKNOWN':'نامشخص',
           'SYNTHETIC_ACCOUNT':'حساب آزمایشی','SYNTHETIC_CARD':'کارت آزمایشی','SYNTHETIC_IBAN':'شبای آزمایشی'}
_FA_DIGITS = str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹')
_CURRENCY = re.compile(r'(?<!\w)(?:ریال|تومان|تومن|IRR|IRT)(?!\w)', re.I)
_INTERNAL_ID = re.compile(r'\b(?:acct|loan|card|txn|inst|recipient|destination|method|policy|payment)-[0-9a-f]{16}-', re.I)
_FENCED = re.compile(r'\A```(?:json)?[ \t]*\r?\n(.*?)\r?\n```\Z', re.S | re.I)


def _invalid():
    return ProviderError('INVALID_RESPONSE_BINDING')


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate field')
        result[key] = value
    return result


def _parse(text):
    if not isinstance(text, str):
        return None
    candidate = text.strip()
    if not (candidate.startswith(('{','[','```'))):
        return None
    # Do not silently downgrade malformed JSON/fences to visible prose.
    if len(candidate) > 32000:
        raise ProviderError('RESPONSE_LENGTH_EXCEEDED')
    if candidate.startswith('```'):
        match = _FENCED.fullmatch(candidate)
        if not match:
            raise _invalid()
        candidate = match[1]
    try:
        return BoundResponse.model_validate(json.loads(candidate, object_pairs_hook=_unique_object))
    except (ValueError, TypeError, RecursionError, ValidationError):
        raise _invalid() from None


def _literal_policy(parts):
    # Check across segment boundaries before substitution. Literal numbers and
    # currency units are forbidden in bound mode; the renderer supplies both.
    # This avoids trying to infer currency semantics from generated prose.
    text = ''.join(p.text if isinstance(p, TextPart) else ' value ' for p in parts)
    error = structural_error(text)
    if error:
        raise ProviderError(error)
    normalized = _decimal_text(text).replace('*', '').replace('`', '').replace('_', '')
    if any(c.isdecimal() for c in normalized) or _CURRENCY.search(normalized) or _INTERNAL_ID.search(normalized):
        raise ProviderError('UNVERIFIED_NUMERIC_VALUE')


def _presentation_parts(parts):
    # Model-supplied ordered line markers become bullets; no unverified number
    # is ever displayed. Normalize only the start of actual visible lines.
    result = []
    at_start = True
    for part in parts:
        if not isinstance(part, TextPart):
            result.append(part)
            at_start = isinstance(part, CollectionPart)
            continue
        lines = part.text.splitlines(keepends=True)
        for i, line in enumerate(lines):
            if at_start or i:
                lines[i] = re.sub(r'^([ \t]*)[0-9۰-۹٠-٩]{1,2}[.)][ \t]+', r'\1- ', line)
        text = ''.join(lines)
        result.append(part.model_copy(update={'text':text}))
        at_start = text.endswith(('\n','\r'))
    return result


def _value(data, path):
    entity = data['entity']
    if data.get('source')==COMPUTE_SOURCE and len(path)==1 and path[0]=='input_count':
        return path[0],data[path[0]]
    if len(path) == 1 and path[0] in ('count', 'as_of'):
        return path[0], data[path[0]]
    if len(path) == 2 and path[0] == 'summary' and entity == 'accounts' and path[1] in _SUMMARY_FIELDS:
        return path[1], data['summary'][path[1]]
    if data.get('source')==QUERY_SOURCE:
        if len(path)==2 and path[0]=='page' and path[1] in _QUERY_PAGE_FIELDS:
            return path[1],data['page'][path[1]]
        if len(path)==3 and path[0]=='coverage' and path[1] in _QUERY_PERIODS and path[2] in ('from','to'):
            return path[2],data['coverage'][path[1]][path[2]]
    if len(path) == 2 and path[0] == 'coverage' and (entity == 'transactions' or data.get('source')==QUERY_SOURCE) and path[1] in _COVERAGE_FIELDS:
        return path[1], data['coverage'][path[1]]
    if (len(path) == 3 and path[0] == 'items' and type(path[1]) is int
            and 0 <= path[1] < len(data['items']) and path[2] in row_fields(data)):
        return path[2], data['items'][path[1]][path[2]]
    raise _invalid()


def _format(field, value):
    field=field.rsplit('.',1)[-1]
    if field.endswith(('_rial', '_toman')):
        if type(value) is not int or value < 0:
            raise _invalid()
        unit = 'ریال' if field.endswith('_rial') else 'تومان'
        return f'{value:,}'.replace(',', '٬').translate(_FA_DIGITS) + ' ' + unit
    if field in ('count','limit','offset','total_matches'):
        if type(value) is not int or value < 0:
            raise _invalid()
        return str(value).translate(_FA_DIGITS)
    if field in ('complete','has_more','synthetic','execution_enabled'):
        if type(value) is not bool:
            raise _invalid()
        return 'بله' if value else 'خیر'
    if field in ('status', 'direction','category','kind'):
        return _LABELS[value]
    if field in ('date', 'due_date','paid_date', 'as_of', 'from', 'to'):
        return jalali_display(value)
    if not isinstance(value, str) or not safe_text(value) or _INTERNAL_ID.search(value):
        raise _invalid()
    return value


def _format_data(data,field,value):
    if data.get('source')!=COMPUTE_SOURCE:
        if value is None and data.get('source')==QUERY_SOURCE: return 'نامشخص'
        if data.get('source')==QUERY_SOURCE:
            spec=field_spec(data['entity'],field,CATALOG[data['entity']].relations) if field in row_fields(data) else None
            if spec and spec.kind=='integer': return _format('count',value)
            if spec and spec.kind=='boolean': return _format('complete',value)
            if spec and spec.kind=='enum': return _LABELS.get(value,value)
        return _format(field,value)
    if field=='input_count': return _format('count',value)
    if field in ('result_rial','result_toman','capacity_rial','fee_rial','result_count','result_ratio'):
        if value is None and field=='result_ratio': return 'تعریف‌نشده (مخرج صفر)'
        raw=str(value); whole,sep,frac=raw.partition('.')
        n=f'{int(whole):,}'.replace(',', '٬')
        if whole.startswith('-') and int(whole)==0: n='-0'
        suffix=' ریال' if field.endswith('_rial') else ' تومان' if field.endswith('_toman') else ''
        return (n+('٫'+frac if sep else '')).translate(_FA_DIGITS)+suffix
    if field=='result_comparison': return {'LT':'کمتر','EQ':'برابر','GT':'بیشتر'}[value]
    return _format(field,value)


_HEADERS = {'name':'نام','alias':'عنوان','status':'وضعیت','masked_reference':'شناسه ماسک‌شده',
            'date':'تاریخ شمسی','due_date':'سررسید شمسی','direction':'نوع',
            'balance_rial':'موجودی','balance_toman':'موجودی',
            'amount_rial':'مبلغ','amount_toman':'مبلغ',
            'remaining_debt_rial':'مانده بدهی','remaining_debt_toman':'مانده بدهی'}


def _collection(data, part, request, displayed=None, blocks=None):
    if part.ref.path != ('items',):
        raise _invalid()
    selection = part.select
    fields = selection.fields
    allowed = row_fields(data)
    semantic=data.get('source')==QUERY_SOURCE
    computed=data.get('source')==COMPUTE_SOURCE
    if (semantic or computed) and (selection.where is not None or selection.sort_by is not None):
        # Query filtering/sorting precedes pagination. Never silently treat
        # a page-local comparison as a global query result.
        raise _invalid()
    if len(set(fields)) != len(fields) or not set(fields) <= allowed:
        raise _invalid()
    # Collapse alternate currency projections of the same field in visible collections.
    # Keep the exact underlying evidence and typed units unchanged.
    if part.display in ('table','list','collapsible'):
        fields=tuple(f for f in fields if not(f.endswith('_toman') and f[:-6]+'_rial' in fields))
    if part.display=='key_value' and len(fields)!=2: raise _invalid()
    if part.display in ('bar','line') and (len(fields)!=2 or not _numeric_field(data,fields[1]) or _numeric_field(data,fields[0])):
        raise _invalid()
    rows = list(data['items'])
    condition = ''
    numeric = {f for f in allowed if f.endswith(('_rial','_toman'))}
    if selection.where is not None:
        predicate = selection.where
        if predicate.field not in numeric:
            raise _invalid()
        compare = {'gt':operator.gt,'ge':operator.ge,'lt':operator.lt,'le':operator.le,'eq':operator.eq}[predicate.op]
        threshold = monetary_operand(predicate.operand, request, predicate.field)
        rows = [r for r in rows if compare(r[predicate.field], threshold)]
        op_label = {'gt':'بیشتر از','ge':'حداقل','lt':'کمتر از','le':'حداکثر','eq':'برابر با'}[predicate.op]
        condition = 'شرط: ' + _HEADERS[predicate.field] + ' ' + op_label + ' ' + _format(predicate.field, threshold) + '\n'
    if selection.sort_by is not None:
        if selection.sort_by not in numeric | (allowed & {'date','due_date'}):
            raise _invalid()
        rows.sort(key=lambda r:(r.get(selection.sort_by) is not None,r.get(selection.sort_by)), reverse=selection.descending)
        if selection.sort_by=='due_date': rows.sort(key=lambda r:r.get('due_date') is None)
    rows = rows[:selection.limit]
    if displayed is not None:
        indices = {id(row): i for i, row in enumerate(data['items'])}
        displayed.append(DisplayedRows(part.ref.observation_id, tuple(indices[id(row)] for row in rows), tuple(fields), True))
    coverage = ''  # run-level coverage notice below also applies to scalar bindings
    if (semantic or computed or selection.where is None) and len(rows)<data['count']:
        coverage+='\nتنها بخشی از رکوردهای صفحه نمایش داده شده است.'
    if not rows:
        from .empty_results import explain_empty
        empty = condition + explain_empty(data) + coverage
        if blocks is not None: blocks.append(block('text',content=empty))
        return '\n' + empty + '\n'
    cells = [[_format_data(data,f, r[f]) for f in fields] for r in rows]
    # Reject embedded table delimiters and controls in typed row text.
    if any(any(c in v for c in ('|','\n','\r','\t')) for row in cells for v in row):
        raise _invalid()
    headers = [header(data,f) for f in fields]
    if blocks is not None:
        if condition: blocks.append(block('text',content=condition.rstrip()))
        if part.display in ('bar','line'):
            y=fields[1]
            unit='ریال' if y.endswith('_rial') else 'تومان' if y.endswith('_toman') else ''
            chart_headers=[headers[0],headers[1]+(' ('+unit+')' if unit and unit not in headers[1] else '')]
            blocks.append(chart(part.display,chart_headers,cells,[r[y] for r in rows]))
        else:
            blocks.append(block(part.display,headers=tuple(headers),rows=tuple(map(tuple,cells))))
        if coverage: blocks.append(block('text',content=coverage.strip()))
    if part.display in ('table','bar','line','collapsible','key_value'):
        headings = '| ' + ' | '.join(header(data,f) for f in fields) + ' |'
        divider = '| ' + ' | '.join('---' for _ in fields) + ' |'
        result = '\n'.join([headings, divider, *['| ' + ' | '.join(row) + ' |' for row in cells]])
    else:
        result = '\n'.join('- ' + '؛ '.join(row) for row in cells)
    return '\n' + condition + result + coverage + '\n'


def _numeric_field(data, field):
    if field in METRIC_FIELDS: return field != 'result_comparison'
    if data.get('source') in (QUERY_SOURCE, COMPUTE_SOURCE):
        return field_spec(data['entity'],field,CATALOG[data['entity']].relations).kind in ('money','integer')
    return field.endswith(('_rial','_toman'))


def _scalar_label(data, field, path):
    if field in row_fields(data):
        label=header(data,field)
        if field.endswith(('_rial','_toman')):
            unit='ریال' if field.endswith('_rial') else 'تومان'
            if unit not in label: label+=' ('+unit+')'
        if len(path)==3 and path[0]=='items':
            row=data['items'][path[1]]
            # Include only a visible typed row label when present, never an ID.
            if field!='alias' and 'alias' in row_fields(data) and 'alias' in row:
                label=_format_data(data,'alias',row['alias'])+' — '+label
        return label
    return {'count':'تعداد رکوردهای نتیجه','input_count':'تعداد رکوردهای ورودی',
            'total_balance_rial':'مجموع موجودی (ریال)','total_balance_toman':'مجموع موجودی (تومان)',
            'as_of':'تاریخ داده','total_matches':'تعداد رکوردهای منطبق',
            'offset':'موقعیت صفحه','limit':'حد صفحه','has_more':'صفحه بعد موجود است',
            'complete':'پوشش کامل','from':'ابتدای بازه','to':'انتهای بازه','note':'توضیح پوشش'}.get(field,field)


def validated_observation(obs, context, run, *, expected_id=None):
    """Immutable same-run presentation, not a fresh tool-use grant."""
    try:
        context.require_access(obs.scope, permissions=PERMISSION)
        if (obs.run_id!=run.run_id or obs.scope!=run.scope or obs.source not in BANK_DATA_SOURCES
                or (expected_id is not None and obs.observation_id!=expected_id)
                or obs.created_at<run.created_at or obs.created_at>datetime.now(timezone.utc)):
            raise _invalid()
        return (validate_compute_result(obs.data) if obs.source==COMPUTE_SOURCE else
                validate_query_result(obs.data) if obs.source==QUERY_SOURCE else validate_result(obs.data['entity'],obs.data))
    except (KeyError,TypeError,ValueError,AccessDenied):
        raise _invalid() from None


def render_response(text, observations, context, run, *, banking_enabled):
    """Return display text plus validated, scoped debug/provenance metadata.

    Plain replies are allowed only without banking evidence.
    Bound replies have a separate deterministic renderer: monetary values are
    never parsed from model prose. Tool-cache TTL is intentionally not a
    presentation deadline for immutable same-run MOCK observations.
    """
    context.require_access(run.scope, permissions=frozenset({'conversation.read'}))
    proposal = _parse(text)
    if proposal is None:
        bank_evidence = banking_enabled and any(o.source in BANK_DATA_SOURCES for o in observations.values())
        # Never accept a raw financial claim just because its number appears
        # somewhere in the observations (possibly on a different row).
        if banking_enabled and any(o.source==COMPUTE_SOURCE for o in observations.values()):
            raise _invalid()
        error = response_error(text, (o for o in observations.values() if o.source in BANK_DATA_SOURCES) if banking_enabled else ())
        if error:
            raise ProviderError(error)
        if bank_evidence:
            raise _invalid()
        return RenderedResponse(text, blocks=(block('text',content=text),))
    if not banking_enabled or context.environment != 'MOCK':
        raise _invalid()
    if proposal.kind == 'insufficient_data':
        content='اطلاعات کافی برای پاسخ معتبر به این درخواست در دسترس نیست. لطفاً درخواست خود را دقیق‌تر بیان کنید.'
        return RenderedResponse(content, proposal.model_dump(mode='json'), blocks=(block('text',content=content),))
    parts = _presentation_parts(proposal.parts)
    # Check original text for secrets before stripping presentation syntax.
    error = structural_error(''.join(p.text if isinstance(p, TextPart) else ' value ' for p in proposal.parts))
    if error:
        raise ProviderError(error)
    _literal_policy(parts)
    pieces = []
    data_cache = {}
    parents = []
    count = 0
    displayed = []
    blocks=[]
    inline=[]
    def flush():
        text=''.join(inline)
        inline.clear()
        if len(text)>16000: raise ProviderError('RESPONSE_LENGTH_EXCEEDED')
        if text.strip(): blocks.append(block('text',content=text))
    for part in parts:
        if isinstance(part, TextPart):
            if part.display=='text':
                pieces.append(part.text); inline.append(part.text)
            else:
                flush(); blocks.append(block(part.display,content=part.text))
                pieces.append('\n'+part.text+'\n')
            continue
        if isinstance(part, DividerPart):
            flush(); blocks.append(block('divider')); pieces.append('\n—\n')
            continue
        ref = part.ref
        try:
            obs = observations[ref.observation_id]
            if ref.observation_id not in data_cache:
                data_cache[ref.observation_id] = validated_observation(obs,context,run,expected_id=ref.observation_id)
            if isinstance(part, CollectionPart):
                flush()
                pieces.append(_collection(data_cache[ref.observation_id], part, run.original_request, displayed,blocks))
            else:
                field, value = _value(data_cache[ref.observation_id], ref.path)
                data=data_cache[ref.observation_id]
                formatted=_format_data(data,field,value)
                if part.display=='inline':
                    pieces.append(formatted); inline.append(formatted)
                else:
                    flush(); label=_scalar_label(data,field,ref.path)
                    if part.display=='progress':
                        if data.get('source')!=COMPUTE_SOURCE or field!='result_ratio' or value is None: raise _invalid()
                        blocks.append(progress(label,formatted,value))
                    else: blocks.append(block('metric',label=label,value=formatted))
                    pieces.append('\n'+label+': '+formatted+'\n')
                if len(ref.path)==3 and ref.path[0]=='items':
                    displayed.append(DisplayedRows(ref.observation_id, (ref.path[1],), (field,), False))
            if obs.producer_node_id not in parents:
                parents.append(obs.producer_node_id)
            count += 1
        except (KeyError, IndexError, TypeError, ValueError, ValidationError, AccessDenied):
            # Never reveal whether a rejected ID/path belonged to another owner.
            raise _invalid() from None
    if not count:
        raise _invalid()
    flush()
    content = ''.join(pieces)
    if len(content)>16000: raise ProviderError('RESPONSE_LENGTH_EXCEEDED')
    # Backend-owned coverage notice even for scalar bindings. Do not rely on
    # the model to disclose that data are historical, partial or paginated.
    notes=[]
    for data in data_cache.values():
        if data.get('source')==COMPUTE_SOURCE:
            note='محاسبه روی داده آزمایشی؛ تاریخ قدیمی‌ترین داده (شمسی UTC): '+jalali_display(data['as_of'])+'.'
            if data['operation'] not in ('ADD','SUBTRACT','MULTIPLY','DIVIDE','COMPARE'):
                note+=' تعداد رکوردهای ورودی: '+_format('count',data['input_count'])+'.'
            for ev in data['evidence']:
                if ev['entity']=='transactions':
                    note+=' محاسبه فقط روی نمونه محدود تراکنش‌هاست، نه صورت‌حساب کامل.'
                    if ev.get('effective'): note+=' بازه داده: '+jalali_display(ev['effective']['from'])+' تا '+jalali_display(ev['effective']['to'])+'.'
                    if ev['reason']=='PARTIAL_ACCESS_WINDOW': note+=' بخشی از بازه خارج از دسترسی است.'
                    if ev['reason']=='OUTSIDE_ACCESS_WINDOW': note+=' بازه خارج از دسترسی است؛ نبود داده معادل صفر واقعی نیست.'
                if ev['entity']!='transactions' and ev.get('effective'): note+=' بازه داده: '+jalali_display(ev['effective']['from'])+' تا '+jalali_display(ev['effective']['to'])+'.'
                if ev.get('undated_count'): note+=f" برای {ev['undated_count']} قسط تاریخ سررسید ثبت نشده است؛ تعلق آن‌ها به بازه زمانی قابل تعیین نیست."
                if ev['page_partial']: note+=' یکی از ورودی‌ها از صفحه محدود داده آمده است.'
            if not data['complete']: note+=' پوشش داده کامل نیست؛ نتیجه فقط بر مبنای داده‌های در دسترس است.'
            if data['rounded']: note+=' گرد کردن نیم به زوج اعمال شده (مبلغ به نزدیک‌ترین ریال و نسبت تا شش رقم اعشار).'
            if data['status']=='EMPTY': note+=' داده منطبق برای محاسبه وجود ندارد؛ این به معنی صفر واقعی نیست.'
            if data['status']=='INSUFFICIENT': note+=' منابع فرضی برای هدف کافی نیستند.'
            if data['status']=='UNDEFINED': note+=' نتیجه تقسیم بر صفر تعریف‌نشده است.'
            if data.get('allocation'):
                a=data['allocation']; money=lambda k:_format_data(data,'result_rial',a[k])
                note+=' طرح فرضی تخصیص، نه مجوز یا اجرای انتقال. هدف: '+money('target_rial')+'؛ تخصیص: '+money('total_allocated_rial')+'؛ کسری: '+money('shortfall_rial')+'؛ کارمزد فرضی کل: '+money('total_fee_rial')+'. فرض کارمزد هر منبع: '+money('fee_per_source_rial')+'؛ ذخیره هر منبع: '+money('reserve_per_source_rial')+'؛ سقف هر منبع: '+money('max_per_source_rial')+'؛ حداکثر منابع: '+_format('count',a['max_sources'])+'.'
            if note not in notes: notes.append(note)
            continue
        if data.get('source')!=QUERY_SOURCE:
            if data['entity']=='transactions' and not data['coverage']['complete']:
                note='نمونه محدود تراکنش‌ها؛ صورت‌حساب کامل نیست. بازه داده (شمسی UTC): '+jalali_display(data['coverage']['from'])+' تا '+jalali_display(data['coverage']['to'])+'.'
                if note not in notes: notes.append(note)
            continue
        page=data['page']; c=data['coverage']
        note='تاریخ داده آزمایشی (شمسی UTC): '+jalali_display(data['as_of'])+'.'
        if data['entity']=='transactions':
            note+=' نمونه محدود تراکنش‌ها؛ صورت‌حساب کامل نیست.'
            if c.get('effective'):
                note+=' بازه قابل نمایش: '+jalali_display(c['effective']['from'])+' تا '+jalali_display(c['effective']['to'])+'.'
            if c['reason']=='PARTIAL_ACCESS_WINDOW': note+=' بخشی از بازه درخواستی خارج از محدوده دسترسی است.'
            if c['reason']=='OUTSIDE_ACCESS_WINDOW': note+=' بازه درخواستی خارج از محدوده دسترسی است.'
        if data['entity']!='transactions' and c.get('effective'):
            note+=' بازه درخواستی: '+jalali_display(c['effective']['from'])+' تا '+jalali_display(c['effective']['to'])+'.'
        if c.get('undated_count'):
            note+=f" برای {c['undated_count']} قسط تاریخ سررسید ثبت نشده است؛ تعلق آن‌ها به بازه زمانی قابل تعیین نیست. وضعیت معوق و ترتیب زمانی فقط برای اقساط تاریخ‌دار مشخص است."
        if page['offset'] or page['has_more']:
            note+=' این صفحه شامل '+_format('count',data['count'])+' از '+_format('count',page['total_matches'])+' رکورد منطبق در داده‌های در دسترس است.'
        if note not in notes: notes.append(note)
    if notes:
        content=content.rstrip()+'\n\n'+'\n'.join(notes)
        blocks.extend(block('text',content=note) for note in notes)
    # Recheck the fully rendered text for sensitive labels, combined secret
    # patterns and length. Do not feed renderer-owned values through the old
    # ambiguous prose-number parser again.
    error = structural_error(content)
    if error:
        raise ProviderError(error)
    if len(blocks)>256: raise ProviderError('RESPONSE_LENGTH_EXCEEDED')
    return RenderedResponse(content, proposal.model_dump(mode='json'), tuple(parents), count, tuple(displayed),tuple(blocks))
