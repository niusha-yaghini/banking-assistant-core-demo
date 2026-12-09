"""Ground transfer slots and resolve uniquely scoped aliases, not user intents.

Money notation is checked against the current user message. Unrecognized or
ambiguous notation is clarified in the workflow, never guessed as a unit.
"""
import re
from .contracts import SCALE_FACTORS

_UNIT = re.compile(r"(?<!\w)(?:تومان|تومن|تمن|ریال)(?!\w)")
_SCALES = {'هزار':'THOUSAND','میلیون':'MILLION','میلیارد':'BILLION'}
_NUMBERS = {'یک':1,'یه':1,'دو':2,'سه':3,'چهار':4,'پنج':5,'شش':6,'هفت':7,'هشت':8,'نه':9,'ده':10,'بیست':20,'سی':30,'چهل':40,'پنجاه':50,'شصت':60,'هفتاد':70,'هشتاد':80,'نود':90,'صد':100,'دویست':200,'سیصد':300,'چهارصد':400,'پانصد':500,'ششصد':600,'هفتصد':700,'هشتصد':800,'نهصد':900}
# This is a conservative literal money parser, not an intent classifier. Model
# still chooses the workflow and amount phrase. Complex wording can be clarified.
_MONEY = re.compile(r'(?<!\w)(?P<number>\d{1,12}|'+ '|'.join(sorted(_NUMBERS,key=len,reverse=True))+r')(?:\s*(?P<scale>هزار|میلیون|میلیارد))?(?:\s*(?P<unit>تومان|تومن|تمن|ریال))?(?!\w)')
_METHODS = {'INTERNAL': ('انتقال داخلی','حساب به حساب','داخلی'), 'CARD_TO_CARD': ('کارت به کارت',), 'INTERBANK': ('بین بانکی','پایا','ساتنا','پل')}


def _units(text):
    return {'IRR' if m.group()=='ریال' else 'TOMAN' for m in _UNIT.finditer(text)}


def _literal(match):
    number=match['number']; coefficient=int(number) if number.isdecimal() else _NUMBERS[number]
    scale=_SCALES.get(match['scale'])
    return coefficient, scale, coefficient*SCALE_FACTORS[scale], ('IRR' if match['unit']=='ریال' else 'TOMAN' if match['unit'] else None)


def ground_transfer(request, text, *, multiple_transfers=False, continuation=False):
    from .service import alias_key
    text=alias_key(text)
    phrase=alias_key(request.amount_phrase) if request.amount_phrase else ''
    occurrences=list(re.finditer(r'(?<!\w)'+re.escape(phrase)+r'(?!\w)',text)) if phrase else []
    scoped=len(occurrences)==1
    if scoped:
        following=re.match(r'\s+(تومان|تومن|تمن|ریال)(?!\w)',text[occurrences[0].end():])
        if following and not _units(phrase): phrase+=following.group()
    scale=request.scale; amount=request.amount
    # A single literal matching the extracted coefficient or expanded amount
    # can disambiguate its scale and adjacent unit. Never attach the currency
    # of some other amount to this transfer. Exact copied phrases take priority.
    literal=None
    if scoped:
        match=_MONEY.fullmatch(phrase)
        if match: literal=_literal(match)
    elif amount is not None:
        matches=[_literal(m) for m in _MONEY.finditer(text) if m['unit'] or m['scale']]
        proposed=amount*SCALE_FACTORS[scale]
        matching=[m for m in matches if proposed==m[2] or (scale is None and amount==m[0])]
        if len(matching)==1: literal=matching[0]
        elif len(matches)==1 and not multiple_transfers and matches[0][1] and not continuation:
            # A mismatching scaled amount is not silently replaced.
            amount=None;scale=None
    if literal:
        coefficient,literal_scale,expanded,unit=literal
        if amount is None or amount*SCALE_FACTORS[scale]==expanded or (scale is None and amount==coefficient):
            # Preserve expanded integers if already correctly extracted.
            if amount is None or (scale is None and amount!=expanded):
                amount,scale=coefficient,literal_scale
        else: amount=None;scale=None
    else:
        # Unit-only answers in active workflows are deliberately supported.
        # For compound/ambiguous amounts ask rather than borrow a unit.
        units=_units(phrase) if scoped else _units(text) if continuation and amount is None else set()
        if not scoped and not multiple_transfers and amount is not None:
            all_spans=[m for m in _MONEY.finditer(text) if m['unit'] or m['scale']]
            # Only a single explicitly stated amount/unit is safe as fallback
            # (e.g. a compound Persian number not supported by the small parser).
            if len(all_spans)<=1: units=_units(text)
        unit=next(iter(units)) if len(units)==1 else None
        if scale not in (None,'UNIT') and not any(v==scale and k in (phrase if scoped else text) for k,v in _SCALES.items()):
            amount=None;scale=None
    if request.unit is not None and request.unit!=unit: unit=None
    methods={kind for kind,words in _METHODS.items() if any(re.search(r'(?<!\w)'+re.escape(word)+r'(?!\w)',text) for word in words)} if not multiple_transfers else set()
    method=next(iter(methods)) if len(methods)==1 else None
    if request.transfer_method is not None and request.transfer_method!=method: method=None
    if amount is not None and amount*SCALE_FACTORS[scale]>10**12: amount=None;scale=None
    return request.model_copy(update={'amount':amount,'scale':scale,'unit':unit,'transfer_method':method})


def matching_aliases(items, alias):
    from .service import alias_key
    if not alias: return []
    label=alias_key(alias)
    def variants(value):
        key=alias_key(value)
        # Exact scoped labels and common Persian possessive suffixes. No fuzzy
        # nearest match. A collision is handled by asking the user.
        return {key,key+'م',key+'ام',key+' م',key+' ام',key.replace(' ','')}
    return [item for item in items if label in variants(item['alias']) or label.replace(' ','') in {v.replace(' ','') for v in variants(item['alias'])}]
