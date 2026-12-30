import asyncio

import pytest
from starlette.requests import Request

from app.v3.infrastructure.settings import V3Settings
from app.v3.api.local_access import allow_local
from scripts.container import DesktopPort, desktop_url


@pytest.mark.parametrize("opt_in", [None, "false", "true"])
def test_desktop_uses_explicit_financial_setting_before_health(monkeypatch, opt_in):
    from scripts import container

    env = dict(DESKTOP_BIND="127.0.0.1", NIUSHA_V3_ENABLED="true",
               NIUSHA_V3_STORAGE_ENABLED="true", NIUSHA_V3_DATABASE_URL="postgresql://localhost/unused",
               NIUSHA_V3_AGENT_ENABLED="true", NIUSHA_V3_INTELLIGENCE_PROVIDER="mock",
               NIUSHA_V3_MOCK_BANKING_ENABLED="true", NIUSHA_V3_WORKFLOW_FIRST_ENABLED="true",
               NIUSHA_V3_TOOL_CATALOG_MODE="hybrid")
    if opt_in is not None:
        env["NIUSHA_V3_FINANCIAL_WORKFLOWS_ENABLED"] = opt_in
    monkeypatch.setattr(container.os, "environ", env)

    class HealthChecked(Exception):
        pass

    async def health(repo):
        assert repo.settings.financial_workflows_enabled == (opt_in == "true")
        assert repo.settings.workflow_first_enabled
        raise HealthChecked

    monkeypatch.setattr(container.PostgresRepository, "health", health)
    with pytest.raises(HealthChecked):
        asyncio.run(container.main())


def test_desktop_urls():
    assert desktop_url("postgresql://demo:a%40b@127.0.0.1:5433/demo?sslmode=prefer") == (
        "postgresql://demo:a%40b@host.docker.internal:5433/demo?sslmode=prefer"
    )
    assert desktop_url("redis://localhost:6380/0") == "redis://host.docker.internal:6380/0"
    assert desktop_url("postgresql://database/demo") == "postgresql://database/demo"


@pytest.mark.parametrize("bind,host,peer,extra,expected", [
    ("127.0.0.1", "127.0.0.1", "172.30.251.1", [], True),
    ("127.0.0.1", "localhost", "172.30.251.1", [], True),
    ("127.0.0.1", "192.168.250.56", "172.30.251.1", [], False),
    ("127.0.0.1", "localhost", "172.30.251.3", [], False),
    ("192.168.250.56", "192.168.250.56", "172.30.251.1", [], True),
    ("192.168.250.56", "localhost", "172.30.251.1", [], False),
    ("192.168.250.56", "192.168.250.56", "172.30.251.3", [], False),
    ("192.168.250.56", "192.168.250.56", "172.30.251.1", [(b"forwarded", b"for=localhost")], False),
    ("192.168.250.56", "192.168.250.56", "172.30.251.1", [(b"origin", b"http://other")], False),
])
def test_port_mapping(bind, host, peer, extra, expected):
    settings = V3Settings(enabled=True, allow_lan=bind != "127.0.0.1",
                          allowed_hosts="192.168.250.56", allowed_networks="192.168.250.0/24")
    scope = dict(type="http", path="/", server=("172.30.251.2", 8000), client=(peer, 50000),
                 headers=[(b"host", f"{host}:8000".encode()), *extra])

    async def check(mapped, receive, send):
        assert allow_local(Request(mapped), settings) is expected

    asyncio.run(DesktopPort(check, bind)(scope, None, None))
