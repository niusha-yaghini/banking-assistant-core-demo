"""Backend-only OmidBank transport. One attempt per request, no redirect or retry."""
import base64
import logging
from jsonschema import Draft202012Validator
from .client import Client
from .crypto import seal, decode_response
from .financial_contracts import _OPERATIONS, validate_payload
from app.v3.application.ports.financial import OutcomeUnknown
from app.v3.domain.financial.domain import canonical

logger = logging.getLogger("uvicorn.error")
FINAL_OPERATIONS = frozenset({'transfer_to_own', 'pay_installment', 'transfer_to_other_step3',
                              'card_transfer', 'approve_paya', 'approve_satna', 'approve_pol'})


class FinancialClient(Client):
    async def financial_call(self, operation, payload, *, tracking=None, guard=None):
        validate_payload(operation, payload)
        if 'amount' in payload and (type(payload['amount']) is not int or payload['amount'] <= 0):
            raise ValueError('INVALID_AMOUNT')
        spec = _OPERATIONS[operation]
        if spec['method'] != 'POST' or (not spec['encrypted'] and operation != 'get_withdraw_payment_token'):
            raise ValueError('UNSUPPORTED_FINANCIAL_CONTRACT')
        if bool(tracking) != (operation in FINAL_OPERATIONS) or bool(guard) != (operation == 'pay_installment'):
            raise ValueError('INVALID_DISPATCH')
        headers = self.headers.copy()
        if tracking:
            headers.update({'X-Sophia-Operation-Ref': tracking['operation_ref'],
                            'X-Sophia-Phase-Ref': tracking['phase_ref'],
                            'X-Sophia-Payload-Digest': tracking['payload_digest']})
        if guard:
            headers['X-Sophia-Installment-Guard'] = base64.urlsafe_b64encode(canonical(guard)).decode().rstrip('=')
        stage = 'encryption'
        status = None
        try:
            wire, key = seal(payload, self.key, 'nonce-tag-ciphertext') if spec['encrypted'] else (payload, None)
            stage = 'request'
            response = await self.http.post(spec['path'], headers=headers, json=wire)
            status = response.status_code
            if status != 200 or response.headers.get('X-Bank-Mode') != 'simulator':
                raise ValueError()
            stage = 'decryption'
            result = decode_response(response.json(), key, 'nonce-tag-ciphertext', 'encryptedData')
            stage = 'bank_result'
            if (not Draft202012Validator(spec['response_schema']).is_valid(result)
                    or result['isSuccess'] is not True or result['statusCode'] != spec['success_status_code']
                    or (result['data'] is None and operation != 'send_harim_otp')):
                raise ValueError()
            return result['data']
        except Exception as exc:
            logger.warning('OMIDBANK_CALL_FAILED operation=%s stage=%s status=%s error_type=%s',
                           operation, stage, status, type(exc).__name__)
            raise OutcomeUnknown('BANK_OUTCOME_UNVERIFIED') from None
