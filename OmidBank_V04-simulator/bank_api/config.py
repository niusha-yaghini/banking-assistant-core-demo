from __future__ import annotations
import os
from dataclasses import dataclass
from urllib.parse import urlsplit
from .crypto import LAYOUTS


def require_url(value, allow_http=False):
    p=urlsplit(value)
    if p.scheme not in (('http','https') if allow_http else ('https',)) or not p.hostname or p.username or p.password or p.query or p.fragment or any(c.isspace() for c in value) or '\\' in value:
        raise ValueError('Invalid service base URL (HTTPS required outside explicit local development)')
    p.port
    return value.rstrip('/')


def require_origin(value):
    """Accept only an explicit browser origin, never a URL pattern or a path."""
    p = urlsplit(value)
    if (p.scheme not in ('http', 'https') or not p.hostname
            or p.username is not None or p.password is not None
            or '*' in value or any(c.isspace() for c in value) or '\\' in value
            or value != f'{p.scheme}://{p.netloc}'):
        raise ValueError('BANK_ALLOWED_ORIGINS requires exact http(s) origins without paths or wildcards')
    p.port  # Reject malformed and out-of-range ports at startup.
    return value

@dataclass(frozen=True)
class Settings:
    mode: str
    api_key: str
    private_key_file: str = ''
    crypto_layout: str = ''
    response_wrapper: str = 'encryptedData'
    database: str = './state/bank.sqlite3'
    fixture_file: str = ''
    simulation_otp: str = '123456'
    bank_session_ttl_seconds: int = 3600
    demo_seed_profile: str = 'baseline'
    external_destinations: str = 'synthetic'
    allow_mobile_login: bool = False
    password_profile: str = 'unconfirmed'
    legacy_enabled: bool = False
    legacy_token: str = ''
    legacy_responses_file: str = ''
    legacy_allowed_codes: tuple[str,...] = ()
    upstream_base_url: str = ''
    upstream_identity_url: str = ''
    upstream_transaction_url: str = ''
    upstream_vas_url: str = ''
    upstream_payment_url: str = ''
    upstream_extradata_url: str = ''
    payment_profile: str = 'unconfirmed'
    transfer_profile: str = 'legacy-demo'
    upstream_api_key: str = ''
    allow_http_upstream: bool = False
    ca_file: str = ''
    timeout: float = 15.0
    max_body_bytes: int = 1024*1024
    max_response_bytes: int = 4*1024*1024
    host: str = '127.0.0.1'
    port: int = 8888
    allowed_hosts: tuple[str,...] = ('localhost','127.0.0.1','bank-api')
    allowed_origins: tuple[str,...] = ()
    expose_docs: bool = False

    def check(self):
        if self.mode not in ('simulator','forward'): raise ValueError('BANK_MODE must explicitly be simulator or forward')
        if len(self.api_key)<24: raise ValueError('BANK_API_KEY must have at least 24 characters')
        if self.mode=='simulator':
            if not self.private_key_file or not self.fixture_file: raise ValueError('Simulator requires explicit private-key and fixture paths')
            if self.crypto_layout not in LAYOUTS: raise ValueError('Set BANK_CRYPTO_LAYOUT explicitly; bank byte ordering is not documented')
        else:
            require_url(self.upstream_base_url,self.allow_http_upstream)
            for url in (self.upstream_identity_url,self.upstream_transaction_url,self.upstream_vas_url,self.upstream_payment_url,self.upstream_extradata_url):
                if url: require_url(url,self.allow_http_upstream)
            if not self.upstream_api_key: raise ValueError('BANK_UPSTREAM_API_KEY is required in forward mode')
            if self.legacy_enabled: raise ValueError('Legacy simulator routes cannot be enabled in forward mode')
        if self.demo_seed_profile not in ('baseline','rich-v1','rich-v2'): raise ValueError('Invalid BANK_SIM_SEED_PROFILE')
        if self.payment_profile not in ('unconfirmed','demo-explicit-service-map'): raise ValueError('Invalid BANK_SIM_PAYMENT_PROFILE')
        if self.transfer_profile not in ('legacy-demo','p4-diverse-v1','sepah-demo-v1','sepah-demo-v2'): raise ValueError('Invalid BANK_SIM_TRANSFER_PROFILE')
        if self.external_destinations not in ('synthetic','seeded-only'): raise ValueError('Invalid BANK_SIM_EXTERNAL_DESTINATIONS')
        if self.response_wrapper not in ('encryptedData','json-string','plain'): raise ValueError('Invalid BANK_RESPONSE_WRAPPER')
        if self.password_profile not in ('unconfirmed','demo-documented-fields-as-passwords'): raise ValueError('Invalid password profile')
        for origin in self.allowed_origins:
            require_origin(origin)
        if not 3600 <= self.bank_session_ttl_seconds <= 86400: raise ValueError('BANK_SESSION_TTL_SECONDS must be between 3600 and 86400')
        if self.timeout<=0 or self.max_body_bytes<=0 or self.max_response_bytes<=0: raise ValueError('Invalid bounds')
        if self.legacy_enabled and (len(self.legacy_token)<24 or not self.legacy_responses_file or not self.legacy_allowed_codes):
            raise ValueError('Legacy mode requires separate token, original-compatible fixture file and allowlist')
        return self

    @classmethod
    def from_env(cls):
        e=os.environ
        return cls(mode=e.get('BANK_MODE',''),api_key=e.get('BANK_API_KEY',''),
            private_key_file=e.get('BANK_PRIVATE_KEY_FILE',''),crypto_layout=e.get('BANK_CRYPTO_LAYOUT',''),
            response_wrapper=e.get('BANK_RESPONSE_WRAPPER','encryptedData'),database=e.get('BANK_DATABASE','./state/bank.sqlite3'),
            fixture_file=e.get('BANK_FIXTURE_FILE',''),simulation_otp=e.get('BANK_SIMULATION_OTP','123456'),
            bank_session_ttl_seconds=int(e.get('BANK_SESSION_TTL_SECONDS','3600')),
            demo_seed_profile=e.get('BANK_SIM_SEED_PROFILE','baseline'),
            external_destinations=e.get('BANK_SIM_EXTERNAL_DESTINATIONS','synthetic'),
            allow_mobile_login=e.get('BANK_SIM_ALLOW_MOBILE_LOGIN','false').lower()=='true',
            password_profile=e.get('BANK_PASSWORD_CHANGE_PROFILE','unconfirmed'),
            legacy_enabled=e.get('BANK_ENABLE_LEGACY_ROUTES','false').lower()=='true',
            legacy_token=e.get('BANK_API_TOKEN',''),legacy_responses_file=e.get('BANK_SIMULATION_RESPONSES_FILE',''),
            legacy_allowed_codes=tuple(x.strip() for x in e.get('BANK_API_ALLOWED_NATIONAL_CODES','').split(',') if x.strip()),
            upstream_base_url=e.get('BANK_UPSTREAM_BASE_URL',''),upstream_identity_url=e.get('BANK_UPSTREAM_IDENTITY_URL',''),
            upstream_transaction_url=e.get('BANK_UPSTREAM_TRANSACTION_URL',''),upstream_vas_url=e.get('BANK_UPSTREAM_VAS_URL',''),
            upstream_payment_url=e.get('BANK_UPSTREAM_PAYMENT_URL',''),upstream_extradata_url=e.get('BANK_UPSTREAM_EXTRADATA_URL',''),
            payment_profile=e.get('BANK_SIM_PAYMENT_PROFILE','unconfirmed'),
            transfer_profile=e.get('BANK_SIM_TRANSFER_PROFILE','legacy-demo'),
            upstream_api_key=e.get('BANK_UPSTREAM_API_KEY',''),
            allow_http_upstream=e.get('BANK_ALLOW_HTTP_UPSTREAM','false').lower()=='true',ca_file=e.get('BANK_CA_FILE',''),
            timeout=float(e.get('BANK_API_TIMEOUT_SECONDS','15')),host=e.get('BANK_API_HOST','127.0.0.1'),port=int(e.get('BANK_API_PORT','8888')),
            allowed_hosts=tuple(x.strip() for x in e.get('BANK_ALLOWED_HOSTS','localhost,127.0.0.1,bank-api').split(',') if x.strip()),
            allowed_origins=tuple(x.strip() for x in e.get('BANK_ALLOWED_ORIGINS','').split(',') if x.strip()),
            expose_docs=e.get('BANK_EXPOSE_DOCS','false').lower()=='true').check()
