"""HTTP regression checks for the standalone simulator's unchanged bank contract.

Run with: python -m unittest discover -s tests -p 'test_contracts.py' -v
Only temporary keys and SQLite files are written; the shipped fixture is read-only.
"""
from __future__ import annotations

import json
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from bank_api.app import create_app
from bank_api.config import Settings
from bank_api.contracts import CATALOG, OPERATIONS, routes, validate
from bank_api.crypto import decode_response, seal


ROOT = Path(__file__).resolve().parents[1]
PASSWORD_ALIAS = '/Identity/v2/Authentication/users/Password-change/otp/verify'
ORIGINS = ('http://192.168.250.199:7060', 'http://localhost:5173', 'http://127.0.0.1:3000')


class StandaloneContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture_path = ROOT / 'fixtures' / 'customers.json'
        cls.customers = json.loads(cls.fixture_path.read_text(encoding='utf-8'))['users']
        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.public_key = cls.private_key.public_key()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='omidbank-contract-tests-')
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        key_path = self.directory / 'private.pem'
        key_path.write_bytes(self.private_key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption()))
        self.settings = Settings(
            mode='simulator', api_key='unit-test-api-key-with-at-least-24-characters',
            private_key_file=str(key_path), fixture_file=str(self.fixture_path),
            database=str(self.directory / 'bank.sqlite3'), crypto_layout='nonce-tag-ciphertext',
            allowed_hosts=('testserver', 'localhost', '127.0.0.1', '192.168.250.199'),
            allowed_origins=ORIGINS, transfer_profile='sepah-demo-v2', expose_docs=True,
        )
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def invoke(self, operation, payload=None, bearer='', *, path=None, headers=None):
        op = OPERATIONS[operation]
        payload = {} if payload is None else payload
        wire, key = seal(payload, self.public_key, self.settings.crypto_layout) if op['encrypted'] else (payload, None)
        supplied = {'X-Api-Key': self.settings.api_key}
        if bearer:
            supplied['Authorization'] = 'Bearer ' + bearer
        supplied.update(headers or {})
        args = ({'params': payload} if op.get('request_location') == 'query' else {}) if op['method'] == 'GET' else {'json': wire}
        response = self.client.request(op['method'], path or op['path'], headers=supplied, **args)
        body = decode_response(response.json(), key, self.settings.crypto_layout, self.settings.response_wrapper)
        return response, body

    def token(self, index=0, *, login=False):
        user = self.customers[index]
        response, answer = self.invoke('get_token', {
            'nationalCode': user['nationalCode'], 'mobileNumber': user['mobileNumber'],
        })
        self.assertEqual(response.status_code, 200)
        validate(OPERATIONS['get_token']['response_schema'], answer)
        initial = answer['data']['accessToken']
        if not login:
            return initial
        response, answer = self.invoke('login_um', {
            'userName': user['userName'], 'password': user['password'],
        }, initial)
        self.assertEqual(response.status_code, 200)
        validate(OPERATIONS['login_um']['response_schema'], answer)
        return answer['data']['accessToken']

    def test_registered_counts_and_explicit_alias_only(self):
        self.assertEqual(len(OPERATIONS), 136)
        self.assertEqual(len(routes()), 142)
        self.assertIn(('POST', PASSWORD_ALIAS), routes())
        self.assertEqual(routes()[('POST', PASSWORD_ALIAS)][0]['id'], 'verify_password_change_otp')
        self.assertEqual(OPERATIONS['verify_password_change_otp']['path'],
                         '/Identity/v2/Authentication/users/password-change/otp/verify')
        for unresolved in CATALOG['unresolved_references']:
            self.assertFalse(any(path == unresolved['path'] for _, path in routes()))
        response = self.client.post('/IDENTITY/v2/Authentication/users/password-change/otp/verify')
        self.assertEqual(response.status_code, 404)

    def test_both_password_verify_spellings_share_real_otp_workflow(self):
        bearer = self.token(login=True)
        primary = OPERATIONS['verify_password_change_otp']['path']
        for path in (primary, PASSWORD_ALIAS):
            response, answer = self.invoke('send_password_change_otp', {}, bearer)
            self.assertEqual(response.status_code, 200)
            response, answer = self.invoke('verify_password_change_otp',
                                           {'otpCode': self.settings.simulation_otp}, bearer, path=path)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(answer['isSuccess'])
            self.assertTrue(answer['data']['token'])
            validate(OPERATIONS['verify_password_change_otp']['response_schema'], answer)

    def test_get_token_requires_api_key_but_not_bearer(self):
        user = self.customers[0]
        payload = {'nationalCode': user['nationalCode'], 'mobileNumber': user['mobileNumber']}
        path = OPERATIONS['get_token']['path']
        bad = self.client.post(path, json=payload)
        self.assertEqual(bad.status_code, 401)
        self.assertEqual(bad.json()['statusCode'], 220)
        ok, answer = self.invoke('get_token', payload)
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(answer['isSuccess'])

    def test_initial_token_cannot_skip_bank_login(self):
        bearer = self.token()
        response, answer = self.invoke('get_customer_deposits', {}, bearer)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(answer['statusCode'], 220)
        bearer = self.token(login=True)
        response, answer = self.invoke('get_customer_deposits', {}, bearer)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(answer['data']['items'])

    def test_existing_two_customers_keep_separate_sessions_and_accounts(self):
        self.assertEqual(len(self.customers), 2)
        first, second = self.token(0, login=True), self.token(1, login=True)
        self.assertNotEqual(first, second)
        r1, a1 = self.invoke('get_customer_deposits', {}, first)
        r2, a2 = self.invoke('get_customer_deposits', {}, second)
        self.assertEqual((r1.status_code, r2.status_code), (200, 200))
        accounts1 = {x['depositNumber'] for x in a1['data']['items']}
        accounts2 = {x['depositNumber'] for x in a2['data']['items']}
        self.assertTrue(accounts1 and accounts2)
        self.assertFalse(accounts1 & accounts2)
        response, answer = self.invoke('get_customer_deposits', {}, first,
                                       headers={'X-Bank-National-Code': self.customers[1]['nationalCode']})
        self.assertEqual(response.status_code, 401)
        self.assertFalse(answer['isSuccess'])

    def test_session_expiry_and_token_expiry_are_distinct(self):
        at = int(time.time())
        with patch('bank_api.simulator.now', return_value=at):
            initial = self.token()
        user = self.customers[0]
        with patch('bank_api.simulator.now', return_value=at + 60):
            response, answer = self.invoke('login_um', {'userName': user['userName'], 'password': user['password']}, initial)
        self.assertEqual(response.status_code, 200)
        login_token = answer['data']['accessToken']
        with patch('bank_api.simulator.now', return_value=at + 3599):
            response, _ = self.invoke('get_customer_deposits', {}, login_token)
        self.assertEqual(response.status_code, 200)
        with patch('bank_api.simulator.now', return_value=at + 3601):
            response, answer = self.invoke('get_customer_deposits', {}, initial)
            self.assertEqual(response.status_code, 401)
            self.assertEqual(answer['statusCode'], 220)
            response, _ = self.invoke('get_customer_deposits', {}, login_token)
            self.assertEqual(response.status_code, 200)
        with patch('bank_api.simulator.now', return_value=at + 61 + self.settings.bank_session_ttl_seconds):
            response, answer = self.invoke('get_customer_deposits', {}, login_token)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(answer['statusCode'], 220)

    def test_two_clients_for_one_customer_do_not_share_otp_grants(self):
        first, second = self.token(0, login=True), self.token(0, login=True)
        self.assertNotEqual(first, second)
        response, _ = self.invoke('send_password_change_otp', {}, first)
        self.assertEqual(response.status_code, 200)
        response, answer = self.invoke('verify_password_change_otp',
                                       {'otpCode': self.settings.simulation_otp}, second)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(answer['isSuccess'])
        response, answer = self.invoke('verify_password_change_otp',
                                       {'otpCode': self.settings.simulation_otp}, first)
        self.assertEqual(response.status_code, 200)
        response, answer = self.invoke('get_customer_deposits', {}, second)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(answer['data']['items'])

    def test_cross_customer_get_token_pair_is_rejected(self):
        response, answer = self.invoke('get_token', {
            'nationalCode': self.customers[0]['nationalCode'],
            'mobileNumber': self.customers[1]['mobileNumber'],
        })
        self.assertEqual(response.status_code, 401)
        self.assertFalse(answer['isSuccess'])

    def test_contract_rejects_plaintext_on_encrypted_endpoint(self):
        bearer = self.token()
        response = self.client.post(OPERATIONS['login_um']['path'], json={
            'userName': self.customers[0]['userName'], 'password': self.customers[0]['password'],
        }, headers={'X-Api-Key': self.settings.api_key, 'Authorization': 'Bearer ' + bearer})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()['isSuccess'])

    def test_get_query_and_body_contracts(self):
        bearer = self.token(login=True)
        response, answer = self.invoke('get_sejam_token', {'nationalCode': self.customers[0]['nationalCode']}, bearer)
        self.assertEqual(response.status_code, 200)
        headers = {'X-Api-Key': self.settings.api_key, 'Authorization': 'Bearer ' + bearer}
        path = OPERATIONS['get_sejam_token']['path']
        response = self.client.get(path, params=[('nationalCode', 'a'), ('nationalCode', 'b')], headers=headers)
        self.assertEqual(response.status_code, 400)
        response = self.client.request('GET', path, json={'nationalCode': self.customers[0]['nationalCode']}, headers=headers)
        self.assertEqual(response.status_code, 400)

    def test_ambiguous_operations_stay_blocked_by_default(self):
        self.assertEqual(self.settings.password_profile, 'unconfirmed')
        self.assertEqual(self.settings.payment_profile, 'unconfirmed')
        bearer = self.token(login=True)
        response, answer = self.invoke('change_password', {
            'currentUsername': 'old', 'newUsername': 'new', 'token': 'not-consumed',
        }, bearer)
        self.assertEqual(response.status_code, 409)
        response, answer = self.invoke('generate_payment_url', {
            'paymentToken': 'not-issued', 'amount': 100000, 'serviceType': 91001,
            'payId': 'SIM-FUND-1', 'extraData': '',
        }, bearer)
        self.assertEqual(response.status_code, 409)

    def test_cors_preflight_for_both_clients_needs_no_bank_credentials(self):
        for origin in ORIGINS:
            response = self.client.options(OPERATIONS['get_token']['path'], headers={
                'Origin': origin, 'Access-Control-Request-Method': 'POST',
                'Access-Control-Request-Headers': 'authorization,content-type,x-api-key,x-bank-national-code',
            })
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers['access-control-allow-origin'], origin)
            self.assertIn('Origin', response.headers['vary'])
            self.assertNotIn('*', response.headers['access-control-allow-methods'])
            self.assertIn('authorization', response.headers['access-control-allow-headers'].lower())

    def test_cors_allows_documented_methods_and_local_tracking_headers(self):
        for method in ('GET', 'POST', 'PUT', 'DELETE'):
            response = self.client.options('/Bank/v2/GiftCards/order/preview', headers={
                'Origin': ORIGINS[1], 'Access-Control-Request-Method': method,
                'Access-Control-Request-Headers':
                    'x-api-key,x-sophia-operation-ref,x-sophia-phase-ref,x-sophia-payload-digest,x-sophia-installment-guard',
            })
            self.assertEqual(response.status_code, 200)

    def test_cors_refuses_unlisted_origins_methods_and_headers(self):
        for origin in ('https://unlisted.example', 'null', ORIGINS[1] + '.unlisted.example'):
            response = self.client.options(OPERATIONS['get_token']['path'], headers={
                'Origin': origin, 'Access-Control-Request-Method': 'POST',
                'Access-Control-Request-Headers': 'content-type,x-api-key',
            })
            self.assertEqual(response.status_code, 400)
            self.assertNotIn('access-control-allow-origin', response.headers)
            response = self.client.get('/health/live', headers={'Origin': origin})
            self.assertEqual(response.status_code, 403)
            self.assertNotIn('access-control-allow-origin', response.headers)
        for method, headers in (('PATCH', 'x-api-key'), ('POST', 'x-arbitrary-admin-header')):
            response = self.client.options(OPERATIONS['get_token']['path'], headers={
                'Origin': ORIGINS[1], 'Access-Control-Request-Method': method,
                'Access-Control-Request-Headers': headers,
            })
            self.assertEqual(response.status_code, 400)

    def test_allowed_browser_can_read_bank_auth_errors_and_mode(self):
        response = self.client.post(OPERATIONS['get_token']['path'], json={}, headers={'Origin': ORIGINS[1]})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers['access-control-allow-origin'], ORIGINS[1])
        self.assertEqual(response.headers['x-bank-mode'], 'simulator')
        self.assertIn('x-bank-mode', response.headers['access-control-expose-headers'].lower())
        self.assertEqual(set(response.json()), {'data', 'statusCode', 'message', 'isSuccess'})

    def test_host_allowlist_also_applies_before_cors_preflight(self):
        response = self.client.get('/health/live', headers={'Host': 'unlisted.example'})
        self.assertEqual(response.status_code, 400)
        response = self.client.options(OPERATIONS['get_token']['path'], headers={
            'Host': 'unlisted.example', 'Origin': ORIGINS[1],
            'Access-Control-Request-Method': 'POST',
        })
        self.assertEqual(response.status_code, 400)
        response = self.client.get('/health/live', headers={'Host': '192.168.250.199:7060'})
        self.assertEqual(response.status_code, 200)

    def test_non_browser_client_does_not_need_origin(self):
        response = self.client.get('/health/ready')
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('access-control-allow-origin', response.headers)
        self.assertEqual(response.headers['x-bank-mode'], 'simulator')

    def test_cors_configuration_requires_exact_explicit_origins(self):
        for bad in ('*', 'null', 'https://*.example.com', 'https://example.com/',
                    'https://example.com/path', 'https://user@example.com', 'https://@example.com',
                    'https://example.com?x=1', 'https://example.com#fragment', 'https://example.com:bad'):
            with self.subTest(origin=bad), self.assertRaises(ValueError):
                replace(self.settings, allowed_origins=(bad,)).check()
        for good in ('http://localhost:3000', 'http://192.168.250.199:7060', 'https://example.com'):
            replace(self.settings, allowed_origins=(good,)).check()

    def test_openapi_contains_wire_and_decrypted_contracts_for_alias(self):
        document = self.app.openapi()
        primary = document['paths'][OPERATIONS['verify_password_change_otp']['path']]['post']
        alias = document['paths'][PASSWORD_ALIAS]['post']
        self.assertEqual(alias['x-plaintext-request-schema'], primary['x-plaintext-request-schema'])
        self.assertEqual(alias['x-decrypted-response-schema'], primary['x-decrypted-response-schema'])
        self.assertEqual(alias['requestBody']['content']['application/json']['schema']['required'],
                         ['encryptedKey', 'encryptedData'])
        self.assertEqual(alias['security'], [{'ApiKey': [], 'Bearer': []}])


if __name__ == '__main__':
    unittest.main()
