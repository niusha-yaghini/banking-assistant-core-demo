# M09 — Unified Response Engine

## Baseline and scope
The supplied M07 source archive plus the delivered M08 incremental archive is
 the baseline. M09 implements the response contract, registry, deterministic
 binding/rendering and informational components from the roadmap. V2 and the
 read-only synthetic banking boundary remain unchanged. No new dependencies,
 migration, Redis requirement or environment variables are introduced.

## Implementation
- `app/v3/contracts.py`: versioned typed Response snapshot and informational
  blocks, with scope/identity checks and validated presentation data.
- `app/v3/responses/components.py`: deterministic projection from already
  validated evidence into text, heading, summary, metric, key/value, list,
  table, bar/line chart, progress, collapsible and divider blocks. Preserve
  displayed order, formatted units and exact numeric strings; chart geometry
  is illustrative, never a new financial calculation. Progress requires a
  valid bounded computed ratio. Empty/undefined/partial/outside-coverage
  results remain explicit rather than becoming invented zeroes.
- `responses/binding.py` and `finalization.py`: extend the existing bound
  proposal (not a parallel protocol). Preserve approved fields, path, scope,
  run, source and literal checks. Bank evidence requires bound output; the
  earlier numeric-membership-based plain-text compatibility is intentionally
  removed for bank-backed responses. Ordinary social text remains supported.
- `agent/loop.py`, `context/initial.py`, `runtime/agent_runtime.py`: prompt
  version `m09-v1-response-engine`, existing context budget, one bounded repair,
  safe terminal response and snapshot integration. Verified fallback is limited
  to independently valid evidence (a sole scalar computation for literal
  failure, or chart/progress degradation to an approved informational block).
  Its explicit incomplete-response notice and termination reason
  `VERIFIED_EVIDENCE_FALLBACK` distinguish it from the original rejected answer.
  Staged task/note changes are not committed on fallback. Invalid scope,
  references or sensitive output are not repaired by bypassing validation.
- `storage/ports.py`, `storage/postgres.py`, `state/memory.py`: persist the
  immutable response snapshot in the existing terminal event JSONB and link it
  via the assistant message response ID, in the same transaction as the
  message, run and state. Scoped history reads recover snapshots; legacy
  messages remain readable. Preserve actual presentation order for M07.
- `api/` and `static/v3/playground.*`: return typed snapshots with messages,
  keep trace/export scope sanitized, render informational blocks through safe
  DOM operations, support historical snapshots and legacy text. Health exposes
  `milestone=M09` and `response_engine_available`; M08 configuration unchanged.
  No financial execution or actionable controls are introduced.

## Verification
From repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/v3 -p no:cacheprovider -rs
```

In the delivery environment the equivalent Python command completed with
**639 passed, 15 skipped, 0 failed** (M08: 600 passed, 14 skipped). All skips
require a real PostgreSQL database via `NIUSHA_V3_TEST_DATABASE_URL`. The new
M09 suite includes a PostgreSQL integration test (skipped in this environment),
component consistency, exact amounts, partial/empty coverage, invalid bindings,
scope isolation, safe fallback, task rollback, historical snapshot validation,
and a headless Chromium DOM rendering/XSS smoke test (passed).

The scripted regression for the reported M06 SUM failure uses one successful
`compute_banking` call, two ordinary inferences and one repair. After malformed
JSON and a literal violation, the verified fallback returns the actual
117,000,000 toman fixture result with an explicit incomplete-response notice.
Unknown reference and sensitive variants fail closed. These scripted counts
are not company Ollama latency measurements.

Legacy tests expecting plain financial output after banking observations are
updated to use authorized binding, or assert rejection. Existing regression
coverage is retained. Python compilation and JavaScript syntax are checked.

## Installation and acceptance
Stop the backend, overlay the incremental ZIP at repository root and restart.
Keep M08 `.env` values (`chronological_adaptive` and `hybrid` if selected).
Hard-refresh the browser and verify `/api/v3/health` reports M09 with the
response engine available when storage and agent are ready. No migration needed.

Real PostgreSQL, actual company Ollama, and full live Playground acceptance
remain open. The response engine is not a general semantic proof of every
natural-language sentence; evidence binding, conservative literal checks and
safe rendering are not substitutes for model-quality acceptance. Test the
previous M04–M09 natural-language scenarios together, including SUM, filters,
grouping, ratios, partial coverage, mixed blocks and ordinal follow-ups. Check
history after reload and ensure fallback is clearly differentiated. M10 owns
interactive forms/selection/confirmation; M13 owns expanded history UX;
M14 owns advanced inspector and benchmarking. Do not claim real-model latency
improvement or final release readiness before measuring it.

Suggested commit: `feat(v3): implement unified response engine and dynamic component rendering`
