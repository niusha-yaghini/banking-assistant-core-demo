"""M01 LAN opt-in, direct network boundary and V2 isolation."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.requests import Request

from app import main
from app.v3.infrastructure.settings import V3Settings
from app.v3.api.local_access import allow_local

LAN = {
    "NIUSHA_V3_ENABLED": "true",
    "NIUSHA_V3_ENVIRONMENT": "MOCK",
    "NIUSHA_V3_ALLOW_LAN": "true",
    "NIUSHA_V3_ALLOWED_NETWORKS": "192.168.250.0/24,10.20.30.0/24",
    "NIUSHA_V3_ALLOWED_HOSTS": "192.168.250.56,localhost,127.0.0.1",
}
HOST = "192.168.250.56"


def client_for(monkeypatch, *, overrides=None, host=HOST, peer="192.168.250.20", local_development=True):
    monkeypatch.setattr(main, "read_environment", lambda: LAN | (overrides or {}))
    return TestClient(main.create_app(local_development=local_development),
                      base_url=f"http://{host}:8000", client=(peer, 50000))


@pytest.mark.parametrize("peer", [HOST, "192.168.250.20", "10.20.30.7", "::ffff:192.168.250.20"])
def test_approved_lan_peer(monkeypatch, peer):
    with client_for(monkeypatch, peer=peer) as client:
        assert client.get("/").status_code == 200
        assert client.get("/v3").status_code == 200
        assert client.get("/api/v3/health", headers={"Origin": f"http://{HOST}:8000", "Sec-Fetch-Site": "same-origin"}).json()["status"] == "foundation_ready"
        assert client.get("/static/v3/playground.js").status_code == 200
        assert client.get("/static/v3/playground.css").status_code == 200
        assert client.get("/v2").status_code == 404
        assert client.get("/api/v3/conversations").status_code == 404


@pytest.mark.parametrize("peer", ["192.168.251.20", "10.20.31.7", "8.8.8.8", "::ffff:8.8.8.8", "fd00::7"])
def test_unapproved_peer(monkeypatch, peer):
    with client_for(monkeypatch, peer=peer) as client:
        assert client.get("/").status_code == 404
        assert client.get("/v3").status_code == 404
        assert client.get("/api/v3/health").status_code == 404


@pytest.mark.parametrize("headers", [
    {"Host": "192.168.250.57:8000"}, {"Host": "attacker.invalid:8000"},
    {"Host": "localhost:8000"}, {"Host": "127.0.0.1:8000"},
    {"Origin": "http://attacker.invalid"}, {"Origin": f"http://{HOST}:8001"},
    {"X-Forwarded-For": "192.168.250.20"}, {"Forwarded": "for=192.168.250.20"},
    {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"},
    [("Host", f"{HOST}:8000"), ("Host", f"{HOST}:8000")],
    [("Origin", f"http://{HOST}:8000"), ("Origin", f"http://{HOST}:8000")],
])
def test_unsafe_ingress_rejected(monkeypatch, headers):
    with client_for(monkeypatch) as client:
        assert client.get("/v3", headers=headers).status_code == 404
        assert client.get("/api/v3/health", headers=headers).status_code == 404


@pytest.mark.parametrize("overrides", [
    {"NIUSHA_V3_ALLOW_LAN": "false"}, {"NIUSHA_V3_ENABLED": "false"},
    {"NIUSHA_V3_ENVIRONMENT": "PRODUCTION"}, {"NIUSHA_V3_ENVIRONMENT": "SANDBOX"},
    {"NIUSHA_V3_ALLOWED_NETWORKS": ""}, {"NIUSHA_V3_ALLOWED_HOSTS": ""},
])
def test_lan_requires_valid_enabled_mock_configuration(monkeypatch, overrides):
    with client_for(monkeypatch, overrides=overrides) as client:
        assert client.get("/").status_code == 404
        assert client.get("/v3").status_code == 404
        assert client.get("/api/v3/health").status_code == 404


def test_non_development_disables_lan(monkeypatch):
    with client_for(monkeypatch, local_development=False) as client:
        assert client.get("/").status_code == 404
        assert client.get("/v3").status_code == 404
        assert client.get("/api/v3/health").status_code == 404


@pytest.mark.parametrize("overrides", [
    {"NIUSHA_V3_ALLOW_LAN": "yes"},
    {"NIUSHA_V3_ALLOWED_NETWORKS": "0.0.0.0/0"},
    {"NIUSHA_V3_ALLOWED_NETWORKS": "8.8.8.0/24"},
    {"NIUSHA_V3_ALLOWED_NETWORKS": "192.168.250.0"},
    {"NIUSHA_V3_ALLOWED_NETWORKS": "192.168.250.56/24"},
    {"NIUSHA_V3_ALLOWED_NETWORKS": "192.168.250.0/255.255.255.0"},
    {"NIUSHA_V3_ALLOWED_NETWORKS": "192.168.250.0/24,"},
    {"NIUSHA_V3_ALLOWED_NETWORKS": "fd00::/8"},
    {"NIUSHA_V3_ALLOWED_HOSTS": "*"},
    {"NIUSHA_V3_ALLOWED_HOSTS": "0.0.0.0"},
    {"NIUSHA_V3_ALLOWED_HOSTS": "8.8.8.8"},
    {"NIUSHA_V3_ALLOWED_HOSTS": "192.168.250.56:8000"},
    {"NIUSHA_V3_ALLOWED_HOSTS": "http://192.168.250.56"},
    {"NIUSHA_V3_ALLOWED_HOSTS": "localhost,127.0.0.1"},
])
def test_invalid_lan_configuration(overrides):
    with pytest.raises(ValidationError):
        V3Settings.from_environment(LAN | overrides)


@pytest.mark.parametrize("server,host,peer,expected", [
    ("0.0.0.0", HOST, "192.168.250.20", True),
    (HOST, HOST, "192.168.250.20", True),
    ("127.0.0.1", HOST, "192.168.250.20", False),
    ("8.8.8.8", HOST, "192.168.250.20", False),
    ("0.0.0.0", "localhost", "127.0.0.1", True),
    ("0.0.0.0", "127.0.0.1", "127.0.0.1", True),
    ("0.0.0.0", "localhost", "192.168.250.20", False),
    ("127.0.0.1", "localhost", "127.0.0.1", True),
])
def test_direct_socket_boundary(server, host, peer, expected):
    request = Request({"type": "http", "scheme": "http", "path": "/v3", "root_path": "",
                       "server": (server, 8000), "client": (peer, 50000),
                       "headers": [(b"host", f"{host}:8000".encode())]})
    assert allow_local(request, V3Settings.from_environment(LAN)) is expected


def test_invalid_config_local_diagnostics_and_root_available(monkeypatch):
    with client_for(monkeypatch, host="127.0.0.1", peer="127.0.0.1",
                    overrides={"NIUSHA_V3_ALLOWED_NETWORKS": "0.0.0.0/0"}) as client:
        assert client.get("/api/v3/health").status_code == 503
        assert client.get("/api/v3/health").json()["status"] == "invalid_configuration"
        assert client.get("/").status_code == 200
