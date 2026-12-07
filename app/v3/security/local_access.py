"""Direct-loopback-only access for the synthetic M01 Playground.

This is a development boundary, not customer authentication. No LAN or proxy
access is enabled for V3. V2 retains its separate existing access policy.
"""

from ipaddress import ip_address

from fastapi import Request


def _loopback(host: str | None) -> bool:
    try:
        return host == "localhost" or ip_address(host).is_loopback
    except (TypeError, ValueError):
        return False


def allow_local(request: Request) -> bool:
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
        return (_loopback(request.client.host) and _loopback(server[0])
                and _loopback(url.hostname) and url.netloc == hosts[0]
                and url.username is None and (port is None or 1 <= port <= 65535)
                and (not origins or origins[0] == f"{url.scheme}://{url.netloc}"))
    except (TypeError, ValueError):
        return False
