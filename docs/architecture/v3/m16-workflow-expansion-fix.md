# M16 follow-up — broader terminal workflows and smaller selection context

Baseline: `niusha-v3-M16-workflow-routing-cumulative-fix.zip` applied over M15. This patch is incremental; no database migration, dependency or environment change. Keep hybrid Workflow-First enabled. V2 and financial confirmation/execution are unchanged.

## Observed failures on real Ollama

The two supplied conversation exports overlap; there are four distinct runs. BETWEEN (1 inference, 10.99 s), TOP-1 (3 inferences, 64.78 s), ascending sort (1 inference, 9.26 s), filtered COUNT (2 inferences, 14.98 s, failed). The TOP-1 query succeeded in 47 ms, but its terminal renderer required total_matches == 1 even though the explicitly sorted one-row page correctly selected one of three matches. Both COUNT attempts were rejected with INVALID_OPERAND_TYPE at proposed query validation. The raw rejected operands were intentionally not retained; exact malformed value cannot be recovered or claimed.

## Changes

- A single sorted top-one row with a metric presentation now renders the selected visible row fields (including identity) as bound metrics without requiring total_matches == 1. Coverage and partial-page notices still apply. A non-scalar metric request falls back to a table, not a misleading aggregate.
- `count_and_present` is a compact, final-only registered read workflow: `entity`, optional `all_of` (explicit conjunction of bounded predicates), `include`, `period`. It compiles into the existing authorized `COUNT` plan; no new query engine. For OR, grouping and continuation use `aggregate_and_present`. Unknown keys, unsupported predicates, invalid operands, page limits and scope changes are rejected. The accepted trace contains the compiled validated analytical arguments, not unvalidated model text.
- Nested aggregate schema now defines real recursive predicates and typed operands, using the existing semantic query contract; the legacy primitive schema remains compact for full-catalog regression compatibility. Field hints are generated from the existing catalog and include enum values and one-hop relation names. Model-facing enum case normalization accepts only an unambiguous exact ASCII case variant of a registered enum value; API validation and unknown enum rejection remain strict. No user-text intent classification or translated-operand guessing.
- The generic analysis engine supports `RANGE = MAX - MIN` over authorized matched rows using the same exact units, coverage and result envelope. Empty input does not invent a numeric value. Grouping and field checks remain enforced.
- Workflow selection uses a smaller system prompt and compact discovery directory; binding grammar and detailed capability descriptions return when the agent continues. Count shortcut is not redundantly exposed after handoff. Query/filter/sort/rank/chart/relations share the generic query workflow rather than adding near-identical native schemas for each operation. The first call exposes query, aggregate, count and discovery. Financial permissions, explicit confirmation, memory isolation and immutable binding remain unchanged. Prompt marker `m16-v3-workflow-expansion` distinguishes the new route.

Example count arguments:

```json
{"entity":"accounts","all_of":[{"field":"status","op":"EQ","value":"ACTIVE"},{"field":"balance_toman","op":"GT","value":20000000}]}
```

## Verification

`python -m pytest -q tests/v3 --disable-warnings -p no:cacheprovider`: **807 passed, 19 skipped** in 16.62 s. 17 added cases cover top/bottom metric identity, all-match and empty counts, case/number normalization, nested COUNT, schema, RANGE/empty, invalid arguments, card relations, selection/continuation context. Regression includes M16 API/browser contract tests (controlled model, not a live real-model test). PostgreSQL integration tests remain skipped. In a controlled same-request empty-history/no-memory comparison, first-context UTF-8 bytes went from 10662 to 10458 despite the extra shortcut; native schema bytes grew from 6177 to 8500. Bytes are not model tokens or latency. No real Ollama timings or improved model selection rate are claimed.

## Acceptance / follow-up

Retest four real requests in the same conversation and then try accounts/cards relations, RANGE, averages, filtered sums, charts. Target one inference, WORKFLOW_FINAL_RESPONSE, correct output and no response repair. A first-call model may still emit wrong semantic parameters; no guarantee of one inference in every live run. Further work: composed report workflow, share-of-total and what-if calculations across reads, route-specific model configuration and provider timing measurement. Do not solve latency by adding a workflow schema for every wording or weakening authorization, coverage or arithmetic validation.
