# M16 follow-up — workflow routing and startup guard

Status: MOCK implementation, acceptance pending. This supersedes M16's original opt-in policy and initial tool exposure. No migration or V2 changes.

## Observed issue

The supplied December 9 conversation trace has `workflow_first: false` in both runs. Listing accounts succeeded after two inferences (14.51 seconds); the balance filter reached eight inferences and failed with `ITERATION_BUDGET` (45.66 seconds). Its third inference already produced a successful query with the savings account and 80,000,000 toman. The reason for the disabled setting on the user's actual machine is not established by the trace. Process environment overrides `.env`.

## Changes

- Hybrid MOCK banking configured through `V3Settings.from_environment` now defaults to workflow-first when the flag is absent. Full catalog and explicit false remain available for intentional compatibility/A/B.
- The supported `scripts.run_v3` launcher prevents accidental legacy banking runs: selects hybrid when no catalog is specified, rejects explicitly disabled workflow-first/full mode, and provides `--legacy-agent` for deliberate comparisons. `--check-config` checks effective config without service connections. Only safe mode flags are printed. Explicit false is never silently overwritten on normal launch.
- The first LLM call presents only `query_and_present`, `aggregate_and_present`, and the explicit discovery capability (when those workflows are authorized). Memory and primitive tools stay in the directory. A backend-derived compact entity/field map helps the model use valid field names without discovery. Arithmetic involving observed dependencies remains discoverable.
- A valid sole terminal call invokes the existing fixed backend workflow, scoped query/computation service and M09 binding/rendering; then persists the snapshot and completes the run without returning to the model. The same semantics work for an empty result. No natural-language keyword router, dynamic code, or invented API was added.
- A model requesting an unadvertised primitive during workflow selection receives at most one bounded routing retry with the same workflow catalog; hidden tools are not executed or exposed by this mistake. Explicit discovery or a nonterminal workflow allows the existing agent continuation. Invalid terminal rendering can still use the existing bounded agent handoff. Trace records `execution_phase=WORKFLOW_SELECTION` or `AGENT_CONTINUATION`, and `prompt_version=m16-v2-workflow-routing`.
- A fixed MockProvider acceptance fixture exercises the terminal path. It is not a Persian-language router or a substitute for real Qwen acceptance. Financial confirmation, scope, task commits, typed validation, coverage and existing safety constraints are unchanged.

## Installation and verification

Cumulative ZIP contains M16 and the Playground activation fix plus this follow-up; apply over M15 or either M16 revision. Stop the old process and extract into the project root. Retain the current `.env` except for these effective settings:

```dotenv
NIUSHA_V3_TOOL_CATALOG_MODE=hybrid
NIUSHA_V3_WORKFLOW_FIRST_ENABLED=true
NIUSHA_V3_CONTEXT_PROFILE=chronological_adaptive
```

```powershell
$env:NIUSHA_V3_TOOL_CATALOG_MODE = 'hybrid'
$env:NIUSHA_V3_WORKFLOW_FIRST_ENABLED = 'true'
.\.venv\Scripts\python.exe -m scripts.run_v3 --check-config
.\.venv\Scripts\python.exe -m scripts.run_v3 --host 0.0.0.0 --port 8000
```

Preflight must report `enabled=true, banking=true, workflow_first=true, catalog=hybrid`. Confirm the actual running server at `/api/v3/health` reports M16 and `workflow_first_available=true`; refresh Playground. No migration or dependency installation is needed beyond the existing M15/M16 prerequisites.

## Acceptance

In the same conversation, listing accounts, a filter above 50 million toman, an empty filter above 90 million, and total balance must each finish with one inference and one workflow dispatch. `WORKFLOW_FINAL_RESPONSE`, BACKEND origin and no repair are required. These four paths pass using a controlled model through the real application API and fake repository. They do not prove the real model will select semantically correct parameters on every run. Complex requests can need more calls, as can a routing repair. Evaluate fresh live model traces with the effective mode enabled; do not increase iteration budgets to hide routing failures. PostgreSQL integration and real Ollama acceptance remain unverified.

New regression suite covers default config, launcher guards and explicit legacy mode, hidden call rejection/retry, explicit handoff, mock fixture and same-chat requests.
