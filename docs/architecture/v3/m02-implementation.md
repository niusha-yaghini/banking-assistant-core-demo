# M02 — Persistent Storage & Conversation Foundation

Status: implementation prepared; owner acceptance and real database integration tests pending. Based on `banking-assistant-core(4).zip`, M01 foundation, LAN and UI-layout patches (reconstructed file hashes match the working baseline). The frozen V2 files, shared main.py and root requirements.txt are unchanged.

## What is implemented

- V3-only PostgreSQL schema migration `0001_initial.sql`, durable metadata in relational columns, typed JSONB payloads, scope-qualified primary/foreign keys, version checks, event sequence and outbox records.
- `ConversationRepository` and `DemoIdentityRepository` ports, async PostgreSQL adapter, bounded concurrent connections and connect/statement/lock timeouts. No connection is held across an inference. No full connection pool yet.
- Conversation creation writes conversation, initial snapshot and `CONVERSATION_CREATED` event/outbox in one transaction. Rename uses expected version and commits title/state/event together. Read-only navigation uses keyset pagination (20 conversations, 30 messages, max 100, stable ID tie-breaker). Message pages render chronological order. Changing data between pages is not a frozen pagination snapshot.
- Internal atomic `accept_message` (message + queued Run + state + event/outbox, stable client message ID deduplication) and `transition_run` (queued/running/basic terminal states + optional assistant text + state + event/outbox). A unique partial index enforces one queued/running Run per conversation. Generic state updates cannot change active-run links. No public POST messages route yet. Task/interaction/financial lifecycle and response blocks come in later milestones.
- Scope enforced both at repository and route boundary. User navigation uses a backend-owned Session; content queries use a SecurityContext bound to the authorized conversation. Resource IDs alone confer no access. No cross-chat memory retrieval.
- Demo browser credential: high-entropy server-issued token, SHA-256 hash stored in PostgreSQL, separate `niusha_v3_demo` HttpOnly, SameSite=Strict cookie limited to `/api/v3`. No raw token is stored in the database or emitted in telemetry. It grants only synthetic conversation read/write, never banking permissions. LAN HTTP is permitted solely for authorized MOCK development; cookie is Secure only under HTTPS. Real customer identity/session renewal, revocation and reauthentication are future bank-integration work. The default 30-day demo credential expires independently of stored chat rows. Deleting/expiring the cookie or switching browser/host (e.g. LAN IP vs localhost) yields a new demo identity; old chats remain stored but cannot be recovered via the new demo credential. Use the same browser and hostname during PoC tests. Do not use this mechanism for real/private customer data.
- Optional Redis client, namespaced 60-second version hints after successful UI create/rename, short best-effort write budget, health and shutdown. Hints are not used to authorize reads, derive current state or coordinate critical writes. PostgreSQL remains the authority even if Redis is stopped or cleared. Distributed locks/fencing and actual outbox delivery remain later milestone work.
- M02 health reports PostgreSQL readiness and optional Redis readiness. PostgreSQL failure is a V3 503, not a V2 failure. With storage opt-in disabled, M01 health shape and disabled storage behavior remain backward compatible. V3 local/LAN guards remain in place.
- V3 Playground right-side Chat History supports New Chat, listing, switching, renaming, soft deletion and older pages. The center displays stored messages or empty history; the left Foundation Inspector shows storage and Redis status. Text uses textContent, not HTML injection. Composer stays disabled; no model, fake reply, banking or financial effect. Refresh opens latest saved chat; complete navigation/resume/SSE UX comes in M13.

## Database setup (Windows PowerShell, from project root)

1. Install the separate V3 dependencies in the existing virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-v3.txt
```

2. Keep the existing `.env` and all LAN/V2 settings. Add/update these V3 lines (replace `YOUR_LOCAL_HEX_PASSWORD` with a locally generated hex password, identical in both entries; never commit `.env`). Optional generation: `[Guid]::NewGuid().ToString('N')`. Do not repeat existing keys.

```dotenv
NIUSHA_V3_ENABLED=true
NIUSHA_V3_ENVIRONMENT=MOCK
NIUSHA_V3_STORAGE_ENABLED=true
NIUSHA_V3_POSTGRES_PASSWORD=YOUR_LOCAL_HEX_PASSWORD
NIUSHA_V3_DATABASE_URL=postgresql://niusha_v3:YOUR_LOCAL_HEX_PASSWORD@127.0.0.1:5433/niusha_v3
NIUSHA_V3_REDIS_URL=redis://127.0.0.1:6380/0
```

Keep `NIUSHA_V3_ALLOW_LAN`, `NIUSHA_V3_ALLOWED_NETWORKS`, `NIUSHA_V3_ALLOWED_HOSTS` as already configured. The PostgreSQL/Redis ports are local to the backend host, not exposed to the LAN. Use an existing dedicated PostgreSQL database instead if Docker is unavailable/forbidden by company policy; ensure the DSN user can create its own schema/tables. Redis may be omitted (blank URL) without breaking durable storage.

3. If using Docker Compose, start the isolated services and wait until PostgreSQL is healthy:

```powershell
docker compose -p niusha-v3 -f compose.v3.yml up -d
docker compose -p niusha-v3 -f compose.v3.yml ps
docker compose -p niusha-v3 -f compose.v3.yml exec postgres-v3 pg_isready -U niusha_v3 -d niusha_v3
```

The image tags are PostgreSQL 16 and Redis 7. First startup may require company-approved image download. Preserve the PostgreSQL named volume and the initialized password; changing the environment password does not reset credentials of an existing volume. Do not run `down -v` if you want to keep chat data.

4. Apply the migration (safe to repeat for schema version 1):

```powershell
.\.venv\Scripts\python.exe -m app.v3.storage.migrate
```

Expected: `V3 schema version 1 ready.` Migration is explicit and transactional; unsupported versions fail closed. No V2 schema touched. The static v1 migration uses simple semicolon-separated DDL.

5. Launch (stop any existing Uvicorn process first):

```powershell
.\.venv\Scripts\python.exe -m scripts.run_v3 --host 0.0.0.0 --port 8000
```

The launcher uses `uvicorn.Server.serve()` in a Windows selector event loop, compatible with psycopg async connections on Python 3.12. It disables proxy headers and keeps one FastAPI process. Use `--host 127.0.0.1` for loopback-only use. Do not expose the server publicly. The prior Uvicorn invocation can use a Proactor loop on Windows and is not the supported M02 storage launcher there.

6. Open `/v3` on the same host/IP used for your current LAN configuration and `/api/v3/health`. Expected with both services running: `milestone=M02`, `status=foundation_ready`, `ready=true`, `persistence_available=true`, `storage_status=ready`, `redis_status=ready`, `agent_available=false`, `banking_available=false`. When Redis is unconfigured: `redis_status=disabled`; when unavailable: `redis_status=unavailable`, with PostgreSQL still ready.

## API scope

- `POST /api/v3/demo-session` (empty JSON object, sets/reuses opaque demo cookie)
- `POST /api/v3/conversations` (empty JSON object)
- `GET /api/v3/conversations?limit=20&cursor=...`
- `GET /api/v3/conversations/{conversation_id}`
- `PATCH /api/v3/conversations/{conversation_id}` (`title`, `expected_version`)
- `GET /api/v3/conversations/{conversation_id}/state`
- `GET /api/v3/conversations/{conversation_id}/messages?limit=30&cursor=...`

No caller-provided customer ID is accepted. Foreign conversation returns 404; missing/expired demo credential 401; stale version 409; invalid shape 422; unavailable storage 503. Unsupported M03+ endpoints are not implemented. Run/events storage exists internally; no run execution, SSE or outbox publisher yet.

## Tests and manual acceptance

Default V3 suite includes M01 regression, M02 fake-repository API/contract/security tests, and opt-in real DB tests. Do not count skips as real integration passes.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/v3
```

To run the real integration suite, create a **separate** test database once (never use the app database):

```powershell
docker compose -p niusha-v3 -f compose.v3.yml exec postgres-v3 createdb -U niusha_v3 niusha_v3_test
$env:NIUSHA_V3_TEST_DATABASE_URL='postgresql://niusha_v3:YOUR_LOCAL_HEX_PASSWORD@127.0.0.1:5433/niusha_v3_test'
$env:NIUSHA_V3_TEST_REDIS_URL='redis://127.0.0.1:6380/0'
.\.venv\Scripts\python.exe -m pytest -q tests/v3/test_m02_postgres_integration.py
```

Use the actual local password. The test database name must be `niusha_v3_test`; if already created, skip `createdb`. Tests insert randomly scoped synthetic records without dropping tables or flushing Redis; the Redis test deletes only its exact test key. Remove environment variables afterward if desired. Six real integration tests cover migration/reopen, message and Run atomic lifecycle, duplicate admission, concurrent revisions, event/outbox rollback, HTTP cookie isolation Redis hint deletion, and durable soft deletion. Without a real PostgreSQL service and driver, these must be skipped, not marked passed. Real Redis test additionally needs the Redis URL.

Manual UI acceptance:
1. V2 still opens and its ordinary mock balance inquiry works.
2. V3 on the authorized company LAN opens, right Chat History and left Inspector retained. Health displays both stores correctly.
3. Create two chats; rename them with synthetic titles; switch; verify empty histories and composer disabled.
4. Refresh browser and restart Backend, use same browser/IP; titles and conversations still listed. Never clear browser cookies when testing restart persistence.
5. Open an Incognito/new browser window; verify it does not see prior browser's chats. Do not use real private data.
6. Stop optional Redis (`docker compose -p niusha-v3 -f compose.v3.yml stop redis-v3`), refresh health, verify conversations still list and creation works; restart Redis afterward. Never stop/delete PostgreSQL volume for this test.
7. Complete the real integration suite above, especially atomic rollback and concurrency. Keep M02 pending if it fails.

## Evidence and known limits

See the delivery report for actual executed tests. This environment did not contain PostgreSQL, Redis, Docker or their Python drivers, and package installation was unavailable. Real SQL migration and persistence/recovery, actual Redis, Windows loop and browser visual acceptance have not been verified here. No claim of production readiness. No model or bank capability is introduced. User must run the explicit real integration tests before M02 approval.

Suggested commit after acceptance: `feat(v3): introduce persistent conversation storage and repositories`.


## M02 maintenance: ordering and soft deletion
- Fake Repository uses a deterministic increasing clock for chronological tests; equal timestamps have their own test asserting descending conversation ID tie-breaking. Production ordering and keyset cursor remain unchanged.
- `DELETE /api/v3/conversations/{id}?expected_version=N` uses the existing owner/session guard, conversation lock and revision check. The atomic transaction advances state/event sequence, inserts a deletion event/outbox entry and sets status DELETED. No schema migration is required. Deleted chats are excluded from normal reads and mutations; stored messages and audit are retained, not erased.
- Pending work (active run, task or interaction references) prevents deletion with 409 until later lifecycle cancellation/invalidation support is implemented. No banking records are changed.
- Select a chat and use Delete selected chat, then confirm. The next available chat opens, or the welcome screen appears. Cancel leaves the chat untouched. Verify after reload and restart.
- For actual PostgreSQL tests use only the separate niusha_v3_test database. Redis remains optional; the Redis test is skipped if its test URL is unset.
