# Niusha Banking Assistant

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
