"""Conservative synthetic-only text policy; not comprehensive DLP or fact checking."""
import re
import unicodedata
from decimal import Decimal, InvalidOperation, localcontext


def _decimal_text(text):
    normalized=''.join(c for c in unicodedata.normalize('NFKC',text) if unicodedata.category(c)!='Cf')
    return ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in normalized)


_SECRET = re.compile(r'(?:password|passwd|secret|token|otp|pin|cvv2|رمز(?:\s*عبور)?|کد\s*ت[اأ]یید)\s*[:=]|\b(?:postgres(?:ql)?|redis|https?)://[^\s/@:]+:[^\s/@]+@|-----BEGIN [A-Z ]*PRIVATE KEY-----|\b[0-9a-f]{24,}\b|\b(?:sk-[a-z0-9_-]{12,}|eyJ[a-z0-9_-]+\.[a-z0-9_-]+\.[a-z0-9_-]+)\b',re.I)
_INTERNAL_BANK_REF = re.compile(r'\b(?:acct|loan|card|txn|inst|recipient|destination|method|policy|payment)-[0-9a-f]{16}-[a-z0-9_-]+',re.I)
_INTERNAL_QUERY_CURSOR = re.compile(r'(?<![A-Za-z0-9_])\d{1,4}\.[A-Za-z0-9_-]{22}(?![A-Za-z0-9_-])')
_LONG = re.compile(r'\d(?:[\s\-.,/٬٫،]*\d){3,}')
_GROUPED_NUMBER = re.compile(r'(?<!\d)\d{1,3}(?:[ ,٬،.]\d{3})+(?!\d)|(?<!\d)\d{4,}(?!\d)')
_DATE = re.compile(r'(?<!\d)\d{4}[-/]\d{2}[-/]\d{2}(?!\d)')
# Financial notation, not an intent classifier. The unit and scale must be
# explicit. Bound token/group/compound sizes so parsing is predictable.
_NUMBER = r'\d{1,20}(?:[,٬،.٫ ]\d{1,20}){0,6}'
_PART = _NUMBER + r'\s*(?:هزار|میلیون|میلیارد)?'
_MONEY = re.compile(r'(?<![\d.,٬٫،])(?P<expression>'+_PART+r'(?:\s+و\s+'+_PART+r'){0,2})\s*(?P<unit>تومان|تومن|ریال)(?!\w)')
_MONEY_PART = re.compile(r'(?P<number>'+_NUMBER+r')\s*(?P<scale>هزار|میلیون|میلیارد)?')
_SCALES = {None:1,'هزار':1000,'میلیون':1000000,'میلیارد':1000000000}
_REASONING_TAG = re.compile(r'<\s*/?\s*(?:think|thinking|analysis|reasoning)\b',re.I)
_SENSITIVE_NUMBER = re.compile(r'(?:شماره\s*(?:کارت|شبا|حساب)|کد\s*(?:ت[اأ]یید|ملی)|رمز|OTP|PIN|CVV2)\s*[:=]?\s*(?:\*+\s*)?\d(?:[\s\-.,/٬٫،]*\d){3,}',re.I)


def _guard_text(text):
    # Strip ordinary Markdown emphasis/code delimiters for validation only;
    # retain the original accepted text for display and storage.
    return _decimal_text(text).replace('*','').replace('`','').replace('__','')


def _money_decimal(number,scale):
    # Interpret one decimal dot in a scaled amount as decimal notation;
    # otherwise accept only valid thousands groups. Arabic decimal separator
    # is always decimal. Do not silently drop malformed grouping characters.
    if len(number)>64: raise ValueError('Number too large')
    if '٫' in number:
        whole,frac=number.split('٫',1)
    elif number.count('.')==1 and (scale or len(number.rsplit('.',1)[1])!=3):
        whole,frac=number.split('.',1)
    else:
        whole,frac=number,''
    if frac and not frac.isdecimal(): raise ValueError('Invalid decimal')
    if not whole.isdecimal():
        if not re.fullmatch(r'\d{1,3}(?:[,٬،. ]\d{3})+',whole):
            raise ValueError('Invalid grouping')
        whole=re.sub(r'[,٬،. ]','',whole)
    with localcontext() as ctx:
        ctx.prec=80
        return Decimal(whole+('.'+frac if frac else ''))*_SCALES[scale]


def _money_expression(expression):
    # ۱ میلیارد و ۱۷۰ میلیون ریال is a notation of a single amount,
    # not permission for arbitrary aggregation of unrelated observations.
    components=re.split(r'\s+و\s+',expression.strip())
    total=Decimal(0);previous=None
    with localcontext() as ctx:
        ctx.prec=80
        for component in components:
            match=_MONEY_PART.fullmatch(component.strip())
            if not match: raise ValueError('Invalid amount')
            scale=_SCALES[match['scale']]
            if previous is not None and scale>=previous:
                raise ValueError('Ambiguous compound amount')
            total+=_money_decimal(match['number'],match['scale'])
            previous=scale
    return total


def structural_error(text):
    if not isinstance(text,str): return 'INVALID_RESPONSE_FORMAT'
    if not text.strip(): return 'EMPTY_RESPONSE'
    if len(text)>16000: return 'RESPONSE_LENGTH_EXCEEDED'
    if any(unicodedata.category(c)=='Cc' and c not in '\n\r\t' for c in text): return 'INVALID_RESPONSE_FORMAT'
    if _REASONING_TAG.search(text): return 'INVALID_RESPONSE_FORMAT'
    normalized=_guard_text(text)
    if _SECRET.search(normalized) or _SENSITIVE_NUMBER.search(normalized) or _INTERNAL_BANK_REF.search(normalized) or _INTERNAL_QUERY_CURSOR.search(normalized): return 'SENSITIVE_CONTENT_DETECTED'
    return None


def safe_text(text):
    return structural_error(text) is None and not _LONG.search(_guard_text(text))


def response_error(text, observations=()):
    """Check explicit monetary values against typed observed unit fields.

    No arbitrary arithmetic: the authoritative account total is already in the
    observation. Free prose, account/value association and semantic truth remain
    unverified. Fail closed on ambiguous or unobserved long digit sequences.
    """
    error=structural_error(text)
    if error: return error
    numbers=set(); dates=set(); money={'ریال':set(),'تومان':set()}
    def visit(value,key=None):
        if type(value) is int and value>=0:
            numbers.add(str(value))
            if key and key.endswith('_rial'): money['ریال'].add(value)
            if key and key.endswith('_toman'): money['تومان'].add(value)
        elif isinstance(value,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}',value): dates.add(value)
        elif isinstance(value,dict):
            for k,v in value.items(): visit(v,k)
        elif isinstance(value,list):
            for v in value: visit(v)
    for observation in observations:
        visit(observation.data)
    normalized=_guard_text(text)
    invalid=False
    def monetary(m):
        nonlocal invalid
        try:
            amount=_money_expression(m['expression'])
            if amount in money['تومان' if m['unit']=='تومن' else m['unit']]: return 'value'
        except (InvalidOperation,KeyError,ValueError): pass
        invalid=True
        return m.group()
    scrubbed=_MONEY.sub(monetary,normalized)
    if invalid: return 'UNVERIFIED_NUMERIC_VALUE'
    scrubbed=_DATE.sub(lambda m:'value' if m.group().replace('/','-') in dates else m.group(),scrubbed)
    scrubbed=_GROUPED_NUMBER.sub(lambda m:'value' if re.sub(r'[ ,٬،.]','',m.group()) in numbers else m.group(),scrubbed)
    if _LONG.search(scrubbed): return 'UNVERIFIED_NUMERIC_VALUE'
    return None


def safe_observed_response(text, observations):
    return response_error(text,observations) is None


def safe_stored_assistant(text):
    """Previously accepted backend-persisted text, not current numeric evidence."""
    if structural_error(text): return False
    scrubbed=_DATE.sub('value',_MONEY.sub('value',_guard_text(text)))
    scrubbed=_GROUPED_NUMBER.sub('value',scrubbed)
    return not _LONG.search(scrubbed)
