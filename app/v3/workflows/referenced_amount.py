"""Resolve a bank-derived amount slot from an explicit, bounded ratio phrase.

Only called AFTER a model-selected transfer. The bank directory is scoped and
read under the same lock as draft preparation; model arithmetic and model unit
claims are never used as proof. No intent routing or execution authority here.
"""
import re
from fractions import Fraction

from app.v3.application.ports.llm import ProviderError
from app.v3.domain.financial.domain import MAX_AMOUNT_RIAL
from ..responses.operands import _WORDS
from ..computation.references import exact_user_operand
from app.v3.domain.financial.transfer_slots import alias_variants, matching_aliases, _AMBIGUOUS, _MONEY

_RATIOS = {'نصف': Fraction(1, 2), 'نیم': Fraction(1, 2), 'یک دوم': Fraction(1, 2),
           'یک سوم': Fraction(1, 3), 'دو سوم': Fraction(2, 3),
           'یک چهارم': Fraction(1, 4), 'ربع': Fraction(1, 4),
           'سه چهارم': Fraction(3, 4)}
_WORD = r'(?:' + '|'.join(sorted(_WORDS,key=len,reverse=True)) + ')'
_PERCENT = r'(?:\d{1,3}(?:[.٫]\d{1,6})?|'+_WORD+r'(?:\s+و\s+'+_WORD+r'){0,2})(?:\s+درصد|\s*[%٪])'
_RATIO = re.compile(r'(?<![\w.٫])(?P<ratio>' + '|'.join(_RATIOS) + '|' + _PERCENT + r')\s+')
_LOAN_PREFIX = re.compile(r'^(?:مانده بدهی\s+|مانده\s+|بدهی\s+|مبلغ مانده\s+)?')
_ACCOUNT_PREFIX = re.compile(r'^(?:موجودی|مانده موجودی)\s+')
# A ratio amount must end before a transfer clause or be the entire amount
# phrase. Do not accept a prefix of another named entity or an expression
# with extra arithmetic/conditions.
_END = re.compile(r'^(?:$|\s*(?:[،.!؟]|(?:را|رو|از|به|تو|داخل|منتقل|انتقال|واریز|بریز|بفرست|کارت به کارت)(?!\w)))')


def ground_referenced_amount(request, text, rows, *, continuation=False):
    from app.v3.domain.financial.aliases import alias_key
    text = alias_key(text)
    phrase = alias_key(request.amount_phrase) if request.amount_phrase else ''
    marks = [m for m in _RATIO.finditer(text)
             if re.match(r'(?:وام|مانده|بدهی|مبلغ مانده|موجودی)(?!\w)', text[m.end():])]
    if not marks:
        return request
    # Restrict the fallback to a single explicit ratio transfer amount. A
    # copied phrase can also be used in a single transfer or amount revision.
    # Multiple/conditional goals require a richer plan, not a guessed amount.
    if len(marks) != 1 or _AMBIGUOUS.search(text) or re.search(r'(?<!\w)(?:و سپس|بعدش|سپس|و بعد|به علاوه|منهای|به اضافه)(?!\w)', text):
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    mark = marks[0]
    ratio_text = mark['ratio']
    ratio = _RATIOS.get(ratio_text)
    if ratio is None:
        scalar = exact_user_operand({'phrase':ratio_text,'unit':'PERCENT'}, text)
        ratio = Fraction(scalar.numerator,scalar.denominator)
    if not 0 < ratio <= 1:
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    remainder = text[mark.end():]
    candidates = []
    for entity, prefix, field in (('loans', _LOAN_PREFIX, 'remaining_debt_rial'),
                                  ('accounts', _ACCOUNT_PREFIX, 'balance_rial')):
        prefix_match = prefix.match(remainder)
        if not prefix_match:
            continue
        after = remainder[prefix_match.end():]
        for item in rows[entity]:
            for variant in alias_variants(item['alias']):
                if after.startswith(variant) and _END.match(after[len(variant):]):
                    if len(matching_aliases(rows[entity], variant)) == 1:
                        candidates.append((mark.end()+prefix_match.end()+len(variant), entity, item[field]))
    if not candidates:
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    end = max(c[0] for c in candidates)
    matches = {(entity, amount) for stop, entity, amount in candidates if stop == end}
    if len(matches) != 1:
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    # Other monetary literals must not be silently overwritten by a ratio.
    outside = text[:mark.start()] + ' ' + text[end:]
    if any(_MONEY.finditer(outside)) or re.search(r'(?<!\w)(?:تومان|تومن|تمن|ریال)(?!\w)', outside):
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    explicit = text[mark.start():end]
    # Guard against using an incidental ratio from another clause. Accept an
    # exact model-copied amount phrase, a conventional leading amount phrase,
    # or a bounded standalone amount revision. The leading case also repairs
    # legacy read->transfer calls that lost their amount provenance.
    before = text[:mark.start()].strip()
    after = text[end:].strip()
    copied = phrase in (explicit, 'به اندازه '+explicit, 'به میزان '+explicit)
    leading = before in ('', 'به اندازه', 'به میزان', 'مبلغ', 'لطفا به اندازه', 'لطفاً به اندازه')
    standalone = continuation and not after and leading
    if not (copied or (leading and re.match(r'(?:از|به|تو|داخل|را|رو|منتقل|انتقال|واریز|بریز|بفرست)(?!\w)', after)) or standalone):
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    _, base = next(iter(matches))
    value = base * ratio
    # Existing MOCK ledger is exact whole-toman; never silently round.
    if value.denominator != 1 or not 0 < value <= MAX_AMOUNT_RIAL or value.numerator % 10:
        raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
    return request.model_copy(update={'amount': value.numerator, 'scale': None, 'unit': 'IRR', 'amount_phrase': explicit})
