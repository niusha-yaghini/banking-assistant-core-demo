# Niusha Planner Playground

Phase 05.5.3 — Planner Decision Boundary and Tool Selection

The local playground uses native tool calling through explicitly selected OpenRouter or local Ollama. It displays the exact six-field pre-inference context, validated decision, and committed session snapshot. Model-derived arguments are unverified development data.

## Run locally on Windows PowerShell

From the repository root, with Python 3.12 installed:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Set `OPENROUTER_API_KEY` privately, choose an exact compatible `:free` model, and restart after configuration changes. For the developer-reported Nemotron route, the local settings are:

```dotenv
LLM_MODEL=nvidia/nemotron-3.5-lightning:free
LLM_DATA_COLLECTION=allow
LLM_SYNTHETIC_DEVELOPMENT_MODE=true
```

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. To run the tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The browser regression tests use Playwright and an installed Chrome browser. Install Playwright into the virtual environment with `python -m pip install playwright` to include those tests in the same run.

## Local Ollama on Windows

With Ollama running and `qwen3:1.7b` installed, set these values in your local `.env` and restart the app. Process environment overrides take precedence. Switch back by setting `LLM_PROVIDER=openrouter` and restoring the corresponding model and URL.

```dotenv
LLM_PROVIDER=ollama
LLM_MODEL=qwen3:1.7b
LLM_BASE_URL=http://127.0.0.1:11434
LLM_REASONING_ENABLED=false
LLM_DATA_COLLECTION=deny
OLLAMA_NUM_CTX=4096
OLLAMA_KEEP_ALIVE=30m
OLLAMA_NUM_GPU=0
OLLAMA_NUM_THREAD=8
OLLAMA_OUTPUT_MODE=structured
OLLAMA_FEW_SHOT=true
```

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
# Separate terminal for the standalone smoke test
.\.venv\Scripts\python.exe -m scripts.smoke_test_ollama --all
```

The smoke CLI defaults to balance and accepts `--case balance`, `--case installment`, `--case transfer`, or `--case no-tool`. It compares decision type and tool and shows argument values for manual comparison. If the local machine needs more time, adjust `LLM_TIMEOUT_SECONDS` explicitly.

The adapter permits literal HTTP loopback origins, disables proxy inheritance and redirects, and checks that the configured model appears in Ollama's local inventory without remote metadata before sending a prompt. It sends no credentials and trusts the loopback daemon and its inventory. To also disable cloud features at the daemon, use Ollama local-only mode. Use synthetic inputs for both providers. [Ollama local-only configuration](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)

A successful local turn makes one loopback inventory GET and one native chat POST through the lifespan-owned pool. Qwen3 receives `think: false` by default. The app validates native arguments, preserves returned Persian text and JSON null, and rejects tool-shaped assistant text. Model output can still choose the wrong intent or omit or translate a supplied argument. [Ollama native chat API](https://docs.ollama.com/api/chat)

The Planner selects a catalog tool and extracts arguments for supported banking requests, including requests with missing details. Missing arguments use JSON null. It reserves direct replies for requests that need no catalog tool. The conversation shows the selected tool name, and Planner Output shows the full validated decision. State and Tools History record the selection with status `selected`, and the tool call's result stays null. The playground never executes banking tools. Schema validation checks the decision's shape and allowed values. Tool choice and argument accuracy still depend on the model.

The Phase 05.5.3 CPU benchmark adds «موجودی کارتم چقدره» to the Phase 05.5.2 cases. Run `python -m scripts.benchmark_ollama_planner` with the local configuration above. Each arm reports schema validity, decision type, tool match, exact arguments including nulls, token counts, and cold and warm timings. With Qwen3 1.7B and eight CPU threads, structured mode with examples produced 10/10 schema-valid decisions and selected the correct tool on 7/8 banking attempts. Only 4/8 banking attempts had exact arguments. One banking request received a direct answer. A live Chrome check of the added card prompt showed `balance` with source `کارتم` in the inspector and a null tool result in history. The model remains experimental because it can invent missing values, change Persian wording, or miss a supported request.

Inference Diagnostics shows model load, prompt evaluation, generation, and Ollama total durations in milliseconds. It also shows total backend duration, token counts, rates, validation status, and requested execution options. Prompt rate excludes cached tokens when the daemon reports that count. Missing metrics and rates with zero duration are null. Reasoning traces are excluded.

`OLLAMA_OUTPUT_MODE=native` is the default and keeps native tool calling. `structured` uses `/api/chat` with a JSON Schema in `format` and includes the complete tool catalog in the prompt. The wire schema inlines four disjoint alternatives, one for a direct answer and one per tool. It derives object properties from the canonical models, uses constant decision/tool tags and closed objects, and keeps required nullable arguments. It avoids schema references and discriminator metadata in Ollama's grammar. The canonical Pydantic validator still checks the returned JSON before commit. `OLLAMA_FEW_SHOT=true` adds six synthetic examples to the system prompt in structured mode. The six-field PlannerInput stays the same. [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)

Omit `OLLAMA_NUM_GPU` for automatic placement. `0` requests CPU-only inference. Omit `OLLAMA_NUM_THREAD` to use the daemon default. The inspector reports the options sent. Check `ollama ps` for actual placement.

### Structured output benchmark

With the configured model installed and no other active traffic for that model, run the bounded synthetic comparison. It unloads the configured local model before each arm and leaves the final arm's model resident according to `OLLAMA_KEEP_ALIVE`.

```powershell
.\.venv\Scripts\python.exe -m scripts.benchmark_ollama_planner
```

The script fixes zero GPUs, eight threads, and thinking off across all arms. It keeps the configured temperature, token limits, model, and context window. It reuses the same canonical inputs, including a seeded State/reference case, and prints per-turn token/cache counts, durations, validation, expected tool, argument values, exact-match flags, placeholders, and loaded VRAM. Timings cover the standalone backend adapter path. The interactive inspector continues to report full FastAPI handler time separately.

Local run on Ollama 0.40.19 with `qwen3:1.7b`, context 4096, temperature zero, and a 1024-token completion cap. Ollama reported zero loaded VRAM for all 27 trials. Each arm used one cold balance turn, its warm repeat, and seven varying warm inputs.

| Mode | Valid schema | Intended decision | Cold ms | Warm identical ms | Warm varying median ms | Cached tokens on warm varying inputs |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Native | 5/9 | 2/9 | 3,954 | 709 | 661 | 589–590 |
| Structured | 9/9 | 2/9 | 3,692 | 1,134 | 2,187 | 135–136 |
| Structured with examples | 9/9 | 4/9 | 4,281 | 854 | 2,007 | 353–354 |

Both structured arms handled greeting and negation as direct answers. Without examples the model returned direct answers even for banking intents. With examples, both transfer arguments matched semantically and exactly, including the raw amount in تومان and JSON null for the missing amount. Balance, installment, and reference intent still missed on that arm. No textual null placeholders appeared in validated arguments. Schema validity and CPU placement do not establish banking accuracy or production latency. The earlier developer benchmark compared automatic placement and CPU-only with a forced balance schema and warm cache reuse. Its faster CPU timings do not measure the full Planner task.

In the local four-case check with thinking disabled, Qwen3 returned the exact Persian balance source and a direct greeting. It returned a direct answer for installment, and its native transfer call supplied `"5000"` for «پنجاه هزار تومان». These are model-quality limits despite valid output schemas. Review arguments against the synthetic input before interpreting a decision as correct. Completion requests in that run took about 5–20 seconds on the development machine.

### Standalone native-tool diagnostic

With local Ollama selected, `OLLAMA_OUTPUT_MODE=native`, and thinking disabled, run the fixed synthetic probe:

```powershell
.\.venv\Scripts\python.exe -m scripts.smoke_test_ollama --diagnose-balance --inspect-native
```

The comparison uses fresh-session context for «موجودی حساب اصلیم رو بگو». Both calls use the same canonical PlannerInput and request ID. Only the wire-level tools array changes. The normal app sends the full catalog. `--inspect-native` explicitly enables bounded, sanitized assistant-content and tool-call inspection in the terminal. Thinking fields and marked reasoning are excluded. Omit that flag to see the comparison and metrics without native content. A nonzero exit status means at least one exact decision failed to match.

On Ollama 0.40.19 with `qwen3:1.7b`, both requests returned JSON-shaped text in `message.content` with `message.tool_calls` absent and `done_reason: stop`. The three-tool output used «حساب اصلیم». The balance-only output used «حساب اصلی». Both were rejected as `textual_tool_call`. The installed model advertised tools, and its template contained tool-call delimiters. This identifies the API response channel as the immediate cause. It does not isolate model generation from template rendering or Ollama's tool parser.

| Wire catalog | Prompt tokens | Cached prompt tokens | Completion tokens | Load ms | Prompt eval ms | Generation ms | Exact validated decision |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Three tools | 710 | 589 | 20 | 14.40 | 4,825.80 | 1,775.73 | No |
| Balance only | 567 | 386 | 19 | 3.29 | 8,874.94 | 1,751.12 | No |

The original browser session's full context was unavailable. The fresh-session probe reproduces the failure mode. Its metrics came from one sequential comparison with different cache reuse. To isolate the upstream cause, compare a known-working native balance prompt against this prompt with the same local model and settings, inspecting the server's rendered tool template and tool parser behavior on synthetic input. Keep the application's native-call requirement in place.

## Project structure

| Path | Responsibility |
| --- | --- |
| `app/main.py` | FastAPI routes, response assembly, and static files |
| `app/contracts.py` | Pydantic request, State, task, selection, and context schemas |
| `app/state.py` | In-memory sessions and atomic turn updates |
| `app/rule_based_processor.py` | Legacy baseline exercised by isolated tests |
| `app/context_builder.py` | Read-only inspection snapshots and bounded history |
| `app/tools_catalog.py` | Three provider-independent tool descriptions and generated JSON Schemas |
| `app/openrouter_smoke.py` | Configuration, catalog preflight, SDK transport, and native tool adapters |
| `app/ollama.py`, `scripts/smoke_test_ollama.py` | Loopback-only native chat adapter and standalone synthetic smoke test |
| `scripts/smoke_test_openrouter.py` | Standalone synthetic request cases and diagnostics |
| `static/index.html`, `styles.css`, `app.js` | Conversation and JSON inspector |
| `static/fonts/` | Locally served [Shabnam v5.0.1 Without Latin](https://github.com/rastikerdar/shabnam-font/tree/v5.0.1/dist/Without-Latin) and its upstream license |
| `tests/` | Contract, rule, session, context, and API tests |
| `AGENTS.md` | Persistent repository guidance for coding agents |

## Architecture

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

## PlannerInput contract

| Field | Type and purpose |
| --- | --- |
| `user_request` | Latest request with request ID, original text, and locale, or null |
| `chat_history` | Up to three individual user and assistant messages before the latest request, in chronological order |
| `state` | Cumulative typed tasks in chronological order, initially `{"tasks": []}` |
| `tools_catalog` | Three backend-managed definitions with `name`, `description`, and JSON Schema `parameters` |
| `tools_history` | History for the current request ID, including all of its calls in order. Empty before the first request |
| `experiment` | Reserved JSON value, initialized to null |

## Selection and task schemas

The LLM selects tools semantically and supplies arguments. Missing values remain `null`. The prompt asks the model to preserve original wording and monetary units.

| Tool | Task-specific slots |
| --- | --- |
| `balance` | `{"source": null}` |
| `installment_payment` | `{"destination": null}` |
| `money_transfer` | `{"amount": null, "destination": null}` |

Every task has `task_id`, `request_id`, `tool`, `status`, and object-valued `slots`. A tool request uses `selected`. A validated direct answer displays the model's message and uses the legacy no-tool record with `tool: null`, `status: "failed"`, and `slots: {}`. This status reflects the existing State schema. The Planner decision succeeded. A provider failure creates no task.

### Tools History contract

`RequestToolHistory` stores the request ID, unchanged user text, and a list of `ToolCallRecord` objects. Each call has a UUID-based `call_id`, a positive integer `step`, a supported `tool`, typed `arguments` matching that tool, a `status` of `selected`, `running`, `success`, `failed`, or `skipped`, and a `result` object or null. Argument values are strings or null and use the same fields as the task schemas above. The temporary processor records at most one call per request, with `status: "selected"` and `result: null`.

The session store assigns steps starting at 1 independently for every request and retains the entire session history. The Context Builder selects the relevant record by current request ID. A future ongoing-task context may include relevant calls from earlier requests. The current implementation scopes Planner history to one request.

Session responses carry complete stored history in `full_tools_history`, alongside `planner_input`. The Tools History accordion independently expands **Current Request History** and **Full Session History**, shows scoped counters, and identifies stored history as inspection metadata. **Copy JSON** copies the six-field PlannerInput only.

### PlannerOutput contract

`PlannerOutput` is an internal Pydantic union discriminated by `type`. A `FINAL_ANSWER` contains only that tag and a non-blank string `message`. It ends the current turn and can later carry a clarification. A `TOOL_REQUEST` contains the tag, one supported `tool`, and its validated `arguments` object. Arguments use required keys with nullable string values. Unknown tools, unexpected keys, and fields mixed between decision types are rejected.

Valid decisions:

```json
{"type":"FINAL_ANSWER","message":"سلام، چطور می‌توانم کمکتان کنم؟"}
```

```json
{"type":"TOOL_REQUEST","tool":"money_transfer","arguments":{"amount":"۵۰ هزار تومان","destination":"علی"}}
```

Invalid decisions include a blank final message, a final answer with a `tool` field, an unsupported tool, and balance arguments containing `destination` in place of `source`.

Argument models define the catalog's provider-independent JSON Schemas and validate both tool requests and history arguments. State slots describe known task information and use separate Pydantic models, allowing their schemas to evolve independently. The store currently copies the validated argument values into State slots.

## API and message flow

| Method | Path | Response |
| --- | --- | --- |
| GET | `/` | Playground UI |
| POST | `/api/sessions` | Session ID, empty transcript, and initial snapshot (201) |
| GET | `/api/sessions/{session_id}` | Session ID, full transcript, and current snapshot for read-only recovery |
| GET | `/api/sessions/{session_id}/context` | Current inspection snapshot |
| POST | `/api/sessions/{session_id}/messages` | Session ID, full transcript, and updated snapshot |
| POST | `/api/sessions/{session_id}/reset` | Same session ID, cleared transcript, and initial snapshot |

1. FastAPI validates the message body and returns HTTP 422 for blank or invalid input. Valid operations on unknown sessions return HTTP 404.
2. Under a short lock, the store stages the new request and an empty history record. The read-only Context Builder constructs the exact pre-inference context from this staged snapshot.
3. Outside the lock, the selected adapter verifies its route, sends one completion request, and validates the decision. The store maps it to a task and reply, records any selected call with a null result, and commits the whole turn together.
4. After processing, the read-only Context Builder takes at most three prior messages, includes all State tasks, and matches Tools History by current request ID. The current message and its reply stay outside `chat_history`. The updated snapshot contains the new task and any selected call.
5. The browser defaults to **Actual Planner Input — Before Inference** and can switch to **Current Session Snapshot — After Processing**. Output and allowlisted diagnostics are separate. Copy JSON copies the selected input view. Planner Output has a separate copy action.

Failed inference leaves the full transcript, tasks, history, and previous successful inspection unchanged. The frontend retains the draft and shows a Persian error plus sanitized diagnostics for the failed attempt. A manual resend stages a new request ID and can commit once. If delivery is uncertain, **Reload Session** reads the committed snapshot without resending. One inference at a time is permitted per session. Reset discards late results, and a replacement turn for that session can start once the prior request exits.

A browser reload starts a new session. State is process-local and disappears on server restart. Run with a single worker so requests reach the same in-memory store. Locale defaults to `fa-IR`. Session, request, and task IDs use UUID-based suffixes.

Interactive `allow` requires `LLM_SYNTHETIC_DEVELOPMENT_MODE=true` and explicit acknowledgement per session. Reset clears it. The default data policy is `deny`. Obvious long numeric identifiers and credential-like strings are blocked. These checks are limited and users must provide only synthetic, non-confidential input. The application is a localhost development playground. Banking tool execution belongs to a future phase.

## OpenRouter performance baseline

Configuration loads when the application is created. FastAPI's lifespan opens one HTTP client and one OpenAI SDK client and closes the owned pool at shutdown. The message handler runs synchronous network I/O in a worker thread outside the session lock. It stages the request, builds pre-inference context, checks endpoint eligibility from technical metadata, submits one completion, validates the output, and commits the turn atomically.

Set `LLM_PROVIDER_METADATA_TTL_SECONDS=300` in local `.env` to specify a five-minute monotonic TTL, which is also the default. Use `0` to disable metadata caching while keeping the shared clients. The one-entry, process-local cache stores technical metadata for the selected endpoint. A lock serializes cold refreshes across sessions; completion calls can run concurrently. The cache is scoped to the immutable app configuration and discarded at shutdown. Each hit rechecks local pricing and capabilities. No credentials, request or response payloads, banking data, or authorization decisions enter the cache.

On a miss, expiry, or disabled cache, a successful turn dispatches the endpoint-catalog GET and completion POST. On a hit it dispatches only the POST. There is no general models-catalog request. Expired or failed catalog responses cannot supply a route. HTTP or embedded errors with compatibility or pricing statuses (400, 402, 404, 422, 503) invalidate the entry used by that request, without retrying. Request-level zero pricing caps, pinned routing, privacy settings, and provider restrictions apply even on hits.

`provider_metadata_cache` reports the status (`miss`, `hit`, `expired`, or `disabled`), cache age when known, and TTL. `http_client_reused` reports whether the app's lifespan-owned client served the request, including the first turn. It does not measure reuse of a particular TCP connection. The HTTP pool can reuse connections when available. The standalone smoke invocation owns and closes its own clients.

| Diagnostic | Measurement |
| --- | --- |
| `timings_ms.session_staging`, `context_building` | Session lock and staging, then construction of the six-field context |
| `metadata_cache_lock_wait`, `endpoint_catalog_request`, `provider_validation` | Cache-lock wait when enabled, endpoint GET through body receipt when dispatched, then route checks |
| `input_adapter` | Native payload construction |
| `http_client_setup`, `sdk_client_setup` | Client construction on the standalone path. Interactive clients initialize before message handling |
| `completion_request`, `completion_json_decode` | SDK completion round trip through body receipt, then JSON decode |
| `output_parsing`, `output_validation` | Native decision and argument JSON parsing, then Pydantic PlannerOutput validation |
| `session_validation`, `session_commit` | Inspection bundle validation, then task/history mapping, lock wait, and atomic publication |
| `post_processing_context`, `response_model_serialization` | Committed context building and response model construction plus JSON-compatible dump |
| `total_backend` | Inclusive elapsed time inside the message handler through the response model dump. Excludes framework request validation, final JSON encoding, and transfer to the browser |
| `latency_ms` | Completion submission through JSON decode on success, or through completion error handling on failure. Client setup has its own scope |

Timings use a monotonic clock in milliseconds. The stage durations are individual scopes. The total and compatibility latency overlap those stages, and external HTTP durations repeat the corresponding GET/POST stage values. Do not sum them together. The measured stages need not sum exactly to the handler total. The per-handler timings appear on the submission response. Reloading a session retains the inference timings but lacks the original submission handler timings.

`reasoning_tokens` comes from `usage.completion_tokens_details.reasoning_tokens` and is null when unavailable. It is a usage metric, and the inspector excludes reasoning text. If the native argument JSON contains `null`, it stays null. A string such as `"None"` or `"null"` survives parsing, validation, storage, and display as a string. The Planner prompt requests actual JSON null for missing values. The inspector flags textual placeholders with the affected argument name and preserves the original value.

To collect a live baseline manually, start the app as above, open Chrome DevTools **Network**, and send the same synthetic balance question across several fresh sessions. Record the browser request duration, `total_backend`, `completion_request`, endpoint GET duration, and token counts for each turn. Run a separate sequence in one session to see how the full State and recent Chat History affect the prompt. Keep the model and data policy constant for comparison. Report the first turn separately from subsequent turns. No live calls are made by the automated suite.

For the cache comparison, send the same synthetic input in fresh sessions after backend startup, again within the TTL, and after the TTL expires. Restart with `LLM_PROVIDER_METADATA_TTL_SECONDS=0` and repeat. Hold the model, reasoning mode, and policy constant. Record cache status, client reuse, external counts, endpoint and completion durations, backend and Chrome Network durations, schema validity, tool selection, and token counts. A cache hit has a null endpoint request duration. The developer's pre-change sample reported about 938 ms combined for client setup and endpoint lookup. Live savings and the remaining completion cost require manual measurement.

## Reasoning and validation diagnostics

The developer's Nemotron sample spent 8,434.82 ms of 9,172.72 ms in the completion stage (about 92%). The provider reported 1,015 reasoning tokens out of 1,024 completion tokens (about 99%). The model finished with `tool_calls`, and schema validation failed. Reaching the completion budget alone gives no evidence of what validation rule failed.

Set `LLM_REASONING_ENABLED=false` in local `.env` to request disabled reasoning, or `true` to request enabled reasoning. Remove the variable to preserve provider defaults. Explicit modes require advertised `reasoning` support and are forwarded as `reasoning.enabled`. If preflight finds no compatible route or the provider rejects the requested option, the request fails without retrying. If disabled reasoning is accepted but the provider reports reasoning tokens, the inspector shows a warning. Reasoning exclusion is a display control that can still consume tokens. The inspector filters reasoning text separately. [OpenRouter reasoning guide](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens)

The Nemotron free endpoint advertises the `reasoning` parameter. NVIDIA documents a model-level thinking toggle. Those findings do not establish whether this OpenRouter route honors `enabled: false` alongside native tools. [OpenRouter endpoint metadata](https://openrouter.ai/api/v1/models/nvidia/nemotron-3.5-lightning:free/endpoints) · [NVIDIA model card](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-NVFP4)

Inference Diagnostics shows the requested mode, whether it was sent, reasoning and completion token counts, and whether reported completion tokens reached the configured budget. `validation_failure` records the stage, category, and sanitized structural details where available. It distinguishes malformed JSON, missing keys, extra keys, bad argument types, unknown tools, multiple calls, empty responses, and provider-reported truncation. The validation envelope excludes raw values and Pydantic input, context, and message text. Failed decisions leave the session unchanged.

### Controlled manual benchmark

1. Set `LLM_REASONING_ENABLED=true` and restart the localhost application.
2. Use fresh sessions and repeat identical synthetic prompts, including «چقد پول تو کارتمه». Record the selected tool, argument correctness, schema status and category, reasoning and completion tokens, completion duration, total backend time, Chrome Network duration, and reported cost.
3. Change only `LLM_REASONING_ENABLED=false`, restart, and repeat the same prompts and number of samples. Keep the model, provider endpoint, data policy, temperature, context, timeout, and `LLM_MAX_TOKENS=1024` unchanged. Compare quality and median timing, and retain errors with their diagnostic category.

Provider behavior and performance differences require manual live measurement. The automated suite uses mocked responses.

## OpenRouter smoke test

OpenRouter is an external inference provider for this synthetic development PoC. Use synthetic messages, history, slots, and recipients. Keep the API key in a local environment variable or untracked `.env` and leave the example key blank.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
.\.venv\Scripts\python.exe -m scripts.smoke_test_openrouter
```

Enter the key in `.env` through the editor. Explicit environment values take precedence. `LLM_MODEL` accepts an exact OpenRouter model ID ending in `:free`. `LLM_BASE_URL` must point to the official HTTPS API. The SDK timeout applies per HTTP operation. The default runs the balance case once. Other modes are:

```powershell
.\.venv\Scripts\python.exe -m scripts.smoke_test_openrouter --case balance
.\.venv\Scripts\python.exe -m scripts.smoke_test_openrouter --case installment
.\.venv\Scripts\python.exe -m scripts.smoke_test_openrouter --case transfer
.\.venv\Scripts\python.exe -m scripts.smoke_test_openrouter --case no-tool
.\.venv\Scripts\python.exe -m scripts.smoke_test_openrouter --all
.\.venv\Scripts\python.exe -m scripts.smoke_test_openrouter --message "پول بزن به کارت رضا"
```

Every inference requires a fresh public endpoint check for the exact model, zero pricing, native `tools`, automatic `tool_choice`, `temperature`, and `max_tokens`. The request is pinned to the selected endpoint. It includes `parallel_tool_calls: false` only when that endpoint advertises support. Otherwise the parameter is omitted and the CLI reports the omission. The system prompt and output validator enforce a single tool call per Planner decision independently of that parameter.

Routing requires support for all sent parameters, applies zero pricing caps, and disables provider fallback. The SDK makes one attempt per case with streaming disabled. The public catalog verifies price and capabilities. The selected endpoint carries the configured policy into the inference request, where OpenRouter enforces it alongside account and workspace restrictions. [Provider routing documentation](https://openrouter.ai/docs/guides/routing/provider-selection)

`LLM_DATA_COLLECTION=deny` is the default and requests strict privacy routing. Set `LLM_DATA_COLLECTION=allow` explicitly for the standalone CLI's built-in synthetic cases. The CLI warns before sending a request in that mode because the provider may retain or train on the input. Use synthetic, non-confidential data only. Custom `--message` input is available in `deny` mode. There is no automatic privacy downgrade.

The reported Gemma HTTP 429 had `limit_source=upstream_provider_shared_pool`, indicating upstream capacity. The reported Nemotron 3.5 Lightning HTTP 404 said no endpoints matched the data policy for free model training. The former can still occur under either policy. The latter can still occur if account or workspace policy excludes the endpoint.

For the next manual check, keep the desired exact free model ID in `LLM_MODEL` and set `LLM_DATA_COLLECTION=allow` in your local `.env`, then run one built-in case.

```powershell
.\.venv\Scripts\python.exe -m scripts.smoke_test_openrouter --case balance
```

Phase 05.2.1 live verification passed catalog preflight for `google-ai-studio` and sent one synthetic balance request with the optional parameter omitted. OpenRouter returned HTTP 429 after 875 ms. The attempt produced no completion, tool call, PlannerOutput, token counts, or reported cost. No retry was made. Native tool output for this model remains unverified.

The adapter places the trusted instructions in the system role, passes contextual JSON as user-role data, retains prior chat roles, and sends the current request once as the final user message. The native `tools` array wraps each canonical catalog entry in `{"type":"function","function": ...}` and preserves the generated schema.

### Illustrative native exchange

A request excerpt showing the routing controls. The CLI includes the constructed messages and all three native tool definitions.

```json
{
  "model": "google/gemma-4-26b-a4b-it:free",
  "tools": [{
    "type": "function",
    "function": {
      "name": "money_transfer",
      "description": "Handle a user's request to transfer money.",
      "parameters": {
        "type": "object",
        "properties": {
          "amount": {
            "type": ["string", "null"],
            "description": "The raw monetary amount expressed by the user, including its unit when provided."
          },
          "destination": {
            "type": ["string", "null"],
            "description": "The intended recipient or destination."
          }
        },
        "required": ["amount", "destination"],
        "additionalProperties": false
      }
    }
  }],
  "tool_choice": "auto",
  "stream": false,
  "temperature": 0,
  "max_tokens": 1024,
  "provider": {
    "only": ["verified-provider-slug"],
    "require_parameters": true,
    "allow_fallbacks": false,
    "data_collection": "deny",
    "max_price": {"prompt": 0, "completion": 0, "request": 0}
  }
}
```

Illustrative response fragment:

```json
{
  "choices": [{
    "finish_reason": "tool_calls",
    "message": {
      "role": "assistant",
      "content": null,
      "tool_calls": [{
        "id": "call_example",
        "type": "function",
        "function": {
          "name": "money_transfer",
          "arguments": "{\"amount\":\"پنجاه هزار تومان\",\"destination\":\"علی\"}"
        }
      }]
    }
  }]
}
```

Validated PlannerOutput:

```json
{"type":"TOOL_REQUEST","tool":"money_transfer","arguments":{"amount":"پنجاه هزار تومان","destination":"علی"}}
```

The CLI reports schema validity, expected decision and tool selection, exact argument comparison, and latency and token counts when available. Semantic wording differences require manual review.

For HTTP errors, look for `provider_error` in the JSON report. It includes the HTTP status and, when supplied and safe to display, the OpenRouter error code, sanitized message, `limit_source`, provider name, request ID, and the four allowlisted rate-limit headers. HTTP header values take precedence over copies in error metadata. Use the reported `limit_source` to distinguish OpenRouter free-tier limits from upstream shared capacity. If that field is absent, the HTTP status alone cannot identify the source. Provider error bodies, arbitrary headers, credentials, and reasoning are excluded. [OpenRouter rate-limit diagnostics](https://openrouter.ai/blog/tutorials/llm-api-rate-limits/)

To test another compatible free model manually, set `LLM_MODEL` in `.env` to its exact `:free` ID. Clear any conflicting process-level override first. The same price, capabilities, privacy, and strict routing checks apply. Errors stop the command. Offline tests mock HTTP responses and use no inference quota.

The standalone command and interactive app share the OpenRouter adapter. The standalone command continues to limit `allow` to built-in synthetic cases.

## Manual browser evaluation

Open `http://127.0.0.1:8000`, acknowledge the synthetic-data warning if prompted, and send one example per freshly reset session to test independent intent recognition. Then run two examples in sequence and compare the inspector views. The pre-inference view for the second message should contain prior State and up to three preceding messages, with an empty current call list. The post-processing view should show the appended task and any selected call.

| Synthetic message | Expected decision or argument |
| --- | --- |
| چقد پول تو کارتمه | `balance`, source refers to the card |
| چقد پول دارم | `balance`, source null |
| چقدر پول دارم | `balance`, source null |
| چقدر توی کارتم پول دارم | `balance`, source refers to the card |
| چقد توی حسابم پول دارم | `balance`, source refers to the account |
| موجودی حساب اصلی رو بگو | `balance`, source حساب اصلی |
| قسط وام ازدواجم رو بده | `installment_payment`, destination وام ازدواج |
| پنجاه هزار تومان بزن به علی | `money_transfer`, amount پنجاه هزار تومان and destination علی |
| پول بزن به کارت رضا | `money_transfer`, amount null and destination refers to Reza |
| سلام، خوبی؟ | `FINAL_ANSWER` |
| امروز هوا چطوره؟ | `FINAL_ANSWER` |

These are expectations for manual comparison. Equivalent Persian wording may differ from the examples. Phase 05.3 regression tests use mocked provider responses. The developer reported a previous standalone Nemotron balance call with source `main`, 8,563 ms latency, 1,621 tokens, and zero reported cost. This phase used offline verification.

## First-turn pre-inference example

This illustrative canonical input uses a shortened request ID. The matching mocked decision is `{"type":"TOOL_REQUEST","tool":"balance","arguments":{"source":null}}`.

```json
{
  "user_request": {
    "message": "چقدر پول دارم؟",
    "request_id": "REQ_001",
    "locale": "fa-IR"
  },
  "chat_history": [],
  "state": {
    "tasks": []
  },
  "tools_catalog": [
    {
      "name": "balance",
      "description": "Retrieve the user's account or card balance.",
      "parameters": {
        "additionalProperties": false,
        "properties": {
          "source": {
            "description": "The account or card referred to by the user. Use null when unspecified.",
            "type": [
              "string",
              "null"
            ]
          }
        },
        "required": [
          "source"
        ],
        "type": "object"
      }
    },
    {
      "name": "installment_payment",
      "description": "Handle a user's request to pay a loan installment.",
      "parameters": {
        "additionalProperties": false,
        "properties": {
          "destination": {
            "description": "The loan or installment referred to by the user. Use null when unspecified.",
            "type": [
              "string",
              "null"
            ]
          }
        },
        "required": [
          "destination"
        ],
        "type": "object"
      }
    },
    {
      "name": "money_transfer",
      "description": "Handle a user's request to transfer money.",
      "parameters": {
        "additionalProperties": false,
        "properties": {
          "amount": {
            "description": "The raw monetary amount expressed by the user, including its unit when provided.",
            "type": [
              "string",
              "null"
            ]
          },
          "destination": {
            "description": "The intended recipient or destination.",
            "type": [
              "string",
              "null"
            ]
          }
        },
        "required": [
          "amount",
          "destination"
        ],
        "type": "object"
      }
    }
  ],
  "tools_history": [
    {
      "request_id": "REQ_001",
      "text": "چقدر پول دارم؟",
      "tool_calls": []
    }
  ],
  "experiment": null
}
```

## Post-processing PlannerInput example

IDs are shortened for readability. After the four messages «موجودی کارت اصلی», «پرداخت قسط ازدواج», «۵۰۰۰۰ منتقل علی», and «سلام», the snapshot is:

```json
{
  "user_request": {
    "request_id": "REQ_004",
    "message": "سلام",
    "locale": "fa-IR"
  },
  "chat_history": [
    {
      "role": "assistant",
      "content": "installment_payment"
    },
    {
      "role": "user",
      "content": "۵۰۰۰۰ منتقل علی"
    },
    {
      "role": "assistant",
      "content": "money_transfer"
    }
  ],
  "state": {
    "tasks": [
      {
        "task_id": "TASK_001",
        "request_id": "REQ_001",
        "tool": "balance",
        "status": "selected",
        "slots": {
          "source": "اصلی"
        }
      },
      {
        "task_id": "TASK_002",
        "request_id": "REQ_002",
        "tool": "installment_payment",
        "status": "selected",
        "slots": {
          "destination": "ازدواج"
        }
      },
      {
        "task_id": "TASK_003",
        "request_id": "REQ_003",
        "tool": "money_transfer",
        "status": "selected",
        "slots": {
          "amount": "۵۰۰۰۰",
          "destination": "علی"
        }
      },
      {
        "task_id": "TASK_004",
        "request_id": "REQ_004",
        "tool": null,
        "status": "failed",
        "slots": {}
      }
    ]
  },
  "tools_catalog": [
    {
      "name": "balance",
      "description": "Retrieve the user's account or card balance.",
      "parameters": {
        "additionalProperties": false,
        "properties": {
          "source": {
            "description": "The account or card referred to by the user. Use null when unspecified.",
            "type": [
              "string",
              "null"
            ]
          }
        },
        "required": [
          "source"
        ],
        "type": "object"
      }
    },
    {
      "name": "installment_payment",
      "description": "Handle a user's request to pay a loan installment.",
      "parameters": {
        "additionalProperties": false,
        "properties": {
          "destination": {
            "description": "The loan or installment referred to by the user. Use null when unspecified.",
            "type": [
              "string",
              "null"
            ]
          }
        },
        "required": [
          "destination"
        ],
        "type": "object"
      }
    },
    {
      "name": "money_transfer",
      "description": "Handle a user's request to transfer money.",
      "parameters": {
        "additionalProperties": false,
        "properties": {
          "amount": {
            "description": "The raw monetary amount expressed by the user, including its unit when provided.",
            "type": [
              "string",
              "null"
            ]
          },
          "destination": {
            "description": "The intended recipient or destination.",
            "type": [
              "string",
              "null"
            ]
          }
        },
        "required": [
          "amount",
          "destination"
        ],
        "type": "object"
      }
    }
  ],
  "tools_history": [
    {
      "request_id": "REQ_004",
      "text": "سلام",
      "tool_calls": []
    }
  ],
  "experiment": null
}
```

### Full stored Tools History

The same session response exposes these four records separately as inspection metadata.

```json
[
  {
    "request_id": "REQ_001",
    "text": "موجودی کارت اصلی",
    "tool_calls": [
      {
        "call_id": "CALL_001",
        "step": 1,
        "tool": "balance",
        "arguments": {
          "source": "اصلی"
        },
        "status": "selected",
        "result": null
      }
    ]
  },
  {
    "request_id": "REQ_002",
    "text": "پرداخت قسط ازدواج",
    "tool_calls": [
      {
        "call_id": "CALL_002",
        "step": 1,
        "tool": "installment_payment",
        "arguments": {
          "destination": "ازدواج"
        },
        "status": "selected",
        "result": null
      }
    ]
  },
  {
    "request_id": "REQ_003",
    "text": "۵۰۰۰۰ منتقل علی",
    "tool_calls": [
      {
        "call_id": "CALL_003",
        "step": 1,
        "tool": "money_transfer",
        "arguments": {
          "amount": "۵۰۰۰۰",
          "destination": "علی"
        },
        "status": "selected",
        "result": null
      }
    ]
  },
  {
    "request_id": "REQ_004",
    "text": "سلام",
    "tool_calls": []
  }
]
```

### Multiple calls for one request

This grouping is exercised by the internal history tests.

```json
[
  {
    "request_id": "REQ_001",
    "text": "۵۰۰۰۰ منتقل علی",
    "tool_calls": [
      {"call_id": "CALL_001", "step": 1, "tool": "money_transfer", "arguments": {"amount": "۵۰۰۰۰", "destination": "علی"}, "status": "selected", "result": null},
      {"call_id": "CALL_002", "step": 2, "tool": "balance", "arguments": {"source": "اصلی"}, "status": "selected", "result": null}
    ]
  }
]
```

## Complete Tools Catalog JSON

```json
[
  {
    "name": "balance",
    "description": "Retrieve the user's account or card balance.",
    "parameters": {
      "additionalProperties": false,
      "properties": {
        "source": {
          "description": "The account or card referred to by the user. Use null when unspecified.",
          "type": [
            "string",
            "null"
          ]
        }
      },
      "required": [
        "source"
      ],
      "type": "object"
    }
  },
  {
    "name": "installment_payment",
    "description": "Handle a user's request to pay a loan installment.",
    "parameters": {
      "additionalProperties": false,
      "properties": {
        "destination": {
          "description": "The loan or installment referred to by the user. Use null when unspecified.",
          "type": [
            "string",
            "null"
          ]
        }
      },
      "required": [
        "destination"
      ],
      "type": "object"
    }
  },
  {
    "name": "money_transfer",
    "description": "Handle a user's request to transfer money.",
    "parameters": {
      "additionalProperties": false,
      "properties": {
        "amount": {
          "description": "The raw monetary amount expressed by the user, including its unit when provided.",
          "type": [
            "string",
            "null"
          ]
        },
        "destination": {
          "description": "The intended recipient or destination.",
          "type": [
            "string",
            "null"
          ]
        }
      },
      "required": [
        "amount",
        "destination"
      ],
      "type": "object"
    }
  }
]
```
