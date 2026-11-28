"""Deterministic source grounding for the supported read-only requests."""
import re
from dataclasses import dataclass

from tools.niusha_mvp.prepare import normalize

from .contracts import NLUResult, TaskCandidate


class RoutingError(ValueError):
    def __init__(self, outcome: str):
        self.outcome = outcome


BOUNDARY = re.compile(r"[،؛.؟!?]+|\s+و\s+|\s+بعد(?:ش)?\s+")
HISTORY = re.compile(r"(?:آخرین|اخیر|قبلی|تازه[‌ ]?ترین).{0,45}(?:تراکنش|معامله|انتقال|پول|پرداخت|واریز)|"
                     r"(?:سوابق|تاریخچه|ریز)[‌ ]*(?:تراکنش|پرداخت|انتقال)")
BALANCE = re.compile(r"موجودی|مانده|بالانس|balance|(?:چقد(?:ر)?|چند).{0,60}(?:پول|ریال|تومن|تومان).{0,24}(?:دار|تو|مونده)|"
                     r"پول.{0,30}(?:حساب|کارت).{0,25}(?:دار|مونده)|"
                     r"پول\s+(?:تو|در)\s+(?:حساب|کارت)\w*\s+چقد|"
                     r"(?:حساب|کارت)\w*\s+چقد\w*\s+پول\s+دار|"
                     r"(?:چقد(?:ر)?|چند).{0,35}(?:حساب|کارت).{0,20}(?:مونده|مانده|دارم)")
OUT_OF_SCOPE = re.compile(r"\bوام(?:م)?\b|قبض|مسدود|برداشت نقدی|شارژ حساب|ثبت سفارش")
UNSUPPORTED = re.compile(
    r"بفرست|بریز|جابه[‌ ]?جا کن|انتقال (?:بده|کن|انجام بده)|"
    r"(?:کارت[‌ ]?به[‌ ]?کارت|حساب[‌ ]?به[‌ ]?حساب) کن|بزن|" + OUT_OF_SCOPE.pattern)
UNSAFE_CONTEXT = re.compile(r"«|»|(?:^|\s)(?:فرض کن|مثلا|اگر|اگه|هیچ کاری|نکن|نده|نگو)(?:\s|$)")
SCOPE_KIND = re.compile(r"(کارت|حساب)(?!\s*[‌ ]?به)")
ORDINALS = {"اول": 1, "دوم": 2, "سوم": 3}
ORDINAL_WORD = r"(اول|دوم|سوم)(?:ی|م|مونه|مون)?(?![\w‌])"
COLLECTIVE = re.compile(r"(?:همه(?:[ٔ‌ی]*)?|تمام)\s+(?:حساب|کارت)")
EXPLICIT_COMPOUND_BALANCE = re.compile(
    r"(?:الان\s+)?(?:چقد(?:ر)?\s+پول\s+(?:تو(?:ی)?|در)\s+"
    r"(?:کارتم(?:ه|\s+(?:هست|دارم))|حسابم(?:ه|\s+(?:هست|دارم)))"
    r"|موجودی\s+(?:کارتم|حسابم|(?:کارت|حساب)\s+من)\s+چقدر?ه)"
)


@dataclass(frozen=True)
class ReadPlan:
    tasks: tuple[TaskCandidate, ...]
    needs_clarification: bool = False


def parse_tasks(text: str, result: NLUResult) -> tuple[TaskCandidate, ...]:
    return parse_read_plan(text, result).tasks


def parse_read_plan(text: str, result: NLUResult) -> ReadPlan:
    normalized, alignment = normalize(text)
    if normalized != result.normalized_text:
        raise RoutingError("UNAVAILABLE")
    if UNSUPPORTED.search(normalized) or UNSAFE_CONTEXT.search(normalized):
        raise RoutingError("UNSUPPORTED")
    candidates = []
    unresolved = []
    boundaries = [(m.start(), m.end()) for m in BOUNDARY.finditer(normalized)]
    starts = [0, *(end for _, end in boundaries)]
    ends = [*(start for start, _ in boundaries), len(normalized)]
    has_history_clause = any(HISTORY.search(normalized[a:b]) and not BALANCE.search(normalized[a:b])
                             for a, b in zip(starts, ends))
    for a, b in zip(starts, ends):
        part = normalized[a:b].strip()
        if not part:
            continue
        a += len(normalized[a:b]) - len(normalized[a:b].lstrip())
        b = a + len(part)
        history, balance = bool(HISTORY.search(part)), bool(BALANCE.search(part))
        if history and balance:
            unresolved.append("CLARIFICATION_REQUIRED")
            continue
        if not history and not balance:
            if re.search(r"فهرست|لیست|کارتامو نشون|حسابامو نشون", part):
                unresolved.append("UNSUPPORTED")
            continue
        intent = "ACCOUNT_CARD_INQUIRY" if history else "BALANCE_INQUIRY"
        explicit_balance = (balance and has_history_clause
                            and "ACCOUNT_CARD_INQUIRY" in result.predicted_capabilities
                            and EXPLICIT_COMPOUND_BALANCE.fullmatch(part))
        if intent not in result.predicted_capabilities and not explicit_balance:
            unresolved.append("CLARIFICATION_REQUIRED")
            continue
        original_span = (alignment[a][0], alignment[b - 1][1])
        local = [e for e in result.entities if a <= e.normalized_span[0] < e.normalized_span[1] <= b]
        scope_words = {m.group() for m in SCOPE_KIND.finditer(part)}
        if len(scope_words) > 1:
            unresolved.append("CLARIFICATION_REQUIRED")
            continue
        kind = None if not scope_words else ("card" if "کارت" in scope_words else "account")
        if balance and COLLECTIVE.search(part):
            unresolved.append("COLLECTIVE_BALANCE")
            continue
        ordinal = re.search(rf"(?:کارت|حساب)\s+{ORDINAL_WORD}", part) if balance else None
        # Neural entity values are evidence only. Named resources must be resolved by banking.
        hints = {normalized[slice(*entity.normalized_span)] for entity in local
                 if entity.entity_type in {"SOURCE_CARD", "SOURCE_ACCOUNT"}} - {
                     "کارت", "کارتم", "کارتمه", "حساب", "حسابم", "حسابمه"}
        if len(hints) > 1:
            unresolved.append("CLARIFICATION_REQUIRED")
            continue
        hint = next(iter(hints), None)
        explicit = re.search(r"(?:کارت|حساب)\s+([\w‌-]+)", part)
        if explicit and explicit[1] not in {"من", "خودم", "چقدر", "چقد", "چند", "پول",
                                             "را", "رو", "چی", "بود", "هست", "دارم", "به"}:
            hint = hint or explicit[1]
        if ordinal:
            hint = None
        candidates.append(TaskCandidate(
            candidate_id=f"t{len(candidates) + 1}", intent=intent,
            task_type="RECENT_TRANSACTION_INQUIRY" if history else "BALANCE_INQUIRY",
            expected_operation="get_recent_transactions" if history else "get_balance",
            source_span=original_span, requested_order=len(candidates) + 1,
            entity_ids=tuple(e.entity_id for e in local), resource_kind=kind, resource_hint=hint,
            resource_ordinal=ORDINALS[ordinal[1]] if ordinal else None))
    if not candidates:
        if unresolved:
            raise RoutingError(unresolved[0])
        if {"BALANCE_INQUIRY", "ACCOUNT_CARD_INQUIRY"}.intersection(result.predicted_capabilities):
            raise RoutingError("CLARIFICATION_REQUIRED")
        raise RoutingError("UNSUPPORTED")
    return ReadPlan(tuple(candidates), bool(unresolved))
