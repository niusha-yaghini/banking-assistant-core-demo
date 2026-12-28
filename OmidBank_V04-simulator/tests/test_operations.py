"""Encrypted HTTP coverage for every documented semantic operation.

Historical, isolated fixtures exercise all operation families. The deployed v4
fixture and transfer profile are covered separately by financial and TCP tests.
No live bank connection is made.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import sys
import tempfile
import unittest

from fastapi.testclient import TestClient
from bank_api.app import create_app
from bank_api.config import Settings
from bank_api.contracts import OPERATIONS, validate
from bank_api.crypto import public_key, seal, decode_response
from standalone.endpoint_policy import install

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
# The inherited scenario functions use direct imports between their three files.
sys.path.insert(0, str(TESTS))
import scenarios
import scenarios_v21
import scenarios_v22


class ScenarioCaller:
    def __init__(self, http, cfg, label):
        self.http, self.cfg, self.label = http, cfg, label
        self.public = public_key(ROOT / "keys/simulator-public.pem")
        self.token, self.national = "", "0000000001"
        self.records = []

    def request(self, name, args=None, *, extra_headers=None):
        operation = OPERATIONS[name]
        args = {} if args is None else args
        wire, aes = seal(args, self.public, self.cfg.crypto_layout) if operation["encrypted"] else (args, None)
        headers = {"X-Api-Key": self.cfg.api_key, "X-Bank-National-Code": self.national}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        headers.update(extra_headers or {})
        if operation["method"] == "GET":
            kwargs = {"params": args} if operation.get("request_location") == "query" else {}
        else:
            kwargs = {"json": wire}
        response = self.http.request(operation["method"], operation["path"], headers=headers, **kwargs)
        answer = decode_response(response.json(), aes, self.cfg.crypto_layout, self.cfg.response_wrapper)
        self.records.append({"operation": name, "status": response.status_code,
                             "success": answer.get("isSuccess"), "scenario": self.label})
        return response, answer

    def __call__(self, name, args=None):
        if name == "get_token":
            self.national = args["nationalCode"]
        response, answer = self.request(name, args)
        assert response.status_code == 200 and answer.get("isSuccess") is True, (name, response.status_code, answer)
        validate(OPERATIONS[name]["response_schema"], answer)
        if name in ("get_token", "login_um"):
            self.token = answer["data"]["accessToken"]
        return answer["data"]


@contextmanager
def scenario(label, fixture, **overrides):
    with tempfile.TemporaryDirectory(prefix="bank-api-scenarios-") as temp:
        cfg = Settings(mode="simulator", api_key="standalone-scenario-key-" + "x" * 32,
            private_key_file=str(ROOT / "keys/simulator-private.pem"),
            crypto_layout="nonce-tag-ciphertext", database=str(Path(temp) / "bank.sqlite3"),
            fixture_file=str(TESTS / "fixtures" / fixture), allowed_hosts=("testserver",), **overrides)
        install()
        with TestClient(create_app(cfg)) as http:
            yield ScenarioCaller(http, cfg, label)


class AllOperationsTests(unittest.TestCase):
    def test_all_136_operations_over_encrypted_http(self):
        calls = []
        with scenario("base", "legacy-customers.json",
                      password_profile="demo-documented-fields-as-passwords") as api:
            scenarios.run_all(api)
            calls.extend(api.records)
        with scenario("v21", "v22-customers.json") as api:
            scenarios_v21.run_new(api)
            calls.extend(api.records)
        with scenario("v22", "v22-customers.json",
                      payment_profile="demo-explicit-service-map") as api:
            scenarios_v22.run_part4(api)
            calls.extend(api.records)
        observed = {row["operation"] for row in calls if row["status"] == 200 and row["success"]}
        self.assertEqual(set(OPERATIONS), observed)
        self.assertEqual(len(observed), 136)
        print("\nALL_OPERATIONS=" + json.dumps({"operations": len(observed),
            "http_requests": len(calls), "profiles": "explicit test profiles for two ambiguous operations"}))
