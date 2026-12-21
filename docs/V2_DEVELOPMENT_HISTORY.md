# Historical V2 development notes

These notes document earlier phases, not current setup or requirements. References to V1 coexistence, older tools, contracts, configuration and implementation status are historical. See the root README and AGENTS for the active architecture.

### V2.1 foundation

The active playground still runs V1. The parallel V2 package lives in `app/v2/` and uses the [approved architecture](architecture/NIUSHA_ARCHITECTURE_V2.md). V2.1 supplies contracts and declaration infrastructure. There is no V2 endpoint, provider adapter, simulator, executable workflow, or runtime dispatcher in this phase.

| V2 module | Responsibility |
| --- | --- |
| `contracts.py` | Trusted request scope, agent messages, choices, and public error categories |
| `intelligence.py`, `context.py` | Six-field logical context, provider-independent requests, optional answer plus native calls, and provider protocol |
| `tools.py` | Strict model arguments, generated definitions, registry, and typed tool results |
| `state.py`, `banking.py` | Task and session versions, focus, confirmation binding, trusted execution arguments, and financial outcomes |
| `workflows.py`, `storage.py` | Workflow capabilities, version-aware state boundary, history records, and local trace interface |

The current V2 registry contains seven tool declarations.

| Tool | Model inputs |
| --- | --- |
| `balance` | Optional `task_id`, `query_type`, `source_type`, `source_reference` |
| `money_transfer` | Optional `task_id`, raw `amount`, `recipient`, `transfer_method`, `source` |
| `installment_payment` | Optional `task_id`, `loan_reference`, `installment_reference`, `source_reference` |
| `loan_inquiry` | Optional `task_id`, `query_type`, `loan_reference`, `installment_status`, `installment_reference` |
| `confirm_task` | Required `task_id` |
| `cancel_task` | Required `task_id` |
| `conversation` | Required `type`, one of `GREETING`, `FAREWELL`, `GRATITUDE`, `INTRODUCTION`, `CAPABILITIES` |

For optional banking inputs, omission and null supply no new value. Amendment values must be non-null. The runtime chooses the amendment schema from the target task and rejects a field supplied in both `changes` and `restore`. Balance source types are `account` and `card`. Transfer rails are `CARD_TO_CARD`, `PAYA`, `SATNA`, and `INTERNAL_TRANSFER`. The model supplies raw references and amount text. The backend supplies customer identity, resolved banking IDs, integer-rial execution arguments, operation snapshots, and approval evidence.

Tool result status, call processing status, task status, and financial outcome are separate. `RECONCILIATION_REQUIRED` represents a pending or unknown financial outcome in the tool envelope. An accepted `confirm_task` proposal still needs independent authorization. Concrete agent store behavior, enum evidence, written-number coverage, native schema compatibility, confirmation policies, and the explicit V2 activation mechanism remain open.

### V2.2 banking simulator

`app/v2/banking.py` defines the internal `BankingService` protocol, reuses the V2.1 prepared operation and outcome contracts, and adds a separate `AuthorizedExecution` grant. Future trusted workflow code can list accounts, cards, recipients, loans, and installments, look up account or card balances and transaction outcomes, validate transfer and installment inputs, quote transfer fees, and execute synthetic writes. Writes consume a matching customer- and session-bound grant supplied after independent approval. A prepared operation alone cannot execute. V1, model-facing tools, and public HTTP routes have no connection to this service.

`banking_models.py` holds the synthetic entities, postings, and policy. `banking_fixtures.py` seeds two independent customers. The primary customer has 250,000,000, 120,000,000, and 800,000,000 rials across the main, salary, and savings accounts. The main and secondary cards share the main account. Ali has a saved internal destination at the second customer's account. Maryam and Reza have modeled external destinations. The marriage and housing loans carry 1,200,000,000 and 4,500,000,000 rials of unpaid principal. A seeded receipt backs the historical paid installment. The listed opening balances are snapshots after seed history. Fixture modes cover low funds, duplicate names, restricted access, service failure, and pre- or post-commit timeout.

All money uses integer rials. Available balance is the posted balance on active accounts, without holds or overdraft. A supplied source card must be active and linked to the authorized debit account. Transfers debit principal plus fees, then credit the internal account or the external settlement ledger and any fee clearing. External settlement is a synthetic posting only. PAYA and SATNA use immediate synthetic postings. Installment payments debit the source, credit loan clearing, mark the installment paid with a receipt, and reduce debt by the full principal-only amount. Payments have zero fee and close a loan when its debt reaches zero.

| Method | Demo amount limit (rial) | Demo fee (rial) |
| --- | ---: | ---: |
| `CARD_TO_CARD` | 100,000,000 | 10,000 |
| `PAYA` | 500,000,000 | 20,000 |
| `SATNA` | 1,000,000,000 | 50,000 |
| `INTERNAL_TRANSFER` | 1,000,000,000 | 0 |

These limits and fees are artificial, configurable per-method values. Internal transfer requires a saved internal destination. Missing and foreign private resources share one error code. Internal credits can reach another customer through an authorized saved destination without granting access to that customer's account.

`banking_store.py` owns detached in-memory snapshots. `banking_simulator.py` rechecks funds, limits, fees, and installment status inside a single store lock. A validated draft publishes accounts, debt, installments, receipts, postings, and idempotency together. Replays with the same customer, key, and operation return the recorded result. A conflicting key or a second key for the same operation is rejected. Paid status independently prevents duplicate installment debits. A known pre-commit failure can retain an idempotency outcome with no financial changes. A post-commit timeout initially returns `UNKNOWN`. An authorized status lookup by key, transaction, or reconciliation ID returns the recorded outcome. There are no automatic retries.

For development, construct `BankingDataStore(make_bank_seed(...))` and pass it to `BankingSimulator`, or use `BankingSimulator.from_scenario(...)`. The store's developer-only reset restores the seed and clears later receipts and idempotency records. Restart loses in-memory changes. This synchronization applies only to instances sharing one store in one process.

### V2.3 concrete tools and workflows

`app/v2/tool_composition.py` registers typed tools through `build_tool_registry(bank)`. Each banking tool starts a task or uses the exact editable task ID to fill or replace parameters, reuse an exact value from `state_changes`, or request field alternatives with `clarify`. `cancel_task` and `confirm_task` delegate through a trusted, explicitly bound task.

`reference_resolution.py` checks exact IDs first, then compares normalized aliases among records visible to the customer. Ambiguous references return bounded choices. `amount_normalization.py` preserves the raw amount, accepts numeric Latin, Persian, and Arabic-Indic digits, and converts explicit supported units and scales to integer rials. Colloquial amounts such as `20 تومن` require scale clarification. General written numbers and fuzzy matching are deferred.

Balance reads authorized records directly. Transfers and installments validate inputs and return a prepared summary without changing the simulator ledger. Execution requires a runtime-issued confirmation bound to the task, revision, and operation, plus verified approval and a matching execution grant. The simulator revalidates execution constraints and recognizes matching idempotent replays. Unknown outcomes require reconciliation. Amendments clear previous preparation and revalidate. Cancellation applies to eligible unexecuted tasks.

Workflows return typed results, the expected task revision, and detached proposed transitions. V2.3 is source-only and has no active application route.

### V2.4 Agent Runtime

`app/v2/runtime.py` exposes `build_runtime(provider, bank, model=...)` and `AgentRuntime.process(request, trusted_request_context)`. Composition accepts an explicit registry, stores, clock, semantic validator, approval verifier, and response renderer. The host must provision the session with trusted customer/session identity through `runtime.stores.create(context)`. There is no live provider or V2 application route.

`memory_stores.py` coordinates one admitted turn per session at a time. Different sessions can progress independently and can share a synthetic bank. State, visible chat, tool records, and successful request responses publish through one version-checked boundary. Task revisions advance on material transitions. Repeated request IDs are scoped to the session and reuse committed responses or return an already-attempted error. In-memory request identities, locks, traces, and checkpoints are process-local and have no crash durability or retention policy.

The runtime projects the six logical context fields from the current message, scoped state, committed chat/tool history, and registered catalog. The initial projection uses up to six recent chat and tool records and may evolve independently of provider transport. It performs one inference and preflights the complete model batch. `task_manager.py` binds explicit task references and requires clarification for a reference-free call with an existing editable task of the same tool. A batch can create independent same-tool tasks from a snapshot without such tasks. Duplicate call IDs and multiple operations targeting one task are rejected. Invalid calls block financial writes while other eligible calls can proceed. Failure to clarify an independent task does not trigger another inference. Task focus points to the last committed clarification and grants no authority.

Financial preparation publishes the summary with a message ID and one reference per confirmation. A host must bind a reply to that earlier message at ingress, disambiguate a message presenting several confirmations, and independently verify explicit approval for the selected summary. Client references and model calls provide correlation only. Execution requires both the approval verifier and an independent semantic validator for the prepared terms. The runtime checks current material terms and publishes a consumed-confirmation checkpoint before dispatching the authorized write. A changed quote requires a fresh summary. The confirmation ID is the stable idempotency key. An unresolved write remains blocked from repeat execution and can be checked with the owner-scoped internal `reconcile(context, task_id)` lookup. A banking success followed by failed agent publication remains a success requiring reconciliation. The bank and agent stores have separate commit boundaries.

`response_generator.py` gives verified tool results and backend errors precedence. For answer-only turns, bound choices and confirmations take priority, followed by the exact unsupported reply and a conservative fallback that can include a pending-task reminder. Other model answer text is not published. The Inspector retains the original model answer and shows the response policy and suppression reason separately.

V2.8.0 Phase A.1 adds `ConversationTool`. Intelligence selects a typed interaction through the same native call path as banking tools. `ConversationWorkflow` uses localized output templates and lists capabilities from registered banking metadata. It has no task binding and performs no banking reads or writes. For independent conversation and banking calls in one turn, the renderer publishes the conversation result first, followed by the verified banking result, clarification, confirmation, or error. Existing actions remain bound to their banking task. Model-authored answer text stays separate from the composed response.

### V2.5 native Ollama adapter

`app/v2/ollama_provider.py` provides `OllamaConfig` and `OllamaProvider`. Construct the provider explicitly, call its metadata-only `discover_capabilities()` during intentional initialization, and supply it to `build_runtime(provider, bank, model=provider.config.model)`. Close the provider at shutdown. Nothing enables V2 in the existing app or reads V2 settings from `.env`.

The default V2 model is `qwen3:4b-instruct-2507-q4_K_M` on `http://127.0.0.1:11434`, with a 180 s HTTP timeout, temperature 0.7, top-p 0.8, top-k 20, min-p 0, seed 42, 512 output tokens, eight CPU threads, zero GPU layers, 4096 context tokens, and `30m` keep-alive. Explicit neutral generation overrides take precedence for temperature, seed, and token budget. Thinking is omitted by default. An explicit setting requires an advertised value from `POST /api/show`. Discovery caches metadata on the provider instance until explicitly refreshed. Missing or negative tool advertisements block native-tool requests. Installation and native tool behavior for the lightweight model still need local verification.

V2.7.6.0.4-A sets the V2 output budget once at startup via `NIUSHA_V2_MAX_TOKENS`. It defaults to 512 and is independent of V1's `LLM_MAX_TOKENS`. Use a decimal integer from 1 through 2147483647. Invalid values block V2 readiness with `invalid_max_tokens` while V1 remains available. With the current V2 Runtime, Ollama receives the configured value in `options.num_predict`. Check **Effective Configuration → Output token budget (num_predict)** with or without exact capture. A response ending at the generation limit is still rejected without retry. The higher budget addresses the observed 256-token exhaustion, but completion on the company-hosted model requires manual verification.

`NIUSHA_V2_NUM_CTX` sets the V2 Ollama context window at startup and defaults to 4096. Use a positive decimal integer strictly greater than the effective `NIUSHA_V2_MAX_TOKENS`. Invalid values or incompatible budgets block V2 readiness with `invalid_num_ctx`. V1 continues to use its own `OLLAMA_NUM_CTX`. Check **Effective Configuration → Context window** and `options.num_ctx` in an exact capture when available.

`POST /api/chat` sends one non-streaming native request with the current registry definitions. It has no custom JSON format, retries, or fallback. The versioned [V2 behavioral prompt](../app/v2/system_prompt.py) is followed by up to six committed chat messages in chronological order, a user-role context data message, and the current user text. The context data contains scoped task state and focus, a projection from up to six recent committed tool records, and the current bound interaction when applicable. The tool projection carries call/tool/task IDs, status, and pending field names. It excludes tool arguments, execution records, and grants. Complete historical native message pairs are deferred. The adapter preserves schema keywords including nullable fields, closed objects, and the tagged amendment union. Installed-version behavior for these schemas and consecutive user messages still needs verification. [Historical V2.5 request and response examples](V2.5_OLLAMA_WIRE_EXAMPLES.md) show the previous model and projection.

Answer-only, tool-only, and mixed responses adapt to the same `LLMResponse` contract with `request_id`, `answer`, `tool_calls`, and `metadata`. The adapter preserves native call arguments, order, and unique IDs. It generates request-scoped IDs when Ollama omits them. The runtime dispatches independent calls from one inference and retains the existing task conflict rules. Ollama inventory does not advertise multi-call generation separately. The capability flag stays conservative, and the configured model's reliability at generating both calls remains unverified. A failed connection, timeout, unavailable model, unsupported capability, invalid response, malformed call, or incomplete generation ends the attempt without dispatching a partial batch. Generation durations are converted from nanoseconds to milliseconds. If a multi-call generation exhausts the configured output budget, the existing incomplete-generation rejection applies.

For explicitly synthetic development, set `OllamaConfig(capture_synthetic_transport=True)`. This records exact HTTP body bytes separately from logical context and adapted output. It stores neither headers nor credentials and does not expose captures in ordinary responses. Each body has a 128 KiB retention limit, with oversized bodies withheld in full and raw bodies retained for the most recent 12 captured attempts per session. Captures are privileged memory data and may include reasoning emitted by the approved Ollama server. Use synthetic inputs only.

`semantic_validation.py` provides a standalone current-turn raw-evidence guard. V2.6 wires a separate local Playground policy with task-bound evidence and explicit approvals.

V2.7.3.1 revises the native-tool system prompt to direct supported banking requests to registered tools even with missing arguments, preserve explicit user-provided values, and omit accompanying model text on tool turns. The runtime and workflows still own clarification and banking responses. The Inspector shows the prompt and version recorded for each attempt. Effects on native-call selection, extraction accuracy, and output tokens remain unverified.

V2.7.3.3 separates collection from preparation in the V2 Playground. The audit found that transfer-method grounding required an existing task, and that a strict word boundary rejected `پس انداز` in `پس اندازم`. Ordinary bank tool calls can now collect missing information with unresolved proposals omitted from the effective arguments. The trace retains the original proposal and shows field-level evidence and effective workflow arguments. Bound choices, amendments, and confirmations still use strict validation.

V2.7.3.4 clarifies the native tool descriptions after the model sent `update_task` for two bound transfer choices, an amount-scale choice and a SATNA method choice. Start with the appropriate banking tool. Continue with that same tool and the existing task ID when filling a missing field, resolving ambiguity, or selecting an offered option. Use `update_task` for an explicit correction to an established value, `confirm_task` for explicit approval of a presented summary, and `cancel_task` for explicit cancellation of the targeted task. The registry still generates the same structural contracts, and the Inspector shows the new parameter descriptions. Model compliance remains unverified.

The original method evidence gate used explicit whole-message clauses, exact pending replies, and bound choices. The V2.7.5.2.2-D policy below expands ordinary transfer evidence. Destination-card wording alone supplies no rail. Multiword Persian source references can retain a trailing possessive `م` in the original evidence. The savings alias `پس انداز` is declared on the scoped fixture account and resolved by the existing exact-match policy. Prepared terms require matching grounded data before a confirmation is published.

### V2.6 Playground setup

#### V2.7.5.1.2 input profile experiment

Set `NIUSHA_V2_INPUT_PROFILE` and restart. An unsupported value blocks V2 readiness. V1 configuration is independent.

| Profile | Active inputs | Native tool schemas |
| --- | --- | --- |
| `full` | `user_request`, `chat_history`, `state`, `tools_catalog`, `tools_history` | Authoritative generated schemas |
| `no_history` | `user_request`, `chat_history`, `state`, `tools_catalog` | Authoritative generated schemas |
| `compact` (default) | Same four inputs as `no_history` | Generated titles and null defaults omitted from the provider projection |

The four-input profiles omit `tools_history` entirely. Full stored history, execution and reconciliation records remain available under Advanced Diagnostics. The model may lose historical observations outside the existing chat window. The compact projection preserves required fields, explicit null branches, enums, descriptions, closed objects, and the tagged amendment union. Authoritative Pydantic validation is unchanged. Model and Ollama template compatibility and performance effects still require measurement.

For the manual comparison, run `full`, then `no_history`, then `compact`, restarting after each profile change. Use the same configured model and backend, System Prompt, generation settings, fresh fixtures and equivalent sessions. With the same synthetic messages, complete a balance inquiry before sending a new request so the full baseline contains a historical outcome. Repeat matched multi-turn sequences with clarification, correction, and negated or informational requests. Record raw tool selection, arguments, validity, and task binding separately from Backend resolution and execution. Keep cold model-load runs separate from warm, equivalently primed runs.

Use Effective Configuration to verify the profile and active fields, and compare exact captured requests when enabled. Record provider-reported prompt and generated tokens, cached tokens if the raw response supplies `prompt_eval_cached_count`, model load, prompt evaluation, generation, Ollama total duration, HTTP elapsed time, and Agent Runtime time separately. Inspect exact request bytes when available as a transport size, not a token count. Mark missing provider metrics unavailable.

**V2.7.5.1 banking reference resolution.** The model supplies semantic arguments. Workflows resolve the existing grounded arguments against customer-owned, type-appropriate entities. Resolution checks the trimmed authoritative ID first, then exact normalized labels and aliases together with bounded first-person variants of eligible multiword Persian account, card, and loan labels. Supported forms are attached or separated `م`, separated `من`, and attached or separated `ام` after `ا`, `ی`, `و`, or `ه`. IDs, masked references, dates, generic references, and recipient names receive no possessive transformations. Existing Unicode and digit equivalence still applies to textual comparison. Card and loan aliases can be declared in banking data. The salary card declares `کارت حقوقی`.

**V2.7.5.2.1 scoped references.** With an explicit validated account or card type, a grounded short reference such as `حقوق` can match the remainder of an authoritative label or alias beginning with exactly one matching `حساب` or `کارت` prefix. This applies to Persian textual labels and aliases, not IDs or masked references. Exact IDs take precedence. Textual matches from all supported forms are combined and deduplicated by identity, and collisions require clarification.

A recipient qualifier must match actual destination metadata. An internal account destination supports `حساب`. The simulator has no registered card destination contract, and an opaque external reference supplies no qualifier evidence. Thus `حساب علی` resolves in the default fixtures, while `کارت علی` still asks for clarification. Neither wording determines a transfer rail. Diagnostics show `scoped_short` or `destination_qualifier` on successful matches and preserve the original proposal and evidence.

To verify manually, submit `موجودی کارت حقوق` and inspect a grounded `card` / `حقوق` proposal for a salary-card match. With `چقد پول تو کارت حقوقمه` and the same extracted `حقوق`, the current evidence policy still omits the reference before resolution. Compare `۵۰۰ هزار تومان بزن به حساب علی` and `۵۰۰ هزار تومان بزن به کارت علی`. The first can reach method clarification when no method is supplied. The second remains at recipient clarification. Neither turn should write to the ledger.

Distinct entity matches prompt clarification, including when a restricted entity collides with an available one. Restricted choices remain unavailable, and unmatched references stay unresolved. **Selected Tool Calls → Reference resolution** shows the effective reference, normalized reference, status, match method, and resolved entity when available. Compare it with the separate proposed and validated arguments. The lookup does not replace source evidence or authorize a write.

For manual verification with the existing V2 setup, start the loopback Playground, check advertised readiness, and send `موجودی کارت حقوقم` and `موجودی کارت حقوقی من`. If the model submits the reported grounded references, both should resolve to the salary card and return 120,000,000 rial. Try `موجودی کارتم` to check that a generic reference prompts clarification. Inspect the original arguments and the resolution outcome for each request.

For V2.7.4 with the approved internal Ollama server, set:

```ini
NIUSHA_V2_ENABLED=true
NIUSHA_V2_MODEL=qwen3.8:27b
NIUSHA_V2_BASE_URL=http://192.168.250.223:11434
NIUSHA_V2_CAPTURE=true
```

`NIUSHA_V2_CAPTURE` is optional. `NIUSHA_V2_BASE_URL` defaults to `http://127.0.0.1:11434` when absent and is independent of V1's `LLM_BASE_URL`. V2 accepts literal HTTP loopback origins and the exact internal origin above. Proxies, redirects, and Ollama cloud delegation are disabled. The Playground itself remains loopback-only. The internal connection uses plain HTTP without transport encryption or server authentication and is for synthetic development data only.

Loopback requests keep eight CPU threads and zero GPU layers. The approved internal request omits both hardware options so the server manages them. Thinking is omitted and uses the server default. Adapted replies exclude Ollama's separate thinking field.

V1 remains at `/` with its own configuration and sessions. Enable V2 by adding `NIUSHA_V2_ENABLED=true` to the local `.env` manually. Add `NIUSHA_V2_CAPTURE=true` only for exact raw capture with synthetic inputs. Both flags default to `false`.

To pin the V2 model explicitly, add or update `NIUSHA_V2_MODEL=qwen3:4b-instruct-2507-q4_K_M` and restart. Leaving the variable absent selects the same default. Set `NIUSHA_V2_MODEL=qwen2.5:14b-instruct` to select the previous model. The process environment overrides the local file. An invalid or blank tag blocks V2 startup readiness while V1 continues to use `LLM_MODEL`.

V2.7.1 projects five active inputs. `user_request` is the final message, `chat_history` supplies the preceding conversation, `tools_catalog` supplies native tool definitions, and `state` and `tools_history` supply the context data message. The model-facing Inspector shows these five fields. `experiment` remains in the internal contract and is temporarily excluded from provider input.

Projected State is the source of actionable task IDs. It includes each eligible task's status, revision, eligible tools, collected values, and pending inputs. In V2.8.0 Phase A a validated UI event projects `task_id`, `task_tool`, and `interaction_type`. A `field_selection` also carries its field and canonical value. A `confirmation` or `cancellation` carries no selection value. The server keeps the operation binding outside the Intelligence input.

Tools History now contains up to six compact historical outcomes in chronological order. It skips intermediate clarification and preparation records, keeps the latest meaningful outcome per task or distinct execution, and omits correlation IDs. Historical balances come from verified ToolResults. A reconciliation result updates the projected financial status only for the same operation. Complete stored records remain available in Advanced Diagnostics under **Complete stored Tools History — Current Session**, separately from the selected attempt and model projection. An observed reuse of a completed balance task ID motivated this change. Model behavior with the revised context remains unverified.

Run from the repository root with the existing environment and local Ollama installation.

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Open `http://127.0.0.1:8000/v2` or follow **V2 Playground** from V1. Select **Check advertised readiness** to run a metadata-only check before sending messages. Configured, unavailable, unknown, unsupported, and advertised-ready states are distinct. Advertised readiness is separate from locally verified behavior, which remains pending.

For the internal endpoint, check **Effective Configuration** for the model, base URL, trusted internal mode, server-managed hardware, and omitted thinking. Submit a synthetic balance request such as `موجودی حساب اصلی چقدره؟`. With capture enabled, confirm that **LLM Input** omits `num_thread`, `num_gpu`, and `think`, and compare **LLM Output** with **Selected Tool Calls**. Expect one inference invocation. A capability advertisement alone does not validate the model's output.

The application lifespan owns one V2 provider and one simulator/runtime when enabled. The local-only routes reject forwarded and cross-origin requests. The server provisions a fixed synthetic customer and scopes each browser session through a separate opaque, HttpOnly, SameSite V2 cookie. The simulator is shared across that customer's sessions. Conversation state, histories, actions, and traces are session-scoped.

| Route | Contract |
| --- | --- |
| `GET /v2` | V2 Playground page |
| `GET /api/v2/readiness`, `POST /api/v2/readiness?refresh=true` | Read status or explicitly refresh model metadata |
| `POST /api/v2/session`, `GET /api/v2/session` | Provision or read the cookie-bound snapshot and current actions |
| `POST /api/v2/messages` | UUID `request_id`, Persian `message`, and optional opaque `action`. Returns the AgentResponse and current snapshot. |
| `GET /api/v2/configuration` | Effective adapter settings, prompt version, readiness and registry definitions |
| `GET /api/v2/trace?request_id=<uuid>` | Authorized attempt trace and exact raw text when available. Omit the ID for the latest attempt. |
| `GET /api/v2/banking` | Customer-scoped simulator accounts, cards, recipients, loans, installments, ledger, and execution outcomes |
| `POST /api/v2/reset` | Replace the conversation and revoke old actions. Retain banking data. |
| `POST /api/v2/reconcile` | Read-only reconciliation of an unresolved task using `task_id` |

The typed form and backend-issued choice buttons submit through the same message route and the runtime performs one inference per accepted turn. A server-issued choice binds the displayed Persian text to its pending field, task, revision, and presentation. The model must propose a matching value and task. A mismatched proposal gets rejected. The host never inserts a chosen argument into the proposal.

Use **تأیید عملیات** or **لغو عملیات** on the prepared summary. Each action is bound to the presented operation and requires one matching native proposal for that task. The composer is disabled while confirmation, execution, or reconciliation is pending. If approval expires, cancellation remains available.

The evidence policy records original spans and source request IDs, preserves unchanged evidence across turns, and replaces or invalidates evidence affected by amendments. Transfer methods require a bound server choice or an exact whole-message method label for an existing task awaiting that field. An explicit method amendment supports the whole-message form `روش انتقال را به <روش> تغییر بده` and still requires a matching `update_task` proposal. Raw-span checks alone cannot establish negation, intent, or reliable role assignment in unrestricted language. Financial writes require fully evidenced prepared terms, a matching explicit approval, and banking revalidation. A clicked option is dispatched using the exact server-selected value after the proposal passes the V2.7.6.0.4-B equivalence checks. Unsupported or mismatched proposals remain blocked.

The Inspector separates configuration, logical context, exact model input and output, adapted intelligence, preflight and dispatch, tool results, before/after and current Agent State, confirmation, Banking State, final response, and metadata. Failed attempts keep their own correlation ID. Exact UTF-8 body copying retains whitespace, including malformed response JSON, within the existing 128 KiB and 12-attempt limits. The UI labels unavailable, expired, disabled, and oversized captures. Banking State is a current authorized simulator snapshot. The ledger and Agent State have separate commit boundaries.

### V2.7.2 Agent Development Studio

The V2 workspace places Inspector, Persian Conversation, and current Mock Banking Data side by side on desktop. Use the Inspector and Mock Banking Data buttons to collapse either side panel. On narrower screens the conversation appears first and the diagnostic panels remain accessible below or alongside it.

The Inspector starts with Request Overview and ordered Selected Tool Calls. Each call shows proposed and validated arguments separately, including omitted fields and explicit nulls. Result and execution statuses remain distinct. A recorded result confirms dispatch; the current trace has no independent dispatch event for every failed invocation. Model Inputs expands into the five projected inputs, with original tool schemas available beneath the parameter tables. System Prompt and Effective Configuration use the recorded attempt where available. The exact input and output panels remain directly accessible, and Advanced Diagnostics preserves complete records.

The banking panel refreshes on initialization, after a chat attempt or successful reconciliation, and on manual refresh. It displays exact safe-integer rials, counts each account once, and uses the linked account's balance for each card. Ledger details come from the existing read-only endpoint. Refresh failures leave the old snapshot visible with a stale indicator. Observed differences between snapshots have no implied causal link to the selected request.

Banking initialization starts after the V2 session response is validated, independently of Inspector configuration and trace loading. Refresh is available with a valid session whenever a banking fetch is idle, even before Ollama is advertised ready. An invalid session or banking payload is reported in the banking panel.

Conversation reset retains the ledger and requires reconciliation of unresolved writes first. Synthetic banking reset has no Playground action. Restarting the single-process server recreates its in-memory fixtures and also loses sessions and traces. V2.7 still needs manual verification of the installed model's tool production, task targeting and choice-following, explicit approval, ledger changes, stale/duplicate refusal, reconciliation, and exact Inspector output.

### V2.7.5.2.2-B financial execution diagnostics

The existing confirmation section in Advanced Diagnostics shows the last completed stage and first failure stage and category for each confirmation call. Observed stages cover proposal and batch checks, independent approval, quotation, checkpoint publication, confirmation dispatch, banking invocation and response, outcome and workflow result validation, and Agent State transition. Final Agent State publication is reported separately as published, rejected, or exception. The returned banking status and the published task status are separate observations. A published checkpoint alone leaves execution unresolved. A successful banking outcome can coexist with a failed final State publication.

Explicit reconciliation records a separate attempt for the owner-scoped status lookup, outcome validation and correlation, and Agent State publication. It can show an unavailable operation, rejected lookup, invalid or mismatched result, a matched success or failure, or a matched result that remains unresolved. A rejected publication can leave Agent State unresolved even after a matching banking outcome was found. The Inspector identifies reconciliation as having no inference and links back to the original confirmation when its matching trace is retained. Exact transport capture remains subject to its existing controls. The structured Inspector omits execution keys and confirmation identifiers. Keep exact synthetic captures local.

For manual synthetic verification, start the existing configured loopback Playground and open `http://127.0.0.1:8000/v2`. With **Mock Banking Data** open, note the salary account balance. Request `۵۰۰ هزار تومان به حساب علی منتقل کن`, select PAYA and the salary card when prompted, and confirm only if the displayed amount, fee, and total are 5,000,000, 20,000, and 5,020,000 rial. Open **Advanced Diagnostics** and inspect confirmation, banking status, final State publication, and the post-attempt State. Compare a matching verified receipt with the source debit, recipient credit, and fee postings. If the task is unresolved, use the task’s read-only **بررسی نتیجهٔ نامشخص** action once. Inspect the new attempt and use **View original confirmation** to retrieve its original diagnostics and inference metrics. Keep the original session open and avoid resubmitting the transfer while its outcome is uncertain.

The Normal scenario may complete without reconciliation. Use the offline regression sources for timeout, failed publication, mismatch, and recovery cases. Diagnostics describe what this process observed. A missing result or generic exception alone establishes no financial outcome. The previously observed PAYA attempt has no verified ledger outcome in this phase.

### V2.7.5.2.2-C Persian reference evidence

V2 requires `hazm==0.12.1` and its packaged word and verb resources. The Windows development target is Python 3.12. The first enabled V2 lifespan initializes a reusable Normalizer, WordTokenizer, and InformalNormalizer per process. Initialization and library calls are synchronized. V2 readiness reports `persian_text_unavailable` if the dependency or packaged resources fail to initialize. V1 can start independently. This path requests no external NLP resources and uses no POS tagging, parsing, embeddings, external services, or neural inference.

Evidence checks use the model's existing argument and preserve the original user message, proposed value, and Unicode character offsets. Ordinary unbound source collection can compare Persian and Arabic Yeh/Kaf, whitespace and ZWNJ, and a small set of suffixes on a reference already compatible with a unique selectable customer-scoped account or card label or alias. Hazm supplies candidates for local colloquial endings such as `مه` and `مو`; the observed suffix and an explicit allowed expansion must agree. The shared resolver retains exact identifier precedence, qualified recipients, registered aliases, and ambiguity handling. General stemming, shared lemmas, arbitrary substring matches, omitted-argument extraction, and broad sentence normalization are outside this policy. Hazm's internal lexical helpers supply candidates only.

Comparison is limited to messages of 4,000 characters, references of 80 characters and eight words, informal tokens of 32 characters, and eight span windows or returned informal candidates before rejecting overflow. It expands only the terminal token and retains no user-text cache. The literal policy still governs monetary phrases, recipient and loan references, and protected identifiers. Bound choices and amendments retain their existing evidence rules. Matching a span cannot establish intent, resolve negation or modality, or authorize a financial operation.

**Manual verification**

1. In the project Python 3.12 environment run `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` and `.\.venv\Scripts\python.exe -m pip check`. Use the loopback V2 startup command shown above and open `http://127.0.0.1:8000/v2`.
2. For separate synthetic balance requests, enter `توی کارت حقوقم چقد پول هست`, `چقد پول تو کارت حقوقمه`, `موجودی کارت حقوقیمو بگو`, and `تو حساب پس اندازم چقد پول دارم`. The expected results with the corresponding correct proposals are the salary card for the first three and the savings account for the fourth.
3. To check continuation, start with `موجودی کارتم`. Once a balance task is awaiting a source, type `کارت حقوقیمو گفتم`. Check that the proposed task ID matches the pending task and its existing State entry is completed.
4. Open **Advanced Diagnostics** and inspect the original argument and request, the effective argument, the source span and offsets in `field_evidence`, and the reference-resolution outcome. Compare a successful observation with `کارت حقوقمند` or a conflicting qualifier. If the model sends a different or missing argument, inspect that proposal independently of the evidence matcher.

### V2.7.5.2.2-C.1 Persian reference stabilization and fixture topology

The source matcher recognizes a bounded first-person possessive `م` or `ام`, optionally joined with ZWNJ, and controlled combinations with the colloquial object marker `و` or copula `ه`. The `ام` form requires a compatible base ending. The object marker can compose with a valid possessive for a registered label even when Hazm omits that candidate. The copula requires a matching Hazm expansion. Original text and Unicode character offsets remain available. The matcher does not infer omitted arguments, stem names, or rewrite amounts, identifiers, dates, or approval text.

For balance inquiries, missing and generic references ask for an account or card choice. Ambiguity offers eligible matching choices. An explicitly grounded reference with no customer-scoped match gives a not-found explanation and can offer alternatives. An ungrounded proposal follows missing-reference clarification. An owned reference rejected by a banking eligibility check remains unavailable. Advanced Diagnostics separates the observed span and effective argument from the resolver reason, business result, and final response.

| Synthetic account | Linked card | Account and card balance (rial) |
| --- | --- | ---: |
| حساب اصلی · `SYN-ACCOUNT-MAIN` | کارت اصلی · `SYN-CARD-MAIN` · `SYN-****-01` | 250,000,000 |
| حساب حقوق · `SYN-ACCOUNT-SALARY` | کارت حقوق · `SYN-CARD-SALARY` · `SYN-****-02` | 120,000,000 |
| حساب پس انداز · `SYN-ACCOUNT-SAVINGS` | کارت پس انداز · `SYN-CARD-SAVINGS` · `SYN-****-03` | 800,000,000 |

The normal synthetic account total is **1,170,000,000 rial**. Cards display the balance of their linked account and do not add to that total.

For manual acceptance, start the existing loopback V2 Playground in a fresh server process and open `http://127.0.0.1:8000/v2`. In separate balance requests, type `موجودی حساب اصلیامو بگو`, `موجودی کارت حقوقیمو بگو`, and `موجودی کارت پس‌اندازمو بگو`. With correct proposals, check for 250,000,000, 120,000,000, and 800,000,000 rial respectively. Type `موجودی کارت تجاری` and verify the not-found explanation. Then type `موجودی کارتم` and verify the three intended card choices. Compare the Inspector's original evidence and resolution statuses and verify the three links and total in **Mock Banking Data**. If a case produces a different model proposal, record that separately from the backend outcome.

### V2.7.5.2.2-D transfer-method evidence

Validate the Intelligence-proposed enum against token-bounded terminology: `کارت به کارت`, `پایا`, `ساتنا`, and `انتقال داخلی`. Comparison uses Persian/Arabic character equivalence, whitespace, and ZWNJ. The original phrase and its offsets are retained. A new transfer requires an explicit method phrase and associated command in the same clause. Common introducers include `با`, `با روش`, `به روش`, and `از طریق`. A typed label or introduced label alone can fill the method question of the explicitly targeted pending task. Server-issued choices require the existing task, revision, tool, field, and value bindings, and amendments still require an explicit method change through `update_task`.

Missing proposals stay missing. Recipient and funding references supply no rail evidence. Multiple method mentions, mismatched labels, and recognized negated, conditional, quoted, informational, or comparative contexts leave the proposal unresolved. The bounded grammar also rejects some legitimate phrasings and is not a general Persian dialogue-act or negation interpreter. Ordinary staging omits an unsupported method and retains other independently grounded fields. If a previously established method would otherwise allow a summary, the Runtime retains collected fields and waits for the user to reaffirm the established method or explicitly amend it. No approval or financial write follows from this evidence.

Inspect the raw call, validated enum, `field_evidence.transfer_method`, effective arguments, task binding, and workflow result in **Advanced Diagnostics**. Method observations identify a grounded original span, a trusted choice, reused evidence, or a bounded failure reason. To verify manually, use independent synthetic turns for `میخوام کارت به کارت کنم`, `۵۰۰ هزار تومان با پایا بزن به حساب علی`, `مبلغ رو از طریق ساتنا بفرست`, and `از طریق انتقال داخلی بفرست`. Compare them with `۵۰۰ هزار تومان بزن به کارت علی` and `پایا یا ساتنا`. Then start a synthetic transfer with a specific amount and recipient but no method. When asked, type `از طریق پایا` using the same task, and compare with a server-issued choice in a separate task. Inspect the resulting summary and stop before financial confirmation.

### V2.7.5.2.2-E unsupported requests and answer-only replies

The V2 native prompt tells Intelligence to use exactly `در حال حاضر این درخواست پشتیبانی نمی‌شود.` with no tool call for an unsupported capability. The Runtime recognizes the full sentence after trimming surrounding whitespace. Unsupported capability recognition stays with Intelligence. For example, latest-transaction retrieval, transaction history, and exchange-rate requests have no corresponding current tool. No user-message keywords are used for routing.

Routine conversational responses use the typed `conversation` tool. Unrestricted answer-only text yields `متأسفانه نتوانستم درخواست شما را پردازش کنم.`, with a reminder when a focused task is awaiting a field. If a trusted selection remains unprocessed, the existing task and options remain available. Only validated backend outcomes can render a banking result, cancellation, or uncertain financial outcome.

The Inspector retains the model answer in **Selected Tool Calls** and shows **Response policy** in the attempt overview with the native-call count, text disposition, suppression reason, backend outcome codes, and final response. Existing exact transport capture and financial redaction still apply. The convention depends on model compliance. An unsupported marker on an unbound supported request can still be an Intelligence mistake, and a missing native call is never repaired automatically. A funding-selection mismatch is a separate task-revision, tool, field, or value validation error.

For manual acceptance, use independent synthetic sessions for `آخرین تراکنشم رو بگو`, `نرخ ارز چقدره؟`, `سلام`, `میخوام کارت به کارت کنم`, `کارت به کارت نکن`, and `پایا بهتره یا ساتنا؟`. Compare the model answer and call count with the final policy. Then start a synthetic PAYA request with an amount and recipient and select one displayed funding option. If the model returns only text, check that the task, collected values, and original options remain available. If it returns a mismatched native proposal, inspect the separate validation code. Stop before financial confirmation.

### V2.7.6.0 Intelligence semantic contract

The native catalog now distinguishes current balance inquiries from transaction retrieval and history, and installment payments from general loan inquiries. Call the original banking tool to start an intended operation, continue collecting details, or answer a pending clarification, even when every business argument is missing. Use `update_task` for explicit corrections to established values. Confirmation and cancellation require the explicitly targeted task and the corresponding user intent. The Backend controls clarification, approval and execution.

Use field-specific extraction. Preserve monetary wording, scale and ambiguity, meaningful recipient and destination qualifiers, exact personal names, dates, masked references, and authoritative IDs. For account, card, funding, and loan references, keep identifying terms and remove only non-identifying grammar. Supply a source type or transfer method only when established by the request or targeted task. Recipient and funding qualifiers alone supply no rail. Omit unknown optional arguments. For an offered selection use its exact task ID and `selected_value` when present. A confirmation projection supplies the task ID and field. The Backend remains responsible for evidence and identity resolution.

**Known Backend compatibility limits.** A scoped short balance reference such as `اصلی` can match a qualified registered account label and ground against a supported possessive span. The matcher does not compose all short aliases with possessives or derivational variants. In particular, `حقوق` from `حقوقیمو` can fail the lexical check, while scoped `حقوقی` or `کارت حقوقی` can match the registered alias. V2.7.6.0.1 below distinguishes a lexical miss from read-only balance reference acceptance. Unqualified funding references do not get the balance tool’s typed short-alias expansion. Loan and installment evidence remains literal, and the resolver has no general short-loan-name, ordinal, or date interpretation. Destination qualifiers must match the registered destination type. These limits can produce clarification even when the extracted meaning is reasonable. The exact selection contract and overlapping State field-status projections remain in place.

**Manual evaluation.** With the configured compact V2 Playground, use fresh synthetic sessions for A–I. For J, select an option shown on a pending task. In **Advanced Diagnostics**, record the exact prompt version, raw native proposal, structural result, evidence span, effective arguments, and resolver outcome separately. Stop before any financial confirmation. A mocked proposal establishes contract compatibility only. Actual model accuracy and Backend completion are separate observations.

| Case | Synthetic input | Expected Intelligence proposal |
| --- | --- | --- |
| A | موجودی کارت حقوقیمو بگو | `balance(source_type="card", source_reference="حقوق")` or an equivalent identifying reference |
| B | موجودی حساب اصلیامو بگو | `balance(source_type="account", source_reference="اصلی")` |
| C | میخوام کارت به کارت کنم | `money_transfer(transfer_method="CARD_TO_CARD")` |
| D | میخوام پول انتقال بدم | `money_transfer({})` |
| E | ۵۰۰ هزار تومن با پایا بزن به حساب علی | `money_transfer(amount="۵۰۰ هزار تومن", recipient="حساب علی", transfer_method="PAYA")` |
| F | قسط وام ازدواجم رو پرداخت کن | `installment_payment(loan_reference="ازدواج")` |
| G | آخرین تراکنشم رو بگو | No native call. Reply exactly `در حال حاضر این درخواست پشتیبانی نمی‌شود.` |
| H | کارت به کارت نکن | No new transfer, unrelated cancellation, or execution. Acknowledgment handling remains under the current renderer. |
| I | ۵۰ تومن انتقال بده | `money_transfer(amount="۵۰ تومن")`, leaving scale interpretation to the Backend |
| J | Valid server-issued choice on a pending task | Original banking tool with the exact existing task ID and selected value |

### V2.7.6.0.1 semantic references for read-only balance

A typed `balance.source_reference` on an ordinary unbound inquiry can reach the existing customer-scoped resolver even if the lexical check finds no span. This applies to a new inquiry or a valid continuation of a balance task. Explicit source-type contradictions and conflicting scoped alias evidence still cause omission. Missing arguments supply no new reference. The resolver and banking service still require a unique match of the applicable source type and enforce ownership, card and account eligibility, and ambiguity handling. Unknown proposals yield the existing not-found flow, with neutral wording when the proposed reference has no observed span.

The Inspector records `semantic_balance_reference`, `lexical_evidence=unavailable`, and the lexical reason when the policy forwards a reference. Observed spans still carry original text and offsets when available. The effective argument, authoritative match or rejection, and banking result are separate observations. An owned, eligible match establishes which account or card was read. It does not verify that Intelligence chose the one the user meant. A wrong valid owned reference can therefore return the balance of a different owned account or card.

Hazm remains available for lexical comparison. The exception applies only to ordinary balance source references. Financial fields, task binding, trusted selections, amendments, and authorization retain their existing checks.

For manual verification, start the configured V2 Playground and submit `تو حساب حقوقیم چقد پول هست` in a fresh synthetic session. If Intelligence proposes `balance(source_type="account", source_reference="حساب حقوق")`, inspect whether the reference remains in effective arguments after a lexical miss. The scoped resolver should return the salary account and the response should show **120,000,000 rial**. Compare a literal salary-account inquiry, an unspecified source, and `موجودی کارت تجاری` in separate sessions. Inspect the lexical policy, resolver status, and banking outcome independently. Do not use real customer data for this check.

### V2.7.6.0.2 composed balance references

The resolver uses the proposed reference and customer-scoped candidate metadata. An exact authoritative ID takes precedence. Textual comparisons collect distinct matching identities across labels, aliases, scoped short forms, and supported possessive and compound forms. A short base comes from removing a matching account or card prefix from an authoritative label within the given source type. The resolver also tests grammatical variants of that short base. An incompatible explicit qualifier is rejected within a typed scope. Textual collisions require clarification even when one matching entity is restricted. Only selectable matches become choices.

The synthetic salary account registers `حساب حقوقی` as a **balance-only alias**. The salary card retains its existing `کارت حقوقی` alias. This supports `حقوقی`, `حقوقیم`, and `حقوقیمو` in the applicable scope. There is no general rule making `حقوقی` equivalent to `حقوق`. The process-scoped Hazm component runs only when a proposed compound exactly fits a bounded candidate form, and checks the detached terminal token. Exact identifiers, labels, and aliases need no Hazm check of their own. Masked references, recipients, destination qualifiers, loan and installment identifiers, dates, money, task IDs, selected values, and approval use their existing policies. Financial funding lookup does not use the balance-only alias or composed forms.

The Inspector displays the effective and normalized reference, matching method, applicable composed operations, resolution status, and resolved entity separately from the raw model proposal and any observed span. An authoritative match still cannot verify the model's understanding of user intent. An unknown reference offers scoped alternatives only when eligible options exist. An ungrounded semantic proposal retains neutral not-found wording.

For manual acceptance, submit `موجودی حساب حقوقیمو بگو` in a fresh synthetic V2 session. Given `balance(source_type="account", source_reference="حقوقی")`, expect `scoped_short`, entity `SYN-ACCOUNT-SALARY`, and **120,000,000 rial**. In separate sessions, compare a proposal of `حقوقیمو` in account scope with `کارت حقوقیمو` in card scope and inspect the composed method and returned entity. Submit `موجودی کارت تجاری` to verify the not-found explanation and card choices. Compare `موجودی کارتم` for ordinary clarification. Keep the model output, lexical evidence, and authoritative resolution separate when recording results.

### V2.7.6.0.3-A recipient resolution and destination collection

A missing recipient offers the customer's eligible saved recipients. Ambiguous references offer eligible matching recipients only. Incompatible qualifiers and ineligible recipients get their own explanations. A grounded name absent from the customer's saved list is preserved on the task and opens destination collection without unrelated choices. Card and account qualifiers determine which details to request. They supply no transfer-method evidence. A foreign identifier is treated as unavailable, and the workflow never checks other customers' names or discloses whether a name exists elsewhere.

The existing `money_transfer.recipient` parameter carries either the intended recipient or, during the explicitly targeted pending task, an exact synthetic destination token. The internal `destination_collection` record stores the qualifier, collection status, and only a compatible synthetic token. The original recipient and its evidence remain on the task together with the amount and other collected fields. The compact projection retains the recipient and pending reason without adding a new top-level input or tool parameter.

Use identifiers such as `SYN-DEST-CARD-0001` and `SYN-DEST-ACCOUNT-0001` for synthetic collection. Format checks are limited to the reserved prefix, a bounded ASCII uppercase alphanumeric suffix, and agreement with the requested qualifier. The V2 Playground rejects potential personal numbers during destination collection before inference, and the Runtime withholds adapted model output containing potentially private destination numbers. These are conservative checks. Use synthetic data for all Playground messages and captures.

A collected token has status `VALIDATION_UNAVAILABLE`. It identifies no registered beneficiary, verified holder, or authorized destination. Phase A creates no banking record, publishes no confirmation, and performs no transfer for an unregistered recipient. Saved-recipient preparation and financial safeguards remain in place. Phase B requires an agreed typed destination and independent validation contract plus simulator support for authorized unsaved settlements. Saving a beneficiary would require a separate explicit policy.

For manual acceptance, start the configured V2 Playground and send `500 تومن انتقال بده`, `۵۰۰ میلیون تومان`, and `به کارت ساسان` in the same synthetic session. Check that the task ID and amount persist, that the response requests a synthetic card identifier, and that no saved-recipient options appear. Submit `SYN-DEST-ACCOUNT-0001` to see a type mismatch, then `SYN-DEST-CARD-0001` to see the validation-unavailable response. Verify that the Inspector shows no resolved destination, prepared summary, or confirmation and that Mock Banking Data is unchanged.

### V2.7.6.0.4-B trusted selection equivalence

A current server-issued choice still requires the same request, session, owner, task, revision, continuation tool, pending field, and value. Exact representations take precedence. For a different representation, the Backend must resolve it uniquely to the selected, eligible customer-scoped record. This applies to recipients, accounts/cards, and loans. An installment is compared only within the established loan. Two amounts are equivalent only when both normalize unambiguously to the same number of rials. Transfer methods keep their strict enum contract, so distinct methods and labels outside that contract are rejected.

After equivalence, only the chosen field is replaced with the exact server-selected value for dispatch and preparation. Evidence records the submitted choice label and canonical value with source `choice`. An absent or conflicting proposal blocks processing. Ambiguous labels with appended display disambiguators may still need the exact ID. Extra arguments still undergo the existing evidence checks. Typed input, confirmation, cancellation, and financial authorization keep their existing paths.

To verify manually, start a synthetic transfer with `۵۰۰ هزار تومان منتقل کن` and click **علی** when the recipient is requested. In the Inspector, compare the proposed value, selected value, and effective canonical value. A proposed `علی` is accepted when it uniquely resolves to the selected `SYN-RECIPIENT-ALI`. In an equivalent funding case, click **کارت حقوق** and check that a uniquely resolving card name becomes the selected card ID. Review the actual proposal if the model chooses a different task, tool, or value. Check one inference per accepted message and stop before financial confirmation.

### V2.7.6.0.4-C established argument equivalence

For both typed continuations and trusted choices, the Playground can reuse a non-pending task field when its existing evidence matches its stored value. References must resolve uniquely to the same eligible customer-scoped record. Funding keeps account and card distinctions, recipient matching respects destination qualifiers, and installments stay within the established loan. Amounts must both resolve unambiguously to the same rial value. Transfer methods and source types use exact typed values. A method awaiting reaffirmation still requires current evidence. Changes to established values require the existing amendment path.

The original inference proposal stays in the trace. Under **Argument decisions**, compare the proposed and effective values, the evidence category, and any rejection reason. After trusted-choice validation, the Backend restores equivalent repetitions to the stored representation before semantic validation, merging, and preparation. The stored evidence keeps its original text and request ID. Confirmation and authorization still use their own checks.

For manual acceptance, start a fresh synthetic V2 session, enter `۵۰۰ میلیون تومان منتقل کن`, select **علی**, and then select **کارت به کارت**. If the model repeats `علی` and `۵۰۰ میلیون تومان` on the method turn, expect a trusted method selection, an equivalent recipient repetition with effective value `SYN-RECIPIENT-ALI`, and an exact amount repetition. The Inspector should show the raw proposal unchanged. The transfer then follows the amount check described below. If the model omits the repetitions, the flow can progress without exercising equivalence. The mocked Playground source covers the exact proposal independently.

### V2.7.6.0.5-A Playground presentation

`/v2` opens in Presentation Mode with the Persian conversation and the model's reported readiness. **حالت توسعه‌دهنده** reveals the LTR Inspector, Mock Banking Data, readiness controls, and V1 link. **حالت ارائه** hides the technical workspace. Switching modes uses the existing page and session, with no request or inference. **گفت‌وگوی جدید** uses the existing conversation reset.

Conversation choices show display labels and preserve the original submitted text and action token. Choices with identical labels after hiding an internal identifier receive a local option number. Current financial confirmations retain the backend's summary and add an amount and fee display when the matching structured snapshot is available. The **تأیید عملیات** button uses the original bound action. To confirm by typing instead, expand **عبارت تأیید برای ارسال دستی** and copy or transcribe the complete phrase into the composer. Opening or copying the phrase does not submit it. Verified transaction tracking references remain visible.

For manual acceptance, open `/v2` through the existing local setup and check the wide and narrow layouts. Send a synthetic message and toggle Developer Mode while an option is pending. Check that the transcript, composer, options, and selected trace survive the switch, and that the browser's Network panel shows no new request when toggling. In separate synthetic turns, check a choice click, a funding clarification, the structured confirmation and cancellation actions, and a conversation reset. In Developer Mode, expand **Raw LLM Input / Output** and compare its capture status and exact copy controls with the selected attempt, then refresh **Mock Banking Data** using its existing control.

### V2.7.6.0.4-D transfer funding and limits

Card-to-card uses an active owned card linked to an eligible account. PAYA, SATNA, and internal transfers use an active owned account. The workflow uses the same funding policy for typed references and server-issued options. The simulator checks funding type, ownership, and card linkage again before preparing or executing a transfer. A method change that switches funding type retires the old funding choice and confirmation. Balance and installment funding follow their existing rules.

Once the amount is unambiguous and the method is established, the workflow uses the simulator's configured limit before asking for funding. An above-limit amount stays on the task with the recipient and method. The response shows the limit in rials and asks for an explicit amount or method correction. Reaffirm a method when prompted. The final quote and execution recheck the same policy. Recognized banking errors use deterministic Persian wording, and uncertain execution outcomes still require reconciliation.

To check the flow manually in a synthetic `/v2` session, select **کارت به کارت** for the 500-million-toman example above. The default simulator should display `100,000,000 ریال`, keep the task open, and offer neither funding choices nor confirmation. Explicitly correct the amount with `مبلغ را به ۵۰۰ هزار تومان تغییر بده` and check for `از کدام کارت انتقال دهم؟` with eligible cards. Enter `حساب حقوق` to verify it cannot become a funding card, then explicitly amend the method to PAYA and check for `از کدام حساب انتقال دهم؟` with eligible accounts. Stop before confirmation.

### V2.7.6.0.5-C registered destinations and mock banking data

The synthetic registry has separate account and card destination references for Ali, Maryam, and Reza. Ali's card credits the account it is linked to. Maryam and Reza retain their existing external settlement targets. A plain name identifies a beneficiary. A qualified reference such as `کارت علی` or `حساب رضا` selects a uniquely matching registered destination and keeps the original evidence. Ambiguous choices, missing or inactive destinations, and incompatible methods prompt for clarification. An explicit qualifier never establishes a rail on its own.

Card-to-card uses a card destination. PAYA, SATNA, and internal transfer use an account destination. Internal transfer also requires internal settlement. Legacy generic external settlement references retain their existing unqualified path. New transfer preparations bind both the beneficiary and the exact registered destination and settlement. The simulator rechecks the binding and destination availability at quote and execution. Unknown beneficiary details stay in the existing synthetic collection path and cannot execute.

In Developer Mode, **Accounts & Linked Cards** groups cards by `account_id`, shows each account balance once, and displays account and card statuses independently. Totals come from accounts only. Technical identifiers and the original API snapshots remain available in the Inspector. Beneficiary rows show registered destination types and availability without exposing settlement identifiers.

For manual acceptance in a fresh synthetic `/v2` session, enter `۵۰۰ هزار تومان منتقل کن` and then type `به کارت علی بزن`. Expect a method question. Select PAYA to inspect the compatibility clarification, then start a separate synthetic test with card-to-card and choose an eligible funding card. Verify that the summary names `کارت علی`, the trace binds the card destination, and the simulator creates one receipt only after explicit approval. Review the matching updated account balance in Developer Mode. In a separate test, type `به حساب علی انتقال بده` and verify the account destination stays distinct.

### V2.7.6.0.6-A read-only loan and installment inquiries

`loan_inquiry` lists or counts all loans or loans with remaining debt, looks up a specific loan's remaining debt or the customer's total debt, lists or counts installments with an optional paid or unpaid filter, and returns the next unpaid installment or details for a specific installment. A specific debt lookup needs a loan reference. For other inquiries, a supplied loan reference narrows the scope. A specific installment can be identified by its Gregorian due date, a trusted selection, or exact reference. An ambiguous date may match installments from multiple loans.

The backend reads one customer-scoped snapshot of recorded debt and installment statuses. Next unpaid means the earliest due unpaid installment, including older unpaid installments, ordered by due date and then stable record ID. The tool does not classify arrears or convert calendar dates. Verified results use rials and Gregorian dates, with structured details in the Inspector and in the conversation when its attempt trace is available. The read creates no confirmation, transaction, or reconciliation.

For manual acceptance in a fresh synthetic V2 session, ask `بگو چند تا وام پرداخت نشده دارم`, then `چقدر بدهی وام دارم؟`, `چند تا قسط پرداخت کردم؟`, and `قسط بعدی وام ازدواجم چقدره؟`. The current seed has two loans with debt totaling 5,700,000,000 rials, one paid installment, and four unpaid installments. Check one inference per message in the Inspector, and compare the loan and installment records before and after the read. To verify updated data, perform an independently authorized synthetic installment payment and repeat the inquiry.

### V2.7.6.0.6-E contextual banking references

V2 projects up to 12 distinct references from the latest 32 committed tool records. Only completed tasks with a verified successful tool result contribute. The projection is inside State in every input profile. It carries roles and installment loan scope without reopening completed tasks. Beneficiaries and destinations use turn-local handles. The Inspector retains committed-turn provenance separately.

The model must propose a compatible argument when the current message explicitly refers to a past entity or value. The backend checks the original expression, the session-scoped antecedent, current ownership and eligibility, and proposed identity before staging the canonical value. Multiple plausible references require the user to specify the intended entity. Transfer funding references require an explicit source cue such as `از همین حساب`. Past details cannot satisfy a current method reaffirmation or replace independent financial approval.

For manual acceptance, read the savings account balance in a fresh synthetic session, then type `از همین حساب میتونی 500 تومن بزنی برای علی`. In compact mode, inspect **Recent references** and the source span in **Evidence spans**. Choose **۵۰۰ هزار تومان** and check that the existing transfer keeps the savings account and asks for the remaining method. Stop before approving. If an incomplete generation occurs, inspect the provider completion evidence separately.

### V2.7.6.0.6-D aggregate balances and failed attempts

`balance` supports `SINGLE` (default), `TOTAL`, and `LIST`. For aggregates omit `source_reference`. Use `account`, `card`, or `combined` scope. An omitted scope inherits a pending task's scope, or defaults to combined for a new request. A model-proposed aggregate continuation retains the task ID while replacing the pending single-resource question.

Aggregates read one owner-scoped snapshot. Active accounts and active cards linked to active accounts contribute, and each underlying account is counted once. Itemized rows group linked resources under the same balance. The reply reports excluded resources when a total is partial.

Ollama completion rejection records available done status, finish reason, output budget, generated tokens, and field-presence flags. A failed turn is shown in the current tab without entering committed chat or model history. A refresh clears that tab-local display. The raw attempt remains subject to existing trace retention and capture policy.

Manually try `موجودی کل حسابام چقدره` and `موجودی همه حسابامو جدا جدا بگو` in a fresh synthetic V2 session. Check the total, row count, and one inference in the Inspector. If an incomplete response occurs, check that both the submitted message and the Persian error appear and that switching modes sends no request.

### V2.7.6.0.6-B Persian reference grounding

Ordinary V2 argument staging uses the same bounded reference evidence for funding, loans, and installment aliases. The matcher checks the proposed base against customer-scoped candidates and records the original span, offsets, and comparison operations. Payment and inquiry use the scoped installment register. Ordinals such as `قسط اول` and `قسط دوم` are fixture aliases within a loan, including installments already paid. Existing dates, amounts, exact identifiers, recipient names, and trusted choice bindings retain their separate evidence rules. Balance retains its existing read-only semantic reference policy.

In a fresh synthetic session, type `وام ازدواجم رو پرداخت کن`. If the model proposes `وام ازدواج`, the Inspector should show the original span `وام ازدواجم`, effective argument `وام ازدواج`, and the resolved marriage loan. The next question should ask which installment. Type `قسط دوممو از حساب اصلیم پرداخت کن` and check that any prepared summary identifies the chosen installment and still requires independent confirmation. Stop before approving. In a separate session try `چقدر از وام مسکنمو مونده؟` and inspect the comparison operations.

| Path | Responsibility |
| --- | --- |
| `app/main.py` | FastAPI routes, response assembly, and static files |
| `app/contracts.py` | Pydantic request, State, task, selection, and context schemas |
| `app/task_policy.py` | Semantic requirements, evidence checks, and state transitions |
| `app/state.py` | In-memory sessions and atomic turn updates |
| `app/rule_based_processor.py` | Legacy baseline exercised by isolated tests |
| `app/context_builder.py` | Read-only inspection snapshots and bounded history |
| `app/tools_catalog.py` | Three provider-independent tool descriptions and generated JSON Schemas |
| `app/openrouter_smoke.py` | Configuration, catalog preflight, SDK transport, and native tool adapters |
| `app/ollama.py`, `scripts/smoke_test_ollama.py` | Loopback-only native chat adapter and standalone synthetic smoke test |
| `scripts/smoke_test_openrouter.py` | Standalone synthetic request cases and diagnostics |
| `static/index.html`, `styles.css`, `app.js` | Conversation and JSON inspector |
| `static/fonts/` | Locally served [Shabnam v5.0.1 Without Latin](https://github.com/rastikerdar/shabnam-font/tree/v5.0.1/dist/Without-Latin) and its upstream license |
| `tests/` | Contract, rule, session, context, and API tests |
| `AGENTS.md` | Persistent repository guidance for coding agents |
