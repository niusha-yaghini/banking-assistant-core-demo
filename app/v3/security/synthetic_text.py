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
        r'\d(?:[\s\-.,/]*\d){3,}',
        r'(?:password|passwd|secret|token|otp|pin|cvv2|رمز(?:\s*عبور)?|کد\s*ت[اأ]یید)\s*[:=]',
        r'\b(?:postgres(?:ql)?|redis|https?)://[^\s/@:]+:[^\s/@]+@',
        r'-----BEGIN [A-Z ]*PRIVATE KEY-----',
        r'\b[0-9a-f]{24,}\b',
        r'\b(?:sk-[a-z0-9_-]{12,}|eyJ[a-z0-9_-]+\.[a-z0-9_-]+\.[a-z0-9_-]+)\b',
    ))
