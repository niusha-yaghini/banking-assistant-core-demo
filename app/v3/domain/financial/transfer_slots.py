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
    from .aliases import alias_key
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
        elif len(matches)==1 and not multiple_transfers and matches[0][1] is None and matches[0][3]=='TOMAN' and matches[0][0]<1000:
            literal=matches[0]
        elif len(matches)==1 and not multiple_transfers and matches[0][1] and not continuation:
            # A mismatching scaled amount is not silently replaced.
            amount=None;scale=None
    if literal:
        coefficient,literal_scale,expanded,unit=literal
        # Some providers return both the fully expanded number and the
        # matching scale. Only a unique, verbatim user span can prove that
        # applying this scale again would multiply the amount twice.
        if scoped and literal_scale and scale == literal_scale and amount == expanded:
            amount = coefficient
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
    # Small unscaled colloquial toman amounts require explicit scale selection.
    if literal and literal[1] is None and literal[3]=='TOMAN' and literal[0]<1000:
        amount,scale=literal[0],'AMBIGUOUS'
    if request.unit is not None and request.unit!=unit: unit=None
    methods={kind for kind,words in _METHODS.items() if any(re.search(r'(?<!\w)'+re.escape(word)+r'(?!\w)',text) for word in words)} if not multiple_transfers else set()
    method=next(iter(methods)) if len(methods)==1 else None
    if request.transfer_method is not None and request.transfer_method!=method: method=None
    if amount is not None and amount*SCALE_FACTORS[scale]>10**12: amount=None;scale=None
    return request.model_copy(update={'amount':amount,'scale':scale,'unit':unit,'transfer_method':method})


def alias_variants(value):
    from .aliases import alias_key
    key=alias_key(value)
    return {key,key+'م',key+'ام',key+' م',key+' ام',key+' من',key.replace(' ','')}


def matching_aliases(items, alias):
    from .aliases import alias_key
    if not alias: return []
    label=alias_key(alias)
    return [item for item in items if label in alias_variants(item['alias']) or label.replace(' ','') in {v.replace(' ','') for v in alias_variants(item['alias'])}]


# This is a conservative role/slot grounder over the scoped bank directory,
# not a keyword intent router. Only runs after a model-selected TRANSFER.
# Ambiguous alternatives, negation, and multi-transfer text are not guessed.
_AMBIGUOUS = re.compile(r'(?<!\w)(?:یا|نه|نکن|نکنید|به جز|به غیر از|بجز|غیر از|به جای|بجای|اگر|اگه|مگر)(?!\w)')
_ROLE = re.compile(r'(?<!\w)(از|به)\s+')
_ACTION = r'(?:منتقل|انتقال|واریز|کارت به کارت|بفرست|بریز|پرداخت|کن|بده|را|رو|مبلغ)'
_TAIL = re.compile(r'^\s*(?:$|[،,.؛!?؟]|'+_ACTION+r'(?!\w)|'+_MONEY.pattern+r')')


def ground_named_transfer(request, text, rows, *, multiple_transfers=False, allow_partial=False, source_dependency=False):
    """Recover explicit FROM/TO names and a simple literal between them.

    No extra inference, no fuzzy matching or identity disclosure. Only unique
    scoped aliases are used. A tightly bounded pair (name + optional literal
    money + name) prevents borrowing the payer of a later installment. A
    sequence with multiple transfers needs explicit per-step model slots.
    """
    from .aliases import alias_key
    if multiple_transfers or source_dependency: return request
    text=alias_key(text)
    if _AMBIGUOUS.search(text): return request
    accounts=rows['accounts']
    cards=[r for r in rows['cards'] if r['status']=='ACTIVE']
    tables={'از':[*accounts,*cards], 'به':[*accounts,*cards,*rows['destinations']]}
    matches=[]
    for mark in _ROLE.finditer(text):
        role=mark.group(1); start=mark.end(); rest=text[start:]; candidates=[]
        for item in tables[role]:
            for variant in alias_variants(item['alias']):
                if rest.startswith(variant) and (len(rest)==len(variant) or not re.match(r'\w',rest[len(variant)])):
                    candidates.append((len(variant),item['alias']))
        if not candidates: continue
        longest=max(n for n,_ in candidates)
        # Also validate collisions using the same scoped resolver as execution.
        names={alias for n,alias in candidates if n==longest}
        if len(names)!=1 or len(matching_aliases(tables[role],rest[:longest]))!=1: continue
        matches.append((role,next(iter(names)),mark.start(),start+longest))
    pairs=[]
    for left,right in zip(matches,matches[1:]):
        if left[0]==right[0]: continue
        gap=text[left[3]:right[2]].strip()
        gap=re.sub(r'^مبلغ\s+','',gap)
        gap=re.sub(r'\s+(?:رو|را)$','',gap)
        literal=_MONEY.fullmatch(gap) if gap else None
        if gap and not literal: continue
        if not _TAIL.match(text[right[3]:]): continue
        # Never accept a prefix of a longer, unrecognized name (e.g. "اصلی دوم").
        pairs.append((left,right,literal))
    if len(pairs)==1:
        left,right,literal=pairs[0]
        named={left[0]:left[1],right[0]:right[1]}
        update={'source_alias':named['از'],'target_alias':named['به']}
        if not literal:
            # Also support a single literal immediately before/after the pair.
            # Require a full preceding amount phrase or an explicit transfer
            # action after a following amount; never borrow later payment sums.
            before=re.sub(r'^(?:لطفا|لطفاً)\s+','',text[:left[2]].strip())
            before=re.sub(r'^مبلغ\s+','',before)
            preceding=_MONEY.fullmatch(before)
            after=text[right[3]:].lstrip()
            following=_MONEY.match(after)
            if following and not re.match(r'^\s*(?:(?:را|رو)\s+)?(?:منتقل|انتقال|واریز|کارت به کارت|بفرست|بریز)(?!\w)',after[following.end():]):
                following=None
            if bool(preceding)!=bool(following): literal=preceding or following
        if literal:
            coefficient,scale,expanded,unit=_literal(literal)
            if 0<expanded<=10**12:
                # A uniquely scoped exact phrase wins over a model-converted
                # amount, including an assumed toman-to-rial conversion.
                # Keep the existing representation when already equivalent.
                if request.amount is not None and request.amount*SCALE_FACTORS[request.scale]==expanded:
                    update.update(amount=request.amount,scale=request.scale,unit=unit)
                else:
                    update.update(amount=coefficient,scale=scale,unit=unit)
                if scale is None and unit=='TOMAN' and coefficient<1000:
                    update.update(amount=coefficient,scale='AMBIGUOUS',unit=unit)
            else:
                update.update(amount=None,scale=None,unit=unit)
        return request.model_copy(update=update)
    if allow_partial and len(matches)==1:
        role,alias,_,end=matches[0]
        if _TAIL.match(text[end:]):
            return request.model_copy(update={'source_alias' if role=='از' else 'target_alias':alias})
    return request

