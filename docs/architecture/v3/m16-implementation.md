# M16 — Workflow-first execution and agent optimization

Status: implementation delivered for MOCK acceptance; **not release approved**.
Baseline: original M07 archive overlaid with M08, M09, M10, M11 and M12–M15
patches (224 non-cache files matched the reconstructed M15 baseline byte for byte).
No V2 source edits. No schema migration, new dependency, or environment file edits.

## Motivation and design

Real traces supplied during acceptance showed 6 LLM calls for listing accounts,
5 for filtering balances (failed finalization), and 7 for total balance. The
primitive read and computation engines already returned correct evidence.
M16 gives the model a choice to end a read-only run using an approved,
parameterized workflow. A single successful native terminal call is sufficient
for a response, without a second model inference for prose or binding.

The informational registry derives typed wrappers from the original registered
`query_banking`, `compute_banking` and `compute_values` capabilities. It reuses
their exact authorization, argument/operand validation, reference resolution,
result types, timeouts, semantic engine and computation engine. The aliases do
not introduce financial writes, natural-language regex routing, separate data
access, user-controlled scope, arbitrary expressions or executable templates.

| Workflow | Underlying capability | Presentation |
| --- | --- | --- |
| `query_and_present` | `query_banking` | table/list, label+numeric chart, single matching scalar metric |
| `aggregate_and_present` | `compute_banking` | metric for scalar; collection for groups/other results |
| `calculate_and_present` | `compute_values` | typed arithmetic/comparison result after scoped dependencies |

The first two schemas are exposed eagerly in hybrid mode; arithmetic is
progressively discovered. Primitive schemas remain discoverable, and an
explicitly discovered primitive replaces the equivalent wrapper schema to
avoid redundant context. `completion=continue` returns evidence and allows
parallel/dependent reads; `completion=final` (default) is a sole-call terminal
request. Mixed batches containing a terminal call are rejected before any
sibling dispatch. Pending task/note proposals prevent terminal fast-path use.
The model selects the intended semantic plan; backend validates the plan and
output, but cannot prove arbitrary natural-language goal completeness. Use
continuation/agent for compound goals and clarification.

The terminal renderer creates a normal typed M09 `BoundResponse` solely from
backend-owned labels and scoped observation refs. The existing renderer checks
all refs, fields, data types and currency, retains empty/partial/paged coverage,
and preserves display ordering. It never forwards raw identifiers or prose
from a tool turn. Invalid display combinations hand back the existing evidence
for agent completion, or fail if the normal budget is exhausted. Rendering
cannot authorize execution. The response snapshot has BACKEND origin and
`WORKFLOW_FINAL_RESPONSE` termination; it uses the existing atomic commit.

No extra query runs just to generate a response. Within a wrapper, display and
completion changes share the canonical data fingerprint and can reuse a fresh
observation; separate primitive names retain their original fingerprint. A
read-only, all-reused tool batch with no staged task/note may transition to the
existing bounded tool-free finalization instead of another unconstrained tool
turn. Financial-enabled runtime retains its previous progress behavior.

Collection fallback extends M09 after a literal-policy error: only one parsed
reference/selection, independently validated, with all rejected prose discarded
and explicit partial-response notice. Unknown refs, sensitive text and internal
fields cannot become fallback success. The original literal policy remains strict;
we deliberately do not allow unbound model-authored amounts or currency claims.

Inspector continues to use actual graph events (not invented steps). Inference
nodes have workflow-first mode/prompt version; response nodes have workflow name
and terminal outcome; offline metrics report `workflow_terminal_count` (committed
runs only) and `one_inference_count`. No new trace includes private reasoning.

## Activation and rollback

On a previously migrated, synthetic M15 installation, stop the backend, extract
the ZIP into the project root and replace files. Set in `.env`:

```dotenv
NIUSHA_V3_CONTEXT_PROFILE=chronological_adaptive
NIUSHA_V3_TOOL_CATALOG_MODE=hybrid
NIUSHA_V3_WORKFLOW_FIRST_ENABLED=true
```

MOCK banking and Agent/storage must already be enabled. Workflow-first requires
hybrid; disabling the flag restores the prior tool catalog/loop (the safe
collection fallback and extra metrics are retained). Financial enablement is
independent; retain the previous safe MOCK settings. No migration is needed.
Restart `python -m scripts.run_v3 --host 0.0.0.0 --port 8000`. Health should report
`milestone: M16`, `workflow_first_available: true`, `release_status:
acceptance_pending` if the runtime is ready. `false` restores the M15 label.

## Automated verification

- 28 M16 cases: one-inference query/filter/empty result/aggregate/chart, safe
  pagination, units, scope, whole-batch validation, schema discovery, continuation
  and reuse, handoff on invalid display, bounded no-progress finalization,
  collection fallback and invalid-ref rejection, history snapshot/metrics,
  opt-in settings, native Ollama HTTP MockTransport, financial prompt coexistence.
- Prior M15 regression: 752 passed, 19 PostgreSQL tests skipped.
- Full V3 regression: 780 passed, 19 skipped in 14.21s. Python compile check and ZIP diff
  verification performed. No new dependency or migration.

## Real acceptance and limitations

A scripted/mock HTTP provider establishes execution-path behavior, not actual
Qwen language interpretation, inference count distribution or latency. Repeat the
original four requests and unseen variations, with same fixture, model, context,
warm/cold state, history and options. Evaluate goal correctness first, then
inference count, real latency and token usage. `WORKFLOW_FINAL_RESPONSE` and one
`INFERENCE_STARTED` are the expected fast-path outcome when the model selects a
valid terminal plan; not guaranteed for every natural-language request. Verify
empty queries, paged/partial data, units, charts, compound requests, ordinal
references, ambiguous requests and financial preparation/confirmation isolation.

Limits: this is a generic informational workflow layer, not a universal multi-step
report compiler or autonomous workflow learning. Complex reports and financial
preparation keep the adaptive and existing workflow paths; no changes to financial
execution, OTP/confirmation, or interaction contracts. Projections beyond the
M09 component budget use agent continuation, and coverage notices remain explicit
rather than automatically paging across a full statement. Model semantic errors,
wrong filters and omitted goals remain possible, and must be measured. Strict
literal rejection remains on the free-form agent path. PostgreSQL integration
and real company Ollama were unavailable here. The existing full-repository V2
collection issue was not addressed; only V3 regression was rerun. Release gates
remain open.

Suggested commit:
`feat(v3): introduce workflow-first execution and deterministic finalization`


## M16 routing and activation follow-up

See `m16-strict-routing-fix.md` for the updated default, first-stage exposure,
launcher preflight and acceptance criteria. The initial opt-in policy and
initial exposure described above are superseded by this follow-up.
