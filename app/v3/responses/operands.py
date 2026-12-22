"""Bounded user-supplied monetary operands, not a natural-language router.

The model identifies an exact phrase from the current user request. Backend
parses it, checks the unit, and performs comparisons with integer arithmetic.
No model-supplied computed amount is accepted. Missing unit in an otherwise
unambiguous spoken threshold uses the MOCK product's default toman.
"""
import re
from decimal import InvalidOperation

from app.v3.application.ports.llm import ProviderError
from app.v3.domain.security.synthetic_text import _decimal_text, _money_expression

_WORDS = {
    'صفر': 0, 'یک': 1, 'دو': 2, 'سه': 3, 'چهار': 4, 'پنج': 5,
    'شش': 6, 'هفت': 7, 'هشت': 8, 'نه': 9, 'ده': 10, 'یازده': 11,
    'دوازده': 12, 'سیزده': 13, 'چهارده': 14, 'پانزده': 15,
    'شانزده': 16, 'هفده': 17, 'هجده': 18, 'نوزده': 19, 'بیست': 20,
    'سی': 30, 'چهل': 40, 'پنجاه': 50, 'شصت': 60, 'هفتاد': 70,
    'هشتاد': 80, 'نود': 90, 'صد': 100, 'یکصد': 100, 'دویست': 200,
    'سیصد': 300, 'چهارصد': 400, 'پانصد': 500, 'ششصد': 600,
    'هفتصد': 700, 'هشتصد': 800, 'نهصد': 900,
}
_SCALES = {'هزار': 1000, 'میلیون': 1000000, 'میلیارد': 1000000000}
_UNIT = re.compile(r'(?<!\w)(ریال|تومان|تومن)(?!\w)')


def _normalize(value):
    return ' '.join(_decimal_text(value).replace('ي','ی').replace('ك','ک').split())


def _words_amount(value):
    tokens = value.split()
    if not tokens or len(tokens) > 24 or tokens[0] == 'و' or tokens[-1] == 'و':
        raise ValueError()
    total = group = 0
    last_scale = 10**12
    last_word = 1000
    join = False
    previous_scale = False
    for token in tokens:
        if token == 'و':
            if join:
                raise ValueError()
            join = True
            continue
        if token in _SCALES:
            scale = _SCALES[token]
            if join or previous_scale or not 0 < group < 1000 or scale >= last_scale:
                raise ValueError()
            total += group * scale
            group = 0
            last_scale = scale
            last_word = 1000
            previous_scale = True
            continue
        number = _WORDS[token]
        if (group or previous_scale) and not join:
            raise ValueError()
        if number == 0 and len(tokens) != 1:
            raise ValueError()
        if number >= last_word or (last_word < 100 and not (last_word >= 20 and last_word % 10 == 0 and number < 10)):
            raise ValueError()
        group += number
        last_word = number
        join = False
        previous_scale = False
    return total + group


def monetary_operand(phrase, request, field):
    try:
        phrase = _normalize(phrase)
        request = _normalize(request)
        # Exact source span, not a model-created expression or a substring of
        # another numeral. Whitespace/digit normalization is deterministic.
        match = re.search(r'(?<!\w)' + re.escape(phrase) + r'(?!\w)', request)
        if not phrase or not match:
            raise ValueError()
        suffix = re.search(r'\s+(ریال|تومان|تومن)$', phrase)
        if suffix:
            unit = suffix[1]
            expression = phrase[:suffix.start()]
        else:
            expression = phrase
            units = {'تومان' if m == 'تومن' else m for m in _UNIT.findall(request)}
            if len(units) > 1:
                raise ValueError()
            unit = next(iter(units), 'تومان')
        unit = 'تومان' if unit == 'تومن' else unit
        if not field.endswith('_rial' if unit == 'ریال' else '_toman'):
            raise ValueError()
        # Reject a model-selected partial phrase, such as 'پنجاه' from
        # 'پنجاه میلیون' or a trailing component of a compound amount.
        before = request[:match.start()].rstrip().split()
        after = request[match.end():].lstrip().split()
        before = [t.strip('،,؛;:.!?؟()') for t in before]
        after = [t.strip('،,؛;:.!?؟()') for t in after]
        def number_token(token):
            return token in _SCALES or token in _WORDS or token.isdecimal()
        if before and (number_token(before[-1]) or
                       (before[-1] == 'و' and len(before)>1 and number_token(before[-2]))):
            raise ValueError()
        if after and (number_token(after[0]) or
                      (after[0] == 'و' and len(after) > 1 and number_token(after[1]))):
            raise ValueError()
        amount = (_money_expression(expression) if any(c.isdecimal() for c in expression)
                  else _words_amount(expression))
        if amount != int(amount) or not 0 <= amount <= 10**18:
            raise ValueError()
        return int(amount)
    except (ValueError, KeyError, TypeError, InvalidOperation, OverflowError):
        raise ProviderError('INVALID_RESPONSE_BINDING') from None
