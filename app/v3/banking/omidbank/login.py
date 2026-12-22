"""Verify simulator identities and expose only approved profile fields."""
import logging
from app.v3.application.ports.storage import StorageUnavailable
from app.v3.domain.security.context import AccessDenied
from .client import Client
from .identity import for_owner, identities, owner


def suffix(value):
    return value[-2:] if len(value) >= 10 and value.isdecimal() else '••'


class OmidBankDirectory:
    def __init__(self, settings):
        self.settings = settings

    def recognizes(self, customer_id):
        try:
            for_owner(self.settings, customer_id)
        except PermissionError:
            return False
        return True

    def profiles(self, customer_id, *, masked):
        users, active = [], None
        for username, identity in identities(self.settings).items():
            if customer_id and owner(identity) == customer_id:
                active = username
            profile = {'username': username, 'display_name': identity['display_name']}
            if masked:
                profile.update(masked_mobile='09•• ••• ••' + suffix(identity['mobile_number']),
                               masked_national_code='••••••••' + suffix(identity['national_code']))
            users.append(profile)
        return {'users': users, 'active': active}

    async def authenticate(self, username):
        identity = identities(self.settings).get(username)
        if not identity:
            raise AccessDenied('ACCESS_DENIED')
        stage = 'bank_login'
        try:
            async with Client(self.settings, identity) as bank:
                stage = 'customer_info'
                profile = await bank.call('get_customer_info', {'nationalCode': identity['national_code']})
                stage = 'identity_verification'
                if not isinstance(profile, dict) or profile.get('nationalCode') != identity['national_code']:
                    raise AccessDenied('ACCESS_DENIED')
            return owner(identity)
        except Exception as exc:
            logging.getLogger("uvicorn.error").warning(
                'DEMO_SESSION_FAILED stage=%s error_type=%s', stage, type(exc).__name__)
            if isinstance(exc, AccessDenied):
                raise
            raise StorageUnavailable('BANK_DEMO_SESSION_FAILED') from None
