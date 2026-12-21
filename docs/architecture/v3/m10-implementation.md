# M10 — Structured User Interactions

Baseline: M09 response engine. Scope: Stage A, synthetic/read-only banking.

## Contract and execution

The agent may propose a declarative interaction before banking observations:

```json
{"kind":"interaction","spec":{"kind":"single_select","prompt":"Which reporting period?","options":["Current month","Previous month"],"continuation":"agent"}}
```

Kinds: `single_select`, `multi_select`, `action_buttons`, `form`, `text_input`,
`amount_input`, `date_input`, `date_range_input`. A form has up to six typed
fields (`text`, `amount`, `date`, `date_range`); selection has up to twelve
options. Amount fields require explicit `IRR` or `TOMAN`; values are exact
positive integers no greater than 10^12. Dates use Gregorian ISO dates.
No arbitrary callbacks, HTML, URLs as executable destinations, credentials,
financial approvals, or banking execution are supported.

The backend validates the proposal, assigns opaque IDs and a 30-minute expiry,
and persists an interaction block in the normal response snapshot. The source
run completes with `PENDING_INTERACTION`; it does not retain the active run
lock while the user decides. Pending refs are tied to a checkpoint, scope,
and conversation state version. Historical interactions cannot be replayed.

`POST /api/v3/conversations/{conversation_id}/interactions/{interaction_id}/events`
accepts `client_event_id`, `expected_version`, `revision`, `action` (submit,
cancel, revise), `selected`, `values`, and `clear_fields`. Option and field
IDs are from the backend snapshot. For example, after substituting the issued
IDs and current state version:

```json
{"client_event_id":"event-unique-id","expected_version":4,"revision":0,"action":"submit","selected":["issued-option-id"]}
```

The `collect` handler acknowledges nonfinancial input deterministically; the
`agent` handler admits a queued run with the original user goal and validated
input. Cancellation and draft revision are deterministic. The registered
handlers do not authorize financial operations. Text replies use normal agent
admission and supersede pending controls. Validation fails closed on unknown,
stale, expired, malformed or out-of-scope events. An identical accepted retry
returns the existing run; conflicting reuse of an event ID is rejected.

Draft form revision merges SET (provided values), KEEP (omitted values), and
CLEAR (explicit `clear_fields`); it issues a new interaction ID and revision,
keeps the original expiry, and invalidates the old checkpoint. Required fields
are enforced on final submit. A maximum of 24 draft revisions is supported.

## Storage and UI

Existing PostgreSQL tables, JSONB response snapshots, scoped events and state
versioning are reused. Acceptance, pending-ref consumption, run admission,
message/state changes and deterministic completion are in one transaction.
No migration, new dependency or environment variable is required. Scope is
restored from scoped SQL rows when validating durable M09 binding evidence;
trace observation payloads intentionally omit customer and conversation IDs.
The Playground renders native DOM inputs and controls, never model HTML. It
uses the issued IDs and current version, disables stale/expired controls, and
can restore historical snapshots and active form drafts. Private event keys and
draft values are excluded from trace/export projections where applicable.

## Activation and acceptance

Apply the complete incremental M10 patch to M09. Keep the M08 Hybrid settings
if already enabled (`NIUSHA_V3_CONTEXT_PROFILE=chronological_adaptive`,
`NIUSHA_V3_TOOL_CATALOG_MODE=hybrid`). Restart and hard-refresh the browser.
Health reports `milestone=M10` and `interaction_available=true`.

Executed in the development container on 2026-12-08:

- M09 baseline: 639 passed, 15 skipped.
- Final `python -m pytest -q tests/v3 -p no:cacheprovider -rs`:
  687 passed, 16 skipped (12.78s). All skips require
  `NIUSHA_V3_TEST_DATABASE_URL` and real PostgreSQL.
- Python compilation and `node --check` for Playground and execution graph passed.
- Chromium interaction rendering, draft handling and XSS tests passed as part
  of the suite. Mock-provider tests cover deterministic zero-inference paths,
  agent reentry, deduplication, scope, stale/forged events and typed values.

## Limits and next stage

M10 intentionally supports generic nonfinancial interactions before banking
reads. A proposal after banking evidence is rejected rather than weakening M09
binding. Mixed evidence-bound financial selection/confirmation and financial
execution are not implemented here. Optional interaction syntax may be omitted
under M08 context budget pressure; Hybrid mode is recommended. Real PostgreSQL
transactions/restart and actual Ollama behavior require acceptance in the target
environment; mock tests are not substitutes. The prior M04–M09 live-model
acceptance remains outstanding. M11 owns the financial workflow contracts and
independent authorization/confirmation/receipt controls.
