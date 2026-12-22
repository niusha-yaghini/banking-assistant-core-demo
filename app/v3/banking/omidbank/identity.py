"""Explicit demo allowlist; never accepts credentials or owner IDs from browser."""
import json
from hashlib import sha256

def identities(settings):
    raw=json.loads(settings.omidbank_demo_users.get_secret_value())
    if not isinstance(raw,list) or not raw: raise ValueError('Demo users required')
    result={}
    for i in raw:
        if set(i)!={'username','password','national_code','mobile_number','display_name'} or any(not isinstance(v,str) or not v for v in i.values()): raise ValueError('Invalid demo user')
        if i['username'] in result: raise ValueError('Duplicate demo user')
        result[i['username']]=i
    if len({i['national_code'] for i in raw})!=len(raw): raise ValueError('Duplicate customer')
    return result

def owner(identity):
    return 'omidbank-'+sha256(identity['national_code'].encode()).hexdigest()[:32]

def for_owner(settings,customer_id):
    from app.v3.domain.security.context import AccessDenied
    for i in identities(settings).values():
        if owner(i)==customer_id:return i
    raise AccessDenied('ACCESS_DENIED')
