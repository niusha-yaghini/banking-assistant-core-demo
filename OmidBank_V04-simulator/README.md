# OmidBank standalone simulator

This directory contains the standalone synthetic simulator, version
`2.2.1-standalone.20261215`. It runs independently of the Niusha application.
The parent Compose project continues to use its configured HTTP endpoint.

## First checkout on Windows

Run these commands from this directory with the application's Python 3.12
environment available. The setup script needs `cryptography`.

```powershell
..\.venv\Scripts\python.exe scripts/setup_local.py
docker compose up -d --build
```

Check [readiness](http://127.0.0.1:7060/health/ready). The generated configuration
binds to loopback. Later starts need only the Compose command. Use a separate
port and project name if another simulator is already running.

Setup generates an ignored `.env`, key pair and synthetic fixtures from
`seed_templates/`. Rerunning it preserves existing files. The container reads
keys and fixtures through read-only mounts. On Linux the container user (UID
10001) needs read access to those mounts. Keep local credentials and the
private key outside Git. Keep the original package's checksum file separately
if you need to verify that distribution.

For a new client connection, configure the simulator URL, matching API key,
demo users and simulator **public** key in the client's private configuration.
The assistant's existing configuration is unchanged. When running a client
in Docker, use an address and public-key path reachable from that container.
The original Persian guides describe the upstream network profile. Use the
local settings instead of their example address and replace credential
placeholders locally.

## Isolated verification

```powershell
docker compose run --rm --no-deps bank-simulator python scripts/run_tests.py
```

The suite uses synthetic fixtures and temporary databases. The client and
smoke utility read `BANK_API_KEY` from the environment. The standalone Python
server also requires this variable. Compose reads it from the local `.env`.

- [Persian API and deployment guide](README_FA.md)
- [Rich demo profile](docs/RICH_DEMO_FA.md)
- [Original package test report](docs/TEST_REPORT_20261215.md)
