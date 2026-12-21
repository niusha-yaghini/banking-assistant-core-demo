"""Scoped MOCK recipient matching and typed, non-real destination input."""
import re
from hashlib import sha256
from .transfer_slots import matching_aliases

KINDS={'CARD_TO_CARD':'CARD','INTERNAL':'ACCOUNT','INTERBANK':'IBAN'}
DEST_KINDS={'CARD':'SYNTHETIC_CARD','ACCOUNT':'SYNTHETIC_ACCOUNT','IBAN':'SYNTHETIC_IBAN'}
TOKEN_PATTERN=r'^MOCK-(CARD|ACCOUNT|IBAN)-[0-9a-f]{32}-[0-9]{2}$'


def recipient_matches(rows,alias):
    from .service import alias_key
    if not alias: return []
    label=alias_key(alias)
    exact=matching_aliases(rows,label)
    if exact: return exact
    label=re.sub(r'^(?:کارت|حساب|شماره شبا|شبا|گیرنده)\s+', '',label)
    exact=matching_aliases(rows,label)
    if exact: return exact
    # First name only; never fuzzy-match or auto-pick a homonym.
    if ' ' not in label:
        return [r for r in rows if alias_key(r['alias']).split()[0]==label]
    return []


def destination_token(raw,method,customer_id):
    """Only deliberately invalid, reserved demo identifiers are accepted.

    Actual card/IBAN/account identifiers never reach durable storage or LLM.
    The raw demo value is converted to an owner-bound opaque key and masked suffix.
    """
    if type(raw) is not str or method not in KINDS: raise ValueError('Invalid mock destination')
    value=re.sub(r'[\s-]','',raw.translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789'))).upper()
    kind=KINDS[method]
    pattern={'CARD':r'0000[0-9]{12}','ACCOUNT':r'0000[0-9]{6,14}','IBAN':r'IR00[0-9]{22}'}[kind]
    if not re.fullmatch(pattern,value) or not any(c!='0' for c in value[4:]): raise ValueError('Invalid mock destination')
    key=sha256((customer_id+':'+kind+':'+value).encode()).hexdigest()[:32]
    return f'MOCK-{kind}-{key}-{value[-2:]}'


def token_parts(token):
    if not re.fullmatch(TOKEN_PATTERN,token): raise ValueError('Invalid mock token')
    _,kind,key,suffix=token.split('-')
    return kind,key,suffix


def token_destination(plan,customer_id):
    from .domain import prefix_for
    kind,key,suffix=token_parts(plan.destination_reference)
    prefix=prefix_for(customer_id)
    return {'destination_id':f'destination-{prefix}-reg-{key}', 'recipient_id':f'recipient-{prefix}-reg-{key}',
            'alias':plan.target_hint or 'گیرنده جدید','kind':DEST_KINDS[kind],'masked_reference':f'SYN-****-{suffix}'}


def unauthorized_source(request,text,rows):
    """Recover explicitly named third-party FROM endpoint, not a new intent."""
    from .service import alias_key
    normalized=alias_key(text)
    names={r['alias'] for r in rows['destinations']} | {r['alias'].split()[0] for r in rows['destinations'] if ' ' in r['alias']}
    names.add('فلانی')
    for name in sorted(names,key=lambda n:(-len(n),n)):
        if re.search(r'(?<!\w)از\s+(?:کارت|حساب)\s+'+re.escape(name)+r'(?!\w)',normalized):
            own=matching_aliases([*rows['accounts'],*rows['cards']], 'کارت '+name) + matching_aliases([*rows['accounts'],*rows['cards']], 'حساب '+name)
            if not own:return request.model_copy(update={'source_alias':name})
    return request
