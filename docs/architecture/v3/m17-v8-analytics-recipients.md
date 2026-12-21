# M17-v8 — Analytical workflows and mock recipients

## Installation
1. Stop backend, back up the synthetic database, extract this cumulative patch at project root.
2. Run `python -m app.v3.storage.migrate` with the existing environment. Expected schema version: 7. This migration permits fixture v2 but does not rewrite existing snapshots.
3. Restart as usual and hard-refresh the browser. Inspector prompt version: `m17-v8-analytical`.
4. To obtain the expanded demo seed, use a new mock banking identity or explicitly select **Reset MOCK dataset** in the Foundation Inspector. Reset affects all mock banking data for that identity, including balances and payments; existing historical receipts are preserved and pending drafts invalidated. Do not reset if you need the previous state.

## Features
- `installment_affordability`: read-only oldest unpaid/overdue installment by loan alias and eligible owned accounts, balances and shortfalls. Does not prepare or execute payment.
- `compare_spending`: explicit Jalali months or last N calendar months including current month; scoped debit totals, bar chart with value labels, monthly table and deterministic comparative text. Data is a limited sample, and debit totals include transfers (not necessarily consumption). Current month is partial; empty/out-of-window observations are not asserted to be zero. Years omitted mean most recent occurrence of that month. No second LLM call required when selected initially. Other authorized tools remain discoverable.
- Seed v2: 22 installments (6 paid, 4 overdue, 12 unpaid), 8 additional sample saved recipients, including two people named Ali. Pending installments sum to each loan's debt. Existing v1 snapshots continue to work. Saved recipients are sample directory entries, not proof of historical payments to each named person.
- Exact recipient/full name or first-name match; ambiguous matches require selection. Explicit unowned source is rejected as an executable source; user may choose an owned account instead. A new named recipient uses a structured UI form dependent on method and is saved only after confirmed mock transfer. No actual banking rails. Use only synthetic examples: card `0000000000000123`, account `0000000123`, IBAN `IR000000000000000000000123`. The raw form value is converted into a scoped opaque identifier with masked suffix. Actual bank details are not intended for this environment.

## Validation
`python -m pytest -q tests/v3 --disable-warnings`: 935 passed, 22 skipped (includes 7 new regression cases). `node --check static/v3/playground.js`: passed. Provider controlled, not an evaluation of local Ollama's natural-language selection. Live PostgreSQL migration and manual browser acceptance still required; root legacy V2 test collection has an existing import error. No new dependencies.

## Suggested manual requests
- قسط اول پرداخت نشده وام ازدواجم رو با کدوم حسابم میتونم پرداخت کنم
- خرج و مخارجم توی سه ماه اخیر چه تفاوتی کرده
- خرج و مخارج ماه آبان و آذر رو مقایسه کن
- از حساب اصلی صد هزار ریال برای علی واریز کن
- از حساب اصلی صد هزار ریال برای مریم واریز کن
- از حساب اصلی صد هزار ریال برای نرگس واریز کن
- از کارت علی به کارت حقوقم صد هزار ریال منتقل کن
