# M08 — Hybrid Context & Tool Discovery

## Scope and implementation

M08 extends the existing V3 Agent Loop, registry, memory session and observation executor; it introduces no parallel runtime, financial write tool, database migration, dependency or V2 change. M09 response-contract work is intentionally deferred.

- `context/adaptive.py` and `context/initial.py`: versioned context profiles. `chronological_adaptive` keeps chronological recent turns under the configured budget; `state_first` retains a smaller recent window with a scoped memory index; `goal_first` uses generic Unicode lexical relevance for older optional turns (not intent classification or tool routing); `minimal` keeps a very small initial history and drops optional history in subsequent inference. Historical user/assistant turns are grouped and emitted chronologically, with the exact current request preserved. The full history is scope-checked before selection; unsafe stored text is omitted. Historical facts are not fresh evidence. In hybrid/experimental profiles the bounded structural memory index includes counts, up to two active task revisions, and up to two recent presentation summaries (banking permission required); details and notes remain on-demand via M07 recall. No raw historical user text is promoted to system instructions.
- The configured `num_ctx - max_output_tokens` budget retains the M07 conservative UTF-8 byte proxy; this is not tokenizer output or a measured token count. Optional history and inline previews are reduced before failing closed. The optional memory index can be omitted under pressure; system policy, discovery metadata, the original request, and complete native assistant/tool role groups cannot be truncated. Hybrid previews include legacy read rows as well as semantic/computed rows. Identical reused observation previews are compacted to an ID pointing to the later copy; the durable full observations and reference paths are unchanged. Actual provider token metrics are recorded separately when supplied.
- `context/discovery.py`: a run-local authorized directory of compact capability metadata, with eager core schemas determined by registry metadata (not by sample user intents). In `hybrid`, the model calls `discover_capabilities` with authorized hidden names; after full validation and successful tool completion, the next inference includes their native schemas. The discovery call is a typed registered read capability and consumes the existing iteration/tool budgets. Full catalog mode remains the comparison baseline. An authorized, valid but unadvertised proposed call can trigger at most one schema-expansion recovery per run, with **no execution of that rejected batch or any sibling**. Unknown names, duplicate names, unauthorized capabilities, stale references and malformed calls remain blocked. Discovery does not grant permission. Subsequent calls still pass the executor's complete validation and authorization.
- `agent/executor.py`, `data_access/tools.py`, `computation/tools.py`: canonical fingerprints operate on validated/resolved arguments, not on natural-language patterns. For scalar ungrouped `COUNT/SUM/MIN/MAX/AVG/RATIO` only, analysis sort is result-invariant and omitted from the fingerprint. Grouped output, CUMSUM and ALLOCATE preserve sort. Semantic reads canonicalize only effective default fields, page size and default ordering identical to the service's cursor identity; filters, operands, periods, includes, explicit projections, cursors and non-equivalent orders remain distinct. Cache keys include same-run scope and parent observation IDs. Reuse is limited to fresh observations, once per fresh result; expiration permits a new authorized read within existing budgets. Reuse does not make an expired reference valid. A duplicate-only batch after reuse can enter the existing bounded structured finalization path; hybrid follow-up explicitly prompts the model to reuse existing evidence rather than repeat calls. No additional planning inference or unconditional early stop is introduced.
- `agent/loop.py`: records actual context phase/profile/version, authorized/native schema counts, schema bytes, discovered names, versioned tools, budget unit, history selection/trim, preview compaction, reuse, provider metrics and elapsed agent time through existing graph events. Final response repair receives no discovery directory or native schemas. Its validation rules are unchanged; M09 owns response quality. The inspector uses existing details JSON and labels schema recovery. Health reports M08, configured context profile and catalog mode; Playground displays both.

## Configuration and installation

No migration or dependency installation is needed for an already running M07. Keep the user's `.env`, database, LAN and Ollama settings. To activate progressive discovery, set only:

```dotenv
NIUSHA_V3_CONTEXT_PROFILE=chronological_adaptive
NIUSHA_V3_TOOL_CATALOG_MODE=hybrid
```

The programmatic/default setting `full` is intentionally retained for comparison and compatibility; an existing explicit `full` environment value continues to select full mode. The example environment file demonstrates hybrid. Restart the backend and hard-refresh the Playground. `/api/v3/health` should report `milestone=M08`, `tool_catalog_mode=hybrid`, `context_profile=chronological_adaptive` and prior readiness flags. To compare, change only catalog mode to `full` and restart. Other profiles are experimental comparative settings; no live quality/latency recommendation is asserted.

## Verification evidence

Test environment: Python 3.13.5; synthetic reader, scripted/mock provider and HTTP MockTransport; no company Ollama or configured PostgreSQL test DSN. The initial M07 regression suite has 558 passing tests and 14 integration skips. After M08:

```text
python -m pytest -q tests/v3 -p no:cacheprovider -rs
600 passed, 14 skipped in 7.78s
python -m compileall -q app/v3 tests/v3
node --check static/v3/playground.js
node --check static/v3/execution-graph.js
```

42 new passing M08 test cases cover mode comparison, discovery of missing capabilities, dependency graph, no sibling dispatch on invalid batch, permission filtering and downgrade protection, bounded schema recovery, budgets and long history, profiles, scope and memory index, task commit/rollback, ordinal recall and fresh reads, semantic filters, computation composition, canonical fingerprints, fresh-cache expiry, compact native roles, mock and Ollama HTTP transport, regression for repeated scalar SUM, and legacy preview provenance. Three prior health assertions are updated only for the milestone version. All 14 skips are real PostgreSQL integrations requiring `NIUSHA_V3_TEST_DATABASE_URL`. No UI browser acceptance or live Ollama benchmark was performed.

### Controlled context comparison

One identical scripted SUM scenario (no historical memory, same fixture, two inference calls, 117 million toman in both modes):

| Initial inference | Full | Hybrid |
|---|---:|---:|
| Native schemas (including discovery in hybrid) | 11 | 5 |
| Serialized native schema bytes | 7,551 | 5,005 |
| Serialized context bytes (messages + tools) | 9,876 | 8,226 |

The initial full/hybrid context comparison is a UTF-8 JSON byte measurement, not tokens, speed, or real model intelligence. The separate repeated-SUM scripted regression simulates list, compute, repeat, equivalent sort and finalization: five inference events, one actual computation execution and one reused computation result, then bounded structured finalization. This is not a measured reproduction of the previous live Ollama 42.84-second trace. Real models may require an extra discovery inference for a non-core capability; a small context can still fail closed if mandatory schemas and role groups cannot fit. Discovery loads selected schemas for the remaining run; no untested model-specific eviction or tokenizer policy is claimed.

## Acceptance and next milestone

Inspect `/api/v3/health` and the graph details after installation. Compare the same requests with identical Ollama configuration in full/hybrid. Preserve the exact scope, coverage, units, original request and memory/task semantics. Do not infer that M04/M06 response-binding defects are resolved: M09 owns the response engine; live mixed and multi-turn conversation acceptance is deferred until M08/M09 per the handoff. Continue to use synthetic data only.

Proposed commit: `feat(v3): introduce adaptive context building and hybrid capability discovery`
