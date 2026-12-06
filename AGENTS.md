# Niusha repository guide

## Project Overview

Niusha is an agentic banking assistant under incremental development. The local playground inspects structured context and validated decisions from the explicitly selected OpenRouter or local Ollama Planner.

## Development Principles

- Keep the architecture simple. Implement, test, and understand one phase before proceeding.
- Avoid speculative abstractions, premature optimization, and unrelated dependencies.
- Preserve existing behavior unless the task explicitly changes it. Make agreed data contract changes explicit.
- Keep the frontend an inspection interface and the backend the source of truth.

## Mandatory V2 Intelligence Boundary

Intelligence owns natural-language understanding, intent and dialogue acts, roles, contextual reference interpretation, tool selection, argument extraction, and natural replies. Do not implement these responsibilities in the backend with phrase lists, keywords, regex classifiers, or scenario exceptions. Canonical banking labels, registered aliases, monetary units, localized templates, and test fixtures are legitimate domain data. Legacy language-dependent mechanisms are migration work. Do not extend or relocate them.

Intelligence has exactly two semantic output components, `answer` and `tool_calls`. Answer-only, tool-call-only, and mixed responses are valid. An empty or whitespace-only answer with no calls is invalid. Correlation and inference metadata are technical information. Keep operation-specific semantics in the selected tool schema and add no top-level semantic classifications.

Every banking tool delegates to a deterministic workflow. The backend checks structure, normalizes evidence, resolves authoritative identities, manages tasks, enforces business rules, authorizes independently, executes, and reconciles. A model confirmation proposal alone grants no authority. Keep Intelligence replaceable without changing banking workflows. Use exactly one inference per accepted message or structured interaction.

Accepting Intelligence output and publishing response text are separate decisions. Publish typed conversation outcomes first, then authoritative banking outcomes and errors. Keep accompanying model text in diagnostics under existing privacy controls. For unrestricted answer-only text, use the conservative structural fallback and retain the exact unsupported-response convention.

The seven-tool registry includes stateless `conversation`. Intelligence alone selects its enum. Each banking tool starts a task or uses its exact editable task ID to fill or replace parameters, reuse values from `state_changes`, or request field alternatives. Keep confirmation and cancellation separate. Keep task IDs, approvals, and transitions out of stateless invocations. Dispatch independent native calls from one inference with existing conflict and authorization safeguards.

## Current Architecture

- The FastAPI request handler validates and routes requests, assembles API responses, and serves the frontend.
- The session store stages and publishes each turn atomically in memory. It stores the transcript, cumulative State, and full request-level Tools History per session.
- State tracks versioned typed tasks across requests. Tools History groups selections under the request ID where they occurred.
- The Context Builder reads session data and the stable Tools Catalog and returns a detached six-field PlannerInput.
- The interactive route and corresponding smoke CLI share each provider's adapter. The store stages the turn, calls the Planner outside the global lock, and commits only validated results. The legacy rule-based module serves isolated tests and comparison.
- The frontend inspector renders backend values and exposes full stored history separately from the Planner context.
- The session response exposes the exact pre-inference input, validated output, and allowlisted diagnostics separately from the post-processing snapshot. Failed inference commits nothing. One in-flight turn per session prevents duplicate commits, and reset invalidates late results.

```mermaid
flowchart LR
    UI[Playground UI] --> API[FastAPI]
    API --> Store[Stage session turn]
    Store --> Builder[Pre-inference Context Builder]
    Builder --> Adapter[Configured Planner adapter]
    Adapter -->|Local inventory and native chat| Local[Ollama on loopback]
    Adapter --> Cache[Bounded endpoint metadata cache]
    Cache -->|Miss or expiry: endpoint GET| OR
    Adapter --> Commit[Validate and commit decision]
    Commit --> API
    API --> UI
    CLI[Standalone smoke CLI] --> Adapter
    Adapter -->|Completion POST through lifespan-owned pool| OR[OpenRouter]
    OR -->|One native call or Planner envelope| Adapter
    Adapter -->|Validated decision and diagnostics| CLI
    Shared[Canonical PlannerInput, PlannerOutput, and Tools Catalog] --> Store
    Shared --> Builder
    Shared --> Adapter
```

## Data Contracts

- PlannerInput contains `user_request`, `chat_history`, `state`, `tools_catalog`, `tools_history`, and `experiment`.
- State contains `version` and `tasks`. The backend assigns task IDs, keeps each original request ID, and derives typed slots, required and missing slots, clarification target, lifecycle status, and task state version.
- The model-facing proposal uses `START`, `CONTINUE`, `CORRECT`, `CANCEL`, or `RESPOND` with sparse slots. Resolve an ID-free follow-up only when exactly one eligible open task matches. Keep new tasks separate. The backend derives the internal `understanding`, `entities`, `state_update`, and `decision` envelope. Ground transfer methods in destination evidence and let the backend calculate completeness and the next decision.
- Centralize slot requirements and conditional rules in `app/task_policy.py`. Keep user-mentioned references verbatim and unresolved values as JSON null. Require semantic completeness before selection. Treat `READY` as semantic completeness only.
- Keep amount interpretation narrow and evidence-based in `app/amount_policy.py`. Separate missing amount components from ambiguous scale. Keep the same task and raw amount on a scale or unit clarification. `20 تومن` preserves the number and unit and requires a scale clarification. Its alternatives never grant execution or banking verification.
- Each history record contains `request_id`, `text`, and ordered `tool_calls`. Each call contains `call_id`, `step`, `tool`, `arguments`, `status`, and `result`. Steps start at 1 per request.
- Planner history is filtered by the current request ID. The full history is stored per session and returned separately as `full_tools_history` for inspection.
- Chat History contains at most three prior individual messages and excludes both messages of the current turn. The full transcript is kept separately.
- Before inference, the staged context contains the new request, prior State and chat, and an empty current call list. The frontend displays the committed snapshot.
- Social and unsupported turns keep State unchanged. Collecting tasks have no call. A selected call has a null result. Provider or proposal failures leave the transcript, State, history, and previous inspection intact.

## Current Banking Tools

`balance`, `installment_payment`, and `money_transfer` are catalog entries used for semantic selection and argument extraction. Preserve original Persian wording and amounts. The active path applies the validated decision without running a banking tool.

Identify the current intent before checking slot completeness. A supported banking request needs a typed task proposal even when all slots are missing. Ask about an applicable missing slot using a backend template. Use the farewell identifier only for a real farewell. Prior assistant tool names and selected tasks record selections without execution. Evaluate semantic accuracy separately from schema validity and keep test prompts distinct from few-shot examples.

## Repository Structure

| Path | Responsibility |
| --- | --- |
| `app/main.py` | Request handlers, response assembly, static serving |
| `app/contracts.py` | Pydantic API, task, slot, and history contracts |
| `app/task_policy.py` | Backend slot requirements, evidence checks, and staged task transitions |
| `app/state.py` | Atomic turn updates and history management |
| `app/context_builder.py` | Read-only Planner context construction |
| `app/rule_based_processor.py` | Temporary selection and extraction |
| `app/tools_catalog.py` | Three provider-independent tool definitions and generated parameter schemas |
| `app/openrouter_smoke.py`, `scripts/smoke_test_openrouter.py` | Isolated OpenRouter adapters, transport, and synthetic smoke CLI |
| `app/ollama.py`, `scripts/smoke_test_ollama.py` | Loopback-only native Ollama adapter and synthetic smoke CLI |
| `static/` | HTML, CSS, browser JavaScript, and local Shabnam assets |
| `tests/` | Contract, processor, store, context, API, and Chrome regression tests |
| `requirements.txt`, `README.md` | Dependencies, setup, and usage examples |

## Coding Conventions

V2 lives in `app/v2/` alongside the active V1 playground. Use [the V2 architecture specification](docs/architecture/NIUSHA_ARCHITECTURE_V2.md) for V2 work. Keep `contracts`, `intelligence`, and `context` provider-independent. Generate the seven native tool definitions from the strict tool input models in `tools.py`. Keep trusted execution arguments in `banking.py`, lifecycle and confirmation binding in `state.py`, and abstract workflow and storage boundaries in `workflows.py` and `storage.py`.

Omitted or null model inputs supply no new value, and amendments require a non-null editable field. The backend owns customer identity, task/revision binding, confirmation, and execution. Keep call processing, tool result, task lifecycle, and banking outcome separate. V2.1 tool declarations remain non-executable. Keep V1 wiring intact.

V2.2 adds the internal `BankingService` protocol and synthetic simulator in `app/v2/banking*.py`. Keep banking data independent of agent State. Writes require a trusted customer/session-bound execution grant and revalidate inside the same atomic store boundary as postings and idempotency. Treat post-commit timeout as unknown until an authorized lookup confirms the outcome. Keep reset developer-only and separate from conversation reset. All fixtures, limits, fees, and settlement behavior are synthetic. Agent workflows, runtime dispatch, provider integration, and V2 activation remain deferred.

Use Python 3.12, typed Pydantic v2 contracts, and explicit validation for tool-specific shapes. Keep request handling, mutation, processing, and context reads separate. Represent missing positions as null and preserve original Persian Unicode and whitespace. Keep IDs unique and scope all reads and writes to the selected session. Render API text using DOM text APIs, preserve stable response contracts, and keep inspector metadata out of copied PlannerInput.

## Testing and Verification

Run from the repository root in PowerShell.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

For browser regressions, use installed Chrome and install Playwright in the same environment.

```powershell
.\.venv\Scripts\python.exe -m pip install playwright
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider tests/test_browser.py
```

Execute applicable tests after changes. Report actual results and identify skipped checks, limitations, and unverified assumptions.

Keep normal tests offline with mocked HTTP transport and synthetic keys. A live smoke run is explicit and defaults to a single inference.

## External Provider Configuration

Use a single configured Planner model. The local model is Qwen3 4B. Ollama supports native and schema-constrained structured output. Keep its model-facing schema compact and check action-field compatibility, slot ownership, and completeness in the backend. Render clarification wording in the backend and discard optional model wording after protected-text checks. Few-shot examples stay in the trusted system prompt. The current user message stays last, with earlier chat roles preserved. The benchmark and smoke paths require an explicit manual invocation.

Ollama structured mode uses closed semantic alternatives from `app/structured_proposal.py`. Both providers use semantic JSON for follow-ups. A native function submission proposes a new task and the backend controls progression. Verify grammar support on the installed local daemon before drawing runtime conclusions.

The opt-in Ollama `p2.1` profile uses the versioned prompt in `app/ollama_prompts.py`, including its embedded examples. It uses compact context with a semantic extraction catalog, preserves prior chat order, and omits the thinking flag. The evaluated profile uses `OLLAMA_OUTPUT_MODE=json` with `qwen3:4b-instruct-2507-q4_K_M`. `OLLAMA_FEW_SHOT` only controls legacy appended examples. JSON generation and schema-constrained generation share strict backend validation. For P2.1 amount grounding, accept an exact source span first, then recover a unique digit-equivalent span from the current message. Keep the original model proposal separate from the grounded evidence.

`LLM_CONTEXT_MODE=full` preserves the existing wire context. `compact` projects semantic information from the same canonical PlannerInput. Inspect the actual model-facing projection separately. Keep local attempted-decision diagnostics separate from the committed proposal and never persist a failed turn into canonical State or history. Bound diagnostic slot values to allowlisted categories or safe verbatim user spans.

Use the standalone Ollama CLI's `--diagnose-balance` mode for the fixed synthetic three-tool versus balance-only comparison. Native response inspection requires explicit `--inspect-native` and remains terminal-only. Exclude thinking and credentials. Keep the full tool catalog and strict native-call validation in the interactive app, and report only safe failure categories there.

Select `openrouter` (default) or `ollama` explicitly with `LLM_PROVIDER`. Local Ollama accepts only a literal HTTP loopback origin, an installed local model tag, and `LLM_DATA_COLLECTION=deny`. Verify the model inventory before chat, reject remote aliases and redirects, and send no credentials. Use the lifespan-owned pool and native tool definitions. Qwen3 thinking is disabled by default. Keep reported metrics separate from Planner contracts and preserve Persian values and JSON null. For manual synthetic verification run `.\.venv\Scripts\python.exe -m scripts.smoke_test_ollama --all`. Keep ordinary tests offline.

Use the variables documented in `.env.example`. Process environment values take precedence over untracked local `.env`. Keep credentials out of source, logs, frontend payloads, test fixtures, and diagnostics. Preserve Git exclusions and never display authorization headers or provider reasoning.

Reuse `LLM_TIMEOUT_SECONDS` for Ollama. The default is 30 seconds, and the local development example is 120. Record the effective HTTPX connect, read, pool, and write limits and the request stage on timeout. Report request lengths and configured budgets separately from provider-measured token counts. Timeout diagnostics contain no raw payloads and failed turns publish no session changes.

Use only explicit `:free` OpenRouter model IDs with verified zero pricing and compatible endpoint parameters. Keep strict parameter and privacy routing, zero pricing caps, and disabled model fallback, provider fallback, and SDK retries. Stop when those conditions cannot be met. Send typed slot schemas as native function definitions. Accept one native proposal or a strict JSON envelope. Keep all provider inputs synthetic. The OpenRouter setup is a development PoC.

Require native tools, automatic tool choice, temperature, and max-token support. Pin the request to the endpoint checked by preflight. Send `parallel_tool_calls: false` only when that endpoint advertises support and report omission otherwise. Enforce the single-call limit in the system prompt and reject multiple calls during output validation.

Phase 05.2.1 verified that the Gemma free endpoint passes preflight with the optional parameter omitted. The single live balance attempt returned HTTP 429, so successful native tool output remains unverified.

Allowlist provider error diagnostics. Record HTTP status, sanitized message, error code, reported limit source, provider name, request ID, and the documented rate-limit headers when available. Exclude raw bodies, arbitrary headers, credentials, and reasoning. Use the reported source for diagnosis and leave missing fields unspecified. Model changes go through the explicit `LLM_MODEL` configuration and the same free-route checks.

`LLM_DATA_COLLECTION` defaults to `deny`. Interactive `allow` requires `LLM_SYNTHETIC_DEVELOPMENT_MODE=true` and explicit per-session acknowledgement enforced by the backend. Reset clears acknowledgement. Show the persistent Persian warning and reject obvious sensitive identifiers. Input checks are limited and users must supply only synthetic, non-confidential data. Standalone `allow` remains limited to built-in smoke cases. The provider may retain or train on inputs. Carry the validated policy from preflight into routing and respect account and workspace restrictions.

## Financial Safety

The opt-in Ollama P2.2 lifecycle requires a backend-rendered operation summary and explicit approval before simulating a transfer or installment payment. Bind approval to the pending task revision and validated slots. Corrections invalidate prior approval, cancellation closes the task, and completed or failed tasks cannot execute again. Keep simulation local, record results as `SIMULATED`, and preserve selection-only behavior for other profiles and providers.

P2.3 retains the confirmation lifecycle and uses versioned transfer slots for amount, recipient, method, and optional source. Ground method enums in the current message and retain source spans in Planner Output entities. Do not migrate recipient categories into payment methods. For choice-or-text replies, the backend defines options and the frontend submits the displayed label through the ordinary message pipeline.

P2.4 uses the simplified slot model to generate the active canonical transfer catalog. Recover amount evidence only through a unique exact or approved equivalent span, preserve its original text and offsets, and normalize that original evidence before commit. Keep ungrounded values out of ordinary diagnostics. Context-bound colloquial approval still requires a valid CONFIRM proposal and independent whole-message, summary, and revision checks.

P2.5.1 is the opt-in Qwen2.5 14B Instruct JSON profile. Keep its exact prompt and map raw method phrases to operational enums only after proving explicit selection. Validate proposal structure and task binding before considering recovery. Recovery can discard one unsupported or ungrounded extra method on an eligible transfer START or CONTINUE during data collection. Revalidate the filtered proposal, preserve atomicity, and prevent same-turn confirmation or execution. Keep raw proposal inspection screened and limited to acknowledged synthetic loopback use.

Fresh START recovery accepts a recognized command at a token boundary at the end of the message, or before a bounded destination ending in the proposed recipient. This guard controls partial acceptance only. Keep explicit method selection and downstream evidence validation independent of it.

Reconcile P2.5.1 amount-only CORRECT to CONTINUE only for a grounded whole-message selection of an offered amount scale. Verify the latest committed clarification, task identity, task revision, original digit, currency, and selected scale. Revalidate a separate proposal and keep reconciliation independent of partial-method recovery and execution.

Use synthetic development data. The playground must avoid real banking API calls, financial transactions, collection or storage of banking credentials, and fabricated balances or transaction results. Any future financial execution requires trusted authorization and appropriate safeguards.

## Performance Baseline

The app loads configuration at creation. FastAPI's lifespan owns and closes one HTTP pool and SDK client per app. Sync calls run in worker threads outside the session lock. The standalone path closes its own clients. Cache one technical endpoint record per immutable runtime configuration using `LLM_PROVIDER_METADATA_TTL_SECONDS` (default 300, zero disables). Serialize cold refreshes, recheck route eligibility on hits, discard expired records on failed refresh, and invalidate the used record on compatibility or pricing errors without retrying. Keep credentials and request, response, and banking data out of the cache. Preserve request-level routing, free pricing, and privacy controls on every completion.

Report cold GET and POST attempts separately from warm POST-only calls. Report absent network timing as null on a hit, and keep startup costs outside message timings. A shared client flag describes pool use. It does not establish socket reuse. README defines measurements and the manual cold, warm, expired, and disabled-cache comparison.

Report reasoning tokens only when supplied in completion usage details. Exclude reasoning traces. Reject textual null placeholders in task evidence. Compare repeated live baseline measurements manually before choosing the next optimization.

`LLM_REASONING_ENABLED=true` or `false` sends an explicit OpenRouter reasoning request only on an eligible route. Omission keeps provider defaults. Advertised support does not establish that the route honors disabling. Report nonzero reasoning tokens after a disable request. Keep reasoning exclusion distinct from disabling. For validation diagnostics, emit bounded names, stable codes, and Pydantic locations without input values. Use the finish reason as evidence of truncation and track the token budget separately. Benchmark enabled and disabled modes in fresh sessions while holding the model, context, and token budget constant.

## Git Workflow

Inspect existing changes before editing and preserve unrelated user work. Create commits and push only with explicit approval.

## Current Development Status

Phase 06.3 integrates the P2.1 Ollama profile for one Qwen3 4B Instruct inference per turn. The backend resolves tasks, calculates pending fields, and derives the next decision. Rejected attempts are visible separately from committed turns. General Persian word-number normalization, BIO datasets, broader dialogue resolution, and banking execution are deferred. The standalone experimental results are separate from playground runtime verification.

## Documentation Maintenance

Assemble the V2 tools through `tool_composition.build_tool_registry(bank)` with an injected `BankingService`. The four banking tools delegate to the workflows in `business_workflows.py`. Task update, cancellation, and confirmation tools delegate using an explicitly bound task. `reference_resolution.py` resolves exact IDs and scoped aliases. `amount_normalization.py` preserves raw numeric evidence and requires clarification of ambiguous scale.

Keep workflow preparation read-only and return typed results with detached proposed task transitions. An amendment invalidates preparation and revalidates the affected inputs. Cancellation is limited to eligible unexecuted tasks. Preserve idempotency and reconciliation handling. Keep V2 disconnected from V1 until explicitly directed.

V2.4 composes an injected provider, bank and registry in `app/v2/runtime.py`. Use `memory_stores.py` for owner-scoped session coordination, atomic agent-state/history publication and privileged attempt traces. Keep `task_manager.py` responsible for preflight and revision-aware task transitions. Require explicit references for ambiguous tasks. Keep `response_generator.py` deterministic for verified banking results and suppress mixed model answer text.

Require trusted ingress presentation binding and independent verified approval before issuing execution grants. Publish the consumed confirmation and stable execution correlation before a banking write. Preserve verified banking outcomes across agent publication failures and reconcile by read-only lookup with no extra inference. Keep session coordination, idempotency and reconciliation claims scoped to the process-local stores.

V2.5 adds the explicitly composed loopback `OllamaProvider` in `app/v2/ollama_provider.py`, the versioned behavioral prompt in `system_prompt.py`, and a bounded raw-span guard in `semantic_validation.py`. Use metadata-only capability discovery explicitly, keep advertisements separate from observed local behavior, and preserve registry JSON Schemas on the single non-streaming native chat request. Keep prior chat chronological, context data outside the trusted system prompt, and current user text last. Preserve the approval and independent semantic gates. The raw-span guard cannot authorize confirmation.

V2.6 exposes the isolated loopback Playground at `/v2` when `NIUSHA_V2_ENABLED=true`. Its lifespan owns the provider, simulator, and runtime. Keep local readiness discovery explicit and use the cookie-bound synthetic session. Option clicks and complete typed confirmation phrases must both pass through `AgentRuntime.process` once. Preserve task-revision and presentation binding, field evidence, independent approval, and execution revalidation. Never derive authorization from the model call or an arbitrary client object.

Enable exact transport-body capture only with `NIUSHA_V2_CAPTURE=true` for synthetic local use. Keep captures paired, bounded, transient, and separate from ordinary responses and headers. Keep reset conversation-only and reconcile unresolved financial outcomes before reset. Preserve the V1 path and defer local runtime verification to V2.7.

V2.7.1 defaults to `qwen3:4b-instruct-2507-q4_K_M`. Select another explicit local tag with `NIUSHA_V2_MODEL`, independently of V1's `LLM_MODEL`. Keep installation and native tool behavior separate from configuration. The five model-facing inputs are `user_request`, `chat_history`, `state`, `tools_catalog`, and `tools_history`. Retain `experiment` internally and omit it from provider input and the model-facing Inspector. Project only the current bound choice as `state.selected_interaction`. A confirmation projection contains only the task ID and field. Preserve all server-side evidence and authorization checks.

V2.7.2 scopes Studio styling to `static/v2.css`. Render by attempt and call correlation, preserve omissions and explicit nulls in argument comparisons, and keep raw capture unmodified. Keep current Mock Banking Data on the existing read-only endpoint. Use authorized account balances for card displays and label differences between refreshes as observed snapshot changes.

V2.7.3.1 directs the model to call registered tools for supported banking requests even with missing information, include explicit user-provided arguments, and omit accompanying text on tool turns. Keep clarification and banking responses runtime-owned. Record the exact prompt and its version per attempt. Prompt effectiveness remains unverified.

V2.7.3.3 stages Playground argument evidence before ordinary collection. Omit unresolved candidates from workflow input and retain the original proposal in the trace. Keep stale choices, amendments, task binding, and approval checks strict. Require grounded prepared terms before publishing a confirmation. Resolve account aliases only within scoped candidates and keep execution safeguards independent of collection.

Use the original banking tool for pending answers, offered choices, and corrections to an editable task. Preserve bound interaction mismatch rejection and independent authorization.

V2.7.3.5 keeps actionable task IDs in projected State and separates collected values from pending fields. Preserve scoped selected interaction details and mask confirmation codes only in historical chat. Project Tools History as compact outcomes without correlation IDs or superseded questions. Keep complete stored records accessible separately in authorized diagnostics. An incorrect model-supplied task ID still fails preflight.

V2.7.4 permits outbound V2 Ollama calls to the exact approved internal origin `http://192.168.250.223:11434` or literal HTTP loopback through `NIUSHA_V2_BASE_URL`. Browser access defaults to loopback. The synthetic LAN demo requires explicit `NIUSHA_V2_ALLOW_LAN=true`, a client CIDR list, and a Host allowlist. Keep full diagnostics and exports on loopback and disable exact capture during LAN mode. Internal provider requests omit CPU and GPU overrides, use server-default thinking, and carry synthetic data only. Reject redirects, proxy inheritance, and cloud-delegated models. The explicitly enabled V2 exact capture may include the raw thinking field from either allowed origin. Keep it out of adapted replies and ordinary diagnostics.

V2.7.5.1 resolves existing grounded banking references with exact IDs, scoped labels and domain aliases, and bounded candidate-derived Persian possessives for eligible account, card, and loan references. Keep typed arguments and original evidence intact. Deduplicate by authoritative identity, keep restricted matches in ambiguity checks, and retain existing eligibility checks for options and banking access. Keep structured resolution diagnostics separate from proposed and validated arguments.

V2.7.5.2.1 adds scoped short-label matching only under an explicit account or card type. Qualify recipient names only when authoritative destination metadata supports the qualifier. Keep unsupported qualifiers unresolved, preserve original evidence, and never infer a transfer rail from destination wording.

V2.7.5.1.2 fixes the V2 input profile at startup via `NIUSHA_V2_INPUT_PROFILE`. Default to `compact`, which transmits four inputs and strips generated titles and null defaults from copies of the native schemas. `no_history` keeps full schemas with the same four inputs. `full` retains the previous five-input baseline. Preserve authoritative input models and stored Tools History. Report exact captured request bytes separately from provider-reported tokens.

Keep exact Ollama capture limited to direct loopback development for both submission and read. Exclude forwarded requests and remote providers. Production embeddings must disable this feature with `create_app(local_development=False)`. Capture only the serialized chat request body and assistant message content. Exclude headers, environment secrets, separate thinking fields, and unrestricted provider payloads. Keep replay manual and performed against loopback only.

The LLM Input / Output inspector pairs the latest attempt's exact request and assistant text under one request ID without acknowledgement or content screening. Capture assistant text before proposal parsing. Keep ordinary input checks and the separately acknowledged, screened historical trace API intact. Historical traces retain at most 12 attempts per session with a 32 KiB cap per section. Both views read stored observations without inference, and reset clears them.

Review and update this guide whenever architecture, data contracts, development commands, or project conventions change. Keep it focused on persistent instructions. Use README for setup, usage, and examples.

V2.7.5.2.2-B keeps financial stage observations in per-request traces. Record the last completed stage, a bounded failure stage and category, banking outcome, and final Agent State publication separately. Trace explicit reconciliation under its own request ID and link it to the prior confirmation only after owner-scoped correlation. Keep private keys and confirmation identifiers out of structured Inspector data. Keep exact transport capture on its existing path. Never use traces as authority for a financial outcome, grant, retry, or additional inference.

V2.7.5.2.2-C initializes Hazm 0.12.1 once per enabled process using packaged resources. Keep imports and initialization off the V1 path and report a V2 readiness failure if initialization fails. Use bounded Persian comparisons only to ground already-proposed banking references against customer-scoped candidates. Keep original evidence slices and offsets, omit unresolved proposals during ordinary collection, and retain the strict paths for bound choices and amendments. Keep monetary evidence, identifiers, recipients, transfer methods, and financial authorization under their existing policies.

V2.7.5.2.2-C.1 supports bounded possessive and colloquial marker combinations for scoped source labels. Keep generic and missing balance references separate from grounded unmatched references, and preserve ambiguity and banking eligibility checks. The normal primary-customer fixture has one card per main, salary, and savings account. Card balances come from their linked accounts, and the account total is 1,170,000,000 rial.

V2.7.5.2.2-D validates only the proposed transfer enum using bounded terminology, clause cues, an eligible pending-task reply, or a bound interaction. Keep raw phrase offsets, omit unsupported ordinary method proposals, and retain independently grounded values. Block preparation when unresolved method evidence would otherwise reuse an established rail and require an explicit reaffirmation or amendment. Preserve independent financial authorization and execution.

V2.7.5.2.2-E uses the exact answer-only phrase `در حال حاضر این درخواست پشتیبانی نمی‌شود.` for unsupported capabilities identified by Intelligence. Phase A.1 replaces the legacy conversational clause matcher with typed conversation results. Trusted selections that remain unprocessed retain their task and options. Record response policy and suppression reasons separately from the original model answer.

V2.7.6.0 uses parameter-specific semantic extraction descriptions generated from the existing typed tool declarations. Preserve protected wording and identifiers, omit unresolved optional arguments, and retain exact trusted selection values. Current balance is separate from transaction retrieval. Use the original banking tool to start or continue incomplete tasks. Treat proposed references as evidence candidates and keep authoritative identity resolution and authorization in the Backend. Evaluate the native proposal separately from Backend grounding and model accuracy.

V2.7.6.0.1 forwards structurally valid ordinary balance source references to the customer-scoped resolver after a lexical miss. Preserve explicit source contradictions, unique resolution, ownership, and banking eligibility. Record semantic acceptance separately from observed evidence and never synthesize a span. Keep amendments, trusted choices, financial arguments, and independent authorization under their existing strict checks.

V2.7.6.0.2 composes typed short balance aliases with bounded possessive and colloquial forms derived from authoritative labels. Keep exact IDs first, collect textual collisions across identities before choosing, and use Hazm only to check a candidate-matched detached compound. Keep the salary account's `حساب حقوقی` alias scoped to balance lookups. Preserve protected and financial reference policies, ownership, and banking eligibility.

V2.7.6.0.3-A keeps unregistered recipient collection on the bound transfer task. Preserve the original grounded recipient and earlier collected fields. Reuse the recipient parameter for exact synthetic details while collection is pending, and keep the detail status separate from a resolved banking identity. Never create a beneficiary, publish a confirmation, or execute for an unverified destination. Keep saved-recipient resolution and independent financial authorization in place.

V2.7.6.0.4-A configures the V2 output budget with `NIUSHA_V2_MAX_TOKENS` at startup. Default to 512 and require a positive signed 32-bit decimal integer. Keep V1's budget independent, expose the effective Ollama `num_predict` in the Inspector, and continue to reject incomplete generations without retries or budget escalation.

V2.7.6.0.4-B preserves the request, owner, task, revision, continuation tool, pending field, and current choice binding before checking a proposed value. Compare references against the same scoped candidates as the workflow and compare only unambiguous equal-rial amounts. Canonicalize only an accepted selected field, retain the raw proposal, and record the actual server-issued choice as evidence. Keep confirmation, cancellation, and additional financial arguments under their existing safeguards.

V2.7.6.0.4-C reuses the same field-aware comparison for evidenced arguments on the bound task. Canonicalize equivalent non-pending repetitions before semantic validation and workflow dispatch. Preserve the stored value and original evidence, keep raw model arguments intact, and show per-field outcomes in the Inspector. Preserve method reaffirmation and use the explicit amendment path for changes. Equivalence carries no financial authority.

V2.7.6.0.4-D uses a single transfer funding-type policy for workflow resolution, trusted choices, and the simulator. Card-to-card requires an eligible card linked to an eligible account. PAYA, SATNA, and internal transfer require an eligible account. Changes across funding types retire the existing funding choice and prepared terms. Check the simulator's configured amount limit before funding collection and again at quote and execution. Keep recoverable over-limit tasks open for explicit amendments. Render verified business errors in Persian and keep uncertain outcomes on the reconciliation path. The destination model retains its existing rail limitations.

V2.7.6.0.5-A defaults the V2 page to Presentation Mode. Keep the mode switch local to the DOM and preserve the current session, composer, pending actions, and Inspector trace. Remove technical identifiers from conversation display only. Submit the original action label and token, and keep the exact live typed-confirmation phrase available under disclosure. Use only a matching task revision and presentation for structured financial display values. Keep V1 assets separate.

V2.7.6.0.5-C separates a registered beneficiary from its synthetic destination references. Preserve explicit account and card qualifiers and keep rail selection independent. Bind the exact destination and settlement to prepared transfer terms and revalidate them inside the simulator. Keep unregistered details unverified. Group cards by account in Mock Banking Data and count balances only from accounts. Preserve the existing typed approval, automatic reconciliation, and verified receipt paths.

V2.7.6.0.6-A registers `loan_inquiry` as a read-only tool through the existing executable hierarchy. Read loans and installments in one owner-scoped simulator snapshot. Use recorded loan debt and installment status, and choose the earliest due unpaid installment even if its due date has passed. Keep inquiry clarification in the ordinary task lifecycle and keep it outside financial preparation, confirmation, execution, and reconciliation. Retain the single-inference contract and render verified results in the backend.

V2.7.6.0.6-B shares bounded Persian span grounding across applicable V2 funding, loan, and scoped installment references. Require authorized candidate aliases for morphological evidence and keep ambiguous identities for clarification. Store the original evidence and preserve attempt offsets and comparison operations. Treat installment ordinal aliases as loan-scoped data and retain exact amount, date, recipient, and protected identifier rules. Grounding does not authorize payment.

V2.7.6.0.6-D extends the existing balance read with single, total, and itemized modes. Aggregate one customer-scoped snapshot by unique underlying account ID, retaining resource counts and disclosing excluded sources. Keep failed-turn display out of committed chat and report provider completion evidence without inferring token exhaustion from the error code.

V2.7.6.0.6-E projects recent banking references from successful committed tool results within the existing session. Keep reference history separate from actionable tasks and financial approval. Ground only explicitly requested contextual arguments and verify current type, role, ownership, and eligibility before using a canonical value. Preserve the current expression and originating committed request separately.

Destination registration UX (synthetic simulator, stage 1): the current registration workflow supports owner-scoped synthetic destinations after bound consent and numeric entry. `SimulatorPolicy.strict_destination_validation` defaults to false for development only; keep the strict format implementation available for reactivation. Length hints are advisory (card 16 digits, simulated account 10 digits, Iranian IBAN 24 digits after IR). Keep numeric normalization, masking, duplicate prevention, customer ownership, task/revision binding, and independent transfer authorization. `CHANGE_DESTINATION_TYPE` is a server-issued recipient selection; it reopens the type menu without creating a task or registering a destination. Preserve amount and recipient, and invalidate incompatible transfer method and funding evidence only when the user selects an incompatible new type. Do not treat relaxed simulator input as real-bank verification.

Destination registration UX (stage 2): after accepted registration consent, use the established transfer rail to enter identifier collection directly (card-to-card: card; PAYA/SATNA: honor a compatible explicit destination qualifier, otherwise IBAN by default; account still available through change type). With no established rail, offer the type menu. Never infer a rail from a name or raw text in the workflow. Preserve the explicit change-type menu and invalidate incompatible funding/rail only after a new type is selected. Project the canonical masked destination-entry message without any digits into the current model request and user chat history. Keep the masked display, bound DESTINATION_INPUT token, raw identifier confinement, sensitive-output rejection, independent evidence and financial confirmation unchanged.
