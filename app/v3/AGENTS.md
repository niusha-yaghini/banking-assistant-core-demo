# Niusha V3 development boundary

## OmidBank simulator integration

- Follow [the current integration guide](../../docs/architecture/v3/omidbank-integration.md) for provider selection, startup, test coverage and remaining limits. Older milestone notes describe previous releases.
- Keep the V3 synthetic registry switch separate from provider selection. Compose the same selected reader and financial service at runtime, during preview and in the durable run transition. Only `local_mock` may access mock banking tables and mutations.
- The OmidBank client uses documented simulator HTTP operations exclusively. Keep full banking identifiers, destinations, login headers, OTP and card credentials out of model context, durable drafts, exports and logs. A lost session or reference requires manual recovery.
- Require schema 13, workflow-first hybrid mode and explicit financial opt-in. The model may prepare only. Validate the scoped UI challenge, revision and refreshed terms, commit consumption and dispatch intent before a final request, then reconcile using authenticated status evidence and transaction details. Never automatically retry unknown effects. Require independent confirmation for each next step.


Read `docs/architecture/v3/architecture-overview.md`, `architecture-decisions.md`,
`component-contracts.md`, `security-invariants.md`, `implementation-roadmap.md`
and `testing-strategy.md` before implementing a milestone. The V2-specific
single-inference, tool and lifecycle rules in the root guide apply to frozen V2,
not to V3's approved adaptive agent. Preserve the shared development principles.

- V2 remains frozen. Never import V2 runtime, state, workflows, banking or
  provider internals from V3. Shared application wiring changes must be minimal
  and accompanied by relevant V2 regression checks.
- Build only the current milestone. No scenario-based natural-language routing,
  keyword or regex intent classifiers, or per-example prompt fixes.
- The agent interprets goals and composes approved tools; deterministic backend
  code validates permissions, calculations, state, confirmation and execution.
  Valid structured interactions use the fast path when possible.
- Keep authenticated customer and conversation scope independent from model/client
  arguments. Memory and observations are strictly scoped to the current chat.
- Do not expose financial execution or administrative capabilities as agent tools.
  Before enabling any financial effects, implement the complete confirmation,
  revalidation, durable idempotency and reconciliation requirements of M11.
- Use synthetic data only in Stage A. Never store or log credentials, OTP, PIN or
  raw sensitive data. Audit and critical state persistence cannot be optional.
- Add and run current-milestone automated tests and report limitations accurately.
  The owner performs local Playground acceptance. Deliver only changed/new files
  in ZIP, with paths, checks, explicit deletions if any and an English commit
  suggestion. Never commit without owner approval.
- M01 foundation is not an implemented agent, database, banking adapter or
  authentication service. See the M01 implementation notes for current limits.

## M02 storage boundary
- PostgreSQL `niusha_v3` schema is the only durable application source. Redis
  is optional and its short-lived version hints are never read as authoritative.
- `ConversationRepository` navigation accepts a trusted MOCK Session; a bound
  SecurityContext is required for chat content, State, runs and events. Do not
  rebind this context in agent tools. The browser demo credential is not bank
  authentication and never grants any banking permission.
- Explicit migration precedes enabling storage. The new dependency list is
  `requirements-v3.txt`; do not change frozen V2 dependencies. On Windows use
  `python -m scripts.run_v3` for the compatible selector loop.
- M02 storage primitives are reused by the opt-in M03 Agent Runtime. Keep
  message admission, response persistence and event sequencing transactional.
- Use only synthetic text. Before exposing natural-language writes in M03,
  implement sensitive-input policy and do not persist credentials/OTP/PIN or
  raw sensitive data in logs, events or diagnostics.

## M03 agent boundary
- Only enable `NIUSHA_V3_AGENT_ENABLED=true` with migrated PostgreSQL in MOCK.
  Use the single-worker launcher; a database session advisory lock prevents
  overlapping startup recovery, not a distributed fencing guarantee.
- V3 config is independent of V2; explicitly configure the authorized local or
  private Ollama origin and installed model tag. Mock provider is explicit, never
  a silent fallback. Check native tools metadata and reject remote/cloud models.
- The initial capability is read-only capability metadata, not a bank adapter.
  Validate complete native calls and bind trusted scope before dispatch. Full
  capability registry, observations and graph are M04; banking data is M05.
- Use synthetic messages only. The conservative text guard rejects recognizable
  secrets and long digit sequences but is not comprehensive DLP. Do not enter
  actual bank/customer data, credentials, OTP or PIN. No raw reasoning in logs or SSE.
- Health readiness describes the runtime, not a successful live model inference.
  Startup marks orphaned queued/running runs failed without replay. On persistent
  storage finalization failure restart the single process after DB recovery.

## M04 tools, graph and read-only synthetic bank boundary
- M04 supersedes the M03 capability-only milestone. Enable synthetic banking
  explicitly with NIUSHA_V3_MOCK_BANKING_ENABLED=true after migration v2.
  The dedicated mock_banking.read grant is synthetic only; the demo identity
  remains unrelated to real bank authentication or financial permissions.
- Register backend-approved typed, read-only tools. Validate the entire batch,
  scope, references and arguments before dispatch. Parallel reads are bounded.
  Results must satisfy typed contracts before immutable observations are recorded.
- Use only current-run observations in the reference resolver and reuse cache.
  Do not expose secrets, arbitrary code, SQL, external URLs or financial writes.
- Graph nodes/edges and observations are recorded as append-only durable run
  events, not generated by a model. Scope every graph read to its owner and
  conversation; project stored events for historical inspection and live SSE.
- The synthetic banking snapshot is independent of V2 and persists per demo
  identity. No financial operation, full query DSL or real bank access in M04.

## M04 response data binding follow-up
- For banking facts prefer the `bound_response` final JSON protocol described in
  `docs/architecture/v3/m04-response-binding.md`. The model selects approved
  fields and writes connective prose; the backend renders values and units.
- Resolve references only against current-run, same-scope, authorized, typed
  MOCK observations. Never expose raw identifiers or arbitrary object paths in
  rendered text. Literal numeric values and units are forbidden in bound prose.
- Rendering an immutable same-run read snapshot is distinct from reusing a
  cached observation for a new tool call. Do not relax tool-reference expiry,
  scope checks or financial execution rules for presentation.
- Keep the existing guarded plain-text compatibility path until full M09
  response contracts are implemented. It is not complete semantic fact checking.
- Capture only validated binding proposals and their rendered text when opt-in
  capture is enabled; never persist unvalidated binding JSON or private reasoning.

## M05 semantic read boundary
- `data_access` owns the typed semantic catalog, query validation, deterministic
  read-only query service and projection of synthetic snapshots. `banking.ports`
  defines the reader interface. Preserve the existing snapshot and legacy tools.
- Both agent and conversation-scoped HTTP routes use the same service and
  `mock_banking.read` authorization. Never accept caller-selected customer scope,
  raw SQL, arbitrary joins, or financial writes. Cursors are signed and scoped.
- Transactions are a limited synthetic sample within the configured maximum
  three Gregorian calendar months relative to snapshot `as_of` (UTC); expose
  coverage and paging, never equate a page or sample with a full statement.
- Only approved fields may be rendered in responses; IDs and cursors are not
  displayable. Model previews are bounded; full observations remain immutable.
- M06 owns general computation and aggregation; M09 owns the full response engine.

## M06 computation boundary
- `computation` owns finite typed analytical plans, integer IRR calculations,
  explicit rounding and exact ratio composition. Aggregate the authorized full
  matched set before paging, never a partial page. Preserve evidence and scope.
- `compute_banking` and `compute_values` are read-only capabilities. Resolve
  operands from authorized, fresh same-run observations or exact current-user
  spans; no arbitrary expressions, external code or model-generated results.
- Allocation is a hypothetical capacity plan with explicit fee/reserve/limit
  assumptions. No actual payment, account debit, authorization or receipt.

## M08 adaptive context and discovery boundary
- `context` owns versioned context profiles, conservative UTF-8 byte-budget
  projection and run-local progressive discovery. Preserve the exact user
  request, policy, authorized scope and native assistant/tool role groups.
  Never mistake estimated context size for actual provider token counts.
- `full` is the comparison baseline; `hybrid` discovers missing native schemas
  through the approved registry. Schema exposure is not authorization. Validate
  all calls before dispatch, bound schema recovery, and never execute siblings
  from a rejected batch. Do not use natural-language scenario/keyword routing.
- Memory projection is scoped historical metadata; retrieve details on demand.
  Use fresh authorized banking reads and preserve immutable full observations.
  Canonicalize only proven result-invariant arguments; preserve filters,
  coverage, cursor identity, grouping, allocation priority and reference lineage.
- M08 does not relax response validation or implement financial execution.
  See `docs/architecture/v3/m08-implementation.md` for activation, evidence and
  remaining real-environment acceptance requirements.

## M09 unified response engine boundary
- `responses` owns validated same-run binding, deterministic component
  projection, coverage labels and bounded response repair. After banking
  observations, the earlier plain-text compatibility path is superseded by
  validated bound responses. Do not equate numeric membership with factual
  attribution; no model-supplied financial values or unapproved reference paths.
- Informational blocks are read-only and versioned. Store the rendered snapshot
  with the assistant message, terminal event and state atomically; preserve
  displayed row order. Historical display is not fresh banking evidence.
- A verified fallback is an explicitly incomplete response, not approval of the
  rejected proposal. Only independently validated evidence may be rendered;
  do not commit staged task/note changes on fallback. Fail closed on unsafe,
  unauthorized or invalid evidence. Never introduce executable UI callbacks in
  this stage; structured interactions are M10.
- Keep capture and exports scoped/sanitized. No raw rejected response, new
  banking execution, database migration or V2 change is needed for M09.

## M10 structured user interaction boundary
- Model proposals are declarative nonfinancial questions and forms; backend issues
  opaque IDs, scopes them to a durable response/checkpoint, and validates expiry,
  revision, optimistic state version, input type and option membership.
- The registered collect handler, draft revisions and cancellation do not invoke
  the model; agent continuation re-enters with the original request and validated
  input as untrusted user data. No model-selected callback, arbitrary endpoint,
  HTML/JS, credential input, financial confirmation or financial execution.
- Pending interaction consumption, deduplication, message/response snapshots,
  run admission and state changes are atomic. New free text supersedes pending
  interactions. Draft SET/KEEP/CLEAR creates a new immutable checkpoint; expiry
  is not extended. Prior snapshots remain historical and non-actionable.
- M10 proposals precede banking reads. Do not replace bound banking evidence
  with unbound option labels; evidence-bound financial selection/confirmation
  remains outside this stage. Keep M09 financial response validation intact.

## M11 synthetic financial workflow boundary
- Opt-in MOCK only, PostgreSQL schema v3. Agents propose plans or sparse draft
  revisions; the independent trusted UI confirmation endpoint alone may execute.
  Text, model output, an interaction option or an observation is never approval.
- Lock conversation then owner snapshot; revalidate scoped identifiers, exact
  amount/unit, policy, expiry, revision, state version and dataset generation.
  Bind the challenge to the exact quote. No implicit requote or confirmation.
- Update synthetic balances, ledger/event, receipt and terminal history in one
  transaction. Deduplicate event IDs with request digests; recover unknown results
  by scoped read, never automatic execution retry. Preserve historical receipts
  across reset. Do not expose challenges in traces or historical snapshots.
- No real payment rail, credential capture, real OTP, external destination data,
  batch/conditional operations, or V2 changes. A mock button is not bank auth.

## M12–M15 combined implementation boundary
- Schema v4 extends the M11 ledger; all financial effects are MOCK only.
  M12 permits an explicit ordered batch of complete transfers/full installment
  payments, or delegated multi-source transfer allocation. No nested batches,
  implicit account substitution, partial installments or automatic retries.
  Bind all selected members, conditions, decisions, order and exact quote to
  the independent M11 confirmation. Preflight on copies; revalidate at commit.
  False conditions are skipped, first business failure stops later members;
  record prior successful effects and every member outcome atomically. A
  technical transaction failure rolls back rather than inventing a receipt.
- M13 navigation/history/export/reconciliation are read-only and zero inference.
  SSE streams recorded run progress, not unvalidated model text. Cancellation
  of an Agent run is distinct from cancellation/reversal of a financial event.
  Trusted reset invalidates pending operations across the owner generation;
  never delete historical receipts or expose reset as an Agent capability.
- M14 evaluation/replay uses recorded scoped events only. Never execute a tool,
  replay a debit or invoke the model from replay. Unknown token usage is null;
  context bytes are a proxy, completed runs do not establish goal correctness.
- M15: do not release/tag or enable beyond isolated MOCK until all acceptance
  gates pass. V2 is frozen. Read the combined implementation report for real
  database/provider/browser limitations, regression blockers and test evidence.

## M16 workflow-first optimization boundary
- Hybrid MOCK banking uses Workflow-First by default. `scripts.run_v3` refuses
  an explicitly disabled workflow or full catalog on ordinary banking launches;
  `--legacy-agent` deliberately opts into M15 for A/B. `--check-config` validates
  effective settings without service connections. Process environment overrides `.env`.
- First model call offers terminal workflows and explicit discovery, not primitive
  tools or memory capabilities. Invalid hidden calls get at most one routing retry
  without schema expansion. Explicit discovery/continuation enables agent reasoning.
- The authorized primitive registry supplies generic informational workflows;
  no keyword/intent routing, arbitrary plans, new data sources, or financial
  execution authority. Model chooses parameters and completion mode; `final`
  must be the sole call in its batch, and cannot commit a staged task/note.
- `continue` returns ordinary scoped evidence; `final` uses existing M09
  bound rendering and durable atomic response commit without another inference.
  Never infer semantic goal correctness from valid arguments or a completed run.
- Reuse is for scoped identical data plans, not cached answers. Preserve paging,
  coverage, exact units, response refs, memory order and existing authorization.
  Collection fallback drops rejected prose and independently validates selection.
- Financial/interaction paths and confirmation boundaries remain unchanged.
  Keep acceptance pending until real Ollama and PostgreSQL tests and unseen
  compound requests establish both correctness and performance.
