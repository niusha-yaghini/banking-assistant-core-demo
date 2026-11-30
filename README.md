# Niusha Planner Playground

Phase 01 — Planner Context Inspection

This local development app displays the context a future Planner will receive. It stores conversation messages in memory and shows the API response beside the conversation. The Planner is disconnected and the three catalog entries are descriptive metadata.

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

## Project structure

```text
app/
    __init__.py            Python package marker
    main.py                FastAPI routes, response assembly, and static serving
    contracts.py           Pydantic models and message validation
    state.py               In-memory sessions, message storage, and reset
    context_builder.py     Planner input construction and history selection
    tools_catalog.py       Three tool descriptions
static/
    index.html             Conversation layout and seven accordion sections
    styles.css             Responsive layout, message bubbles, and JSON formatting
    app.js                 API calls, backend response rendering, and UI controls
tests/
    test_contracts.py      Model validation and Unicode preservation
    test_state.py          Versioning, request IDs, isolation, and reset
    test_context_builder.py  Context selection, catalog stability, and snapshot isolation
    test_api.py            Endpoint responses, lifecycle, and errors
requirements.txt           Runtime and test dependencies
.gitignore                 Existing exclusions for environments and generated files
README.md                  Local setup, API flow, and examples
```

## API and message flow

| Method | Path | Response |
| --- | --- | --- |
| GET | `/` | Playground UI |
| POST | `/api/sessions` | New session, empty messages, and initial Planner input (201) |
| GET | `/api/sessions/{session_id}/context` | Current Planner input |
| POST | `/api/sessions/{session_id}/messages` | Session ID, conversation messages, and updated Planner input |
| POST | `/api/sessions/{session_id}/reset` | Session ID, cleared messages, and restored initial Planner input |

1. The browser creates a session and renders its response, including the tool catalog.
2. On submit, FastAPI validates the JSON body and rejects blank or invalid messages with HTTP 422. Valid operations on unknown sessions return HTTP 404.
3. The store loads the session, generates a unique request ID, adds a user message, and increments the state version in one locked update.
4. The Context Builder takes the latest request and selects all earlier messages in order. It combines them with the working state, catalog, and reserved fields into a validated `PlannerInput`.
5. The API returns the full conversation alongside that context. The browser refreshes the message log and each section's JSON while preserving the open sections.
6. Reset restores version zero and clears the selected conversation under the same session ID.

A page reload creates a new session. Session data is process-local and disappears when the server restarts. Run with a single worker so requests reach the same in-memory store. The locale defaults to `fa-IR`. Session and request IDs use UUID-based suffixes.

## Example Planner inputs

IDs are shortened for readability. These examples use synthetic messages.

### Initial session

```json
{
  "user_request": null,
  "chat_history": [],
  "working_state": {
    "session_id": "SESSION_001",
    "state_version": 0,
    "active_task_id": null,
    "tasks": {},
    "expected_input": null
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
  "tools_history": [],
  "pending_tool_requests": [],
  "experiment": null
}
```

### After three messages

```json
{
  "user_request": {
    "request_id": "REQ_003",
    "message": "۵۰ هزار تومن بزن به کارت علی",
    "locale": "fa-IR"
  },
  "chat_history": [
    {
      "role": "user",
      "content": "سلام"
    },
    {
      "role": "user",
      "content": "موجودی حسابم چقدره؟"
    }
  ],
  "working_state": {
    "session_id": "SESSION_001",
    "state_version": 3,
    "active_task_id": null,
    "tasks": {},
    "expected_input": null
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
  "tools_history": [],
  "pending_tool_requests": [],
  "experiment": null
}
```
