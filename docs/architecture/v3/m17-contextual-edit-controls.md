# M17-v6 follow-up — contextual workflow edit controls

## Scope
Editable transfer and installment payment drafts now expose a compact set of targeted change actions in every active question, recovery step and confirmation preview. This is a follow-up to M17-v6; the prompt and agent routing version stay unchanged. No new LLM tool, migration, dependency or model configuration is required. V2 is unchanged.

## Contract and lifecycle
- The scoped financial operation detail/event response projects `edit_controls` from the saved plan and current mock banking directory. List responses and terminal, wrong-generation or active-run operations do not include these controls. Controls are not stored in historical response snapshots or added to model context.
- Transfer actions cover selected source/destination account or card, amount, unit and transfer method. Amount edits use a full numeric value in the already selected unit and clear scale so the old multiplier is not applied twice. Unit changes preserve the numeric amount; the user sees the new rial value before confirmation. Card edits update the linked account together; account edits clear the old card and allow normal card resolution. Internal transfer selection clears card slots.
- Installment actions cover selected loan, installment and source account. Selecting a different loan clears the old installment but keeps the explicitly selected payer; the new installment and payer are checked by the usual quote workflow. Paid installments are not offered. Insufficient source balances disable that alternative where the amount is known. An explicit choice can still lead to an ordinary recovery question if eligibility changes or another required slot is missing.
- Opening/closing an edit menu is local DOM state, with no POST and no inference. Selecting an option submits the existing sparse `revise` event with the operation ID, expected conversation version, revision and new client event ID. The ordinary scope, generation, state/version, validation, quote, OTP reset and independent authorization checks remain authoritative. There is no automatic debit on edit, and sequence tails/previous successful receipts are not modified.
- The current prompt/preview is replaced while a picker is open, avoiding a simultaneously visible confirm button. Back returns to the unchanged draft without writing. After selecting, the server determines the next step or issues a new preview; confirmation and OTP are still required. Historical completed transactions remain read-only. Pending drafts can still be opened via the previous resume controls.
- This release does not add suggested next-query actions to arbitrary informational or social messages, nor a generic batch-item editor. Registration/batch retain their existing form behavior.

## Verification
`python -m pytest tests/v3 -q --disable-warnings`: 907 passed, 21 skipped, 0 failed (25.83 s). Five new tests cover preserving transfer parameters, card-linked account updates and new quote bindings, changing loan and paying the new installment in the mock domain, lifecycle exposure, and a Chromium UI test verifying local menu navigation and a version-bound sparse revision. PostgreSQL integration and real Ollama are not verified here. One previous test fixture now includes the bank snapshot required for the new projection. `node --check static/v3/playground.js` passes.

## Installation
Apply the cumulative overlay relative to M15 or over installed M17-v6; restart backend and hard refresh the browser. Existing migration 6 and environment settings stay unchanged. Expected workflow prompt version remains `m17-v6-compact-routing`. No files are removed.

Suggested commit: `feat(v3): add contextual parameter editing to financial workflows`
