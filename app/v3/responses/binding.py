"""M04 typed final-response binding, deliberately not a full response engine.

The model may arrange prose and select approved scalar observation fields. It
cannot supply a value, a currency conversion, an executable expression, a
customer identifier, or an arbitrary path. A binding presents the immutable
snapshot read in this run; it is not permission to reuse expired data for a
new tool call or financial operation.
"""
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import Field, ValidationError

from ..banking.contracts import validate_result
from ..banking.fixtures import PERMISSION
from ..contracts import Contract, ValueReference
from ..intelligence.provider import ProviderError
from ..security.context import AccessDenied
from ..security.synthetic_text import structural_error, response_error, safe_text, _decimal_text


class TextPart(Contract):
    text: Annotated[str, Field(strict=True, min_length=1, max_length=4000)]


class ReferencePart(Contract):
    ref: ValueReference


class BoundResponse(Contract):
    kind: Literal['bound_response']
    parts: Annotated[list[TextPart | ReferencePart], Field(min_length=1, max_length=120)]


@dataclass(frozen=True)
class RenderedResponse:
    content: str
    proposal: dict | None = None
    observation_nodes: tuple[str, ...] = ()
    binding_count: int = 0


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
_LABELS = {'ACTIVE': 'فعال', 'PAID': 'پرداخت‌شده', 'OVERDUE': 'معوق',
           'UNPAID': 'پرداخت‌نشده', 'CREDIT': 'واریز', 'DEBIT': 'برداشت'}
_FA_DIGITS = str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹')
_CURRENCY = re.compile(r'(?<!\w)(?:ریال|تومان|تومن|IRR|IRT)(?!\w)', re.I)
_INTERNAL_ID = re.compile(r'\b(?:acct|loan|card|txn|inst)-[0-9a-f]{16}-', re.I)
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


def _value(data, path):
    entity = data['entity']
    if len(path) == 1 and path[0] in ('count', 'as_of'):
        return path[0], data[path[0]]
    if len(path) == 2 and path[0] == 'summary' and entity == 'accounts' and path[1] in _SUMMARY_FIELDS:
        return path[1], data['summary'][path[1]]
    if len(path) == 2 and path[0] == 'coverage' and entity == 'transactions' and path[1] in _COVERAGE_FIELDS:
        return path[1], data['coverage'][path[1]]
    if (len(path) == 3 and path[0] == 'items' and type(path[1]) is int
            and 0 <= path[1] < len(data['items']) and path[2] in _ROW_FIELDS[entity]):
        return path[2], data['items'][path[1]][path[2]]
    raise _invalid()


def _format(field, value):
    if field.endswith(('_rial', '_toman')):
        if type(value) is not int or value < 0:
            raise _invalid()
        unit = 'ریال' if field.endswith('_rial') else 'تومان'
        return f'{value:,}'.replace(',', '٬').translate(_FA_DIGITS) + ' ' + unit
    if field == 'count':
        if type(value) is not int or value < 0:
            raise _invalid()
        return str(value).translate(_FA_DIGITS)
    if field == 'complete':
        if type(value) is not bool:
            raise _invalid()
        return 'بله' if value else 'خیر'
    if field in ('status', 'direction'):
        return _LABELS[value]
    if field in ('date', 'due_date', 'as_of', 'from', 'to'):
        # ISO date is supplied by the backend, not an inferred calendar conversion.
        return value
    if not isinstance(value, str) or not safe_text(value) or _INTERNAL_ID.search(value):
        raise _invalid()
    return value


def render_response(text, observations, context, run, *, banking_enabled):
    """Return display text plus validated, scoped debug/provenance metadata.

    Plain replies retain the existing strict validator for compatibility.
    Bound replies have a separate deterministic renderer: monetary values are
    never parsed from model prose. Tool-cache TTL is intentionally not a
    presentation deadline for immutable same-run MOCK observations.
    """
    context.require_access(run.scope, permissions=frozenset({'conversation.read'}))
    proposal = _parse(text)
    if proposal is None:
        error = response_error(text, observations.values() if banking_enabled else ())
        if error:
            raise ProviderError(error)
        return RenderedResponse(text)
    if not banking_enabled or context.environment != 'MOCK':
        raise _invalid()
    _literal_policy(proposal.parts)
    pieces = []
    data_cache = {}
    parents = []
    count = 0
    for part in proposal.parts:
        if isinstance(part, TextPart):
            pieces.append(part.text)
            continue
        ref = part.ref
        try:
            obs = observations[ref.observation_id]
            context.require_access(obs.scope, permissions=PERMISSION)
            if (obs.run_id != run.run_id or obs.scope != run.scope or obs.source != 'mock-banking-v1'
                    or obs.created_at < run.created_at or obs.created_at > datetime.now(timezone.utc)):
                raise _invalid()
            if ref.observation_id not in data_cache:
                data_cache[ref.observation_id] = validate_result(obs.data['entity'], obs.data)
            field, value = _value(data_cache[ref.observation_id], ref.path)
            pieces.append(_format(field, value))
            if obs.producer_node_id not in parents:
                parents.append(obs.producer_node_id)
            count += 1
        except (KeyError, IndexError, TypeError, ValueError, ValidationError, AccessDenied):
            # Never reveal whether a rejected ID/path belonged to another owner.
            raise _invalid() from None
    if not count:
        raise _invalid()
    content = ''.join(pieces)
    # Recheck the fully rendered text for sensitive labels, combined secret
    # patterns and length. Do not feed renderer-owned values through the old
    # ambiguous prose-number parser again.
    error = structural_error(content)
    if error:
        raise ProviderError(error)
    return RenderedResponse(content, proposal.model_dump(mode='json'), tuple(parents), count)
