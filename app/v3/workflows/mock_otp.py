"""Synthetic confirmation only. Never accept or deliver real banking credentials."""
from datetime import timedelta
from hashlib import sha256
from secrets import randbelow, compare_digest

OTP_TTL = timedelta(minutes=2)
MAX_ATTEMPTS = 5


def issue(challenge, expires_at, now):
    code = f'{randbelow(1_000_000):06d}'
    return code, verifier(challenge, code), min(expires_at, now + OTP_TTL)


def verifier(challenge, code):
    return sha256(f'niusha-mock-otp-v1:{challenge}:{code}'.encode()).hexdigest()


def state(row, now):
    if not row.get('otp_digest'):
        return 'NOT_ISSUED'
    if row.get('otp_attempts', 0) >= MAX_ATTEMPTS:
        return 'LOCKED'
    if row['otp_expires_at'] <= now:
        return 'EXPIRED'
    return 'ISSUED'


def check(row, code, now):
    status = state(row, now)
    if status != 'ISSUED':
        return 'OTP_' + status
    if not compare_digest(row['otp_digest'], verifier(row['challenge'], code)):
        return 'OTP_INVALID'
    return None
