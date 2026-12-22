"""Display-only synthetic identifiers, derived from persisted owner card/account IDs.
Never add these to model tools, observations, chat history or the semantic catalog.
The leading zero namespaces are deliberately non-real; CVV2 is a test label,
not an authentication value. No real credential storage or validation is provided.
"""
from hashlib import sha256
from app.v3.domain.security.context import AccessDenied
from app.v3.domain.banking.access import authorize


def _digits(kind, ref, length):
    return str(int(sha256(('niusha-mock-display:'+kind+':'+ref).encode()).hexdigest(),16)%10**length).zfill(length)


async def card_details(reader,context,alias):
    authorize(context)
    snapshot=await reader.snapshot(context)
    authorize(context)
    matches=[c for c in snapshot['cards']['items'] if c['alias']==alias]
    if len(matches)!=1: raise AccessDenied('ACCESS_DENIED')
    card=matches[0]
    accounts=[a for a in snapshot['accounts']['items'] if a['account_id']==card['account_id']]
    if len(accounts)!=1: raise AccessDenied('ACCESS_DENIED')
    account=accounts[0]
    # The full mock display strings are not valid real payment identifiers.
    number='00000000'+_digits('card',card['card_id'],6)+card['masked_reference'][-2:]
    return {'synthetic':True,'alias':card['alias'],'account_alias':account['alias'],
            'card_number':'-'.join(number[i:i+4] for i in range(0,16,4)),
            'account_number':'0000'+_digits('account',account['account_id'],6),
            'iban':'IR00'+'00000000000000'+_digits('iban',account['account_id'],8),
            'cvv2':'TEST-'+_digits('cvv2',card['card_id'],3),
            'expiry':'1410/12','status':card['status']}
