# M17-v12 — Generalized Workflows & Agent Recovery

## Scope and evidence

Incremental patch on M17-v11 plus the previously installed vLLM provider, v9 account scope, and v10 synthetic seed/directory patches. No V1/V2, database schema, seed, provider, financial execution, or browser change. The latest failing GLM trace showed a `CALL_ENVELOPE` rejection followed by four successful intermediate reads, then a second envelope rejection. The captured rejected calls did not retain their arguments, so their exact malformed shape cannot be reconstructed. In the actual agent, a terminal workflow mixed with siblings produces that class of rejection; the regression constructs this plausible envelope failure and confirms recovery. The successful intermediate sum was scoped to all overdue installments rather than the requested loan. Increasing output tokens from 2048 to 4096 did not prevent that later failure.

## Generalized read-only installment affordability

The existing `installment_affordability` capability now accepts:

| Argument | Contract |
|---|---|
| `loan_alias` | Owned loan label; absent permits all loans for a group selector, unless a known explicit loan label is present in the current request. First/date selection with more than one possible loan requires clarification. |
| `account_alias` | Owned account label; absent compares active accounts individually, unless an explicit known account label is present. |
| `selector` | `FIRST_UNPAID` (legacy default), `OVERDUE`, `UNPAID` (includes overdue), `EXACT_DUE_DATE` |
| `evaluation` | `COLLECTIVE` (legacy default) or `INDIVIDUAL` |
| `due_date` | Exact ISO Gregorian date only with `EXACT_DUE_DATE`; the renderer uses Jalali. |

The native model schema asks for the selector and evaluation; the runtime retains legacy defaults for existing calls. Exact named aliases in the current user request are validated/grounded against the owner-scoped directory after the model selects the workflow. Omitted explicit known names are recovered; conflicts or multiple explicit names require clarification, not a guessed substitute. A loan/bank label prefix variant is supported. This is not a natural-language intent classifier or a general semantic verification of arbitrary queries.

The handler reads a single authorized snapshot, excludes paid installments, sorts by due date, and validates individual and collective capacity using the existing read-only quote policy, account availability and cumulative loan-debt bounds. It renders all selected installments, their total in canonical IRR, account availability, shortfall and eligibility, and hypothetical remaining balance when appropriate. For `INDIVIDUAL`, each row reports eligible accounts independently; those rows never imply that the account can fund them all. `COLLECTIVE` tests one account funding the whole selected set, not pooling several accounts. The quote path is read-only and no `apply`, payment draft, OTP, confirmation or bank mutation is invoked. The output is informational; any actual payment remains subject to trusted financial preparation and confirmation, with a fresh eligibility check.

Example (model proposal, not a payment):

```json
{"name":"installment_affordability","arguments":{"loan_alias":"وام مسکن","account_alias":"حساب پس انداز","selector":"OVERDUE","evaluation":"COLLECTIVE"}}
```

On v10's seed 4 the expected amount is IRR 15,000,000, savings IRR 800,000,000, hypothetical remaining IRR 785,000,000. Values are read afresh, not constants in the workflow. A controlled provider chooses this route with one inference.

## Tool recovery

- Retain whole-batch prevalidation: terminal workflows, read plans and financial proposals must remain sole calls. Never dispatch siblings of a rejected batch.
- Emit fixed, value-free `CALL_ENVELOPE` reasons such as `TERMINAL_REQUIRES_SOLE_CALL`, `STAGED_MEMORY_PROPOSAL`, `MEMORY_PROPOSAL_CONFLICT`, `MALFORMED_FUNCTION`, and `UNAVAILABLE_CAPABILITY` instead of empty diagnostics for these cases.
- Workflow-first runs get at most two Tool Call Repairs in total, one per stage. A second stage becomes eligible only after a new successful banking observation (not reused evidence, not discovery alone). Existing iteration, tool proposal and runtime budgets still apply. Legacy agent recovery remains capped at one repair.
- Preserve accepted assistant/tool groups and scoped observations across a later rejected batch. Repair can replan with the original exposed schemas; structural batch repair may also choose an already exposed read plan or explicit authorized discovery. It does not silently expose/execute hidden tools or repair unauthorized references.
- Schema and argument repair feedback emphasizes sole-call restrictions and exact filters; invalid argument values are not copied to the inspector. No unbounded retry or financial replay.

## Generic read plan

The existing `execute_read_plan` now supports `account_overview` in addition to query/aggregate/arithmetic steps. It remains a read-only approved composition of one to five steps with earlier `step_ref`/`path` dependencies; arbitrary code, direct foreign observation IDs, forward/cyclic dependencies, payment tools and model-selected identities are rejected. Validate all step shapes before dispatch; validate resolved arguments again before each ready layer. Independent ready steps use the bounded parallel executor. Dependent layers wait for their referenced validated observations. Identical fingerprints in one ready layer fail closed. Output order is the explicit `outputs` order, and the same response binder validates all displayed refs. Multi-step generic reads are separate authorized snapshots, not a transactionally consistent cross-step snapshot; use a specialized single-snapshot workflow when that guarantee matters. The existing derived-computation presentation/unit behavior is unchanged.

For configured `num_ctx >= 32768`, the compact read-plan schema is offered initially, so a valid complete plan can finish with one inference. Smaller contexts retain explicit discovery. No new tool-catalog keyword routing or extra planner model.

## Installation and verification

Replace only the files in the patch at project root, restart the backend, retain current configuration and data. No migration, seed reset or dependencies. The existing 32768 context and 4096 output-token settings are recommended; this patch does not change `.env`. Inspector prompt version: `m17-v12-generalized-recovery`.

Tests: `python -m pytest -q tests/v3 --disable-warnings` and the new `tests/v3/test_m17_v12_generalized_recovery.py`. They cover the exact scope and numbers from seed 4, missing/contradictory aliases, individual vs collective capacity, selected/paid/no-match dates, owner permission, read-only snapshot preservation, two-stage repair with four prior valid observations, no retry loop, alternative-plan discovery/selection, parallel ready-layer reads with typed dependencies, and invalid plan rejection before dispatch. Real company GLM/vLLM, PostgreSQL, and manual browser acceptance are not executed in this environment. No claim is made that the real model always chooses the correct route or that arbitrary model-selected generic queries are semantically correct. No new group payment action or automated tool authoring is included.

Files changed:

- `app/v3/agent/loop.py`
- `app/v3/agent/tool_validation.py`
- `app/v3/workflows/analytical.py`
- `app/v3/workflows/informational.py`
- `app/v3/workflows/read_plan.py`

Files added:

- `tests/v3/test_m17_v12_generalized_recovery.py`
- `docs/architecture/v3/m17-v12-generalized-recovery.md`

No deletions. Suggested commit: `feat(v3): generalize installment affordability and bounded agent recovery`.
