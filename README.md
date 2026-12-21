# Niusha Banking Assistant

## Docker Desktop on the configured Windows workstation

Stop the native Python worker with Ctrl+C before switching to Docker. Two V3
workers must never recover runs against the same database. With Docker Desktop
running, start from the repository root in PowerShell.

```powershell
docker compose up -d --build
```

Open [V3 Chat](http://127.0.0.1:8000/) or [health](http://127.0.0.1:8000/api/v3/health).
Use `docker compose ps` to check readiness and `docker compose down` to stop.
Rebuild after editing the UI. The container runs one worker with financial
workflows disabled. Keep the configured V3 settings in the ignored `.env`.
Compose forwards only listed V3 variables. Avoid printing resolved Compose
configuration because it includes credentials.

This deployment uses the existing migrated PostgreSQL service on the host
(`niusha-v3-postgres`, port 5433, restart policy `unless-stopped`). It waits
for database readiness and translates loopback database and Redis URLs to
`host.docker.internal`. It never creates, migrates or replaces the existing
database. A manually stopped database must be started again. For a fresh
installation provision and migrate the database once using the section below.
Keep the external simulator and Ollama reachable from Docker Desktop.

### Optional company LAN setup

Docker Desktop masks the original client IP. The private bridge uses
`172.30.251.0/29` and only its gateway can use the mapped listener.
Windows Firewall must enforce the real client subnet before forwarding.
Keep the active Ethernet firewall profile enabled with local rules allowed.
If it is disabled or managed by policy, contact IT before enabling LAN.
The demo is for trusted users with synthetic data only.

For this workstation set `NIUSHA_V3_ALLOWED_HOSTS` to include `192.168.250.56`
and `NIUSHA_V3_ALLOWED_NETWORKS=192.168.250.0/24`. Run once in elevated
PowerShell from the repository root.

```powershell
.\scripts\Enable-NiushaLan.ps1
```

The script adds two inbound rules limited to TCP 8000 on the Ethernet IP
and writes an ignored `compose.override.yaml`. Run the usual Compose command
in a normal terminal. Use [LAN Chat](http://192.168.250.56:8000/) on the host
and company subnet. Verify from both an allowed and a blocked client before
sharing. Stop Compose before changing network profiles, addresses or firewall
rules. To revert, stop Compose, remove the generated override and remove
the two rules named `Niusha-V3-Block-Outside-LAN` and `Niusha-V3-Allow-LAN`.

## Niusha V3 with the OmidBank simulator

Use the [V3 integration guide and API matrix](docs/architecture/v3/omidbank-integration.md) for the private synthetic demo. Start in `D:\Workspaces\banking-assistant-core` with Python 3.12 and the V3 settings in `docs/architecture/v3/v3.env.example`. Keep credentials in the ignored `.env`. Stop the application before migration and back up the application database. The simulator is an external HTTP service.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-v3.txt
# Only for a new local database using the bundled Compose file
docker compose --env-file .env -f compose.v3.yml up -d --wait postgres-v3
$env:NIUSHA_V3_ALLOW_LAN='false'
$env:NIUSHA_V3_FINANCIAL_WORKFLOWS_ENABLED='true'
.\.venv\Scripts\python.exe -m scripts.run --check-config
.\.venv\Scripts\python.exe -m app.v3.storage.migrate
.\.venv\Scripts\python.exe -m scripts.run --host 127.0.0.1 --port 8000
```

Open [V3 Chat](http://127.0.0.1:8000/). Omit the Compose command when PostgreSQL is already running. Set the financial switch to `false` for read-only access. Enabling it exposes actual simulator actions. Use only authorized synthetic destinations and test profiles. Each visitor can select either configured profile.

## Application layout

V3 is the sole application. `/` and `/v3` serve the same guarded UI; `/api/v3/*` remains unchanged. `scripts.run_v3` is a compatibility alias for `scripts.run`. V3 is enabled by default; explicit `NIUSHA_V3_ENABLED=false` remains a maintenance switch. Storage, agent, LAN and financial actions still require their existing opt-ins. Remove obsolete `NIUSHA_V2_*` entries from your local `.env` manually. No database migration or banking provider change is part of B10.

- `app/main.py`: application composition and public static mounts.
- `app/v3/`: agent, banking, storage, workflows and API.
- `static/v3/`, `static/fonts/`: public UI assets.
- `tests/v3/`: regression tests.

Historical V3 milestone documents may describe the former coexistence with V2. Follow the current integration guide for deployment.
