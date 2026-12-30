"""Run the actual entrypoint over TCP and verify shared persistent state."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import socket
import secrets
import subprocess
import sys
import tempfile
import time
import unittest

import httpx
from client.bank_client import BankClient
from scripts.smoke import run

ROOT = Path(__file__).resolve().parents[1]


class StandaloneTCPTests(unittest.TestCase):
    def test_real_entrypoint_two_clients_and_restart(self):
        with tempfile.TemporaryDirectory(prefix="bank-simulator-tcp-") as temp:
            database = Path(temp) / "bank.sqlite3"
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = int(os.getenv("BANK_TEST_PORT", sock.getsockname()[1]))
            url = f"http://127.0.0.1:{port}"
            env = dict(os.environ, BANK_MODE="simulator", BANK_API_HOST="127.0.0.1", BANK_API_PORT=str(port),
                BANK_DATABASE=str(database), BANK_PUBLIC_URL="http://192.168.250.199:7060",
                BANK_ALLOWED_HOSTS="127.0.0.1,localhost,192.168.250.199",
                BANK_API_KEY=secrets.token_urlsafe(32),
                BANK_PRIVATE_KEY_FILE=str(ROOT / "keys/simulator-private.pem"),
                BANK_FIXTURE_FILE=str(ROOT / "fixtures/customers.json"),
                BANK_PASSWORD_CHANGE_PROFILE="unconfirmed", BANK_SIM_PAYMENT_PROFILE="unconfirmed",
                BANK_SIM_TRANSFER_PROFILE="sepah-demo-v2", BANK_CRYPTO_LAYOUT="nonce-tag-ciphertext",
                BANK_RESPONSE_WRAPPER="encryptedData", BANK_EXPOSE_DOCS="true",
                BANK_ALLOWED_ORIGINS="http://192.168.250.199:7060,http://localhost:5173")

            @contextmanager
            def running():
                with (Path(temp) / "server.log").open("a") as log:
                    process = subprocess.Popen([sys.executable, "-m", "standalone.server"],
                        cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
                    try:
                        deadline = time.monotonic() + 20
                        with httpx.Client(timeout=1, trust_env=False) as http:
                            while time.monotonic() < deadline:
                                if process.poll() is not None:
                                    self.fail("Server startup failed: " + (Path(temp) / "server.log").read_text())
                                try:
                                    response = http.get(url + "/health/ready")
                                    if response.status_code == 200 and response.json()["status"] == "ready":
                                        break
                                except httpx.HTTPError:
                                    pass
                                time.sleep(0.1)
                            else:
                                self.fail("Server readiness deadline exceeded")
                        yield
                    finally:
                        process.terminate()
                        try:
                            process.wait(timeout=10)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait(timeout=5)

            with running():
                summary = run(url, api_key=env["BANK_API_KEY"], transactions=True)
                with BankClient(url, api_key=env["BANK_API_KEY"]) as bank:
                    bank.login_demo("demo1")
                    before_restart = bank.call("get_customer_deposits")["data"]
                    loan_before = bank.call("get_installments", {"loanNumber": "L1004", "pageNumber": 0,
                        "pageSize": 50, "installmentType": 1})["data"]
                schema = httpx.get(url + "/openapi.json", trust_env=False).json()
                self.assertEqual(schema["servers"], [{"url": "http://192.168.250.199:7060"}])
                self.assertEqual(schema["x-contract-sha256"], hashlib.sha256((ROOT / "contracts/operations.json").read_bytes()).hexdigest())
                count = sum(len(methods) for methods in schema["paths"].values())
                self.assertEqual(count, 142)
                ids = {x for methods in schema["paths"].values() for operation in methods.values()
                       for x in operation["x-operation-ids"]}
                self.assertEqual(len(ids), 136)
            with running():
                with BankClient(url, api_key=env["BANK_API_KEY"]) as bank:
                    bank.login_demo("demo1")
                    self.assertEqual(bank.call("get_customer_deposits")["data"], before_restart)
                    self.assertEqual(bank.call("get_installments", {"loanNumber": "L1004", "pageNumber": 0,
                        "pageSize": 50, "installmentType": 1})["data"], loan_before)
            summary["restart_preserved_balances_and_installments"] = True
            summary["openapi_method_path_pairs"] = 142
            print("\nTCP_SMOKE=" + json.dumps(summary, ensure_ascii=False))
