# M17-v5 — Deterministic workflow recovery

## Scope

Fix the blocked `WAITING_INPUT` installment flow where every account option was disabled. The prior successful transfer and its receipt remain immutable. The recovery is computed against current scoped mock bank data, not a model suggestion.

- Before asking for a payer, check active accounts with the same quote rules used by financial preparation. If no account can pay, return an installment-selection question with other payable unpaid/overdue installments of the selected loan.
- If that loan has no payable alternative, offer explicitly opening all loans only when another loan has a payable installment. Otherwise provide a plain conversational stop option. No substitute installment, different loan, or account is chosen automatically.
- Already-paid or currently ineligible installments use the same recovery path. An alternative selected by a click clears the payer so that the next step presents fresh account options.
- Insufficient-funds transfers with no suitable account offer a return to the amount step (preserving the endpoints and currency), or stop. Invalid transfer amounts can also return to amount input. This is not a universal recovery engine for every tool failure.
- `next_step.recovery` and `next_step.can_stop` are additive, server-generated presentation flags. The UI sends only the existing trusted revision/cancel events, with operation ID and revision/state version. There is no new LLM call or execution permission. No generic edit/cancel buttons are shown on ordinary slot questions.
- Existing confirmation digest, OTP, revision, generation and bank revision checks still apply; a changed installment requires its own new preview and confirmation. No automatic multi-account funding or rollback of earlier committed operations.
- No migration, dependency or environment change. Existing M17-v4 drafts can get the new recovery options on a fresh GET if they remain valid and pending. The prompt itself is unchanged, so the existing prompt version remains correct; the playground asset cache key is `m17-recovery5`.

## Verification

New tests cover same-loan recovery, the real revision method and subsequent domain application, immutable earlier receipt, already-paid installments, exhausted alternatives, transfer amount recovery and Chromium dispatch of revision/stop. The existing opt-in PostgreSQL sequence test now selects the unaffordable installment first and exercises recovery before confirming the affordable alternative. The PostgreSQL test is not verified without the configured real test database. Real Qwen text continuation has not been evaluated. The deterministic click path does not require the model.
