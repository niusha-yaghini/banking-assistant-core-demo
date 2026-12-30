"""Initialize a standalone synthetic simulator without printing or replacing secrets."""
import json
import os
from pathlib import Path
import secrets

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[1]


def create(path: Path, data: bytes) -> None:
    path.parent.mkdir(exist_ok=True, parents=True)
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb') as stream:
        stream.write(data)


def setup() -> None:
    private = ROOT / 'keys/simulator-private.pem'
    public = ROOT / 'keys/simulator-public.pem'
    if public.exists() and not private.exists():
        raise SystemExit('Restore the matching private key before continuing.')
    if not private.exists():
        key = rsa.generate_private_key(public_exponent=65537, key_size=3072)
        create(private, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                          serialization.NoEncryption()))
    else:
        key = serialization.load_pem_private_key(private.read_bytes(), password=None)
    if not public.exists():
        create(public, key.public_key().public_bytes(serialization.Encoding.PEM,
                                                     serialization.PublicFormat.SubjectPublicKeyInfo))
    elif serialization.load_pem_public_key(public.read_bytes()) != key.public_key():
        raise SystemExit('The local key files do not match. Existing files were preserved.')

    env = ROOT / '.env'
    if not env.exists():
        create(env, (f'BANK_API_KEY={secrets.token_urlsafe(32)}\n'
                     'BANK_BIND_IP=127.0.0.1\nBANK_PUBLIC_URL=http://127.0.0.1:7060\n').encode())

    templates = ROOT / 'seed_templates'
    primary = ROOT / 'fixtures/customers.json'
    passwords = {}
    if primary.exists():
        existing = json.loads(primary.read_bytes())
        if existing.get('simulationOnly') is not True:
            raise SystemExit('Only synthetic fixtures are supported.')
        passwords = {u['userName']: u['password'] for u in existing['users']}
    for template in sorted(templates.glob('*.json')):
        target = primary if template.name == primary.name else ROOT / 'tests/fixtures' / template.name
        if target.exists():
            continue
        seed = json.loads(template.read_bytes())
        if seed.get('simulationOnly') is not True:
            raise SystemExit('Only synthetic fixtures are supported.')
        for user in seed['users']:
            name = user['userName']
            user['password'] = passwords.setdefault(name, secrets.token_urlsafe(18))
        create(target, json.dumps(seed, ensure_ascii=False, indent=2).encode())
    print('Local simulator files ready. Existing files were preserved.')


if __name__ == '__main__':
    setup()
