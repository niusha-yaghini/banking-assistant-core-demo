"""Conservative admission guard for the synthetic-only M03 playground.

Not a comprehensive DLP product. Real customer data is prohibited independently
of this heuristic; secure structured inputs are a later milestone.
"""
import re
import unicodedata


def safe_text(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 16000:
        return False
    if any(unicodedata.category(c) == 'Cc' and c not in '\n\r\t' for c in text):
        return False
    # Normalize for detection only, preserve original text in stored accepted messages.
    normalized = ''.join(c for c in unicodedata.normalize('NFKC', text) if unicodedata.category(c) != 'Cf')
    return not any(re.search(pattern, normalized, re.I) for pattern in (
        r'\d(?:[\s\-.,/٬٫،]*\d){3,}',
        r'(?:password|passwd|secret|token|otp|pin|cvv2|رمز(?:\s*عبور)?|کد\s*ت[اأ]یید)\s*[:=]',
        r'\b(?:postgres(?:ql)?|redis|https?)://[^\s/@:]+:[^\s/@]+@',
        r'-----BEGIN [A-Z ]*PRIVATE KEY-----',
        r'\b[0-9a-f]{24,}\b',
        r'\b(?:sk-[a-z0-9_-]{12,}|eyJ[a-z0-9_-]+\.[a-z0-9_-]+\.[a-z0-9_-]+)\b',
    ))


def _decimal_text(text):
    normalized=''.join(c for c in unicodedata.normalize('NFKC',text) if unicodedata.category(c)!='Cf')
    return ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in normalized)


# The initial M03 input guard deliberately rejects long numbers. M04 must not
# reject amounts/dates supplied by the approved mock adapter. Permit only
# numeric values evidenced in this run's validated observations, never a new
# credential or arbitrary model-generated digit sequence. Free prose remains
# unverified; this is not a full financial-claim validator or DLP solution.
_GROUPED_NUMBER = re.compile(r'(?<!\d)\d{1,3}(?:[ ,٬.]\d{3})+(?!\d)|(?<!\d)\d{4,}(?!\d)')
_DATE = re.compile(r'(?<!\d)\d{4}[-/]\d{2}[-/]\d{2}(?!\d)')


def safe_observed_response(text, observations):
    if not isinstance(text,str) or not text.strip() or len(text)>16000:
        return False
    numbers=set(); dates=set()
    def visit(value):
        if type(value) is int and value>=0:
            numbers.add(str(value))
        elif isinstance(value,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):
            dates.add(value)
        elif isinstance(value,dict):
            for v in value.values(): visit(v)
        elif isinstance(value,list):
            for v in value: visit(v)
    for observation in observations:
        visit(observation.data)
    scrubbed=_decimal_text(text)
    scrubbed=_DATE.sub(lambda m: 'value' if m.group().replace('/','-') in dates else m.group(),scrubbed)
    scrubbed=_GROUPED_NUMBER.sub(lambda m:'value' if re.sub(r'[ ,٬.]','',m.group()) in numbers else m.group(),scrubbed)
    return safe_text(scrubbed)


def safe_stored_assistant(text):
    """Previously accepted, backend-persisted assistant output only.

    No new numeric authority: M04 requires a current tool read for monetary facts.
    Still reject recognizable credentials/control characters in stored prose.
    """
    if not isinstance(text,str) or not text.strip() or len(text)>16000:
        return False
    scrubbed=_DATE.sub('value',_decimal_text(text))
    scrubbed=_GROUPED_NUMBER.sub('value',scrubbed)
    return safe_text(scrubbed)
