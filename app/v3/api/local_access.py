"""Direct development access: loopback by default, explicit private LAN opt-in.

This is not customer authentication. Never use this boundary for real banking
or private customer data. Uvicorn must run with --no-proxy-headers.
"""

from ipaddress import IPv4Address, IPv4Network, ip_address
from typing import Protocol

from fastapi import Request


class AccessSettings(Protocol):
    enabled: bool
    allow_lan: bool
    environment: str
    allowed_hosts: tuple[str, ...]
    allowed_networks: tuple[IPv4Network, ...]


def _loopback(host: str | None) -> bool:
    try:
        return host == "localhost" or ip_address(host).is_loopback
    except (TypeError, ValueError):
        return False


def allow_local(request: Request, settings: AccessSettings | None = None) -> bool:
    server = request.scope.get("server")
    hosts = request.headers.getlist("host")
    origins = request.headers.getlist("origin")
    if (request.client is None or server is None or len(hosts) != 1
            or len(origins) > 1 or hosts[0].endswith(":")
            or any(name == "forwarded" or name.startswith("x-forwarded-") for name in request.headers)
            or request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}):
        return False
    try:
        url = request.url
        port = url.port
        if (url.scheme not in {"http", "https"} or url.netloc != hosts[0]
                or url.username is not None or not (port is None or 1 <= port <= 65535)
                or (origins and origins[0] != f"{url.scheme}://{url.netloc}")):
            return False
        peer = ip_address(request.client.host)
        # Docker Desktop masks the original peer. LAN filtering for this
        # dedicated mapping must already have happened on the Windows host.
        desktop = request.scope.get("niusha.desktop_bind")
        if desktop is not None:
            if desktop == "127.0.0.1":
                return url.hostname in {"127.0.0.1", "localhost"}
            return bool(settings and settings.enabled and settings.allow_lan
                        and settings.environment == "MOCK" and desktop == url.hostname
                        and desktop in settings.allowed_hosts)
        if _loopback(str(peer)) and _loopback(server[0]) and _loopback(url.hostname):
            return True
        if settings is None or not settings.enabled or not settings.allow_lan or settings.environment != "MOCK":
            return False
        # When Uvicorn binds to 0.0.0.0, ASGI normally reports the actual
        # destination socket IP. Also accept an explicitly wildcard bind.
        if url.hostname not in settings.allowed_hosts:
            return False
        if server[0] not in {"0.0.0.0", "::", url.hostname} and not (
                _loopback(server[0]) and _loopback(url.hostname)):
            return False
        if peer.is_loopback:
            return True
        if _loopback(url.hostname):
            return False
        peer = getattr(peer, "ipv4_mapped", None) or peer
        return isinstance(peer, IPv4Address) and any(peer in network for network in settings.allowed_networks)
    except (TypeError, ValueError):
        return False
