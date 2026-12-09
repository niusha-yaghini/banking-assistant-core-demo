# M17-v10 — Varied installments and saved MOCK destination inspector

## Install / compatibility
This incremental patch targets M17-v9 plus the vLLM provider patch. Extract at the project root, replacing matching files. No files removed; no new dependencies, model/provider changes, or `.env` changes. Stop the application, back up the dedicated MOCK database, and apply `python -m app.v3.storage.migrate` (storage schema version 9). Migration adds fixture generation 4 to the existing check constraint without rewriting existing rows. Historical generations 1 (5 installments), 2 (22), and 3 (12) keep their original values and IDs, including executed payments/transactions. New identities or an explicit `Reset MOCK dataset` after migration receive generation 4. Reset is destructive to that identity's mock balances, payments, transactions, registered destinations and financial drafts; do not reset if those records need to be retained. Existing identities can inspect their saved destination directory without resetting. Restart and hard refresh; the HTML also bumps static JS/CSS cache keys.

## Seed
Six installments per loan; exact IRR amounts listed by status. The outstanding total matches the unchanged remaining debt per loan. Original starting account balances are unchanged (250M, 120M, 800M IRR). Historical payments remain illustrative synthetic fixtures. The schedule exercises small amounts, affordability from only some accounts, exact balance matches, and insufficient funds.

| Loan | Paid amounts | Overdue | Unpaid amounts | Outstanding |
|---|---:|---:|---:|---:|
| Marriage | 1M, 8M | 5M | 45M, 250M, 900M | 1,200M IRR |
| Housing | 3M, 20M | 15M | 85M, 650M, 3,750M | 4,500M IRR |

Total: 12 installments; 4 paid, 2 overdue, 6 unpaid. Existing recipient seed and transfer methods stay available in the new generation.

## Mock Banking Data
The conversation-scoped `GET /api/v3/conversations/{id}/mock-banking` retains the six original `entities` and adds `saved_destinations` (`as_of`, `count`, `items`). The directory uses the same authorized snapshot and workflow metadata read, with existing semantic validation and recipient relations. It includes the seed directory and any subsequently registered destinations (including new destinations persisted after a successful synthetic transfer). Display rows contain only recipient name, destination alias, kind and masked reference; internal destination IDs, tokens and full raw identifiers are not exposed by the added directory. The earlier seed names do not imply verified historical transfers. The stored raw card number is intentionally unavailable, and no number is fabricated. No LLM invocation, data write or new tool is required for the directory. UI: `Mock Banking Data > Saved Destinations`; names, types (Card / Account / IBAN), masked references, and count; refresh/reopening the conversation reloads current data. Text rendered with textContent. Existing refresh after financial operations is reused.

## Verification
- `PYTHONPATH=. python -m pytest -q tests/v3/test_m17_v10_mock_directory.py tests/v3/test_m04_tools_graph.py`: 27 passed (includes 8 new cases and Chromium).
- `PYTHONPATH=. python -m pytest -q tests/v3`: 969 passed, 23 skipped (28.95 s, before HTML cache-key-only update).
- New tests verify seed counts/statuses/debt/currency/amount spread; payment effects; version selection; a metadata-bearing read after actual domain-level successful transfer, mask-only response and owner/read permission checks; Chromium renders the two Ali entries and twelve-installment count. Existing real DB integration remains opt-in; no live PostgreSQL migration or real GLM/vLLM connection tested here. No V2 files changed.

Commit: `feat(v3): enrich mock installments and expose saved destination directory`
