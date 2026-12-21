# M06 — Deterministic Computation Engine

## Scope
Extends the accepted M05 argument-normalization baseline. The read-only computation service reuses the authorized semantic read port and computes over matched rows before projection/paging. No migrations, new dependencies, bank writes, V2 changes, or real banking adapter. M07–M15 remain separate.

## Contracts
- `compute_banking`: `query` (M05 query without limit/cursor), `operation`, optional `field`, `other_field`, `group_by`, `sign` or `allocation`. COUNT counts matching rows; SUM, MIN, MAX, AVG, CUMSUM and RATIO use numeric base-entity fields; RATIO divides sums. Grouping and relation filtering use approved catalog fields. CUMSUM uses explicit or catalog ordering. Result and input budgets are 100 and 1000 rows respectively.
- `compute_values`: ADD/SUBTRACT/MULTIPLY/DIVIDE/COMPARE on typed references. Right operand may instead be an exact current-user phrase with unit IRR/TOMAN/COUNT/PERCENT. References must be authorized, fresh and from the same run. Reject mixed incompatible dimensions and untrusted fields. No executable expressions.
- Monetary arithmetic uses integer IRR; TOMAN conversion retains the exact tenth when needed. Monetary means and fractional arithmetic round half to even to the nearest rial. Ratios display up to six decimal places, retain exact fractional provenance for composition. Undefined division is explicit; known empty SUM/COUNT is zero, empty MIN/MAX/AVG is EMPTY; outside coverage is not zero.
- Results retain source, operation, input count, output rows, evidence (snapshot/period/page coverage), rounding and status. Response binding renders approved fields; the backend attaches coverage and hypothetical allocation notices. Computation graph nodes use actual execution events.
- ALLOCATE is a hypothetical greedy capacity plan over authorized balance rows. Requires target, per-source fee and reserve, per-source maximum and source-count limit; the agent also grounds the target phrase in the user's request. Default order is descending eligible capacity with deterministic ties; explicit query sort controls priority and can yield a shortfall even if another order could fund the target. Assumptions are not real bank policy. No actual money movement, transfer authorization or split installment.

## Direct acceptance
Open Mock Banking Data > Semantic Query Lab. Run computation (not Run query) using:

```json
{"query":{"entity":"accounts"},"operation":"SUM","field":"balance_rial"}
```

Expected: `result_rial=1170000000`, `result_toman=117000000`, `input_count=3`, `complete=true`.

```json
{"query":{"entity":"transactions","filter":{"field":"direction","op":"EQ","value":"DEBIT"}},"operation":"SUM","field":"amount_rial","group_by":["category"]}
```

Expected: matching grouped results, `complete=false` (limited synthetic sample); not totals of a page. Health reports M06 and `computation_available` when runtime is ready. Agent prompt version `m06-v1-computation`.

## Configuration and validation
Optional `NIUSHA_V3_COMPUTE_TIMEOUT_SECONDS` (default 5, allowed 1–30). No required environment changes. Run `python -m pytest -q tests/v3 -p no:cacheprovider -rs`. New tests cover aggregation before paging, signed/cumulative sums, grouped results, exact units, rounding, overflow, empty/outside data, hypothetical allocation, operand grounding and scoped references, agent composition/graph/rendering and the direct HTTP endpoint with test storage. Live PostgreSQL and company Ollama acceptance remain unrun; no claim of model accuracy on unseen natural-language queries. Browser UI has static syntax checks only. The optional time limit wraps the computation handler; synchronous bounded Python work is not preemptible. Full response semantics, context planning and financial workflows remain later milestones.

Suggested commit: `feat(v3): enable deterministic computation and composable banking analysis` after user acceptance.
