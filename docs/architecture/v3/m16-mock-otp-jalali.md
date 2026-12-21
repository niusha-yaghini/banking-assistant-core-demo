# M16 follow-up — MOCK execution, demo OTP, Persian calendar

Baseline: M16 workflow-expansion-fix, applied after M16 routing cumulative fix. V2 unchanged. No real bank or SMS gateway is connected. Keep financial execution disabled outside the explicitly synthetic playground.

## Setup

1. Stop V3, back up the development PostgreSQL database and overlay this patch at the repository root.
2. Apply `python -m app.v3.storage.migrate`. Migration 0005 adds the OTP verifier, expiry and attempt count to `financial_operations`; it does not delete prior records. Health accepts older migrations for read-only mode, but financial mode requires all five migrations.
3. Set `NIUSHA_V3_FINANCIAL_WORKFLOWS_ENABLED=true` explicitly in the existing `.env`; keep banking and Workflow-First enabled. `scripts.run_v3 --check-config` now reports the effective financial flag. Environment variables take precedence over `.env`.
4. Start V3 and hard refresh the playground. Check `/api/v3/health`: `financial_workflows_available`, `workflow_first_available`, `banking_available`, `agent_available` should be true.

## Lifecycle

The existing M11/M12 workflow ledger remains the owner of the mutation. A simple unconditional transfer can be proposed in a single model response (`financial_transfer_request`); backend resolves only unique aliases within the locked authorized snapshot, constructs the typed Plan and produces the existing preview. Missing/ambiguous labels remain unset for manual selection. Complex/batch and installment workflows continue to use their existing proposal paths. No model capability can issue an OTP, confirm or execute a financial operation. Users can also prepare directly from the financial panel without a model.

- Open the operation, review the exact preview, choose the explicit preview-confirmation / demo code button.
- `POST .../financial-operations/{operation_id}/issue-otp` accepts the expected state version, revision, digest and challenge. It requires the existing confirmation permission, same-origin policy and scoped current preview. One issuance per preview; code is randomly generated, returned only in this response to the synthetic inbox, and is not an actual SMS or bank OTP.
- The verifier is bound to the preview challenge, stored with a maximum two-minute lifetime (never beyond preview expiry), and permits at most five invalid attempts. Incorrect codes do not mutate balances. Lost, locked or expired code requires an explicit new preview via revision. No automatic resend/execute. Revision, cancellation, execution, reset and deletion clear OTP fields.
- `POST .../confirm` now requires six ASCII digits in `otp`. Playground accepts Persian digits and converts them before sending the structured event, not to the LLM. The existing operation/digest/state/bank-revision/owner checks and idempotent terminal reconciliation remain mandatory.
- Execution and receipt remain one PostgreSQL transaction, with source debit and internal target credit both recorded in the existing synthetic transaction snapshot. New records of the same business day appear before older records when date-led sorting is used. Raw snapshot is bounded to 100 records as before; semantic query is a limited three-month synthetic sample, not a complete statement. Ledger receipts are independent and durable. No new transaction event is appended on a failed or repeated confirmation.
- Do not use real account, card, PIN or OTP data. The demo code is not an independent production authentication channel; this is a simulation only. No raw code is stored in history or traces; redaction includes the new fields.

## Calendar

Gregorian ISO UTC dates remain authoritative in database, API, cursor/fingerprint, query filters, raw exports, and technical trace. No destructive data migration. Backend response cells, scalar dates, charts, coverage notices, receipts, chat UI, financial panel and human-readable mock data render Persian dates. Browser date fields accept Jalali date text (YYYY/MM/DD) and convert to validated Gregorian ISO before the existing event contract is called. Existing historical response rendering also converts legacy ISO display strings without changing stored snapshots. Calendar conversion was cross-checked against Intl Persian calendar for every day 1900–2100. Natural-language date interpretation is still model-dependent; no new model calendar parser was introduced.

## Verification

Run `python -m pytest -q tests/v3 -p no:cacheprovider -rs`. New tests cover calendar boundaries, exact OTP contracts, expiry/lock, alias resolution, one-inference financial preparation with a scripted provider, transfer debit/credit and same-day history query, and schema readiness. Existing financial PostgreSQL tests now explicitly issue a code and test rejected confirmation before successful execution, repeated confirmation and rollback. Browser component tests exercise the two-step confirmation and Jalali form input. Real PostgreSQL and the company Ollama model are not available in this environment; their acceptance remains pending.
