"""One-process, standalone deployment of the documented synthetic bank API."""
from __future__ import annotations

import copy
import hashlib
import os
from pathlib import Path
from urllib.parse import urlsplit

from bank_api.app import create_app
from bank_api.config import Settings
from bank_api.contracts import routes
from .endpoint_policy import install

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_URL = "http://192.168.250.199:7060"
VERSION = "2.2.1-standalone.20261215"


def settings() -> Settings:
    # This distribution is a simulator. It cannot be switched to bank forwarding.
    if os.environ.get("BANK_MODE", "simulator") != "simulator":
        raise ValueError("This standalone distribution only supports BANK_MODE=simulator")
    defaults = {
        "BANK_MODE": "simulator",
        "BANK_API_HOST": "0.0.0.0", "BANK_API_PORT": "7060",
        "BANK_DATABASE": str(ROOT / "state/bank.sqlite3"),
        "BANK_PRIVATE_KEY_FILE": str(ROOT / "keys/simulator-private.pem"),
        "BANK_FIXTURE_FILE": str(ROOT / "fixtures/customers.json"),
        "BANK_ALLOWED_HOSTS": "192.168.250.199,localhost,127.0.0.1,bank-simulator",
        "BANK_ALLOWED_ORIGINS": "http://192.168.250.199:7060,http://localhost:3000,http://localhost:5173",
        "BANK_SIM_TRANSFER_PROFILE": "sepah-demo-v2",
        "BANK_SIM_SEED_PROFILE": "rich-v2",
        "BANK_CRYPTO_LAYOUT": "nonce-tag-ciphertext",
        "BANK_RESPONSE_WRAPPER": "encryptedData",
        "BANK_SIMULATION_OTP": "123456", "BANK_EXPOSE_DOCS": "true",
        "BANK_ENABLE_LEGACY_ROUTES": "false",
    }
    for key, value in defaults.items():
        os.environ.setdefault(key, value)
    cfg = Settings.from_env()
    if cfg.legacy_enabled:
        raise ValueError("Legacy routes are not part of this standalone distribution")
    return cfg


def application(cfg: Settings | None = None):
    cfg = cfg or settings()
    if cfg.mode != "simulator" or cfg.legacy_enabled:
        raise ValueError("Only the documented simulator routes are supported")
    if cfg.simulation_otp != "123456":
        raise ValueError("Standalone demo requires OTP 123456")
    install()
    app = create_app(cfg)
    original_openapi = app.openapi
    public_url = os.environ.get("BANK_PUBLIC_URL", DEFAULT_URL).rstrip("/")
    parsed = urlsplit(public_url)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.path or parsed.query or parsed.fragment or parsed.username):
        raise ValueError("BANK_PUBLIC_URL must be an HTTP(S) origin")

    def openapi():
        result = copy.deepcopy(original_openapi())
        result["info"].update(title="OmidBank standalone bank simulator", version=VERSION,
            description="Synthetic bank API. X-plaintext-request-schema describes the payload BEFORE encryption; x-decrypted-response-schema describes the response AFTER decryption. Documented names and types are preserved.")
        result["servers"] = [{"url": public_url}]
        result["x-contract-sha256"] = hashlib.sha256((ROOT / "contracts/operations.json").read_bytes()).hexdigest()
        for (method, path), operations in routes().items():
            entry = result["paths"][path][method.lower()]
            entry["x-operation-ids"] = [op["id"] for op in operations]
            entry["x-simulator-bank-session-required"] = any(op["bank_session"] for op in operations)
            if operations[0]["encrypted"] and cfg.response_wrapper == "encryptedData":
                entry["responses"]["200"] = {
                    "description": "Encrypted response; decrypt encryptedData using this request's AES key.",
                    "content": {"application/json": {"schema": {
                        "type": "object", "properties": {"encryptedData": {"type": "string"}},
                        "required": ["encryptedData"], "additionalProperties": False}}},
                }
            entry["responses"]["default"] = {
                "description": "Bank error envelope. Operation execution errors may be encrypted; early authentication, decryption or schema errors may be plaintext even on an encrypted route. Always check HTTP status, isSuccess and statusCode."}
        result["x-simulator-profile"] = {
            "transfer": cfg.transfer_profile, "cryptoLayout": cfg.crypto_layout,
            "responseWrapper": cfg.response_wrapper, "passwordChange": cfg.password_profile,
            "payment": cfg.payment_profile, "seed": cfg.demo_seed_profile, "mode": "simulator"}
        return result

    app.openapi = openapi
    return app


def main():
    import uvicorn
    cfg = settings()
    uvicorn.run(application(cfg), host=cfg.host, port=cfg.port, workers=1,
                access_log=False, proxy_headers=False, limit_concurrency=256,
                timeout_keep_alive=10, timeout_graceful_shutdown=25)


if __name__ == "__main__":
    main()
