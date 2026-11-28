# Intent taxonomy and source mapping

- Version: 0.1.3
- Status: Draft
- Scope: Task 05, Subtask 01

## Initial MVP capability contract

The initial MVP has exactly five ordered neural capability outputs:

| Output | Boundary | Traceability |
|---|---|---|
| BALANCE_INQUIRY | Retrieve the authoritative balance of an owned eligible account or card. | FR-015, UC-001 |
| CARD_TO_CARD_TRANSFER | Prepare a mock transfer using card references. | FR-016, UC-002.1 |
| ACCOUNT_TO_ACCOUNT_TRANSFER | Prepare a mock transfer using account references. | FR-016, UC-002.2 |
| BANKING_QUESTION | Answer from verified approved information, or return a safe unavailable response. | FR-017, UC-003 |
| ACCOUNT_CARD_INQUIRY | List or identify owned accounts/cards, present permitted details, and retrieve authorized recent transaction records, amounts and statuses. Balance is a separate task. | FR-012, FR-019, FR-021 |

Use multi-label BCE supervision for the five outputs and BIO token cross entropy for the second head. Unspecified or conflicting transfer rails require clarification. Both rails map to the existing unified transfer task and MCP capability with a typed method. Dialogue controls, task candidates, routing outcomes and authoritative banking outcomes remain separate. Retain AFFIRM, DENY, PROVIDE_INFORMATION, CORRECT_INFORMATION, CANCEL_TASK, RESUME_TASK, GREETING and unsupported handling in context-aware deterministic dialogue/routing. These annotations cannot grant authorization. Standalone owned operation-status recovery is part of transfer lifecycle, with no additional neural output.

Cash deposits, withdrawals, bill payments, loan applications, card blocking, delivery tracking, additional payment rails and other unapproved operations are deferred. Account/card listing is read-only through the existing list tools. Authentication and ownership remain independent. Transfers retain the per-task FSM, explicit confirmation, bound mock OTP, independent authorization, idempotency, reconciliation and FR-024.

## Historical pilot taxonomy

The 11-label definitions and external mapping table below describe the preserved pilot. They remain traceability evidence for migrating pilot rows. The active MVP learner uses the ordered five-output contract above. Capabilities unknown at a turn are masked. Clear dialogue-only, unsupported and OOD turns can supervise absence of a new supported capability, with their control or routing label stored separately.

## Historical pilot label order and coverage

Use the eleven labels from the [NLU contract](../architecture/nlu_engine_design.md). Transfer method is slot evidence under MONEY_TRANSFER. A compound with two transfers still has one MONEY_TRANSFER bit and two deterministic task candidates.

| Label | Custom coverage |
|---|---|
| BALANCE_INQUIRY | Eligible account balance with explicit or carried account/card evidence. |
| MONEY_TRANSFER | Card-to-card and account-to-account initiation, missing method, recipients, validation and compounds. |
| BANKING_QUESTION | Static supported questions with approved content. |
| PROVIDE_INFORMATION | Supply missing slots, a scoped account/card selection, recipient disambiguation or contextual reference. |
| AFFIRM | Affirmation and continuation in scope. Server-side confirmation rules govern mutations. |
| DENY | Negative reply to a current scoped prompt. |
| CORRECT_INFORMATION | Correct amount, recipient, method or other slot with expected gate invalidation when applicable. |
| CANCEL_TASK | Cancel current work, with authoritative cancellation or reconciliation when required. |
| RESUME_TASK | Resume suspended work. Label the incoming supported intent when it interrupts, and annotate the expected suspension separately. |
| GREETING | Standalone and task-prefacing greetings. |
| UNSUPPORTED | Unsupported banking operations or rails. Annotate OOD separately and mask the intent head when no canonical class applies. |

Clarification, recipient resolution and interruption are contextual behavior. Include authorized operation-status lookup in scoped dialogue evaluation using the safe operation reference. Its neural representation remains an open annotation decision. When this pilot was annotated, account/card coverage was limited to balance and eligible resource selection. The active MVP contract above now includes authorized recent transaction history. Generic account/card administration and IBAN transfers remain outside scope.

## Annotator decision guide

Required evidence means the task needs it to proceed. Label clear intent even when slots are missing. Structured UI actions and mock OTP bypass intent classification. [Requirements](../requirements/requirements.md) · [Use cases](../requirements/use_cases.md) · [Scenarios](../requirements/conversation_scenarios.md)

| ID / Persian name | Include and exclude | Required / optional evidence | Positive / negative example and related labels | Traceability |
|---|---|---|---|---|
| BALANCE_INQUIRY / استعلام موجودی | Ask for an eligible current balance. Exclude disputes and statements. | Eligible resource before lookup / account, card, ordinal or context reference. | «موجودی حساب الف چقدره؟» / «چرا واریزم نیومده؟» / PROVIDE_INFORMATION | FR-005, FR-015 · UC-001, UC-008 · SC-001–005, SC-034 |
| MONEY_TRANSFER / انتقال وجه | Initiate a supported transfer, including missing method. Exclude how-to questions and unsupported rails. | Method, source, destination and exact amount/unit before execution / alias, order or context. | «از حساب الف به حساب ب پول بفرست» / «چطور کارت‌به‌کارت کنم؟» / BANKING_QUESTION, CORRECT_INFORMATION | FR-008–011, FR-016, FR-024 · UC-002.1, UC-002.2, UC-010–011 · SC-006–025, SC-027–028, SC-036–038, SC-065–066 |
| BANKING_QUESTION / پرسش اطلاعات بانکی | Ask for static guidance on approved topics. Exclude live personal data and actionable transfer requests. | Identifiable topic / method mention. | «کارت‌به‌کارت چطور انجام میشه؟» / «موجودیم چقدره؟» / BALANCE_INQUIRY, MONEY_TRANSFER | FR-017–018 · UC-003, UC-012 · SC-058–060 |
| PROVIDE_INFORMATION / تکمیل اطلاعات | Answer a scoped slot prompt. Exclude deliberate replacement of a prior value. | Scoped prompt and slot evidence / amount, method, alias, ordinal or reference. | «دومی» after a recipient prompt / «گیرنده قبلی رو عوض کن» / CORRECT_INFORMATION, AFFIRM | FR-005–006, FR-008–011 · UC-004–005, UC-008, UC-011 · SC-007–010, SC-014, SC-061–062 |
| AFFIRM / پاسخ مثبت | Agree with a current prompt. Exclude structured approval events, OTP and new requests. | Current applicable prompt / task reference. | «بله، ادامه بده» to a continuation prompt / «از حساب ب بفرست» / DENY, RESUME_TASK | FR-004, FR-006, FR-013, FR-024 · UC-010, UC-014 · SC-039, SC-043, SC-047 (guard coverage) |
| DENY / پاسخ منفی | Decline a prompt in scope. Exclude explicit task cancellation. | Current applicable prompt / task reference. | «نه» to a current choice / «کل انتقال رو لغو کن» / AFFIRM, CANCEL_TASK | FR-004, FR-006, FR-013, FR-024 · UC-007, UC-010, UC-014 · SC-033, SC-039, SC-043 (adjacent cases) |
| CORRECT_INFORMATION / اصلاح اطلاعات | Replace previously supplied information. Exclude initial slot completion. | Scoped task and affected slot / replacement value or method. | «مبلغش رو ۲۰۰ تومان کن» / «۲۰۰ تومان» when initially asked / PROVIDE_INFORMATION | FR-005, FR-010, FR-013–014 · UC-006, UC-014 · SC-030–032, SC-047, SC-063 |
| CANCEL_TASK / لغو کار | Stop eligible pending work. Exclude completed transfer reversals. | Scoped task / task reference. | «انتقال قبلی رو لغو کن» with pending work / «پول انتقال انجام‌شده رو برگردون» / DENY, UNSUPPORTED | FR-010, FR-020, FR-024 · UC-007, UC-010, UC-015 · SC-033, SC-039, SC-054 |
| RESUME_TASK / ادامه کار متوقف‌شده | Return to suspended work. Exclude new tasks and affirmation of a current prompt. | Eligible suspended task / task reference or ordinal. | «برگردیم به انتقال قبلی» / «یه انتقال جدید انجام بده» / AFFIRM, MONEY_TRANSFER | FR-005, FR-023 · UC-008–009 · SC-035, SC-064 |
| GREETING / احوال‌پرسی | Recognize a greeting alone or with a task. Exclude OOD questions. | None / none. | «سلام، وقت بخیر» / «هوا چطوره؟» / BALANCE_INQUIRY if co-occurring | FR-001–002 · No dedicated UC or SC. Cover a greeting plus UC-001 with SC-004-style formal phrasing. |
| UNSUPPORTED / درخواست بانکی پشتیبانی‌نشده | Recognize a clearly unapproved banking action or rail. Keep ambiguous banking and OOD separate. | None / method or identifier evidence. | «با آیبان پول بفرست» / «از حساب الف به حساب ب پول بفرست» / MONEY_TRANSFER, BANKING_QUESTION | FR-009, FR-018 · UC-005, UC-012 · SC-026, SC-029, SC-040 |

## Multi-label conversion

Preserve original publisher split, ID, label and text. Store any canonical label, mapping version and reviewer disposition separately. For a verified BANKING_QUESTION mapping, the 11-position target and supervision mask both equal `[0,0,1,0,0,0,0,0,0,0,0]` in the order above. The other positions carry masked placeholders. Enable another position only after explicit annotation establishes a positive or negative. Apply BCEWithLogitsLoss elementwise, normalize by eligible mask weight, and skip the intent loss if that weight is zero.

Use the external source as auxiliary intent supervision only. Mask BIO loss for every external token and exclude external rows from Task Parser and dialogue supervision. Keep unresolved and unsupported rows separate from training. [Dataset strategy](dataset_strategy.md) · [Annotation](annotation_specification.md)

## Persian-Banking77 mapping

These dispositions apply to source labels. Direct Mapping has zero eligible source labels at class level. Split counts below are measured before any filtering. Transformation requires a verified row-level semantic match and a new derived annotation. Human-review rows stay quarantined until adjudicated. Not-supported rows stay source-only and never automatically become UNSUPPORTED or OOD examples.

| Source intent | Disposition | Eligibility | Train | Validation | Test |
|---|---|---|---:|---:|---:|
| `Refund_not_showing_up` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 146 | 16 | 40 |
| `activate_my_card` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 143 | 16 | 40 |
| `age_limit` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 99 | 11 | 40 |
| `apple_pay_or_google_pay` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 113 | 13 | 40 |
| `atm_support` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 78 | 9 | 40 |
| `automatic_top_up` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 114 | 13 | 40 |
| `balance_not_updated_after_bank_transfer` | Requires Human Review | BALANCE_INQUIRY only when the user explicitly requests current balance. Exclude investigations. | 154 | 17 | 40 |
| `balance_not_updated_after_cheque_or_cash_deposit` | Requires Human Review | BALANCE_INQUIRY only for explicit current balance. Exclude cheque and deposit investigations. | 163 | 18 | 40 |
| `beneficiary_not_allowed` | Requires Human Review | Exclude beneficiary administration and unsupported troubleshooting. Label does not establish recipient resolution. | 140 | 16 | 40 |
| `cancel_transfer` | Requires Human Review | CANCEL_TASK only for explicit cancellation of a scoped pre-execution task. Exclude reversals and recalls. | 141 | 16 | 40 |
| `card_about_to_expire` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 116 | 13 | 40 |
| `card_acceptance` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 53 | 6 | 40 |
| `card_arrival` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 138 | 15 | 40 |
| `card_delivery_estimate` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 101 | 11 | 40 |
| `card_linking` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 125 | 14 | 40 |
| `card_not_working` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 101 | 11 | 40 |
| `card_payment_fee_charged` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 168 | 19 | 40 |
| `card_payment_not_recognised` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 151 | 17 | 40 |
| `card_payment_wrong_exchange_rate` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 150 | 17 | 40 |
| `card_swallowed` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 55 | 6 | 40 |
| `cash_withdrawal_charge` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 159 | 18 | 40 |
| `cash_withdrawal_not_recognised` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 144 | 16 | 40 |
| `change_pin` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 110 | 12 | 40 |
| `compromised_card` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 77 | 9 | 40 |
| `contactless_not_working` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 32 | 3 | 40 |
| `country_support` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 116 | 13 | 40 |
| `declined_card_payment` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 138 | 15 | 40 |
| `declined_cash_withdrawal` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 156 | 17 | 40 |
| `declined_transfer` | Requires Human Review | Only scoped operation-status lookup. Exclude dispute or remediation. | 120 | 13 | 40 |
| `direct_debit_payment_not_recognised` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 164 | 18 | 40 |
| `disposable_card_limits` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 109 | 12 | 40 |
| `edit_personal_details` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 109 | 12 | 40 |
| `exchange_charge` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 109 | 12 | 40 |
| `exchange_rate` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 101 | 11 | 40 |
| `exchange_via_app` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 106 | 12 | 40 |
| `extra_charge_on_statement` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 149 | 17 | 40 |
| `failed_transfer` | Requires Human Review | Distinguish scoped result lookup, explicit new supported transfer and unsupported remediation. | 123 | 14 | 40 |
| `fiat_currency_support` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 113 | 13 | 40 |
| `get_disposable_virtual_card` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 87 | 10 | 40 |
| `get_physical_card` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 96 | 10 | 40 |
| `getting_spare_card` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 116 | 13 | 40 |
| `getting_virtual_card` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 88 | 10 | 40 |
| `lost_or_stolen_card` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 74 | 8 | 40 |
| `lost_or_stolen_phone` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 109 | 12 | 40 |
| `order_physical_card` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 108 | 12 | 40 |
| `passcode_forgotten` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 95 | 10 | 40 |
| `pending_card_payment` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 143 | 16 | 40 |
| `pending_cash_withdrawal` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 129 | 14 | 40 |
| `pending_top_up` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 134 | 15 | 40 |
| `pending_transfer` | Requires Human Review | Only scoped supported operation-status lookup. No ETA prediction. | 133 | 15 | 40 |
| `pin_blocked` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 104 | 11 | 40 |
| `receiving_money` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 86 | 9 | 40 |
| `request_refund` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 152 | 17 | 40 |
| `reverted_card_payment` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 145 | 16 | 40 |
| `supported_cards_and_currencies` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 116 | 13 | 40 |
| `terminate_account` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 97 | 11 | 40 |
| `top_up_by_bank_transfer_charge` | Mapping Requiring Transformation | Reannotate generic fee questions as BANKING_QUESTION only with verified approved content. Exclude actual top-up questions. | 100 | 11 | 40 |
| `top_up_by_card_charge` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 103 | 11 | 40 |
| `top_up_by_cash_or_cheque` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 103 | 11 | 40 |
| `top_up_failed` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 130 | 15 | 40 |
| `top_up_limits` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 87 | 10 | 40 |
| `top_up_reverted` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 131 | 15 | 40 |
| `topping_up_by_card` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 93 | 10 | 40 |
| `transaction_charged_twice` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 157 | 18 | 40 |
| `transfer_fee_charged` | Requires Human Review | BANKING_QUESTION only for approved generic fee content. Exclude individual charges and disputes. | 155 | 17 | 40 |
| `transfer_into_account` | Requires Human Review | BANKING_QUESTION for approved how-to guidance or MONEY_TRANSFER for unambiguous supported initiation. Exclude top-ups and inbound tracking. | 102 | 11 | 40 |
| `transfer_not_received_by_recipient` | Requires Human Review | Exclude disputes. Consider explicit scoped lookup only. | 154 | 17 | 40 |
| `transfer_timing` | Requires Human Review | BANKING_QUESTION only for verified static approved guidance. Exclude live ETA. | 115 | 13 | 40 |
| `unable_to_verify_identity` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 92 | 10 | 40 |
| `verify_my_identity` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 94 | 10 | 40 |
| `verify_source_of_funds` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 102 | 11 | 40 |
| `verify_top_up` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 113 | 13 | 40 |
| `virtual_card_not_working` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 37 | 4 | 40 |
| `visa_or_mastercard` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 121 | 14 | 40 |
| `why_verify_identity` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 109 | 12 | 40 |
| `wrong_amount_of_cash_received` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 162 | 18 | 40 |
| `wrong_exchange_rate_for_cash_withdrawal` | Unsupported by Niusha | Keep the source operation or topic outside canonical supervision. | 147 | 16 | 40 |


## Pilot decisions

The eleven labels above are fixed for this pilot. Label natural-language cancellation as CANCEL_TASK. Dialogue control and expected banking results are separate annotations. An owned operation-status lookup may be covered by dialogue fixtures with all intent positions masked while its neural representation is open. A non-neural result can establish SUCCEEDED, FAILED or CANCELLED, or leave the outcome unresolved.

The cached publisher splits and 77 class counts were rechecked. Codex reviewed three bilingual train examples for each of the 11 human-review classes and the conditional class. The evidence ledger in the pilot package retains the source identifiers, revision, rationale, and initial leakage findings. No class-wide eligibility was established. The 11 classes remain quarantined for row-level adjudication, the conditional fee transformation still requires independent content and row verification, and the 65 excluded classes remain outside canonical supervision.
