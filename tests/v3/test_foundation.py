"""Local API/lifecycle, configuration isolation and relevant V2 wiring regression."""

import ast
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import main
from app.v3.config.settings import V3Settings


def app_for(monkeypatch, environment, **options):
    monkeypatch.setattr(main, "read_environment", lambda: environment)
    return main.create_app(**options)


def local_client(app, *, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)):
    return TestClient(app, base_url=base_url, client=client)


def test_defaults_and_namespace_isolation():
    settings = V3Settings.from_environment({"NIUSHA_V2_ENABLED": "true", "NIUSHA_V2_MODEL": "other"})
    assert not settings.enabled
    assert settings.model == "qwen3.8:27b"
    settings = V3Settings.from_environment({"NIUSHA_V3_ENABLED": "true", "NIUSHA_V3_NUM_CTX": "8192",
                                           "NIUSHA_V3_MAX_OUTPUT_TOKENS": "1024", "NIUSHA_V2_NUM_CTX": "4096"})
    assert settings.enabled and settings.num_ctx == 8192 and settings.max_output_tokens == 1024
    assert settings.tool_catalog_mode == "full"


def test_disabled_settings_ignore_dormant_invalid_values():
    assert not V3Settings.from_environment({"NIUSHA_V3_ENABLED": "false", "NIUSHA_V3_NUM_CTX": "bad"}).enabled


@pytest.mark.parametrize("override", [{"NIUSHA_V3_ENVIRONMENT": "PRODUCTION"},
                                       {"NIUSHA_V3_ENVIRONMENT": "SANDBOX"},
                                       {"NIUSHA_V3_MAX_OUTPUT_TOKENS": "16384"},
                                       {"NIUSHA_V3_NUM_CTX": "0"},
                                       {"NIUSHA_V3_MAX_ITERATIONS": "0"},
                                       {"NIUSHA_V3_MODEL": "  "},
                                       {"NIUSHA_V3_ENABLED": "yes"}])
def test_invalid_settings_rejected(override):
    with pytest.raises((ValidationError, ValueError)):
        V3Settings.from_environment({"NIUSHA_V3_ENABLED": "true", **override})


def test_enabled_foundation_and_no_implemented_future_endpoints(monkeypatch, caplog):
    app = app_for(monkeypatch, {"NIUSHA_V3_ENABLED": "true"})
    caplog.set_level("INFO", logger="niusha.v3.foundation")
    with local_client(app) as client:
        health = client.get("/api/v3/health")
        assert health.status_code == 200 and health.headers["cache-control"] == "no-store"
        assert health.json() == {"assistant_version": "v3", "milestone": "M01", "schema_version": 1,
                                 "status": "foundation_ready", "ready": True, "environment": "MOCK",
                                 "agent_available": False, "persistence_available": False, "banking_available": False}
        page = client.get("/v3")
        assert page.status_code == 200 and "Niusha V3 Playground" in page.text
        assert page.headers["cache-control"] == "no-store"
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        for path in ("/static/v3/playground.js", "/static/v3/playground.css"):
            assert client.get(path).status_code == 200
        assert client.get("/api/v3/conversations").status_code == 404
        assert client.post("/api/v3/conversations", json={}).status_code == 404
        assert client.get("/api/v3/mock-banking/data").status_code == 404
        assert client.post("/api/v3/mock-banking/reset").status_code == 404
        assert "/api/v3/health" in client.get("/openapi.json").json()["paths"]
    lifecycle = [json.loads(r.getMessage())["event"] for r in caplog.records if r.name == "niusha.v3.foundation"]
    assert lifecycle == ["FOUNDATION_STARTED", "FOUNDATION_STOPPED"]
    with local_client(app):
        pass


def test_no_lifespan_no_readiness(monkeypatch):
    app = app_for(monkeypatch, {"NIUSHA_V3_ENABLED": "true"})
    client = local_client(app)
    try:
        response = client.get("/api/v3/health")
        assert response.status_code == 503 and response.json()["status"] == "not_started"
    finally:
        client.close()


@pytest.mark.parametrize("environment,status", [({}, "disabled"),
                                               ({"NIUSHA_V3_ENABLED": "true", "NIUSHA_V3_NUM_CTX": "PRIVATE-INVALID-VALUE"},
                                                "invalid_configuration")])
def test_not_ready_does_not_leak_configuration_or_break_v2(monkeypatch, caplog, environment, status):
    with local_client(app_for(monkeypatch, environment)) as client:
        response = client.get("/api/v3/health")
        assert response.status_code == 503 and response.json()["status"] == status
        assert not response.json()["ready"]
        assert "PRIVATE-INVALID-VALUE" not in response.text + caplog.text
        assert client.get("/v3").status_code == 200
        assert client.get("/api/v2/readiness").json() == {"status": "disabled"}
        assert client.get("/v2").status_code == 200


@pytest.mark.parametrize("headers", [{"Origin": "http://attacker.invalid"}, {"Host": "attacker.invalid"},
                                      {"X-Forwarded-For": "127.0.0.1"}, {"Forwarded": "for=127.0.0.1"},
                                      {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"},
                                      [("Host", "127.0.0.1"), ("Host", "127.0.0.1")],
                                      [("Origin", "http://127.0.0.1"), ("Origin", "http://127.0.0.1")]])
def test_reject_untrusted_local_ingress(monkeypatch, headers):
    app = app_for(monkeypatch, {"NIUSHA_V3_ENABLED": "true"})
    with local_client(app) as client:
        assert client.get("/v3", headers=headers).status_code == 404
        assert client.get("/api/v3/health", headers=headers).status_code == 404


def test_lan_opt_in_v2_does_not_enable_v3_remote_access(monkeypatch):
    app = app_for(monkeypatch, {"NIUSHA_V3_ENABLED": "true", "NIUSHA_V2_ENABLED": "true",
                                "NIUSHA_V2_MODEL": "", "NIUSHA_V2_ALLOW_LAN": "true",
                                "NIUSHA_V2_ALLOWED_NETWORKS": "192.168.1.0/24", "NIUSHA_V2_ALLOWED_HOSTS": "192.168.1.10"})
    with local_client(app, base_url="http://192.168.1.10", client=("192.168.1.20", 50000)) as client:
        assert client.get("/v2").status_code == 200
        assert client.get("/api/v2/readiness").json() == {"status": "invalid_model"}
        assert client.get("/v3").status_code == 404
        assert client.get("/api/v3/health").status_code == 404


def test_local_development_false_hides_foundation(monkeypatch):
    with local_client(app_for(monkeypatch, {"NIUSHA_V3_ENABLED": "true"}, local_development=False)) as client:
        assert client.get("/v3").status_code == 404
        assert client.get("/api/v3/health").status_code == 404


def test_v2_wiring_and_root_remain_independent(monkeypatch):
    # Compare existing routes with V3 disabled/enabled, no provider connection.
    snapshots = []
    for enabled in ("false", "true"):
        app = app_for(monkeypatch, {"NIUSHA_V3_ENABLED": enabled, "NIUSHA_V2_ENABLED": "false"})
        with local_client(app) as client:
            redirect = client.get("/", follow_redirects=False)
            assert redirect.status_code == 307 and redirect.headers["location"] == "/v2"
            paths = client.get("/openapi.json").json()["paths"]
            snapshots.append((client.get("/v2").content, client.get("/api/v2/readiness").json(),
                              {p: value for p, value in paths.items() if p.startswith("/api/v2/")}))
    assert snapshots[0] == snapshots[1]


def test_v3_never_initializes_v2_or_connects_provider(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("M01 must not initialize a V2 provider or Playground")
    monkeypatch.setattr(main, "V2OllamaProvider", forbidden)
    monkeypatch.setattr(main, "V2Playground", forbidden)
    transport = httpx.MockTransport(forbidden)
    with local_client(app_for(monkeypatch, {"NIUSHA_V3_ENABLED": "true"}, v2_transport=transport)) as client:
        assert client.get("/api/v3/health").status_code == 200


def test_no_v2_imports_in_v3_packages():
    root = Path(__file__).resolve().parents[2] / "app" / "v3"
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                assert not any(alias.name == "app.v2" or alias.name.startswith("app.v2.") for alias in node.names), path
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                assert not (module == "app.v2" or module.startswith("app.v2.") or
                            (node.level and (module == "v2" or module.startswith("v2.") or
                                             any(alias.name == "v2" for alias in node.names)))), path
