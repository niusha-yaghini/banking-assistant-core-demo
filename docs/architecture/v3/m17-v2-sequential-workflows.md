# M17-v2 — Ordered financial workflows and numbered response references

Base: M17 cumulative. The archive contains the full cumulative M16/M17 patch against M15, not a full repository. V2 is unchanged. Migration 6 is required when financial workflows are enabled; existing operations receive an empty sequence tail.

## Ordered workflow contract

`prepare_sequence` is an eager, native financial preparation capability for 2–5 unconditional transfer/full-installment-payment steps. It is selected by the model, not a keyword router. Unspecified parameters remain unset; an unknown unit is not inferred. Conditional plans and delegated multi-source funding remain on the existing `prepare_batch` path. The model has no confirmation/execution capability.

The first operation is persisted under the existing scoped financial ledger lock. Remaining validated draft plans are stored in `sequence_tail` (not quotes or grants). Each successful, explicitly confirmed operation can create exactly one next draft using the newly committed projected bank state, and links it through `next_operation_id`. A receipt and the next draft pointer are persisted in the same backend-owned response. The bank update, event, receipt and successor creation are one local PostgreSQL transaction. Each successor has a separate preview, revision, challenge and OTP check. Cancel, expire, or failure does not start the next member; already successful previous members are not undone. No automatic retry of a financial POST. Existing event IDs reconcile a repeated confirmation against the same ledger row. A sequence of transfers/payments is distinct from a fully approved batch.

Structured slot options send sparse trusted revisions to the existing operation endpoint, without inference. The stateful handler asks for unit before account/destination for an otherwise specified transfer, and for the intended installment before its debit source for a payment. Loan identity is retained while the installment is unknown. Account options show verified balances and disable insufficient accounts. An unambiguous current installment draft may be continued through `continue_installment_payment` for typed text, just as a transfer uses `continue_transfer`; server injects scope and revision. Multiple live drafts require an explicit choice. The demo-only fixed OTP remains 1234; never use this implementation against real rails.

## Numbered display and reference resolution

Every table/list in the chat is numbered in its displayed order. The model sees a compact hint when the most recent saved collection is an installment list. `prepare_installment_payment(row_number=N)` resolves the Nth persisted presentation row's entity ID, scoped to the conversation and customer, then re-reads the current bank data. Ambiguous, missing or out-of-range references are left unselected, never guessed from a raw query order. No previously displayed amount is trusted to approve a payment. The selected installment's current loan/date/amount are shown when choosing a debit account. An installment exceeding all account balances yields disabled choices, not a false success.

The chat renders money as IRR. Exact decimal conversion is used for verified typed display strings (also historical responses); duplicate rial/toman projection columns are suppressed for collections without changing row order or identity. Explicit amount-input unit choices retain TOMAN/IRR. Raw API data, evidence, old snapshot values and model-authored unbound prose are not rewritten: the model is instructed to present IRR. Markdown bold delimiters are removed from rendered prose with textContent; no HTML interpretation is introduced.

## Configuration and acceptance

- Stop backend; extract the cumulative archive over M15 or later M16/M17. Back up the synthetic DB and run `python -m app.v3.storage.migrate` (expected version 6). No new dependency. Preserve previous financial/workflow-first and hybrid settings; restart and refresh assets.
- Health milestone stays M17. Inspect `prompt_version=m17-v2-sequential-workflows`.
- The compact initial routing schema and instructions are tested at the existing 14336-byte proxy budget; no increase to the budget. Backend routing contracts still rely on actual model selecting the right capability. Tests use controlled provider replies, not a live model benchmark.
- New tests exercise one-inference sequence proposal, unit/loan/source slot ordering, exact ordinal resolution, sparse text continuation and browser row numbering/rial rendering. The opt-in real PostgreSQL test covers sequence ledger, independent OTP and replay but requires an actual database. No live model/server acceptance was performed.
