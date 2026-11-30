# Niusha Planner Playground

Phase 05.2.3 — Configurable OpenRouter Data Collection

The playground shows a conversation alongside a six-field, post-processing `PlannerInput` inspection snapshot. Temporary keyword rules produce one task and one request-level history record per accepted user message. Each record can hold an ordered list of tool calls. The AI Planner is a future integration. Extracted tokens are unverified development data.

## Run locally on Windows PowerShell

From the repository root, with Python 3.12 installed:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. To run the tests:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The browser regression tests use Playwright and an installed Chrome browser. Install Playwright into the virtual environment with `python -m pip install playwright` to include those tests in the same run.

## Project structure

| Path | Responsibility |
| --- | --- |
| `app/main.py` | FastAPI routes, response assembly, and static files |
| `app/contracts.py` | Pydantic request, State, task, selection, and context schemas |
| `app/state.py` | In-memory sessions and atomic turn updates |
| `app/rule_based_processor.py` | Temporary keyword rules and positional field extraction |
| `app/context_builder.py` | Read-only inspection snapshots and bounded history |
| `app/tools_catalog.py` | Three provider-independent tool descriptions and generated JSON Schemas |
| `app/openrouter_smoke.py` | Configuration, catalog preflight, SDK transport, and native tool adapters |
| `scripts/smoke_test_openrouter.py` | Standalone synthetic request cases and diagnostics |
| `static/index.html`, `styles.css`, `app.js` | Conversation and JSON inspector |
| `static/fonts/` | Locally served [Shabnam v5.0.1 Without Latin](https://github.com/rastikerdar/shabnam-font/tree/v5.0.1/dist/Without-Latin) and its upstream license |
| `tests/` | Contract, rule, session, context, and API tests |
| `AGENTS.md` | Persistent repository guidance for coding agents |

## Architecture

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

The first matching substring wins, in the priority shown below. Task fields use positions from Python's `message.split()`. Missing positions become `null`, the original message stays intact, and transfer amounts retain their original string form.

| Priority | Keyword | Tool | Task-specific fields and word positions |
| --- | --- | --- | --- |
| 1 | کارت | `balance` | `{"source": null}` with source from word 3 |
| 2 | قسط | `installment_payment` | `{"destination": null}` with destination from word 3 |
| 3 | منتقل | `money_transfer` | `{"amount": null, "destination": null}` with amount from word 1 and destination from word 3 |

Every task has `task_id`, `request_id`, `tool`, `status`, and an object-valued `slots`. A match uses status `selected` and the typed slot fields in the table. An unmatched request uses `tool: null`, `status: "failed"`, and `slots: {}`, with an empty call list and the reply «عملکرد ناموفق». Validation rejects unexpected fields and incompatible tool, status, and slot combinations.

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
2. Under a lock, the session store stages the new user request and an empty request history record. At this point, the Context Builder can read the new request, earlier State, and the empty call list. This staged context is available for future pre-inference use.
3. The temporary processor receives the staged user request and returns a validated `ToolRequest` or `FinalAnswer`. The store maps it to the existing task and assistant reply. For tool requests, it also records step 1 using the decision arguments. The store publishes the task, history, and reply together.
4. After processing, the read-only Context Builder takes at most three prior messages, includes all State tasks, and matches Tools History by current request ID. The current message and its reply stay outside `chat_history`. The updated snapshot contains the new task and any selected call.
5. The browser immediately renders the entire transcript, State, and Tools History from the response while preserving the open accordion sections. Reset clears the selected session's transcript, tasks, and selection history while retaining its ID and catalog.

If a submission response cannot be rendered, **Reload Session** reads the latest transcript and context without resending the message.

A browser reload starts a new session. State is process-local and disappears on server restart. Run with a single worker so requests reach the same in-memory store. Locale defaults to `fa-IR`. Session, request, and task IDs use UUID-based suffixes.

The playground uses positional rules and synthetic data. Its schemas describe planning inputs. The inspector shows post-processing context and displays the full parameter schemas in Tools Catalog. Live inference is isolated in the standalone smoke command.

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

The next phase will connect a verified native-tool Planner to the application flow. This standalone command performs decision inspection only.

## Example PlannerInput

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
