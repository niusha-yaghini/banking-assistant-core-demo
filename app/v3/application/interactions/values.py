"""Pure typed synthetic value validation, shared by event and snapshot contracts."""
from datetime import date
from app.v3.domain.security.synthetic_text import safe_text

class InvalidInteraction(ValueError):
    pass


def _date(value):
    if type(value) is not str or len(value)!=10:
        raise InvalidInteraction('Invalid date')
    try:
        parsed=date.fromisoformat(value)
        if parsed.isoformat()!=value or not 1900 <= parsed.year <= 2100: raise ValueError()
        return value
    except ValueError:
        raise InvalidInteraction('Invalid date') from None


def validate_field_value(field, value):
    """Return a canonical display value, never coerce a client-supplied type."""
    if field.kind=='text':
        if type(value) is not str or len(value)>480 or not safe_text(value):
            raise InvalidInteraction('Invalid synthetic text')
        return value
    if field.kind=='amount':
        if type(value) is not int or not 1 <= value <= 1_000_000_000_000:
            raise InvalidInteraction('Invalid integer amount')
        return f'{value:,} '+('تومان' if field.unit=='TOMAN' else 'ریال')
    if field.kind=='date':
        return _date(value)
    if type(value) is not dict or set(value)!={'start','end'}:
        raise InvalidInteraction('Invalid date range')
    start,end=_date(value['start']),_date(value['end'])
    if start>end: raise InvalidInteraction('Reversed date range')
    return start+' تا '+end
