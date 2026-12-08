# M02 delivery evidence

Status: code prepared; M02 is NOT yet accepted. Owner must run real database tests and UI checks.

## Checks performed
- Reconstructed baseline: source archive (4) + M01 foundation, LAN and UI layout patches; 116 file hashes matched the working baseline (excluding caches).
- `python -m pytest -q tests/v3 --disable-warnings -rs`: 138 passed (114 existing M01 tests + 24 new M02 API/contract tests using a fake storage backend or no database); 5 real PostgreSQL/Redis tests skipped due to missing configured services and drivers. No claim that a real migration or persistence test passed.
- `python -m compileall -q app/v3 scripts/run_v3.py`: passed on Python 3.13.5.
- `node --check static/v3/playground.js`: passed.
- Compose YAML parsed, port mappings local-only. Docker Compose execution not tested.
- Real Uvicorn HTTP smoke with storage configured but driver missing: `/v3` 200, `/api/v3/health` 503 with storage_unavailable, `/api/v3/demo-session` 503, `/v2` 200; clean shutdown. This tests failure isolation, not successful storage.
- Selected frozen V2 suites `tests/test_v2_contracts.py tests/test_v2_tool_registry.py`: 28 passed, 11 failed before and after M02. Existing tool registry tests expect the obsolete `update_task` capability and older tool schema/descriptions; no V2 changes made to fix historical failures. Full V2 banking suite not run.
- File hash comparison: all previously existing V2 files, shared `app/main.py` and root `requirements.txt` byte-identical to reconstructed baseline. No deletions.

## Blockers / decisions
- psycopg and redis Python packages, PostgreSQL and Redis servers and Docker unavailable here. Dependency installation was attempted but package index yielded no matching available distribution. Windows selector-loop behavior and real DB SQL/transactions have not been executed. Use the actual integration suite in `m02-implementation.md` before approval.
- Browser visuals and real LAN behavior remain owner acceptance items. M02 keeps composer disabled.
- Storage opt-in disabled by default; no fake persistence fallback. Separate V3 requirements file and Compose project. Explicit migrations; initial connection-per-transaction bounded by semaphore, not pooled. Redis optional non-authoritative version hints. No outbox publisher, SSE or financial execution yet.
- MOCK browser credential is not real bank authentication; 30-day expiry/cookie loss retains rows but does not restore demo identity. Same browser and host required. HTTP LAN synthetic-only; real/private data forbidden.
- No Git commit or push performed here.

## Files
- NEW: `app/v3/api/conversation_routes.py`
- NEW: `app/v3/conversations/__init__.py`
- NEW: `app/v3/conversations/service.py`
- NEW: `app/v3/storage/__init__.py`
- NEW: `app/v3/storage/migrate.py`
- NEW: `app/v3/storage/migrations/0001_initial.sql`
- NEW: `app/v3/storage/ports.py`
- NEW: `app/v3/storage/postgres.py`
- NEW: `app/v3/storage/redis_cache.py`
- NEW: `app/v3/storage/runtime.py`
- NEW: `compose.v3.yml`
- NEW: `docs/architecture/v3/m02-implementation.md`
- NEW: `requirements-v3.txt`
- NEW: `scripts/run_v3.py`
- NEW: `tests/v3/test_m02_conversations.py`
- NEW: `tests/v3/test_m02_postgres_integration.py`
- MODIFIED: `app/v3/AGENTS.md`
- MODIFIED: `app/v3/api/contracts.py`
- MODIFIED: `app/v3/api/playground.html`
- MODIFIED: `app/v3/api/routes.py`
- MODIFIED: `app/v3/bootstrap.py`
- MODIFIED: `app/v3/config/settings.py`
- MODIFIED: `app/v3/observability/foundation.py`
- MODIFIED: `app/v3/runtime/foundation.py`
- MODIFIED: `docs/architecture/v3/v3.env.example`
- MODIFIED: `static/v3/playground.css`
- MODIFIED: `static/v3/playground.js`
- NEW: `docs/architecture/v3/m02-delivery-report.md`
