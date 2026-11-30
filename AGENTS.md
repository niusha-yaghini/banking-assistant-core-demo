# Niusha repository guide

## Project Overview

Niusha is an agentic banking assistant under incremental development. This repository currently runs a local playground for inspecting context and temporary rule-based decisions. The long-term architecture uses a replaceable Planner that consumes structured context and produces validated structured decisions.

## Development Principles

- Keep the architecture simple. Implement, test, and understand one phase before proceeding.
- Avoid speculative abstractions, premature optimization, and unrelated dependencies.
- Preserve existing behavior unless the task explicitly changes it. Make agreed data contract changes explicit.
- Keep the frontend an inspection interface and the backend the source of truth.

## Current Architecture

- The FastAPI request handler validates and routes requests, assembles API responses, and serves the frontend.
- The session store stages and publishes each turn atomically in memory. It stores the transcript, cumulative State, and full request-level Tools History per session.
- State preserves one typed task per accepted request. Tools History groups ordered calls under each request ID.
- The Context Builder reads session data and the stable Tools Catalog and returns a detached six-field PlannerInput.
- The rule-based processor returns a validated PlannerOutput using deterministic keywords and word positions. The store applies the decision to the task, history, and transcript. The processor has no dependency on the store, API, or frontend.
- The frontend inspector renders backend values and exposes full stored history separately from the Planner context.
- The isolated smoke CLI accepts synthetic PlannerInput and uses OpenRouter as an external inference provider. It converts catalog entries into native functions and validates one native call or direct answer as PlannerOutput. FastAPI continues to run the rule-based path.

```mermaid
flowchart LR
    UI[Playground UI] --> API[FastAPI]
    API --> Store[Session store and rule-based processor]
    Store --> Builder[Context Builder]
    Builder --> UI
    CLI[Standalone smoke CLI] --> Adapter[OpenRouter adapters]
    Adapter -->|Verified free route and native tools| OR[OpenRouter]
    OR -->|One native call or direct answer| Adapter
    Adapter -->|Validated decision and diagnostics| CLI
    Shared[Canonical PlannerInput, PlannerOutput, and Tools Catalog] --> Store
    Shared --> Builder
    Shared --> Adapter
```

## Data Contracts

- PlannerInput contains `user_request`, `chat_history`, `state`, `tools_catalog`, `tools_history`, and `experiment`.
- State is `{"tasks": [...]}`. Each task has `task_id`, `request_id`, `tool`, `status`, and an object-valued `slots`.
- The provider-independent catalog contains `name`, `description`, and JSON Schema `parameters` generated from tool argument models. Required argument keys have nullable values.
- PlannerOutput is a tagged union. `FINAL_ANSWER` carries a non-blank message and ends the turn. `TOOL_REQUEST` carries one supported tool and its validated arguments. State slot models track task information and evolve independently of tool arguments.
- Balance slots contain nullable `source`. Installment slots contain nullable `destination`. Transfer slots contain nullable raw-string `amount` and `destination`. Failed tasks have a null tool, status `failed`, and empty slots.
- Each history record contains `request_id`, `text`, and ordered `tool_calls`. Each call contains `call_id`, `step`, `tool`, `arguments`, `status`, and `result`. Steps start at 1 per request.
- Planner history is filtered by the current request ID. The full history is stored per session and returned separately as `full_tools_history` for inspection.
- Chat History contains at most three prior individual messages and excludes both messages of the current turn. The full transcript is kept separately.
- Before processing, the staged context contains the new user request, prior State, and an empty call list for the new request. The frontend displays the post-processing snapshot with the appended task and any selected call.

## Current Banking Tools

`balance` matches کارت and extracts word 3 as source. `installment_payment` matches قسط and extracts word 3 as destination. `money_transfer` matches منتقل and extracts words 1 and 3 as amount and destination. Priority follows that order. The current tools are catalog entries used for selection and positional extraction.

## Repository Structure

| Path | Responsibility |
| --- | --- |
| `app/main.py` | Request handlers, response assembly, static serving |
| `app/contracts.py` | Pydantic API, task, slot, and history contracts |
| `app/state.py` | Atomic turn updates and history management |
| `app/context_builder.py` | Read-only Planner context construction |
| `app/rule_based_processor.py` | Temporary selection and extraction |
| `app/tools_catalog.py` | Three provider-independent tool definitions and generated parameter schemas |
| `app/openrouter_smoke.py`, `scripts/smoke_test_openrouter.py` | Isolated OpenRouter adapters, transport, and synthetic smoke CLI |
| `static/` | HTML, CSS, browser JavaScript, and local Shabnam assets |
| `tests/` | Contract, processor, store, context, API, and Chrome regression tests |
| `requirements.txt`, `README.md` | Dependencies, setup, and usage examples |

## Coding Conventions

Use Python 3.12, typed Pydantic v2 contracts, and explicit validation for tool-specific shapes. Keep request handling, mutation, processing, and context reads separate. Represent missing positions as null and preserve original Persian Unicode and whitespace. Keep IDs unique and scope all reads and writes to the selected session. Render API text using DOM text APIs, preserve stable response contracts, and keep inspector metadata out of copied PlannerInput.

## Testing and Verification

Run from the repository root in PowerShell.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

For browser regressions, use installed Chrome and install Playwright in the same environment.

```powershell
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_browser.py
```

Execute applicable tests after changes. Report actual results and identify skipped checks, limitations, and unverified assumptions.

Keep normal tests offline with mocked HTTP transport and synthetic keys. A live smoke run is explicit and defaults to a single inference.

## External Provider Configuration

Use the variables documented in `.env.example`. Process environment values take precedence over untracked local `.env`. Keep credentials out of source, logs, frontend payloads, test fixtures, and diagnostics. Preserve Git exclusions and never display authorization headers or provider reasoning.

Use only explicit `:free` OpenRouter model IDs with verified zero pricing and compatible endpoint parameters. Keep strict parameter and privacy routing, zero pricing caps, and disabled model fallback, provider fallback, and SDK retries. Stop when those conditions cannot be met. Pass the canonical schemas as native function definitions and validate a single call or direct answer through PlannerOutput. Keep all provider inputs synthetic. The OpenRouter setup is a development PoC.

Require native tools, automatic tool choice, temperature, and max-token support. Pin the request to the endpoint checked by preflight. Send `parallel_tool_calls: false` only when that endpoint advertises support and report omission otherwise. Enforce the single-call limit in the system prompt and reject multiple calls during output validation.

Phase 05.2.1 verified that the Gemma free endpoint passes preflight with the optional parameter omitted. The single live balance attempt returned HTTP 429, so successful native tool output remains unverified.

Allowlist provider error diagnostics. Record HTTP status, sanitized message, error code, reported limit source, provider name, request ID, and the documented rate-limit headers when available. Exclude raw bodies, arbitrary headers, credentials, and reasoning. Use the reported source for diagnosis and leave missing fields unspecified. Model changes go through the explicit `LLM_MODEL` configuration and the same free-route checks.

`LLM_DATA_COLLECTION` defaults to `deny`. Explicit `allow` is limited to built-in synthetic smoke cases and warns that the provider may retain or train on the input. Carry the validated policy from preflight into routing. OpenRouter enforces it together with account and workspace restrictions. Never downgrade privacy automatically or use confidential inputs. Run one manual synthetic check with `.\.venv\Scripts\python.exe -m scripts.smoke_test_openrouter --case balance`. The reported Gemma 429 identified upstream shared capacity, while the Nemotron 404 identified a data policy mismatch for free model training.

## Financial Safety

Use synthetic development data. The playground must avoid real banking API calls, financial transactions, collection or storage of banking credentials, and fabricated balances or transaction results. Any future financial execution requires trusted authorization and appropriate safeguards.

## Git Workflow

Inspect existing changes before editing and preserve unrelated user work. Create commits and push only with explicit approval.

## Current Development Status

Phases 01–04 established context inspection, structured tasks, temporary selection, multi-step request history, typed slots, and current-request history scoping. Phase 05.1 added provider-independent schemas and validated Planner decisions. Phase 05.2 adds the isolated OpenRouter smoke CLI. Sessions use one in-memory server process, and the inspector shows post-processing context. The next phase will integrate a verified native-tool Planner into the application.

## Documentation Maintenance

Review and update this guide whenever architecture, data contracts, development commands, or project conventions change. Keep it focused on persistent instructions. Use README for setup, usage, and examples.
