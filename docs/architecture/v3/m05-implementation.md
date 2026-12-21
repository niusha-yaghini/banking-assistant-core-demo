# M05 — Semantic Data Access & Mock Banking

## Scope and compatibility

This increment builds on M04 collection/recovery. The existing independently
persisted synthetic banking snapshot, IDs, account balances, legacy tools and
storage migration v2 are preserved. No new dependencies, migration, V2 changes,
real banking integration, financial writes or financial authorization are added.
The enriched fixture view is deterministic and read-only, derived from the
existing snapshot rather than written into a new table.

## Architecture

`banking.ports.BankingReader` is the snapshot reader boundary. `data_access`
contains the semantic catalog, Pydantic contracts, fixture view, service and
registered tools. The same service is called by `describe_banking_catalog` and
`query_banking` and the conversation-scoped HTTP routes. Existing permissions,
conversation scope and reference validation apply. Runtime health exposes M05
and `semantic_query_available` when mock banking is enabled.

Catalog entities: customer, accounts, balances, cards, transactions, loans,
installments, recipients, destinations, transfer_methods, banking_policies,
payment_records. Fields describe types, units, displayability, supported
operators and sorting, and approved one-hop relations. Transfer methods and
payments are descriptive synthetic records only. Paid installment dates are
illustrative fixture dates; they are not receipts. Balances are a view of the
same accounts, not additional assets. The fixture has no holds.

The query service supports bounded projection, one-hop includes, nested AND/OR
predicates, typed comparisons, IN/BETWEEN/IN_PERIOD/IS_NULL, multi-column sort,
explicit transaction period, and signed pagination. Filtering and sorting
precede paging. No SQL or caller-provided identity is accepted. Cursor validity
is tied to the scope, normalized query and snapshot; restart invalidates cursors.
Default page size 20, maximum 100, model inline preview 10. Full validated pages
remain in observations; previews can be compacted further for context budget.
IDs are available for authorized references, never conversational display.
The response renderer uses the approved projected fields, not arbitrary paths.

## Coverage and fixtures

The enriched transactions query uses the persisted snapshot's Gregorian UTC
`as_of`, up to three calendar months inclusive, with explicit accessible,
requested and effective periods. Outside-window and partial-window requests
are identified. The fixture is a limited synthetic sample, not a full statement;
`total_matches` counts matches within the accessible sample. The `period`
parameter controls coverage; date predicates further filter rows. Existing
`list_transactions` and the legacy mock panel retain the original 12-row sample.
The enriched view retains those rows and adds older deterministic samples.
Snapshot balances remain 25m, 12m and 80m toman (117m total).

## Manual acceptance

1. Apply this ZIP over M04 collection/recovery, restart via `scripts.run_v3`,
   refresh browser, confirm health M05 with semantic query available.
2. Select a conversation, expand Mock Banking Data > Semantic Query Lab.
   Run its default transactions query, click Next page, check non-overlapping
   rows, then Describe entity. This tests the data layer without LLM inference.
3. Run this query: `{"entity":"accounts","fields":["alias","balance_toman"],"filter":{"field":"balance_toman","op":"GT","value":50000000}}`.
   Expect the savings account with balance 80000000 toman.
4. Run `{"entity":"transactions","include":["account"],"fields":["date","account.alias","amount_toman"],"filter":{"field":"account.alias","op":"EQ","value":"حساب حقوق"},"limit":5}`.
   Expect only salary-account transactions, with coverage and page metadata.
5. Check natural-language read queries and unauthorized access; export failed
   run JSON if needed. Run `python -m pytest -q tests/v3 -p no:cacheprovider -rs`.
   Configure the separate test database DSN for real PostgreSQL integration.

## Verification and limitations

Clean Python-cache test run: 420 passed, 13 skipped (real PostgreSQL DSN not
configured), including 72 newly passing M05 tests and one new opt-in DB test.
Old V2 workflow test collection independently fails at baseline due to a missing
`UpdateTaskTool` import. No V2 files changed. The real company Ollama and real
PostgreSQL are not verified here. Browser navigation is blocked in this sandbox;
API and static UI tests pass, but interactive browser acceptance remains open.

The LLM may still choose a wrong entity, query, unit or response; a valid query
schema is not proof of semantic correctness. The existing text validator remains
conservative. General aggregation/computation, multi-hop relations, real banking
providers, advanced context selection and complete semantic response validation
remain in their planned later milestones. M05 acceptance is not yet recorded.
