"""Backend-only financial transport. A single context retains the bank session.
Never expose this class as an agent tool or retry a mutation automatically.
"""
from jsonschema import Draft202012Validator
from .client import Client
from .crypto import seal, decode_response
from .financial_contracts import _OPERATIONS, validate_payload

class OutcomeUnknown(RuntimeError):
    pass

class FinancialClient(Client):
    async def financial_call(self, operation, payload):
        validate_payload(operation, payload)
        if 'amount' in payload and (type(payload['amount']) is not int or payload['amount'] <= 0):
            raise ValueError('INVALID_AMOUNT')
        spec = _OPERATIONS[operation]
        if not spec['encrypted'] or spec['method'] != 'POST':
            raise ValueError('UNSUPPORTED_FINANCIAL_CONTRACT')
        wire, key = seal(payload, self.key, 'nonce-tag-ciphertext')
        try:
            response = await self.http.post(spec['path'], headers=self.headers, json=wire)
            if response.status_code != 200 or response.headers.get('X-Bank-Mode') != 'simulator':
                raise ValueError()
            result = decode_response(response.json(), key, 'nonce-tag-ciphertext', 'encryptedData')
            if not Draft202012Validator(spec['response_schema']).is_valid(result):
                raise ValueError()
            if result['isSuccess'] is not True or result['statusCode'] != spec['success_status_code'] or (result['data'] is None and operation != 'send_harim_otp'):
                raise ValueError()
            return result['data']
        except Exception:
            # Even a malformed success response may follow a committed debit.
            raise OutcomeUnknown('BANK_OUTCOME_UNVERIFIED') from None
