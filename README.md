# Niusha Planner Playground

Phase 03 — Multi-Step Tools History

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
| `app/tools_catalog.py` | Three static tool descriptions |
| `static/index.html`, `styles.css`, `app.js` | Conversation and JSON inspector |
| `static/fonts/` | Locally served [Shabnam v5.0.1 Without Latin](https://github.com/rastikerdar/shabnam-font/tree/v5.0.1/dist/Without-Latin) and its upstream license |
| `tests/` | Contract, rule, session, context, and API tests |

## PlannerInput contract

| Field | Type and purpose |
| --- | --- |
| `user_request` | Latest request with request ID, original text, and locale, or null |
| `chat_history` | Up to three individual user and assistant messages before the latest request, in chronological order |
| `state` | Cumulative typed tasks in chronological order, initially `{"tasks": []}` |
| `tools_catalog` | Three backend-managed tool descriptions |
| `tools_history` | Chronological request records, each with `request_id`, original `text`, and an ordered `tool_calls` array |
| `experiment` | Reserved JSON value, initialized to null |

## Selection and task schemas

The first matching substring wins, in the priority shown below. Task fields use positions from Python's `message.split()`. Missing positions become `null`, the original message stays intact, and transfer amounts retain their original string form.

| Priority | Keyword | Tool | Task-specific fields and word positions |
| --- | --- | --- | --- |
| 1 | کارت | `balance` | `{"source": null}` with source from word 3 |
| 2 | قسط | `installment_payment` | `{"destination": null}` with destination from word 3 |
| 3 | منتقل | `money_transfer` | `{"amount": null, "destination": null}` with amount from word 1 and destination from word 3 |

Every task has a `task_id`, `request_id`, and `tool`. A match populates the tool-specific fields directly on the task and returns the tool name as the assistant reply. An unmatched request yields a task with `tool: null` and `status: "failed"`, a history entry with `tool_calls: []`, and the reply «عملکرد ناموفق». Validation rejects extra fields on every task type.

### Tools History contract

`RequestToolHistory` stores the request ID, unchanged user text, and a list of `ToolCallRecord` objects. Each call has a UUID-based `call_id`, a positive integer `step`, a supported `tool`, typed `arguments` matching that tool, a `status` of `selected`, `running`, `success`, `failed`, or `skipped`, and a `result` object or null. Argument values are strings or null and use the same fields as the task schemas above. The temporary processor records at most one call per request, with `status: "selected"` and `result: null`.

The session store assigns steps starting at 1 independently for every request. Its internal history methods append a call to an existing request and retrieve either that request's calls or the full session history. The inspector counts request records and recorded calls separately.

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
2. Under a lock, the session store loads the session, generates a request ID, and stages the original user message. It records where the current request begins in the transcript.
3. The temporary processor applies the keyword and positional rules. The store stages the task and the request history record. If a tool matches, it builds step 1 using the task's extracted fields. The store publishes the task, history, and assistant reply together.
4. The read-only Context Builder uses the recorded boundary to take at most three preceding messages. The current user message and its assistant reply stay outside `chat_history`. The snapshot contains the current task and tool selection and stays consistent on repeated reads.
5. The browser immediately renders the entire transcript, State, and Tools History from the response while preserving the open accordion sections. Reset clears the selected session's transcript, tasks, and selection history while retaining its ID and catalog.

If a submission response cannot be rendered, **Reload Session** reads the latest transcript and context without resending the message.

A browser reload starts a new session. State is process-local and disappears on server restart. Run with a single worker so requests reach the same in-memory store. Locale defaults to `fa-IR`. Session, request, and task IDs use UUID-based suffixes.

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
        "source": "اصلی"
      },
      {
        "task_id": "TASK_002",
        "request_id": "REQ_002",
        "tool": "installment_payment",
        "destination": "ازدواج"
      },
      {
        "task_id": "TASK_003",
        "request_id": "REQ_003",
        "tool": "money_transfer",
        "amount": "۵۰۰۰۰",
        "destination": "علی"
      },
      {
        "task_id": "TASK_004",
        "request_id": "REQ_004",
        "tool": null,
        "status": "failed"
      }
    ]
  },
  "tools_catalog": [
    {
      "name": "balance",
      "description": "Retrieve account balance"
    },
    {
      "name": "installment_payment",
      "description": "Pay a loan installment"
    },
    {
      "name": "money_transfer",
      "description": "Transfer money between accounts or cards"
    }
  ],
  "tools_history": [
    {
      "request_id": "REQ_001",
      "text": "موجودی کارت اصلی",
      "tool_calls": [
        {"call_id": "CALL_001", "step": 1, "tool": "balance", "arguments": {"source": "اصلی"}, "status": "selected", "result": null}
      ]
    },
    {
      "request_id": "REQ_002",
      "text": "پرداخت قسط ازدواج",
      "tool_calls": [
        {"call_id": "CALL_002", "step": 1, "tool": "installment_payment", "arguments": {"destination": "ازدواج"}, "status": "selected", "result": null}
      ]
    },
    {
      "request_id": "REQ_003",
      "text": "۵۰۰۰۰ منتقل علی",
      "tool_calls": [
        {"call_id": "CALL_003", "step": 1, "tool": "money_transfer", "arguments": {"amount": "۵۰۰۰۰", "destination": "علی"}, "status": "selected", "result": null}
      ]
    },
    {
      "request_id": "REQ_004",
      "text": "سلام",
      "tool_calls": []
    }
  ],
  "experiment": null
}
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
