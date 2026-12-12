# Niusha Banking Assistant

The active application is the native-tool architecture in `app/v2/`. V1 and its custom JSON Planner, OpenRouter adapter, endpoints, UI and scripts have been retired. The `/v2` page and `/api/v2/*` API remain stable; `/` redirects to `/v2`.

## Run locally

Python 3.12 is the original development environment. Install dependencies and configure an explicitly allowed Ollama origin using `.env` (not committed):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

```ini
NIUSHA_V2_ENABLED=true
NIUSHA_V2_MODEL=qwen3.8:27b
NIUSHA_V2_BASE_URL=http://192.168.250.223:11434
NIUSHA_V2_CAPTURE=true
NIUSHA_V2_INPUT_PROFILE=compact
NIUSHA_V2_MAX_TOKENS=1024
NIUSHA_V2_NUM_CTX=8192
```


The settings above illustrate the approved synthetic remote development configuration; keep your existing working model and settings. Literal loopback HTTP origins are supported as before. The defaults are `qwen3:4b-instruct-2507-q4_K_M`, `http://127.0.0.1:11434`, 512 output tokens and 4096 context tokens. `NIUSHA_V2_ENABLED=true` remains an explicit opt-in; old `LLM_*` and `OPENROUTER_*` settings no longer configure the app. Do not send real customer data to the simulator or the development model.

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/` (or `/v2`) and select model readiness. The app preserves the loopback / explicit synthetic LAN policy, provider allowlist, capture restrictions, and cookie-bound session. Use Developer Mode for Inspector and Mock Banking Data. The explicit synthetic LAN mode uses `NIUSHA_V2_ALLOW_LAN=true`, `NIUSHA_V2_ALLOWED_NETWORKS` (CIDRs), and `NIUSHA_V2_ALLOWED_HOSTS`; keep it off for ordinary local use. Exact capture is restricted to direct loopback development.

## Architecture

- `app/main.py`: application composition, environment, provider lifespan and static routing.
- `app/v2/runtime.py`, `intelligence.py`, `ollama_provider.py`: one native inference per accepted message; independent backend validation.
- `app/v2/state.py`, `state_revision.py`, `task_lifecycle.py`, `task_manager.py`: versioned tasks, canonical choices, derived execution values, inactive parameters and revision-bound approval.
- `app/v2/memory_stores.py`, `state_events.py`, `conversation_facts.py`: owner-scoped in-memory snapshots, append-only events and grounded historical facts.
- `app/v2/context_builder.py`, `context.py`, `recent_references.py`: bounded model projection, active interaction and historical references.
- `app/v2/business_workflows.py`, `banking_simulator.py`, `banking_store.py`: deterministic simulated banking and independent financial authorization, idempotency and reconciliation.
- `app/v2/amount_policy.py`, `amount_normalization.py`, `output_privacy.py`: preserved numeric and privacy rules, independent of V1.
- `static/v2.html`, `v2.js`, `v2.css`, `v2-inspector.js`: current UI and diagnostics.

The six banking tools are balance, money_transfer, installment_payment, loan_inquiry, transaction_inquiry and banking_details. The registry also supports conversation, confirm_task and cancel_task. Model proposals cannot authorize financial execution. Omitted/null fields preserve existing user parameters; incompatible fields are retained but inactive. Current state and event history remain process-local and are lost at restart. The runtime still hydrates historical task changes for existing consumers; internal typed task `data` remains the authoritative schema, with canonical/derived views rather than duplicate stored fields.

## Verification

Existing V2 test sources remain under `tests/`; `test_browser.py` was reduced to its V2 cases. No new tests are introduced by V1 retirement. Manual UI verification remains required. Run the existing suite only when desired: `python -m pytest tests`. Browser cases additionally require Playwright/Chrome.

See [V2 architecture baseline](docs/architecture/NIUSHA_ARCHITECTURE_V2.md), [historical V2 notes](docs/V2_DEVELOPMENT_HISTORY.md), and the state redesign notes in `docs/`. Earlier documents describe earlier contracts and do not supersede this README or current code.
