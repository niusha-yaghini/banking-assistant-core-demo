"""Async, allowlisted client; no automatic retries or financial effects."""
import json
import logging
import secrets
import time

logger = logging.getLogger("uvicorn.error")
from pathlib import Path
import httpx
from jsonschema import Draft202012Validator
from .crypto import public_key, seal, decode_response
from app.v3.application.ports.storage import StorageUnavailable

OPS=json.loads(Path(__file__).with_name('operations.json').read_text(encoding='utf-8'))

class Client:
    def __init__(self, settings, identity):
        self.identity=identity
        self.key=public_key(settings.omidbank_public_key or Path(__file__).with_name('simulator-public.pem'))
        self.http=httpx.AsyncClient(base_url=settings.omidbank_base_url,timeout=20,trust_env=False,follow_redirects=False)
        self.headers={'X-Api-Key':settings.omidbank_api_key.get_secret_value(),'Accept':'application/json'}
    async def __aenter__(self):
        try:
            i=self.identity
            token=await self.call('get_token',{'nationalCode':i['national_code'],'mobileNumber':i['mobile_number']})
            self.headers.update(Authorization='Bearer '+token['accessToken'])
            self.headers['X-Bank-National-Code']=i['national_code']
            login=await self.call('login_um',{'userName':i['username'],'password':i['password']})
            self.headers['Authorization']='Bearer '+login['accessToken']
            return self
        except BaseException:
            await self.http.aclose(); raise
    async def __aexit__(self,*args):
        await self.http.aclose()
    async def call(self,name,payload=None):
        stage="request_build"
        status=None
        try:
            op=OPS[name]; payload=payload or {}; key=None; wire=payload
            if op.get('request_schema') and not Draft202012Validator(op['request_schema']).is_valid(payload):
                raise ValueError()
            if op['encrypted']: wire,key=seal(payload,self.key,'nonce-tag-ciphertext')
            kwargs=({'params':payload} if op.get('request_location')=='query' else {}) if op['method']=='GET' else {'json':wire}
            stage="http_request"
            r=await self.http.request(op['method'],op['path'],headers=self.headers,**kwargs)
            status=r.status_code
            stage='http_status'
            if status!=200: raise ValueError()
            stage='simulator_mode'
            if r.headers.get('X-Bank-Mode')!='simulator': raise ValueError()
            stage='response_decode'
            result=decode_response(r.json(),key,'nonce-tag-ciphertext','encryptedData')
            stage='bank_outcome'
            if not isinstance(result,dict) or result.get('isSuccess') is not True: raise ValueError()
            stage='response_schema'
            if not Draft202012Validator(op['response_schema']).is_valid(result): raise ValueError()
            return result['data']
        except Exception as exc:
            logger.warning('OMIDBANK_READ_FAILED operation=%s stage=%s http_status=%s error_type=%s', name if name in OPS else 'unknown', stage, status, type(exc).__name__)
            raise StorageUnavailable('OMIDBANK_READ_FAILED') from None
    async def extension(self, name, fields):
        versions = {
            'installments/schedule': 'simulator-installment-schedule-1',
            'installments/rows': 'simulator-installment-rows-1',
            'operations/status': 'simulator-operation-status-1',
        }
        version = versions[name]
        payload = {**fields, 'request_nonce': secrets.token_urlsafe(24)}
        try:
            wire, key = seal(payload, self.key, 'nonce-tag-ciphertext')
            response = await self.http.post('/__simulator/v1/' + name, headers=self.headers, json=wire)
            if response.status_code != 200 or response.headers.get('X-Bank-Mode') != 'simulator':
                raise ValueError()
            result = decode_response(response.json(), key, 'nonce-tag-ciphertext', 'encryptedData')
            observed, expiry = result['observed_at'], result['expires_at']
            if (result['schema_version'] != version or result['deployment_scope'] != 'LOCAL_SIMULATOR_ONLY'
                    or any(result[k] != v for k, v in payload.items())
                    or type(observed) is not int or type(expiry) is not int
                    or expiry - observed != (15 if name == 'operations/status' else 120)
                    or not observed - 5 <= time.time() < expiry):
                raise ValueError()
            return result
        except Exception as exc:
            logger.warning('OMIDBANK_EXTENSION_FAILED operation=%s error_type=%s', name, type(exc).__name__)
            raise StorageUnavailable('OMIDBANK_EXTENSION_FAILED') from None

    async def schedule(self, number):
        return await self.extension('installments/schedule', {'loan_number': number})
