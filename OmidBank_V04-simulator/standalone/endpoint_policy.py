"""seeded-dual-endpoint-rails-v1, exclusively for the offline simulator.

Fixture-authored recipients have independently validated CARD and IBAN indexes
sharing one settlement record. The storage kind remains IBAN for compatibility
with historical transactions. It must not erase the authored CARD endpoint.
Unseeded destinations retain the original rail restrictions and never acquire
an inferred PAN/account conversion.
"""
from functools import wraps

VERSION='seeded-dual-endpoint-rails-v1'


def install():
    from bank_api import external_destinations as endpoints
    original=endpoints.rail_allowed
    if getattr(original,'_oba_seeded_endpoint',False):return

    @wraps(original)
    def rail_allowed(deposit,rail):
        if (rail=='card' and deposit.get('_seeded_contact') is True and
                deposit.get('_external_kind')=='IBAN' and
                str(deposit.get('_external_id','')).startswith('SIMCONTACT-')):
            return True
        return original(deposit,rail)

    rail_allowed._oba_seeded_endpoint=True
    endpoints.rail_allowed=rail_allowed
