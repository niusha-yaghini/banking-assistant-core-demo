# M11 — Financial Workflows (synthetic MOCK only)

## Delivery and boundary

Baseline: M10 plus the previously delivered M08/M09 patches. This is an incremental implementation, not acceptance or release authorization. No V2 changes. The flag `NIUSHA_V3_FINANCIAL_WORKFLOWS_ENABLED` defaults to false. Enable only in an isolated synthetic development database after applying V3 migration 0003. The demo cookie and explicit trusted mock button are a PoC confirmation boundary, not real bank authentication or real OTP. There are no external payment rails, real cards, credentials or real financial effects. Conditional and batch execution are deferred to M12.

## Operation contract

- TRANSFER: scoped source and exactly one owned account or registered synthetic destination; exact integer amount and IRR/TOMAN. Existing whole-toman fixture contract requires amounts in whole toman (IRR divisible by 10); zero fee is an explicit MOCK policy. Internal transfers credit the destination; synthetic external destinations only debit the source. No real settlement.
- PAY_INSTALLMENT: scoped source and installment, full unpaid installment amount derived by backend; debit and update installment and outstanding loan debt together.
- REGISTER_DESTINATION: sanitized synthetic alias and synthetic account/card kind only; backend generates opaque ID. No real account/card details.
- Missing information produces WAITING_INPUT. Rejected business quotes are non-confirmable; revise explicitly. Sparse changes preserve omitted fields and clear null fields. Exact preview, revision, scope, dataset generation, bank revision, state version, expiry and policy bound to confirmation digest. Confirmation expires in ten minutes. No silent substitution or requote.
- Agent final `financial_proposal` or `financial_revision` proposes only; revisions require fresh same-run `list_financial_drafts` evidence. Backend creates the operation with a historical response at successful terminal commit. Agent has no confirm/reset permission or execute tool. Text confirmation is never authority.

## Durable execution and recovery

PostgreSQL migration 0003 extends the existing synthetic snapshot with generation, bank revision and workflow metadata. `financial_operations` holds scoped current state, exact quote, challenge and receipt. `financial_events` is append-only per client event and contains request digest and outcome snapshot, excluding the raw challenge. Conversation then customer bank row locked consistently. Mutations, ledger/event, receipt, state, terminal history and execution graph are one transaction. Duplicate request IDs with different payload/action are rejected; identical retries cannot apply another effect. A GET on the scoped operation reconciles the persisted outcome, not a replay. Pending stale operations require explicit revision, and terminal history is non-actionable. The trusted internal reset invalidates pending operations across the owner generation and preserves receipts; reset UI/API is not exposed in M11. An expired confirmation cannot execute. The demo environment uses no real credentials. No automatic confirmation or retry on transport loss.

## API and UI

`/api/v3/conversations/{conversation_id}/financial-operations`: GET list, POST prepare; GET `/options`; GET `/{operation_id}` reconcile; POST `/{operation_id}/revise`, `/confirm`, `/cancel`. Strict JSON contracts, bounded input, same-origin mutation requests, scoped demo principal and explicit independent permission. Only confirm-authorized live single-operation responses contain confirmation challenge. No challenge in response snapshots or audit payloads. The Playground financial panel creates and revises drafts, reviews exact quote, cancels, confirms and retrieves outcomes. Confirm/cancel/prepare via the panel do not invoke the model. Historical operation summaries and receipts link back to live scoped status, never directly authorize execution. Amount labels are explicit rial. Financial status/errors are sanitized, and UI uses text nodes instead of executable markup.

## Setup and checks

1. Stop backend; back up the isolated synthetic V3 database and apply incremental patch in project root. Do not change V2 or credentials.
2. Preserve V3 storage, agent, MOCK banking, Hybrid settings and set `NIUSHA_V3_FINANCIAL_WORKFLOWS_ENABLED=true` in local `.env` only. Use existing requirements-v3 dependencies.
3. Run `.\.venv\Scripts\python.exe -m app.v3.storage.migrate` (expected schema version 3) before restarting. No destructive migration; no deletion instructions. Do not enable if migration fails. Restart and reload browser; `/api/v3/health` should report M11 and `financial_workflows_available=true` when ready.
4. Run `.\.venv\Scripts\python.exe -m pytest -q tests/v3 -p no:cacheprovider -rs`. Actual delivery run: 730 passed, 18 skipped, 0 failed, 12.14s. 43 additional passed tests and two new opt-in real PostgreSQL tests relative to M10. Chromium financial summary/confirmation and XSS control exercised. The 18 skipped cases require a dedicated real PostgreSQL test DSN (`NIUSHA_V3_TEST_DATABASE_URL`). Real migration, SQL concurrency, transaction rollback, persistence and recovery integration remain unverified in the delivery environment; the PostgreSQL client/server were unavailable. Do not treat unit/browser tests as equivalent. Real Ollama acceptance is deferred by user to final milestone testing. Do not enable any real financial execution.
5. Later manual/real integration acceptance: internal transfer and synthetic external transfer, insufficient funds, revision before confirmation, stale quote rejection after another conversation updates balance, full installment payment, destination registration, expiry/cancel, repeated confirmation, lost response/read-only recovery, reset generation and historical receipt. Verify updated semantic query and deterministic computations against actual synthetic storage. Run real PostgreSQL integration on a dedicated test DB, never production.

Suggested commit: `feat(v3): implement secure financial workflows and authorized execution`.
