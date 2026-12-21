import asyncio

import pytest
from starlette.requests import Request

from app.v3.config.settings import V3Settings
from app.v3.security.local_access import allow_local
from scripts.container import DesktopPort, desktop_url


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
