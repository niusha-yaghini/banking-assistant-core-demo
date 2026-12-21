# M16-v5 — Financial workflow routing

Baseline: M15 + cumulative M16-v4 (`niusha-v3-M16-v4-cumulative-installments-context.zip`).

## Problem reproduced from actual trace

The failing transfer run used `m16-v3-workflow-expansion`, `workflow_first=true`,
`financial_preparation=true`. It called `query_and_present` with `completion=continue`,
then the continuation prompt introduced `Read-only MOCK` and omitted the financial
proposal guide. The read-only response repair generated an unrelated account table.
No financial preparation or debit had occurred.

## Design

- When the runtime, settings, MOCK banking and scoped preparation permission allow,
  register native pure proposal capabilities `prepare_transfer` and
  `prepare_installment_payment` in the initial hybrid workflow catalog. The
  `prepare_batch` capability is discovered on demand to avoid a large initial schema.
  They validate arguments and emit a small `financial-preparation-v1` marker, not a
  quote or execution claim. Each is terminal and must be the sole call in its batch.
- The existing runtime persists the validated proposal via the existing financial
  transition. `prepare_for_run` acquires the authoritative bank lock, resolves exact
  normalized names, quotes and creates the operation in the same terminal transaction.
  No separate ledger, new data store, or execution path is introduced. Incomplete,
  ambiguous or unmatched names leave required fields unset, not guessed. The installment
  selector supports first unpaid (including overdue), exact Gregorian ISO due date,
  or a single unambiguous unpaid installment. Paid exact matches are rejected by the
  existing quote policy. No partial payments. Model-selected semantics must be checked
  by the user against the resulting preview.
- Financial permission comes from backend configuration/runtime and scoped permissions,
  independent of prompt text and budget trimming. Keep a compact essential financial
  policy in selection and continuation; optional legacy details may be removed.
  Continuation no longer describes the whole assistant as read-only when preparation is
  enabled. Legacy JSON proposals/revisions and existing nonfinancial paths remain.
- If a workflow continuation produces an invalid informational response eligible for
  repair while financial preparation is enabled, allow one bounded tool-enabled
  recovery instead of immediately restricting the model to read-only response binding.
  This is not a keyword/intent classifier, automatic financial preparation, or a
  guarantee that a model-chosen workflow fully represents the original semantic goal.
- Proposal tools have no confirm, OTP, reset or execute method. They require the same
  preparation permissions as the ledger, and the runtime strips confirmation/reset
  permission from the agent. Native preparation tool arguments are not retained in
  LLM output captures; marker observations do not expose financial credentials or IDs.
  Existing trusted confirmation, version/digest checks, OTP and atomic mock execution
  remain unchanged. Financial previews and receipts use the existing UI and Jalali display.
- Trace identifies `m16-v5-financial-routing` and `financial_preparation=true/false`;
  successful proposal routing emits `FINANCIAL_PREPARATION`, `WAITING_USER` and the
  selected `workflow_name`. The durable run is complete once preparation is committed,
  not once money has moved. The financial operation's status distinguishes input,
  confirmation and execution. Inspect the operation panel for the authoritative state.

## Validation

`python -m pytest -q tests/v3 -p no:cacheprovider` -> **840 passed, 20 skipped in 17.29s**.
The 16 added passing tests cover native transfer, native installment, ambiguous input,
permission gates, extra/invalid arguments, mixed-batch rejection, conditional batch
routing, continuation under the 14,336-byte proxy limit, read workflow regression,
and a bounded response-recovery regression. The controlled one-call transfer uses
13,832 context bytes with the same 16,384 context / 2,048 output settings as the user
trace. Controlled domain tests verify a 5,000,000 toman transfer yields 75,000,000 and
30,000,000 toman balances plus debit and credit records. No mutation during preview.
A new opt-in real PostgreSQL integration test covers runtime-to-preview, OTP,
confirmation, transaction history and repeated confirmation; it is skipped because
no dedicated test database is configured here. Real Ollama model routing/latency and
live browser-to-PostgreSQL acceptance remain unverified. No promise of one call for
ambiguous/invalid or complex requests; batch discovery and fresh ID lookup can add
inferences. A model can still misinterpret intent; structural validation does not
establish full semantic equivalence. All operations remain synthetic.

## Deployment

Apply the cumulative M16-v5 ZIP to an M15-or-later repository root. Contains all prior
M16-v4 files plus this patch. No deletions, no V2 changes, no new dependencies or
migration beyond existing schema version 5. Ensure migration 5 is installed before
financial features are enabled. Keep `NIUSHA_V3_FINANCIAL_WORKFLOWS_ENABLED=true`,
`NIUSHA_V3_WORKFLOW_FIRST_ENABLED=true`, `NIUSHA_V3_TOOL_CATALOG_MODE=hybrid`,
`NIUSHA_V3_CONTEXT_PROFILE=chronological_adaptive` in effective settings. Restart
backend and refresh browser. Confirm Health `financial_workflows_available=true` and
`workflow_first_available=true`; use a new conversation and inspect the v5 prompt
marker and initial native tool names. Test one named transfer, reject an incorrect
OTP, enter a valid demo OTP via UI, then inspect balance and transaction list.

Suggested commit: `fix(v3): route financial preparation through terminal workflows`
