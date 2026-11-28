# Dialogue Engine Design

- Version: 0.1.4
- Status: Draft
- Jira: Task 04 — System Architecture Design, Subtask 01 — Core Architecture & Component Design

## Initial MVP dialogue alignment

The [five neural capabilities](../dataset/intent_taxonomy.md) are routed to deterministic tasks. Card-to-card and account-to-account both use the existing transfer FSM with their method. Owned account/card listing and recent transaction inquiry use distinct authorized read contracts independent of balance. Dialogue controls bind to the active task, pending prompt or explicitly scoped suspended task. Standalone greetings are conversational. Resume, correction, denial and cancellation use existing state guards; transfer gates and FR-024 remain in effect. The training pilot annotates these controls. Runtime control parsing and integration verification remain application implementation work.

## Scope and ownership

NLU interprets language. DialogueStateManager owns validated state and applies guarded transitions. ContextBuilder reads authorized state to supply the minimum [DialogueContext](nlu_engine_design.md). TaskManager handles ordering, lifecycle and dependencies, SlotManager handles evidence and validation, and task definitions specify required slots and applicable FSM rules. Deterministic DialoguePolicy proposes the next permitted action. BankingExecutor independently validates and executes through controlled MCP. Persian NLG renders permissible data. Use lightweight Python modules and Enum transition rules without a workflow framework or LLM controller.

## State and contract inventory

Illustrative Pydantic field specifications. The [API](api_and_runtime_design.md) defines the wire contract; the tables below define the core semantics. Use closed typed variants, safe references and strict positive Integer IRR at the transfer boundary.

| Contract | Fields and semantics |
|---|---|
| SlotValue | slot_type, value: SlotData or absent, status, source, evidence_ids. SlotData is a tagged union of ValidatedMoney, scoped resource reference, transfer method, currency, question/topic text or an unvalidated typed candidate. Validated status requires the type and boundary check for the slot. |
| ValidatedMoney | original_amount: exact Decimal, currency: Currency, amount_irr: StrictInt; positive, exactly converted and bounded under the approved synthetic convention in [NLU design](nlu_engine_design.md). |
| TaskState | task_id, intent, status, slots, version, detail_revision, depends_on, conditions, requested_order, confirmation, authorization, operation_id, outcome. Gate references may be absent until established. A transfer must have a logical operation identity before confirmation is requested. |
| ConfirmationReference / AuthorizationReference | Safe trusted references to user, session, task, logical operation and exact financial-detail revision, plus approved validity status. Only trusted confirmation/OTP paths create them. Never contain raw OTP. |
| TaskDependency / ValidatedTaskCondition | Trusted predecessor task reference and REQUIRES_SUCCESS; BALANCE_AT_LEAST with authorized balance task/resource and validated required amount. Evaluate only with established allowed evidence. No arbitrary expressions. |
| OperationOutcome | Safe established or unresolved summary and scoped authoritative operation reference, never an independent financial record. |
| DialogueState | session_id, user_reference, state_version, active_task_id, tasks, pending_task_ids, suspended_task_ids, continuation_pending, last_action, turn_index. Optional active/action/continuation fields. |
| PendingContinuation | Compound group reference, remaining eligible independent task IDs, state version and explicit decision status. A boolean or unrelated AFFIRM cannot resume operations. |
| DialogueAction | action_type, task_id, expected_task_version, expected_state_version, payload. Use a discriminator with typed payload appropriate to action. Task fields optional only for session-level responses. |
| BankingOperation | Typed balance/authorized read or transfer request, validated fields, trusted session/task and current version evidence, and for transfers logical identity, confirmation and OTP references. Not an executable model payload. |
| BankingResult | ESTABLISHED_SUCCESS, DEFINITIVE_REJECTION, ESTABLISHED_FAILURE, UNKNOWN_OUTCOME or UNAVAILABLE. Safe typed outcome details and scoped authoritative reference as applicable. After possible execution without proof use UNKNOWN_OUTCOME. |
| AssistantResponse | request_id, session_id, message, response_type, task_id, options, input_requirement, optional safe_operation_reference. No model traces, authorization references, banking secrets or sensitive context. The reference identifies an owned durable operation but is never an authorization credential. |
| ResponseOption / InputRequirement | Option id and label. Requirement carries supported input type, scoped task/action reference and safe display metadata. Client returns are untrusted and checked against session, task, current action and versions. |

SlotStatus is MISSING, CANDIDATE, AMBIGUOUS, INVALID or VALIDATED. Missing may gain typed evidence. Conflicts become ambiguous, failed checks invalid, and only independently checked evidence becomes validated. Corrections or stale resource evidence can demote a slot and force revalidation. Preserve safe turn/evidence IDs and provenance without permanently retaining raw messages. An entity «رضا» is a name candidate, a destination slot can be ambiguous, and only a resolved authorized resource is a validated destination. Validated slots do not establish confirmation or authorization.

State version advances monotonically for session updates. Task version guards task lifecycle changes. Detail revision binds the exact financial fields and invalidates both gates on material changes. Redis coordinates versioned dialogue state; PostgreSQL remains authoritative for money. At most one active task, valid owned references, unique disjoint queue/suspension/terminal memberships, valid acyclic dependencies, no cross-session leakage or raw secrets. See the [data design](data_storage_design.md) for Redis keys, serialization, TTL and WATCH / MULTI / EXEC.

## Task requirements and lifecycle

Balance inquiry needs an authorized account/card reference and type where needed. Use a single deterministically eligible source under approved rules; otherwise clarify. Transfer requires method, source, destination, positive valid amount and established unit. Recipient name is an optional resolution path. Banking question needs question text, optionally a topic, and remains FR-017 Should.

| From | Event and guard | To and updates |
|---|---|---|
| CREATED | Activate owned task in order | COLLECTING_SLOTS, start current slot checklist. |
| COLLECTING_SLOTS | Candidate fields complete | VALIDATING, verify fields and permissions. |
| VALIDATING | Missing, ambiguous or correctable invalid data | COLLECTING_SLOTS, record typed status and ask for correction. |
| VALIDATING | Definitively prohibited or unrecoverable pre-execution fault | REJECTED or FAILED, with established basis and no financial effects. |
| VALIDATING | Complete transfer fields independently valid | Establish or verify the logical operation identity, then enter AWAITING_CONFIRMATION and render the full current summary. |
| AWAITING_CONFIRMATION | Explicit approval matches current session, task, logical operation and detail revision | AWAITING_AUTHORIZATION, retain trusted confirmation reference. |
| AWAITING_AUTHORIZATION | OTP missing, expired or mismatched | Stay AWAITING_AUTHORIZATION unless confirmation stale, then return to AWAITING_CONFIRMATION. Never execute. |
| COLLECTING_SLOTS or VALIDATING before operation persistence | Candidate detail correction | Stay in or return to COLLECTING_SLOTS; update untrusted candidate evidence only. No persisted gates exist. |
| AWAITING_CONFIRMATION or AWAITING_AUTHORIZATION for a persisted operation | Material correction begins | CORRECTION_PENDING only after authoritative validate_transfer correction-begin invalidates prior gates; retain same operation ID and collect revised details. |
| CORRECTION_PENDING | Complete revised details independently validated by validate_transfer correction-complete | AWAITING_CONFIRMATION at the new detail revision; require full summary, fresh confirmation and mock OTP. |
| CORRECTION_PENDING | Missing or invalid revised detail | Stay CORRECTION_PENDING and collect/correct fields. Previously stored details are never executable. |
| COLLECTING_SLOTS, VALIDATING or either awaiting state | Eligible interruption before execution | SUSPENDED, preserve task and scope; no financial action. |
| SUSPENDED | Explicit unambiguous resume and valid session | VALIDATING, recheck slots and gate validity. |
| CREATED or unpersisted local task | Local cancellation before a financial operation exists | CANCELLED locally; no MCP mutation is needed. |
| Persisted pending operation in collecting, validating, correction-pending, awaiting or SUSPENDED | cancel_transfer establishes cancellation before execution boundary | CANCELLED only after authoritative cancellation evidence; no effects from this operation. |
| Persisted operation with uncertain cancellation or execution | Outcome is not established | UNKNOWN_OUTCOME; reconcile with get_operation_status and do not claim cancellation. |
| AWAITING_AUTHORIZATION | Valid bound OTP, current versions, and permitted execution reservation | Verify and reuse the established operation identity. The independent executor revalidates all prerequisites before EXECUTING. A blocked precondition yields no execution. |
| EXECUTING | Authoritative successful result, definitive rejection or established failure | COMPLETED, REJECTED or FAILED respectively; keep authoritative outcome reference. |
| EXECUTING | Timeout or ambiguous return after possible execution | UNKNOWN_OUTCOME, reconcile same operation without unguarded retry. |
| UNKNOWN_OUTCOME | Authoritative reconciliation | COMPLETED, REJECTED or FAILED as established. |
| UNKNOWN_OUTCOME | Authoritative evidence cancellation committed and no financial effects occurred | CANCELLED. Missing record, timeout, disconnect or observer uncertainty is insufficient. |

```mermaid
stateDiagram-v2
  [*] --> CREATED
  CREATED --> COLLECTING_SLOTS
  COLLECTING_SLOTS --> VALIDATING
  VALIDATING --> COLLECTING_SLOTS: missing or invalid
  VALIDATING --> AWAITING_CONFIRMATION: establish identity before confirmation
  VALIDATING --> REJECTED: prohibited
  VALIDATING --> FAILED: established failure
  AWAITING_CONFIRMATION --> AWAITING_AUTHORIZATION: current explicit confirmation
  AWAITING_AUTHORIZATION --> AWAITING_AUTHORIZATION: invalid or expired OTP
  AWAITING_AUTHORIZATION --> AWAITING_CONFIRMATION: stale confirmation
  COLLECTING_SLOTS --> VALIDATING: correction
  AWAITING_CONFIRMATION --> CORRECTION_PENDING: authoritative correction-begin invalidates gates
  AWAITING_AUTHORIZATION --> CORRECTION_PENDING: authoritative correction-begin invalidates gates
  CORRECTION_PENDING --> CORRECTION_PENDING: collect revised details; never execute old snapshot
  CORRECTION_PENDING --> AWAITING_CONFIRMATION: correction-complete independently validates new revision
  COLLECTING_SLOTS --> SUSPENDED
  VALIDATING --> SUSPENDED
  AWAITING_CONFIRMATION --> SUSPENDED
  AWAITING_AUTHORIZATION --> SUSPENDED
  SUSPENDED --> VALIDATING: revalidate
  CREATED --> CANCELLED: local only before operation exists; otherwise authoritative cancel_transfer
  COLLECTING_SLOTS --> CANCELLED: local only before operation exists; otherwise authoritative cancel_transfer
  VALIDATING --> CANCELLED: local only before operation exists; otherwise authoritative cancel_transfer
  AWAITING_CONFIRMATION --> CANCELLED: authoritative cancel_transfer
  AWAITING_AUTHORIZATION --> CANCELLED: authoritative cancel_transfer
  SUSPENDED --> CANCELLED: local only before operation exists; otherwise authoritative cancel_transfer
  CORRECTION_PENDING --> CANCELLED: authoritative cancel_transfer
  AWAITING_AUTHORIZATION --> EXECUTING: verify established identity and independently revalidate after reservation
  EXECUTING --> COMPLETED
  EXECUTING --> REJECTED
  EXECUTING --> FAILED
  EXECUTING --> UNKNOWN_OUTCOME
  UNKNOWN_OUTCOME --> COMPLETED: reconciled
  UNKNOWN_OUTCOME --> REJECTED: reconciled
  UNKNOWN_OUTCOME --> FAILED: reconciled
  UNKNOWN_OUTCOME --> CANCELLED: authoritative cancellation and no effects
```

Balance: CREATED → collect/resolve source → VALIDATING with trusted identity, ownership and permission → EXECUTING authorized read → COMPLETED or safe rejected/failed read. No transfer confirmation or OTP. A request during collection can suspend or queue existing work under policy, never silently replace it. Clarify ambiguous suspension references. Terminal handling removes work from active membership. Uncertain transfers are blocked from competing execution or dependent continuation. They must not permanently block unrelated safe activity without a defined reason. A pre-operation task can be cancelled locally; once an operation is persisted, cancellation goes through cancel_transfer. A committed transfer cannot be cancelled retroactively. Uncertain results require authoritative reconciliation. Cancel and execute serialize on the authoritative PostgreSQL operation row; see the [banking design](banking_integration_design.md).

## FR-024 and deterministic policy

Respect required ordering. If a prerequisite fails, stop affected dependent tasks. Following failure or cancellation, pause remaining financial operations, ask whether eligible independent work should continue, and wait for explicit user direction bound to the current PendingContinuation and eligible task set. Unknown results do not establish success or failure and must block dependent execution until resolved. If cancellation leaves a prerequisite unsatisfied, its dependent cannot run. Independent sessions may proceed concurrently while work stays sequential within each session.

```mermaid
flowchart TD
  Next["Next ordered task"] --> Guard{"Prerequisites established?"}
  Guard -->|Yes| Run["Run permitted task"]
  Guard -->|Failed or cancelled prerequisite| Block["Stop affected dependent tasks"]
  Guard -->|Unknown| Wait["Block dependent execution and reconcile"]
  Wait --> Guard
  Run --> Outcome{"Authoritative outcome"}
  Outcome -->|Success| Next
  Outcome -->|Failure or cancellation| Pause["Pause remaining financial operations"]
  Outcome -->|Unknown| Reconcile["Reconcile this logical operation without re-executing"]
  Reconcile -->|Established result only| Outcome
  Block --> Pause
  Pause --> Ask["Ask about eligible independent tasks"]
  Ask --> Choice{"Current explicit continuation?"}
  Choice -->|Yes| Next
  Choice -->|No or pending| Hold["Hold or cancel as directed"]
```

Representative rule order: invalid request/session; relevant unresolved outcome; applicable cancellation/correction; pending continuation; uncertain interpretation; missing slots; ambiguous slots; invalid slots; missing confirmation; missing authorization; eligible banking action; verified/non-financial response. Context applies throughout. Suspension/resumption and safe unrelated requests use explicit scoped rules, without bypassing uncertainty or overriding guards. Policy proposes actions and never invokes MCP.

## Versioned action payloads

Every stateful action checks current session, expected state/task versions, applicable details and valid transition. A stale UI option cannot establish a transition. The payloads below are discriminated, not open dictionaries.

| Action | Typed payload and applicability | Effect / capability |
|---|---|---|
| CLARIFY_INTENT, CLARIFY_METHOD | Safe intent/method choices when unresolved | Ask; no capability. |
| REQUEST_SLOT | Required SlotType when missing | Collect; none. |
| RESOLVE_AMBIGUITY | Scoped slot and approved options, or proposed authorized lookup | Ask or resolve. Authorized recipient/validation reads via executor when needed, without transfer-only gates. |
| REQUEST_CORRECTION | Invalid slot and safe reason | Request re-entry; none. |
| REQUEST_CONFIRMATION | Verified method/source/destination/value/unit and detail revision | Render current summary; none. |
| REQUEST_AUTHORIZATION | Current confirmation and scoped action reference, with no raw OTP | Prompt for structured event; no financial operation. |
| EXECUTE_BANKING_OPERATION | Validated BankingOperation | Independently check and invoke controlled capability. Transfer requires bound gates; ordinary authorized reads do not. |
| CANCEL_TASK, SUSPEND_TASK, RESUME_TASK | Scoped task reference and transition reason; cancel/suspend before boundary, resume revalidates | Local cancellation only before operation persistence; persisted cancellation calls cancel_transfer and reports established outcome. Suspend/resume are guarded transitions; authorized validation reads only if required. |
| REQUEST_CONTINUATION | Current PendingContinuation | Ask and wait; none. |
| HANDLE_UNKNOWN_OUTCOME | Scoped logical identity and safe status | Present uncertainty and use permitted reconciliation capability if available. |
| HANDLE_SERVICE_FAILURE, UNSUPPORTED_REQUEST | Safe category and user-facing reason | Return limitation; no capability. |
| PROVIDE_RESPONSE | Verified outcome or permitted non-financial data | Render; no capability; optional verified FAQ retrieval only. |
| Safe rejection outcome | INVALID_REQUEST or STALE_STATE with safe reason | Reject or ask to refresh; no execution. |

The transfer sequence is to validate complete details, establish the logical operation identity, request explicit confirmation bound to the operation and current details, verify transaction-bound mock OTP, coordinate the guarded execution reservation, independently validate execution prerequisites, and execute only the authorized operation. Reuse the same identity on retry. A deliberately new transfer requires a distinct identity and fresh confirmation and authorization, even if its details match an earlier transfer. Material corrections invalidate both previous gates. The [banking design](banking_integration_design.md) defines persistence, lifecycle, revision binding, cancellation, idempotency and reconciliation.

The executor verifies all prerequisites independently. Validated BankingResult → state manager → policy → NLG. Successful wording requires authoritative established success. Preparation, confirmation, OTP verification, material correction and cancellation use their applicable controlled MCP capabilities whenever authoritative operation or gate metadata changes; Redis is synchronized only after that change is established. Structured mock OTP enters via trusted ingress and verifier, binds exactly to the operation, and returns only a safe reference. Raw OTP bypasses NLU/LLM and is never stored or logged. Natural text is not OTP authorization. See the API and banking specifications for ingress, binding and reconciliation.

## Persian template response design

TemplateRegistry holds approved Python templates/dictionaries. TemplateSelector matches typed action/outcome, PersianFormatter formats validated numbers and original currency, ResponseRenderer verifies and renders permitted fields, and ResponseGenerator returns AssistantResponse. Missing required fields produce a controlled failure. No invented balance, amount, identity, status, operation reference or banking policy. No Jinja2 or generative model required. Options can express method, authorized recipient/account/card, confirmation, mock OTP input and continuation, under current server checks. A safe operation reference is shown after authoritative preparation and before execution, preferably in the confirmation interaction; it is an identifier, not a credential. Authorized status lookup through chat uses get_operation_status and independently verifies ownership, including from a new valid session of the same user. Loss of both session state and reference leaves recovery discoverability as a PoC limitation. Task 05 must include authorized status requests in taxonomy/evaluation coverage without finalizing labels here. For optional FR-017, retrieve verified, versioned static knowledge with a designated content owner. Prefer lexical and dense retrieval together where useful. Return approved snippets or deterministic Persian templates, and express uncertainty when support is insufficient. Generative synthesis is optional. Balances and transaction history come only from authorized authoritative banking capabilities and remain subject to approved capability scope. A dedicated vector database requires demonstrated need.

Illustrative expected wording, using synthetic references only:

| Situation | Persian response |
|---|---|
| Greeting / missing amount | «سلام، چه کمکی می‌خواهید؟» / «چه مبلغی می‌خواهید منتقل کنید؟» |
| Missing currency / source / destination | «مبلغ به ریال است یا تومان؟» / «از کدام حساب یا کارت؟» / «مقصد را مشخص کنید.» |
| Method / ambiguous recipient | «کارت‌به‌کارت یا حساب‌به‌حساب؟» / «کدام گیرندهٔ مجاز را انتخاب می‌کنید؟» |
| Invalid amount / unavailable resource | «مبلغ معتبر نیست.» / «این حساب یا کارت در دسترس نیست.» |
| Confirmation / revised confirmation | «کارت‌به‌کارت از کارت الف به کارت ب، ۲۵۰۰۰ ریال. تأیید می‌کنید؟» / «مبلغ اصلاح شد. حساب‌به‌حساب از حساب الف به حساب ج، ۳۰۰۰۰ ریال. تأیید می‌کنید؟» |
| Mock OTP / invalid or expired authorization | «احراز آزمایشی این انتقال را تکمیل کنید.» / «احراز آزمایشی معتبر نیست؛ دوباره تلاش کنید.» |
| Verified balance / established success / insufficient funds | «موجودی حساب الف ۱۰۰۰ ریال است.» / «انتقال آزمایشی انجام شد.» / «موجودی کافی نیست. انتقال انجام نشد.» |
| Cancellation / suspension / resumption | «انتقال لغو شد.» / «این درخواست موقتاً متوقف شد.» / «درخواست قبلی را ادامه می‌دهیم.» |
| Unsupported / model unavailable / service failure | «این عملیات پشتیبانی نمی‌شود.» / «اکنون امکان پردازش درخواست نیست.» / «استعلام موجودی در دسترس نیست.» |
| Unknown / continuation / stale | «نتیجهٔ انتقال هنوز مشخص نیست.» / «آیا درخواست مستقل باقی‌مانده را ادامه دهیم؟» / «این انتخاب قدیمی است؛ دوباره انتخاب کنید.» |
| Verified FAQ / unavailable facts | «استعلام موجودی یعنی مشاهدهٔ ماندهٔ حساب.» / «اطلاعات تأییدشده‌ای برای این پرسش ندارم.» |

## Representative multi-turn flows

Illustrative design traces, not executed tests. A/B/C are safe aliases. Card/account references and amounts below are synthetic. Each transfer uses the same explicit full confirmation, structured bound OTP event, independent execution checks, and authorized MCP/authoritative result path shown above. References are canonical sequences or related behavior, not claims of identical scenario text.

| Flow and traceability | User turns → interpretation and state → action, bank result and response |
|---|---|
| Balance, SC-001 and SC-002 | «موجودیم؟» → BALANCE_INQUIRY; if several authorized sources ask «کدام حساب؟» → «حساب الف» fills validated source → authorized balance read executes and returns ۱۰۰۰ IRR → COMPLETED: «موجودی حساب الف ۱۰۰۰ ریال است.» |
| Card transfer with missing fields, SC-061 | «کارت‌به‌کارت کن» → MONEY_TRANSFER with CARD_TO_CARD, COLLECTING_SLOTS. Ask source, destination and amount → «از کارت الف»، «به کارت ب»، «۲۵۰۰۰ ریال» fill slots. AWAITING_CONFIRMATION: «کارت‌به‌کارت از کارت الف به کارت ب، ۲۵۰۰۰ ریال. تأیید می‌کنید؟» → «بله» and matching structured OTP → authoritative success → «انتقال آزمایشی انجام شد.» |
| Account transfer, SC-016 | «از حساب الف به حساب ب ۲۵۰۰۰ ریال بفرست» → method ACCOUNT_TO_ACCOUNT, typed references and amount; validate → «حساب‌به‌حساب از حساب الف به حساب ب، ۲۵۰۰۰ ریال. تأیید می‌کنید؟» → «تأیید می‌کنم» and OTP → independent MCP call → COMPLETED on established success: «انتقال آزمایشی انجام شد.» |
| Ambiguous recipient, SC-014 and SC-062 | «از کارت الف برای رضا ۲۵۰۰۰ ریال کارت‌به‌کارت کن» → candidate recipient name; authorized history returns two eligible matches → RESOLVE_AMBIGUITY → «کارت ب» validates destination → «کارت‌به‌کارت از کارت الف به کارت ب، ۲۵۰۰۰ ریال. تأیید می‌کنید؟» → current approval and OTP → established completion: «انتقال آزمایشی انجام شد.» |
| Material correction, SC-031 and SC-032 | Pending confirmed account transfer A→B, «مبلغش را ۳۰۰۰۰ ریال کن» → CORRECT_INFORMATION, update amount and clear gates → «حساب‌به‌حساب از حساب الف به حساب ب، ۳۰۰۰۰ ریال. تأیید می‌کنید؟» Old OTP rejected. Current approval and fresh OTP precede execution and authoritative success: «انتقال آزمایشی انجام شد.» |
| Cancellation, SC-033 | Pending transfer before boundary, «لغوش کن» → CANCEL_TASK on owned current task, clear gates → CANCELLED, no financial invocation → «انتقال لغو شد.» |
| Interruption/resumption, SC-035 and SC-064 | During transfer collection, «اول موجودیمو بگو» → suspend, authorized balance completes → «موجودی حساب الف ۱۰۰۰ ریال است.» «انتقال قبلی رو ادامه بده» → RESUME_TASK, revalidate task → «حساب‌به‌حساب از حساب الف به حساب ب، ۲۵۰۰۰ ریال. تأیید می‌کنید؟» → fresh applicable gates and authoritative completion: «انتقال آزمایشی انجام شد.» |
| Multiple transfers then balance, SC-036 and SC-065 related | From the [compound NLU example](nlu_engine_design.md), offer sequential collection. «هر دو از حساب الف، حساب‌به‌حساب؛ مبلغ دوم تومان» supplies fields and unit under scope, resolve each authorized destination. Confirm separately: «حساب‌به‌حساب از حساب الف به حساب علی، ۱۰۰۰۰۰ تومان. تأیید می‌کنید؟» and after completion «حساب‌به‌حساب از حساب الف به حساب رضا، ۲۰۰۰۰۰ تومان. تأیید می‌کنید؟» Each has own OTP, authoritative result and success notice. Read authorized balance last → render only returned value. |
| Compound prerequisite failure, SC-038 and SC-039 | «اول موجودی رو بگو، اگه کافی بود برای رضا بفرست؛ بعد موجودی حساب ب رو بگو» → typed balance dependency and independent read. First read fails definitively, dependent transfer stops, ask «استعلام در دسترس نیست. استعلام مستقل حساب ب را ادامه دهیم؟» Wait for current explicit «بله، حساب ب» before authorized second read. |
| Unknown result and reconciliation, SC-054 and SC-055 | «نتیجهٔ انتقال چی شد؟» references pending account transfer already approved under full summary and OTP. MCP return absent after possible execution → UNKNOWN_OUTCOME, no retry effects → «نتیجهٔ انتقال هنوز مشخص نیست.» Later authoritative lookup of same identity establishes success → «انتقال آزمایشی انجام شد.» |
| Unsupported, SC-029 and SC-040 | «با پایا بفرست» → established unsupported capability → safe unsupported action, no execution → «این عملیات پشتیبانی نمی‌شود.» |
| Structured OTP, SC-043–SC-046 | «حساب‌به‌حساب از الف به ب ۲۵۰۰۰ ریال بفرست» → «حساب‌به‌حساب از حساب الف به حساب ب، ۲۵۰۰۰ ریال. تأیید می‌کنید؟» → bound explicit approval. Text cannot satisfy OTP, show «احراز آزمایشی این انتقال را تکمیل کنید.» Structured event goes directly to verifier. Mismatch stays pending; matching current bound reference permits guarded execution and only authoritative success is rendered. |

## Traceability, implementation limits and open decisions

FR-004–FR-024, NFR-005–NFR-008 and NFR-012–NFR-014. See [requirements](../requirements/requirements.md), [use cases](../requirements/use_cases.md), [reference scenarios](../requirements/conversation_scenarios.md), [dialogue research](../research/dialogue_management_and_nlg.md) and [system decision register](system_architecture.md). No banking operation, application or test has been implemented. API, data and banking specifications resolve same-session coordination, binding and authoritative recovery. Template inventory validation and test setup belong to later Foundation and evaluation work.

## Social turns and sequential reads

Recognize gratitude, greeting and closure as deterministic dialogue controls. A thank-you can be acknowledged in Persian alongside a new banking request and is a social-only turn when no request is present. Keep a single active task, pending and suspended queues, and the existing per-task FSM. Combine independent authorized read results in a single Persian response when available. Clarification retains queued tasks and scoped references. A comparison after listing depends on the established resource selection. Preserve FR-024 failure, cancellation and continuation rules for financial tasks.

## Implemented read-flow slice

The local orchestrator registers ordered read candidates and advances one active task at a time. It retains later tasks while clarifying owned resource selection, records authoritative tool results and renders successful and failed reads distinctly. The current FSM slice covers pending, active, awaiting selection, completed, failed and cancelled. Transfer dependencies and the full FR-024 mutation workflow remain separate implementation work.
