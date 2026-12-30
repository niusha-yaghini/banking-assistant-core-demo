"""Document-preserving HTTP client and CLI; encryption is applied on the wire.

python -m client.bank_client --user demo1 call get_customer_deposits --json '{}'
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import httpx
from bank_api.contracts import OPERATIONS, validate
from bank_api.crypto import public_key, seal, decode_response

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URL = os.getenv("BANK_PUBLIC_URL", "http://127.0.0.1:7060")
DEFAULT_KEY = os.getenv("BANK_API_KEY", "")


class BankAPIError(RuntimeError):
    def __init__(self, status: int, payload: Any):
        self.status, self.payload = status, payload
        super().__init__(f"HTTP {status}: {json.dumps(payload, ensure_ascii=False)}")


class BankClient:
    def __init__(self, base_url: str = DEFAULT_URL, api_key: str = DEFAULT_KEY,
                 public_key_file: str | Path = ROOT / "keys/simulator-public.pem",
                 *, timeout: float = 20, transport=None):
        self.base_url = base_url.rstrip("/")
        if not api_key:
            raise ValueError("Set BANK_API_KEY or supply --api-key")
        self.api_key = api_key
        self.public_key = public_key(public_key_file)
        self.token = ""
        self.national_code = ""
        self.http = httpx.Client(base_url=self.base_url, timeout=timeout,
                                 trust_env=False, follow_redirects=False, transport=transport)

    def close(self):
        self.http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def request(self, operation_id: str, payload: dict | None = None, *, headers=None):
        operation = OPERATIONS[operation_id]
        payload = {} if payload is None else payload
        aes_key = None
        wire = payload
        if operation["encrypted"]:
            wire, aes_key = seal(payload, self.public_key, "nonce-tag-ciphertext")
        request_headers = {"X-Api-Key": self.api_key, "Accept": "application/json"}
        if self.token:
            request_headers["Authorization"] = "Bearer " + self.token
        if self.national_code:
            request_headers["X-Bank-National-Code"] = self.national_code
        request_headers.update(headers or {})
        method = operation["method"]
        if method == "GET":
            arguments = {"params": payload} if operation.get("request_location") == "query" else {}
            if payload and not arguments:
                raise ValueError("This GET operation has no documented request parameters")
        else:
            arguments = {"json": wire}
        response = self.http.request(method, operation["path"], headers=request_headers, **arguments)
        try:
            answer = decode_response(response.json(), aes_key, "nonce-tag-ciphertext", "encryptedData")
        except (ValueError, TypeError) as exc:
            raise BankAPIError(response.status_code, {"message": "Response was not a supported JSON/encryption envelope"}) from exc
        return response.status_code, answer

    def call(self, operation_id: str, payload: dict | None = None, *, headers=None):
        status, answer = self.request(operation_id, payload, headers=headers)
        if status != 200 or not isinstance(answer, dict) or answer.get("isSuccess") is not True:
            raise BankAPIError(status, answer)
        validate(OPERATIONS[operation_id]["response_schema"], answer)
        if operation_id in ("get_token", "login_um"):
            self.token = answer["data"]["accessToken"]
        if operation_id == "get_token":
            self.national_code = payload["nationalCode"]
        return answer

    def login(self, *, national_code: str, mobile_number: str, username: str, password: str):
        # A fresh access token is independent of another client's session.
        self.token = ""
        self.national_code = ""
        self.call("get_token", {"nationalCode": national_code, "mobileNumber": mobile_number})
        return self.call("login_um", {"userName": username, "password": password})

    def login_demo(self, user: str = "demo1", password: str | None = None):
        fixture = json.loads((ROOT / "fixtures/customers.json").read_text(encoding="utf-8"))
        seed = next((x for x in fixture["users"] if x["userName"] == user), None)
        if seed is None:
            raise ValueError("Unknown source-defined demo user")
        return self.login(national_code=seed["nationalCode"], mobile_number=seed["mobileNumber"],
                          username=seed["userName"], password=seed["password"] if password is None else password)

    def extension(self, path: str, payload: dict | None = None):
        allowed = {"/__simulator/v1/operations/status", "/__simulator/v1/capabilities",
                   "/__simulator/v1/installments/schedule", "/__simulator/v1/installments/rows"}
        if path not in allowed:
            raise ValueError("Unknown simulator extension path")
        request_headers = {
            "X-Api-Key": self.api_key, "Authorization": "Bearer " + self.token,
            "X-Bank-National-Code": self.national_code}
        if path.endswith("/capabilities"):
            if payload:
                raise ValueError("Capabilities GET has no request body")
            response = self.http.get(path, headers=request_headers)
            answer = response.json()
        else:
            wire, aes_key = seal(payload, self.public_key, "nonce-tag-ciphertext")
            response = self.http.post(path, json=wire, headers=request_headers)
            answer = decode_response(response.json(), aes_key, "nonce-tag-ciphertext", "encryptedData")
        if response.status_code != 200:
            raise BankAPIError(response.status_code, answer)
        return answer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.getenv("BANK_PUBLIC_URL", DEFAULT_URL))
    parser.add_argument("--api-key", default=os.getenv("BANK_API_KEY", DEFAULT_KEY))
    parser.add_argument("--user", choices=("demo1", "demo2"), default="demo1")
    parser.add_argument("--password", default=os.getenv("BANK_DEMO_PASSWORD"))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("login", help="Get access token and log in to bank services")
    sub.add_parser("list", help="List documented operations")
    call = sub.add_parser("call", help="Log in and call one documented operation")
    call.add_argument("operation", choices=sorted(OPERATIONS))
    body = call.add_mutually_exclusive_group()
    body.add_argument("--json", default=None, help="Plaintext JSON object, encrypted by this client")
    body.add_argument("--json-file", type=Path, help="Read plaintext JSON from UTF-8 file")
    args = parser.parse_args()
    if args.command == "list":
        print(json.dumps([{k: op[k] for k in ("id", "title", "method", "path")} for op in OPERATIONS.values()], ensure_ascii=False, indent=2))
        return
    try:
        with BankClient(args.base_url, args.api_key) as bank:
            answer = bank.login_demo(args.user, args.password)
            if args.command == "call":
                data = json.loads(args.json_file.read_text(encoding="utf-8-sig") if args.json_file else args.json or "{}")
                answer = bank.call(args.operation, data)
            print(json.dumps(answer, ensure_ascii=False, indent=2))
    except (BankAPIError, ValueError, httpx.HTTPError) as exc:
        parser.exit(1, str(exc) + "\n")


if __name__ == "__main__":
    main()
