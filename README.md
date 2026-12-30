# Niusha · Banking Assistant Core

**A Persian-language banking assistant that answers questions about synthetic accounts and guides users through simulated banking workflows.**

Niusha pairs a right-to-left chat interface with an account dashboard. Ask for the last five withdrawals, switch to another account, or review an upcoming installment. The language model interprets the request and proposes tools. The backend checks the account scope, validates the proposal and retrieves the data from the selected banking provider.

> [!IMPORTANT]
> **Demo edition · Synthetic data only.** This project is for local evaluation. Anyone with access to the demo can select a test profile. Keep it on loopback, use generated credentials and leave financial workflows disabled for a read-only tour.

[Try the demo](#demo-walkthrough) · [Architecture](#how-it-works) · [Local setup](#local-setup) · [Tests](#verification) · [Technical guides](#technical-guides)

## Demo walkthrough

After [starting the services](#local-setup), open [Niusha](http://127.0.0.1:8000/), choose a test profile and select **ورود به شبیه‌ساز**. Select **ساخت گفت‌وگو و نمایش حساب‌ها** to load the dashboard, then choose a card to select its linked account.

| Try this in chat | What to check |
| --- | --- |
| موجودی این حساب چقدره؟ | Compare the balance with the selected account on the dashboard. |
| پنج برداشت آخر این حساب رو از جدیدترین به قدیمی‌ترین نشون بده. | Check the direction, row limit and ordering of the results. |
| قسط بعدی من کیه و مبلغش چقدره؟ | Look for a due date and amount if the profile has a scheduled installment. |

Switch accounts and repeat the balance question. Then switch profiles from the history sidebar to explore how conversation history is scoped. The dashboard statement can show only a sample. Its visibility toggle hides amounts on the dashboard and statement only.

## How it works

```mermaid
flowchart LR
    UI["Persian web UI"] --> API["FastAPI · /api/v3"]
    API --> W["Workflow and tool validation"]
    W <--> L["Ollama or vLLM"]
    W <--> DB[("PostgreSQL")]
    W --> P{"Selected provider"}
    P --> S["OmidBank HTTP simulator"]
    P --> M["Local mock"]
```

- **Account reads.** For the first ordinary read, a coverage check compares the proposed tools with the requested filters, ordering and limits. A mismatch allows one bounded replan before dispatch.
- **Financial actions.** With explicit opt-in, a transfer starts as a server-owned draft. The UI collects sensitive fields, displays the fee and total debit, and requests confirmation and any required OTP. Each subsequent step needs its own approval.
- **Recovery.** The server records dispatch intent before submission. An uncertain outcome requires reconciliation against provider evidence. Never resubmit an unresolved operation.
- **Session boundaries.** The browser submits a profile alias. Simulator credentials stay on the server. Restarting the worker ends browser sessions. Sign in again to access persisted history.

The UI uses HTML, CSS and JavaScript served by FastAPI. No Node build is required. PostgreSQL stores conversations and workflow state. Redis is optional. The bundled simulator runs as a separate HTTP service.

## Local setup

This walkthrough uses **Windows PowerShell, Python 3.12, Docker Desktop with Compose, Git and Ollama**. Python runs the assistant on the host. Docker runs PostgreSQL 16 and the standalone simulator. Use one application worker per database.

### 1. Prepare the application

```powershell
git clone https://github.com/niusha-yaghini/banking-assistant-core-demo.git
Set-Location banking-assistant-core-demo
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
ollama list
```

Choose an installed model that supports tool calling and Persian. Use its exact tag below. Start Ollama on `127.0.0.1:11434` before opening a chat.

### 2. Start the synthetic bank

```powershell
Push-Location OmidBank_V04-simulator
..\.venv\Scripts\python.exe scripts/setup_local.py
docker compose up -d --build
Pop-Location
Invoke-RestMethod http://127.0.0.1:7060/health/ready
```

The [simulator setup](OmidBank_V04-simulator/README.md) generates its own ignored `.env`, keys and synthetic customer fixtures. It preserves existing files on subsequent runs. Wait for readiness before continuing.

### 3. Connect the assistant

Create a private `.env` at the repository root. If one already exists, edit only the relevant settings. The following is a template for a fresh local installation. Replace all angle-bracket placeholders before starting.

```dotenv
NIUSHA_V3_ENABLED=true
NIUSHA_V3_ENVIRONMENT=MOCK
NIUSHA_V3_ALLOW_LAN=false
NIUSHA_V3_STORAGE_ENABLED=true
NIUSHA_V3_POSTGRES_PASSWORD=<local-password>
NIUSHA_V3_DATABASE_URL=postgresql://niusha_v3:<url-encoded-password>@127.0.0.1:5433/niusha_v3
NIUSHA_V3_AGENT_ENABLED=true
NIUSHA_V3_INTELLIGENCE_PROVIDER=ollama
NIUSHA_V3_OLLAMA_URL=http://127.0.0.1:11434
NIUSHA_V3_MODEL=<installed-model-tag>
NIUSHA_V3_MOCK_BANKING_ENABLED=true
NIUSHA_V3_BANKING_PROVIDER=omidbank
NIUSHA_V3_TOOL_CATALOG_MODE=hybrid
NIUSHA_V3_WORKFLOW_FIRST_ENABLED=true
NIUSHA_V3_FINANCIAL_WORKFLOWS_ENABLED=false
NIUSHA_V3_OMIDBANK_BASE_URL=http://127.0.0.1:7060
NIUSHA_V3_OMIDBANK_PUBLIC_KEY=OmidBank_V04-simulator/keys/simulator-public.pem
NIUSHA_V3_OMIDBANK_API_KEY=<generated-api-key>
NIUSHA_V3_DEFAULT_DEMO_USER=demo2
NIUSHA_V3_OMIDBANK_DEMO_USERS='<profiles-json>'
```

| Value | Where it comes from |
| --- | --- |
| PostgreSQL password | Choose a new local password. Use the same value URL-encoded inside the database URL. |
| API key | Copy `BANK_API_KEY` from `OmidBank_V04-simulator/.env` into the assistant's private configuration. |
| Public key | Use the generated public PEM shown above. The private key stays with the simulator. |
| Profiles | Follow the `NIUSHA_V3_OMIDBANK_DEMO_USERS` JSON array in [the V3 section of .env.example](.env.example). For `demo2` and `demo1`, map `userName`, `password`, `nationalCode` and `mobileNumber` from `OmidBank_V04-simulator/fixtures/customers.json` to `username`, `password`, `national_code` and `mobile_number`. Keep the display names and outer single quotes. |

Keep both environment files, private keys and generated fixtures out of Git. The mock banking flag enables the synthetic tool registry. The provider setting chooses which backend handles requests.

### 4. Start PostgreSQL and launch Niusha

Run from the repository root. Skip the Compose command if you already have a compatible database. Stop any running assistant worker and back up existing data before migration.

```powershell
docker compose --env-file .env -f compose.v3.yml up -d --wait postgres-v3
.\.venv\Scripts\python.exe -m scripts.run --check-config
.\.venv\Scripts\python.exe -m app.v3.storage.migrate
.\.venv\Scripts\python.exe -m scripts.run --host 127.0.0.1 --port 8000
```

The configuration check validates settings offline. Once the worker starts, open [health](http://127.0.0.1:8000/api/v3/health) and verify that `banking_provider` is `omidbank`. Open [the dashboard](http://127.0.0.1:8000/) or its [/v3 alias](http://127.0.0.1:8000/v3).

**Optional financial demo.** After verifying reads, set `NIUSHA_V3_FINANCIAL_WORKFLOWS_ENABLED=true` and restart the worker. Check `financial_workflows_available` and `workflow_first_available` before preparing a transfer. Confirming a transaction can change simulator balances. Use synthetic destinations only.

### Stop the local demo

Press Ctrl+C in the worker terminal. For the services started above, run these commands from the repository root. They retain the database volume.

```powershell
docker compose --env-file .env -f compose.v3.yml stop postgres-v3
Push-Location OmidBank_V04-simulator
docker compose stop
Pop-Location
```

## Docker Desktop on the configured Windows workstation

Once the host database is migrated, the root Compose project can run the application instead of the native worker. Stop the Python worker first. Configure container-reachable addresses for Ollama and the simulator and make the matching public PEM available inside the container. Host loopback and host-only paths will not reach those resources from inside the container.

```powershell
docker compose up -d --build
docker compose ps
```

Run `docker compose down` when finished. The application container expects an existing database and does not provision or migrate it. Rebuilding ends active browser sessions. Avoid printing resolved Compose configuration because it can contain credentials.

## Verification

Run the architecture and foundation checks from the repository root.

```powershell
.\.venv\Scripts\python.exe -m pip install "pytest>=8,<10"
.\.venv\Scripts\python.exe -m pytest -q tests/v3/test_architecture.py tests/v3/test_foundation.py
```

For broader coverage, follow the [isolated database and integration instructions](docs/architecture/v3/omidbank-integration.md) before running `python -m pytest -q tests/v3`. The [simulator test suite](OmidBank_V04-simulator/README.md#isolated-verification) runs separately.

| Symptom | First check |
| --- | --- |
| Configuration check fails | Inspect the model tag, database URL, profile JSON and public key path. |
| Profile login fails | Check simulator readiness and confirm the API key, profiles and public key came from the same setup. |
| Chat stalls | Verify Ollama is running and the configured tag appears in `ollama list`. |
| Session ends after restart | Sign in again. Browser sessions are tied to the worker. |

## Technical guides

| Area | Entry points |
| --- | --- |
| Application | [FastAPI entry point](app/main.py) · [V3 source](app/v3/) · [Architecture and module ownership](docs/architecture/v3/clean-architecture.md) |
| Banking | [Provider integration and API matrix](docs/architecture/v3/omidbank-integration.md) · [Simulator API](OmidBank_V04-simulator/docs/api_reference.md) |
| Interaction | [Web UI](static/v3/) · [Per-account agent settings](docs/architecture/v3/agent-settings.md) |
| Quality | [Security invariants](docs/architecture/v3/security-invariants.md) · [Regression tests](tests/v3/) |

### Asset credits

The interface includes adapted OmidBank demo assets, the Sepah mark and a locally served Vazirmatn Variable subset. Font license notices are available in [static/fonts](static/fonts/OFL.txt) and [static/v3/omid](static/v3/omid/OFL.txt).
