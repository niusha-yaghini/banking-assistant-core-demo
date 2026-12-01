# Niusha repository guide

## Project Overview

Niusha is an agentic banking assistant under incremental development. The local playground inspects structured context and validated decisions from the explicitly selected OpenRouter or local Ollama Planner.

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
- The interactive route and corresponding smoke CLI share each provider's adapter. The store stages the turn, calls the Planner outside the global lock, and commits only validated results. The legacy rule-based module serves isolated tests and comparison.
- The frontend inspector renders backend values and exposes full stored history separately from the Planner context.
- The session response exposes the exact pre-inference input, validated output, and allowlisted diagnostics separately from the post-processing snapshot. Failed inference commits nothing. One in-flight turn per session prevents duplicate commits, and reset invalidates late results.

```mermaid
flowchart LR
    UI[Playground UI] --> API[FastAPI]
    API --> Store[Stage session turn]
    Store --> Builder[Pre-inference Context Builder]
    Builder --> Adapter[Configured Planner adapter]
    Adapter -->|Local inventory and native chat| Local[Ollama on loopback]
    Adapter --> Cache[Bounded endpoint metadata cache]
    Cache -->|Miss or expiry: endpoint GET| OR
    Adapter --> Commit[Validate and commit decision]
    Commit --> API
    API --> UI
    CLI[Standalone smoke CLI] --> Adapter
    Adapter -->|Completion POST through lifespan-owned pool| OR[OpenRouter]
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
- Before inference, the staged context contains the new request, prior State and chat, and an empty current call list. The frontend defaults to this captured input and can show the separately built committed snapshot.
- A successful direct answer stores its model-supplied text and retains the existing failed/no-tool task representation. Provider or validation failures leave the transcript, tasks, history, and previous inspection intact.

## Current Banking Tools

`balance`, `installment_payment`, and `money_transfer` are catalog entries used for semantic selection and argument extraction. Preserve original Persian wording and amounts. The active path applies the validated decision without running a banking tool.

For supported banking requests, instruct the Planner to select a tool even when arguments are missing. Represent missing values as JSON null. Reserve direct answers for requests that need no catalog tool. The Planner must avoid claims of banking work in progress or completed. The conversation shows only the tool name for a validated selection and the inspector shows the full decision. Evaluate semantic accuracy separately from schema validity and keep benchmark prompts distinct from few-shot examples.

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
| `app/ollama.py`, `scripts/smoke_test_ollama.py` | Loopback-only native Ollama adapter and synthetic smoke CLI |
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

Ollama supports explicit native or schema-constrained structured output. Keep native as the default and keep canonical Planner validation in both modes. Structured output uses four inline wire-schema alternatives and the complete tool catalog in the prompt. Few-shot examples belong to the system prompt and stay outside the canonical context. Keep optional GPU/thread settings unset for daemon defaults. Preserve zero GPUs as an explicit CPU-only request, and verify observed placement separately from configuration. Run `.\.venv\Scripts\python.exe -m scripts.benchmark_ollama_planner` only for an explicit local synthetic comparison. It unloads the configured model between arms. Report cold, warm identical, and warm varying measurements separately, with cache reuse and semantic accuracy separate from schema validity.

Use the standalone Ollama CLI's `--diagnose-balance` mode for the fixed synthetic three-tool versus balance-only comparison. Native response inspection requires explicit `--inspect-native` and remains terminal-only. Exclude thinking and credentials. Keep the full tool catalog and strict native-call validation in the interactive app, and report only safe failure categories there.

Select `openrouter` (default) or `ollama` explicitly with `LLM_PROVIDER`. Local Ollama accepts only a literal HTTP loopback origin, an installed local model tag, and `LLM_DATA_COLLECTION=deny`. Verify the model inventory before chat, reject remote aliases and redirects, and send no credentials. Use the lifespan-owned pool and native tool definitions. Qwen3 thinking is disabled by default. Keep reported metrics separate from Planner contracts and preserve Persian values and JSON null. For manual synthetic verification run `.\.venv\Scripts\python.exe -m scripts.smoke_test_ollama --all`. Keep ordinary tests offline.

Use the variables documented in `.env.example`. Process environment values take precedence over untracked local `.env`. Keep credentials out of source, logs, frontend payloads, test fixtures, and diagnostics. Preserve Git exclusions and never display authorization headers or provider reasoning.

Use only explicit `:free` OpenRouter model IDs with verified zero pricing and compatible endpoint parameters. Keep strict parameter and privacy routing, zero pricing caps, and disabled model fallback, provider fallback, and SDK retries. Stop when those conditions cannot be met. Pass the canonical schemas as native function definitions and validate a single call or direct answer through PlannerOutput. Keep all provider inputs synthetic. The OpenRouter setup is a development PoC.

Require native tools, automatic tool choice, temperature, and max-token support. Pin the request to the endpoint checked by preflight. Send `parallel_tool_calls: false` only when that endpoint advertises support and report omission otherwise. Enforce the single-call limit in the system prompt and reject multiple calls during output validation.

Phase 05.2.1 verified that the Gemma free endpoint passes preflight with the optional parameter omitted. The single live balance attempt returned HTTP 429, so successful native tool output remains unverified.

Allowlist provider error diagnostics. Record HTTP status, sanitized message, error code, reported limit source, provider name, request ID, and the documented rate-limit headers when available. Exclude raw bodies, arbitrary headers, credentials, and reasoning. Use the reported source for diagnosis and leave missing fields unspecified. Model changes go through the explicit `LLM_MODEL` configuration and the same free-route checks.

`LLM_DATA_COLLECTION` defaults to `deny`. Interactive `allow` requires `LLM_SYNTHETIC_DEVELOPMENT_MODE=true` and explicit per-session acknowledgement enforced by the backend. Reset clears acknowledgement. Show the persistent Persian warning and reject obvious sensitive identifiers. Input checks are limited and users must supply only synthetic, non-confidential data. Standalone `allow` remains limited to built-in smoke cases. The provider may retain or train on inputs. Carry the validated policy from preflight into routing and respect account and workspace restrictions.

## Financial Safety

Use synthetic development data. The playground must avoid real banking API calls, financial transactions, collection or storage of banking credentials, and fabricated balances or transaction results. Any future financial execution requires trusted authorization and appropriate safeguards.

## Performance Baseline

The app loads configuration at creation. FastAPI's lifespan owns and closes one HTTP pool and SDK client per app. Sync calls run in worker threads outside the session lock. The standalone path closes its own clients. Cache one technical endpoint record per immutable runtime configuration using `LLM_PROVIDER_METADATA_TTL_SECONDS` (default 300, zero disables). Serialize cold refreshes, recheck route eligibility on hits, discard expired records on failed refresh, and invalidate the used record on compatibility or pricing errors without retrying. Keep credentials and request, response, and banking data out of the cache. Preserve request-level routing, free pricing, and privacy controls on every completion.

Report cold GET and POST attempts separately from warm POST-only calls. Report absent network timing as null on a hit, and keep startup costs outside message timings. A shared client flag describes pool use. It does not establish socket reuse. README defines measurements and the manual cold, warm, expired, and disabled-cache comparison.

Report reasoning tokens only when supplied in completion usage details. Exclude reasoning traces. Flag textual placeholders by argument while preserving model output values. Compare repeated live baseline measurements manually before choosing the next optimization.

`LLM_REASONING_ENABLED=true` or `false` sends an explicit OpenRouter reasoning request only on an eligible route. Omission keeps provider defaults. Advertised support does not establish that the route honors disabling. Report nonzero reasoning tokens after a disable request. Keep reasoning exclusion distinct from disabling. For validation diagnostics, emit bounded names, stable codes, and Pydantic locations without input values. Use the finish reason as evidence of truncation and track the token budget separately. Benchmark enabled and disabled modes in fresh sessions while holding the model, context, and token budget constant.

## Git Workflow

Inspect existing changes before editing and preserve unrelated user work. Create commits and push only with explicit approval.

## Current Development Status

Phase 05.5 adds optional local Ollama inference alongside OpenRouter. Sessions use a single in-memory server process. Automated verification uses offline mocks and headless Chrome. Manual synthetic model checks are separate. Execution prerequisites and tool execution belong to a later phase.

## Documentation Maintenance

Review and update this guide whenever architecture, data contracts, development commands, or project conventions change. Keep it focused on persistent instructions. Use README for setup, usage, and examples.
