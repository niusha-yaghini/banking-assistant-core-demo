"""Validated proposals and deterministic event continuation. No banking effects.

A proposal never chooses an executable callback. The only registered handlers
are collection acknowledgement and agent reentry. Input values are untrusted.
"""
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from types import MappingProxyType
from uuid import uuid4
from pydantic import Field, JsonValue, ValidationError, model_validator
from ..contracts import (Contract, Identifier, InteractionSpec, InteractionBlock,
    InteractionOption, InteractionField, NonNegativeInt, ExecutionOwner)
from app.v3.domain.security.synthetic_text import safe_text, safe_stored_assistant
from app.v3.application.ports.storage import VersionConflict
from app.v3.application.ports.llm import ProviderError
from .values import InvalidInteraction, validate_field_value

TTL = timedelta(minutes=30)
NOTICE = 'این تعامل صرفاً آزمایشی است؛ هیچ عملیات یا تأیید مالی انجام نمی‌شود.'
PROMPT = ('\nFor clarification before financial reads, optional final JSON: {"kind":"interaction","spec":{"kind":"single_select","prompt":"question","options":["A","B"],"continuation":"agent"}}. '
          'Kinds: single_select,multi_select,action_buttons,form,text_input,amount_input,date_input,date_range_input. '
          'Forms/inputs use fields:[{label,kind:text|amount|date|date_range,required:true,unit:IRR|TOMAN (amount only)}]. '
          'collect only records nonfinancial input; agent resumes analysis. No secrets, financial confirmation, account options or execution.')

class InteractionProposal(Contract):
    kind: Literal['interaction']
    spec: InteractionSpec

class EventBody(Contract):
    client_event_id: Identifier
    expected_version: NonNegativeInt
    revision: NonNegativeInt
    action: Literal['submit', 'cancel', 'revise'] = 'submit'
    selected: Annotated[tuple[Identifier, ...], Field(max_length=12)] = ()
    values: Annotated[dict[Identifier, JsonValue], Field(max_length=6)] = Field(default_factory=dict)
    clear_fields: Annotated[tuple[Identifier,...],Field(max_length=6)] = ()

    @model_validator(mode='after')
    def shape(self):
        if (len(set(self.selected)) != len(self.selected) or len(set(self.clear_fields))!=len(self.clear_fields)
                or set(self.clear_fields)&self.values.keys()
                or (self.action == 'cancel' and (self.selected or self.values or self.clear_fields))):
            raise ValueError('Invalid event shape')
        return self

@dataclass(frozen=True)
class Continuation:
    owner: ExecutionOwner
    request: str
    display: str
    acknowledgement: str | None = None
    next_block: InteractionBlock | None = None


def _strict_json(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result: raise ValueError('Duplicate JSON key')
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Invalid number')))


def proposal(raw, *, allowed, observations, context, run):
    """Return None for other response protocols; fail closed on interaction JSON."""
    if not isinstance(raw,str): return None
    raw=raw.strip()
    if not raw.startswith(('{','```')): return None
    if len(raw)>32000: raise ProviderError('RESPONSE_LENGTH_EXCEEDED')
    if raw.startswith('```'):
        match=re.fullmatch(r'```(?:json)?[ \t]*\r?\n(.*?)\r?\n```',raw,re.S|re.I)
        if not match: return None
        raw=match[1]
    try:
        candidate = _strict_json(raw)
    except (ValueError, RecursionError):
        return None  # Existing response parser handles malformed JSON.
    if not isinstance(candidate, dict) or candidate.get('kind') != 'interaction':
        return None
    from app.v3.domain.queries.catalog import BANK_DATA_SOURCES
    if (not allowed or context.environment != 'MOCK' or
            any(o.source in BANK_DATA_SOURCES for o in observations.values())):
        raise ProviderError('INVALID_RESPONSE_BINDING')
    context.require_access(run.scope, permissions=frozenset({'conversation.write'}))
    try:
        spec = InteractionProposal.model_validate(candidate).spec
        now = datetime.now(timezone.utc)
        return InteractionBlock(interaction_id=uuid4().hex, kind=spec.kind, prompt=spec.prompt,
            options=tuple(InteractionOption(option_id=uuid4().hex,label=o) for o in spec.options),
            fields=tuple(InteractionField(field_id=uuid4().hex, **f.model_dump()) for f in spec.fields),
            continuation=spec.continuation, expires_at=now+TTL)
    except (ValidationError, ValueError, RecursionError):
        raise ProviderError('INVALID_RESPONSE_BINDING') from None


def historical_text(block):
    """Keep visible choices in history and fallback; never expose internal IDs."""
    return '\n'.join([block.prompt, *(o.label for o in block.options), *(f.label for f in block.fields), NOTICE])


def fingerprint(interaction_id, body):
    # Ignore expected conversation version for retries of an accepted event.
    # Include revision and all semantic values; changed payload is a conflict.
    value = [interaction_id, body.model_dump(mode='json',exclude={'expected_version','client_event_id'})]
    return hashlib.sha256(json.dumps(value, sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()).hexdigest()


def _collect(original, display):
    return Continuation(ExecutionOwner.BACKEND,display,display,'ورودی آزمایشی شما ثبت شد. هیچ عملیات مالی انجام نشده است.')


def _agent(original, display):
    # The originating user goal is always preserved, even if history is trimmed.
    return Continuation(ExecutionOwner.AGENT, original+'\nپاسخ کاربر به تعامل ساختاریافته:\n'+display,display)

HANDLERS=MappingProxyType({'collect':_collect,'agent':_agent})


def resolve(block, body, original, now):
    """Pure, bounded validation/dispatch; repository enforces scope & pending state."""
    if block.revision!=body.revision or block.expires_at<=now:
        raise VersionConflict('STALE_INTERACTION')
    if body.action=='cancel':
        display='لغو تعامل آزمایشی'
        return Continuation(ExecutionOwner.BACKEND,display,display,'تعامل لغو شد. هیچ عملیات مالی انجام نشده است.')
    lines=[]
    if block.options:
        allowed={o.option_id:o.label for o in block.options}
        if (body.action=='revise' or body.clear_fields or body.values or not body.selected or not set(body.selected)<=allowed.keys() or
                (block.kind!='multi_select' and len(body.selected)!=1)):
            raise InvalidInteraction('Invalid selection')
        # Preserve displayed order; never trust client labels or order.
        lines=[o.label for o in block.options if o.option_id in body.selected]
    else:
        fields={f.field_id:f for f in block.fields}
        if body.selected or not (set(body.values)|set(body.clear_fields))<=fields.keys():
            raise InvalidInteraction('Invalid form fields')
        # Explicit CLEAR differs from omission (KEEP). SET is typed and bounded.
        merged=dict(block.draft_values)
        for key in body.clear_fields: merged.pop(key,None)
        for key,value in body.values.items():
            validate_field_value(fields[key],value)
            merged[key]=value
        for field in block.fields:
            if field.field_id not in merged:
                if body.action=='submit' and field.required: raise InvalidInteraction('Missing required field')
                continue
            lines.append(field.label+': '+validate_field_value(field,merged[field.field_id]))
        if body.action=='revise':
            if merged==block.draft_values or block.revision>=24:
                raise InvalidInteraction('No draft change or revision budget exhausted')
            revised=InteractionBlock.model_validate({**block.model_dump(), 'interaction_id':uuid4().hex,
                'revision':block.revision+1,'draft_values':merged})
            display='اصلاح پیش‌نویس آزمایشی:\n'+block.prompt+('\n'+'\n'.join(lines) if lines else '')
            if not safe_stored_assistant(display): raise InvalidInteraction('Unsafe draft')
            return Continuation(ExecutionOwner.BACKEND,original,display,'پیش‌نویس آزمایشی به‌روز شد؛ هنوز نهایی یا اجرا نشده است.',revised)
        if not lines: raise InvalidInteraction('Empty form')
    display=block.prompt+'\n'+'\n'.join(lines)
    result=HANDLERS[block.continuation](original,display)
    if not safe_stored_assistant(display) or not safe_stored_assistant(result.request) or len(result.request)>16000:
        raise InvalidInteraction('Unsafe continuation')
    return result
