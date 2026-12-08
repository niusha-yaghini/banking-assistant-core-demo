# M12–M15 — Combined implementation / acceptance candidate

Baseline: delivered M11. Incremental patch only; no V2 code change. This is a MOCK-only development candidate, not a release approval. `release_status=acceptance_pending` is deliberate. Per user decision, comprehensive real-model/manual acceptance follows the combined implementation. The release gates in `implementation-roadmap.md` and `testing-strategy.md` are unchanged.

## M12 — Batch Operations

The M11 trusted financial ingress and ledger are reused. The `FinancialPlan` contract includes `BATCH` in addition to the existing single-operation plans. Specify exactly one of:

- `members`: ordered list of 1–12 explicit complete transfers or full installment payments. The list is the explicit subset; do not add unrequested members. No nested groups or registration inside a batch.
- `funding`: explicit ordered owned source-account IDs, one existing owned/synthetic destination, exact amount/unit, optional reserve, cap per source and maximum source count. Allocation is deterministic in the delegated order. Insufficient capacity rejects the whole preview; there is no automatic substitution or silent partial funding. Whole-toman constraint and zero MOCK fee from M11 remain unchanged. Full installment payments cannot be split.

Members may have a balance comparison (`account_id`, `op`, `amount_rial`) or a typed catalog predicate/group (`entity`, `filter`, `quantifier`: `EXISTS`/`NOT_EXISTS`). Catalog predicates are limited to complete authorized snapshot entities. Partial transaction history cannot prove a negative condition. All referenced IDs must be in scope, including predicates inside OR and skipped members. Evaluation is in the projected state immediately before each member, not from stale conversation memory. False conditions produce `SKIP_CONDITION` in the preview; no effects. Read-only preflight applies projected effects on copies. Any invalid eligible member or shortfall prevents approval.

One digest binds the ordered plan, exact quote, decisions, policy, state and bank revisions, generation, expiry and challenge. Revising the group requires a new preview/challenge. Confirmation is the existing trusted UI boundary, not an Agent capability. Before committing, revalidate the complete group and condition decisions. Policy `STOP_ON_FAILURE`: a safe business failure records `FAILED`, later members `NOT_EXECUTED`, and earlier successes are retained. The group receipt is `PARTIAL` (some successes) or `FAILED_BATCH` (none). `SUCCEEDED` denotes completed group processing; if all conditions were false it has zero executed members. An unexpected technical/SQL error instead rolls back the transaction. Do not imply external banking settlement. Under normal deterministic preflight, most errors occur before confirmation; runtime partial-failure tests use controlled fault injection.

PostgreSQL schema v4 migration `0004_batch_outcomes.sql` extends status/receipt checks on the existing operation table. Individual outcomes are nested in the group receipt and emitted as recorded WORKFLOW nodes in the persisted graph; no separate execution engine. Existing event deduplication, lock ordering, unknown-result reconciliation and expiry remain. No real rails, OTP or production credentials.

UI: existing financial panel supports a typed JSON group editor and ordered preview/receipt; the backend validates all values. This is not a full graphical per-member form builder. Read-only directory/options supply synthetic IDs. Confirm button is available only for a live confirmable preview. No automatic retry after transport failure.

## M13 — Conversation History Experience

Retains existing persistent conversations, pagination, snapshots and SSE progress. New controls: restore last selected chat within the browser session, recover active run, explicit scoped run cancel, export history, trusted MOCK reset. Restoring/navigation/read-only export/reconciliation does not invoke the model. SSE is recorded progress, not streaming unvalidated model text. A queued/running Agent run can be cancelled; durable terminal transition wins over a late result. Cancellation of an Agent run cannot cancel or reverse a committed financial operation. Use ledger reconciliation for unknown financial outcomes.

New routes under `/api/v3/conversations/{conversation_id}`:

- `POST /runs/{run_id}/cancel` with `{"action":"CANCEL_RUN"}`.
- `GET /history-export`: scoped, bounded JSON (1000 messages, 8 MB payload budget); reject overflow rather than silently truncate.
- `POST /mock-reset` with `{"action":"RESET_MOCK_DATA","expected_version":<current state version>}`: trusted separate permission, synthetic owner only, same-origin JSON. Resets the owner's fixture generation across chats, invalidates pending financial previews, preserves receipts. Not an Agent tool. Old snapshots remain historical, not fresh evidence.

## M14 — Advanced Inspector

Run trace export includes observed metrics. `GET /api/v3/conversations/{conversation_id}/runs/{run_id}/evaluation` returns a scoped recorded timeline and metric summary. The Inspector provides a timeline replay control, not tool/provider re-execution. Workflow member outcomes are actual recorded events, not inferred model plans. Distinguish graph event-processing status from business outcome.

Metrics include started/completed/failed inference counts, tool dispatch/reuse/rejection, reported token totals (null when incomplete), observed inference durations, p50/p95, wall/queue time and peak context UTF-8 bytes (proxy, not token count). Timeline projection allowlists types and metric keys. Trace/history recursively omit sensitive structural fields; these controls do not guarantee arbitrary free text is safe to publish. Capture remains opt-in and synthetic-only. No real customer data may be entered.

Offline comparison of exported run traces:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_v3 run1.json run2.json
```

Bounded input, no network/model/DB calls. Compare like-for-like model, settings, fixture and hardware. Reports `goal_correctness=NOT_EVALUATED`: latency and run completion do not establish correctness. No claimed real Ollama performance improvement or completed learning pipeline.

## M15 — Hardening and release review

Reject duplicate-key message JSON and invalid/sensitive rename input without reflecting it. Add recursive export redaction and bounded history/evaluation. Delete invalidates pending financial operations (when financial schema enabled). Continue existing scoped demo session, storage, query and tool protections. Health reports `milestone=M15` on the Agent path and capability readiness flags; it intentionally does not declare release acceptance. Feature flag remains opt-in. No release tag.

### Apply and run

1. Stop Backend, back up isolated synthetic V3 database, extract combined patch at project root. Existing `.env` and V2 stay untouched. Keep `NIUSHA_V3_FINANCIAL_WORKFLOWS_ENABLED=false` until migration and database integration checks are verified. Retain Hybrid settings; no new runtime dependency or Redis requirement.
2. Run `.\.venv\Scripts\python.exe -m app.v3.storage.migrate`. Expected output: `V3 schema version 4 ready.` Migration only affects `niusha_v3`, does not delete ledger data. Failure: stop and inspect; do not enable financial workflows. Actual PostgreSQL migration was not exercised in the delivery environment.
3. Set dedicated, isolated test database DSN `NIUSHA_V3_TEST_DATABASE_URL` to execute the opt-in PostgreSQL tests; never point tests at production or valuable data. Run `.\.venv\Scripts\python.exe -m pytest -q tests/v3 -p no:cacheprovider -rs`. Verify integration results before enabling MOCK financial feature. Restart via `.\.venv\Scripts\python.exe -m scripts.run_v3 --host 0.0.0.0 --port 8000` (existing authorized synthetic LAN config only), Ctrl+F5, GET `/api/v3/health`.
4. Expected Agent health fields when ready: `milestone=M15`, `release_status=acceptance_pending`, `history_recovery_available=true`, `evaluation_available=true`; `batch_operations_available=true` only if financial workflows are actually available. Disabled is intentional when not configured.

### Release gates still open

- Real PostgreSQL migrations, concurrency, scoped duplicate/reconciliation, technical rollback, group receipt persistence, reset across chats and historical recovery.
- Real Ollama: all earlier milestones' acceptance, unseen natural-language queries, grounding, multi-turn references, task edits, group generation/conditions, correct subset and source selection, repair and safe failures. Capture comparable M11/M15 benchmarks rather than extrapolating from unit tests.
- Full Playground acceptance on target browser: reload/restart/chat switch, history paging, reconnect/cancel, ambiguous result recovery, group JSON editor and accessibility/usability. Targeted Chromium component tests are not a substitute.
- Full V2 regression cannot be certified: repository-wide pytest collection stops on pre-existing `ImportError: cannot import name 'UpdateTaskTool' from 'app.v2.tool_composition'` in `tests/test_v2_workflows.py`, reproduced on unmodified M11. V2 remains frozen; no fix in this patch.
- Review local/LAN demo-only deployment security, error handling, performance/load, and every gate in the approved roadmap. Only then approve release commit/tag `v3.0.0-poc`.

Suggested commit (implementation, not release): `feat(v3): consolidate M12-M15 mock workflows history and evaluation`.

### Delivery test evidence

- Baseline reconstructed from original archive + M08/M09/M10/M11 incremental archives: 218 non-cache files byte-identical to M11 baseline. Baseline suite: 730 passed, 18 skipped.
- Final `python -m pytest -q tests/v3 -p no:cacheprovider -rs`: **752 passed, 19 skipped, 0 failed in 13.84s**. Combined milestone suite: 22 passed, 1 skipped; includes Chromium group preview/partial receipt and confirmation guard. All 19 skips require `NIUSHA_V3_TEST_DATABASE_URL`.
- `python -m compileall -q app/v3 scripts/evaluate_v3.py tests/v3`, `node --check static/v3/playground.js`, `node --check static/v3/execution-graph.js`: successful.
- `python -m pytest -q tests -p no:cacheprovider -rs`: collection blocked by existing V2 ImportError noted above; separate reproduction on baseline `python -m pytest -q tests/test_v2_workflows.py -p no:cacheprovider`. No V2 regression pass is claimed.
- Real PostgreSQL, real Ollama, production deployment and complete end-to-end/load acceptance were not executed. The archive is a development implementation candidate for the next acceptance/fix cycle, not the approved release.
