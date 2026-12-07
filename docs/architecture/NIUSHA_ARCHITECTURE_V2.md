# Niusha — Agentic Banking Assistant Architecture V2

> **Phase 8 update:** V1 coexistence in this historical baseline is superseded by the explicitly approved V1 retirement. V2 is the only active architecture; current setup and state redesign details are in README and the phase notes. Safety and ownership principles remain in force.

**Architecture Specification | Revision 1.0 | 2026-12-02**  
**Status:** Conceptual architecture agreed; implementation pending.  
**Repository:** `banking-assistant-core`  
**Audience:** Developers, architects, and Codex implementation agents.

## 0. How to use this specification

This document consolidates the eight groups of ten architectural principles agreed in the design discussion, Hybrid Task Management (method C), and the subsequently approved parallel V1/V2 development strategy, modular project organization and phased roadmap. It is the proposed baseline reference for V2, not an assertion that V2 already exists in the repository. No repository inspection, code modification, runtime test or benchmark was performed to prepare this document.

**MUST** identifies a requirement from the agreed architecture or a necessary safety invariant. **SHOULD** identifies a recommended implementation detail. **OPEN** identifies a decision that remains to be settled during a phase, not permission to silently change the architecture. Examples of schemas, names, fixture values and method signatures are design illustrations unless explicitly specified as invariants. Preserve agreed boundaries even if the physical implementation uses fewer classes than the logical design.

### Contents

1. Purpose, scope and non-goals
2. Architectural overview and dependency boundaries
3. Canonical input and intelligence contracts
4. Tool framework and seven registered tools
5. Hybrid task management and lifecycle
6. Runtime orchestration and multiple calls
7. Validation and confirmation protocol
8. Banking service and stateful simulator
9. Business workflows
10. Storage, history and observability
11. Concurrency, scaling and failure handling
12. Response generation and UI
13. Provider integration and prompt policy
14. Project structure and coexistence with V1
15. Phased implementation roadmap and baseline gates
16. Deferred evaluation and lightweight intelligence
17. Open design decisions and change control
18. Traceability: all 80 agreed principles

## 1. Purpose, scope and non-goals

Niusha is a Persian-language banking assistant. V2 uses an existing pretrained LLM through native tool calling to interpret natural language, choose business operations, extract arguments and resolve references. A deterministic runtime controls execution; business workflows own banking procedures; a simulator provides stateful synthetic banking data and API behavior.

The immediate objective is a stable functional agent, not a production-ready banking system or a model benchmark. V2 must support balance inquiry, money transfer and installment payment; incomplete or ambiguous requests; explicit correction, confirmation and cancellation; several tasks per session; several native tool calls in one model response; and a full local development inspector.

**Initial operating policy:** one inference per processed user message, including typed or clicked replies. No semantic router bypass, second model, automatic LLM retry, custom-JSON fallback or hidden V1 fallback. A provider failure can end a turn without a usable inference result; it does not authorize a retry. Future agent-loop capability may be represented by a policy boundary but is not enabled in V2's initial baseline.

The longer-term goal is approximately 70,000 concurrent users, eventually using validated teacher data and lighter Persian semantic components if appropriate. This is a design target, not a measured capacity or current service-level commitment.

**Out of scope until the functional baseline is stable:** systematic evaluation harness, large labeled dataset, model comparisons, training/fine-tuning, teacher dataset generation, formal performance benchmarking, distributed storage/queues, GPU cluster, real banking integration. Small component and safety regression test sources and manual functional acceptance remain part of development; they are not the deferred evaluation framework.

## 2. Architectural overview

The five logical layers are interaction, intelligence, agent runtime, business workflows and banking infrastructure. Tools are the boundary between the intelligence contract and workflow orchestration; they may be organized in a dedicated package. State and history stores are cross-cutting infrastructure, not hidden LLM memory.

```mermaid
flowchart TD
    U[User / Chat UI] --> R[Agent Runtime]
    R --> C[Context Builder]
    S[(Session / Chat / Task / Tool History)] --> C
    G[Tool Registry] --> C
    C --> P[Provider Adapter / LLM]
    P --> O[Answer + Tool Calls]
    O --> R
    R -->|Answer only| F[Response Policy / Generator]
    R -->|Validated calls| D[Dispatcher]
    G --> D
    D --> T[Business Tools / Task Tools]
    T --> W[Business Workflows]
    W --> B[Banking Service Interface]
    B --> M[Mock Banking Adapter]
    M --> L[(Synthetic Banking Data / Ledger)]
    W --> R
    R --> S
    R --> X[(Development Trace)]
    R --> F
    F --> U
```

### Responsibility and ownership

| Component | Owns | Must not own |
|---|---|---|
| Interaction | UI, authenticated session binding, HTTP request/response, inspector | Banking decisions or trusted task mutation |
| Intelligence | Language understanding, tool selection, argument extraction, reference proposal, safe general answer | Financial execution, state authority, authentication |
| Registry / tools | Tool definitions, typed argument contracts, invocation interface | Arbitrary direct state mutation or low-level bank access by the model |
| Runtime | Inference budget, dispatch, target binding, state transitions, confirmation, conflict handling, response assembly | A second rule-based natural-language interpreter |
| Workflow | Domain-specific requirements, validation, read APIs, preparation and authorized execution | Unbounded model calls or client identity selection |
| Banking service | Authorized customer-scoped data, transactions, atomic balance and ledger changes, idempotency | Conversation semantics |
| Stores / observability | Durable or in-memory records according to environment; audit and debugging | Injecting raw traces into prompts automatically |

Dependencies SHOULD point toward interfaces. Workflows depend on the banking service interface, not Ollama or a concrete simulator. Tools delegate to workflows, not duplicate their business logic. Runtime can depend on provider and store interfaces without knowing the specific model or future storage technology. Tool instances and workflow logic contain no mutable per-user state.

## 3. Canonical input and intelligence contracts

### 3.1 Logical context

Retain the six canonical concepts: `user_request`, `chat_history`, `state`, `tools_catalog`, `tools_history`, `experiment`. This is the logical internal context, not a requirement to serialize six fields into a single prompt.

| Field | Source | Model projection |
|---|---|---|
| `user_request` | Current user message | Final user-role message, exactly once |
| `chat_history` | Conversation store | Relevant chronological role-preserving messages |
| `state` | Authoritative task store | Compact active-task data, pending input and focus, relevant revision |
| `tools_catalog` | Registry | Native API `tools` parameter, not duplicated catalog text unless provider requires it |
| `tools_history` | Tool history store | Relevant verified results and matching calls, not complete internal API logs |
| `experiment` | Runtime configuration | Only meaningfully relevant context; infrastructure parameters remain outside prompt |

V1 used the last three individual chat messages. V2's exact history-selection algorithm and token budget are OPEN; do not assume the old limit is permanently binding or send unlimited history. Retain complete permitted history separately. Preserve matched assistant/tool records when using provider-native history, and do not fabricate tool results or label runtime-generated text as raw model output. If the chosen provider cannot faithfully encode a historical exchange, project a clearly identified verified summary rather than a fake call.

### 3.2 Internal contracts

```text
AgentRequest
  request_id, session_id, message
  [trusted session/interaction metadata supplied by the server]

LLMRequest
  model, messages[], tools[], generation_config

LLMResponse
  request_id: technical correlation
  answer: string
  tool_calls: list[ToolCall]
  metadata: provider/model, usage, latency, finish status

ToolCall
  name, arguments: object, call_id (provider ID or runtime correlation ID)

AgentResponse
  request_id, message, input_type, options[]
  [structured results / references where appropriate]
```

Identity and access scope come from authenticated server-side session context, never from LLM arguments. `call_id`, `task_id`, `request_id`, `transaction_id` and confirmation identifiers are different concepts. Runtime owns authoritative identifiers; model can only reference legitimate task IDs from context.

The two functional intelligence outputs are **Answer** and **Tool Calls (0..N)**. They can coexist. Metadata is not a semantic instruction. Empty text plus valid tool calls is a normal result. Empty text and no calls, malformed calls, or an incompatible provider response require safe error handling. V1's `kind/tool/slots/task_id/response` semantic proposal is not the V2 wire contract. V1's four `PlannerOutput` groups (`understanding`, `entities`, `state_update`, `decision`) may remain useful in legacy or internal diagnostics; V2 does not ask the LLM to generate them and need not fabricate equivalent data merely for UI compatibility.

V2.8.0 Phase A makes the Intelligence responsibility boundary mandatory. Intelligence interprets natural language, context, roles, references, intent, and dialogue acts. It selects tools, extracts arguments, and produces natural replies. Deterministic backend workflows handle schema and evidence validation, authoritative entity resolution, normalization, lifecycle, business rules, financial authorization and execution, and reconciliation. Do not use natural-language phrase matching to infer semantic actions in the backend. Canonical labels, registered aliases, monetary units, localized templates, and test fixtures are domain data. Legacy language-dependent checks remain migration work.

Operation-specific semantics belong in the selected tool schema. Add no top-level semantic classifications. An answer-only or mixed response can be structurally valid while its text is suppressed by the publication policy. Each accepted message or structured interaction uses one inference. A confirmation proposal still requires independent authorization bound to the exact presentation. Future Intelligence implementations can use the same deterministic workflows.

Validated UI choices project `task_id`, `task_tool`, and `interaction_type`, with `field` and `selected_value` for field selections only. A typed reply can carry a bound target without becoming a structured UI event. Presentation secrets remain server-side.

The V2 Playground accepts free-text edits while a financial task awaits confirmation. The Edit menu opens locally. Selecting a field sends a server-issued action bound to the task revision and presentation and requires one matching business-tool call with `clarify`. Accepted edits and clarifications invalidate the old summary. Financial approval still requires a valid Confirm action and a matching native call. Expired, unexecuted operations can be edited or cancelled. The composer stays disabled through execution and unresolved reconciliation.

## 4. Tool framework

### 4.1 BaseTool and ToolRegistry

```text
BaseTool[Input, Output] (conceptual abstract interface)
  name: unique stable string
  description: model-facing purpose and boundaries
  input_schema: typed argument contract / JSON Schema
  output_schema: typed result contract
  metadata: side-effect category, confirmation policy, other execution hints
  get_definition() -> NativeToolDefinition
  validate_arguments(args) -> typed input or validation error
  invoke(typed_input, trusted_context) -> ToolResult[Output]
```

The registry is the single source of truth for registered tool names, descriptions, input schemas and implementations. It produces native tool definitions and resolves calls to executable objects. Registration rejects duplicate names. Runtime must dispatch only registered and authorized tools. JSON Schema should be generated from typed definitions where practical (Pydantic is a reasonable Python option, subject to repository inspection). Provider schema compatibility must be verified; local validation remains necessary even when the model accepts a schema. Tool output schemas are runtime contracts, not necessarily part of the provider-native tool definition.

Use composition to inject workflows and services. The abstract base must remain small; no banking-specific logic in the base class. A financial tool's metadata identifies potential side effects, but a tool invocation can merely prepare a workflow. Metadata never grants authorization.

### 4.2 Registered tools

| Native name | Conceptual class | Arguments (initial design) | Purpose |
|---|---|---|---|
| `balance` | BalanceTool | optional `task_id`, `source_type`, `source_reference` | Start or complete an inquiry |
| `money_transfer` | MoneyTransferTool | optional `task_id`, `amount`, `recipient`, `transfer_method`, `source` | Start or complete transfer preparation |
| `installment_payment` | InstallmentPaymentTool | optional `task_id`, `loan_reference`, `installment_reference`, `source_reference` | Start or complete installment preparation |
| `loan_inquiry` | LoanInquiryTool | optional `task_id`, `query_type`, `loan_reference`, `installment_status`, `installment_reference` | Read loans, recorded debt, and installment details or status |
| `confirm_task` | ConfirmTaskTool | `task_id` | Propose confirmation of a previously presented operation |
| `cancel_task` | CancelTaskTool | `task_id` | Request cancellation of a cancellable operation |
| `conversation` | ConversationTool | `type` | Publish a deterministic routine social or capability response |

`ConversationTool` is stateless. Intelligence selects `GREETING`, `FAREWELL`, `GRATITUDE`, `INTRODUCTION`, or `CAPABILITIES`. The workflow receives the typed selection and call correlation. It produces a typed reply using localized templates and actual registered banking capability labels. Localized output text never classifies input. The tool has no banking dependency, task binding, or authorization effect. Chat, tool history, and diagnostic records retain the result.

The Ollama adapter preserves native call order, argument objects, and unique IDs. The runtime processes independent calls from one inference under the existing batch preflight and financial gates. Ollama inventory leaves multi-call generation capability unconfirmed. The response generator puts typed conversational replies before banking outcomes, preserving banking actions and errors. Arbitrary model text is suppressed on tool turns and handled conservatively on answer-only turns. The neutral Intelligence response contract is unchanged.

Tool input required fields are not workflow completion requirements. A banking tool may legitimately be called with `{}` when the user clearly requests a new operation without details. Omitted arguments mean no new value, not deletion; null handling and clear-field semantics are OPEN and must be explicit. Do not require missing values merely to make the model emit a complete API payload.

| Field | Proposed model-facing representation | Runtime handling |
|---|---|---|
| `amount` | Raw text preserving currency and scale | Independent integer-rial normalization; retain original and ambiguity |
| `recipient`, `source`, references | Raw human reference | Resolve authorized synthetic banking entities; ask if ambiguous |
| `transfer_method` | Enum: `CARD_TO_CARD`, `PAYA`, `SATNA`, `INTERNAL_TRANSFER` | Verify compatibility with evidence and banking constraints |
| `source_type` | Enum: `account`, `card` | Check against resolved entity |
| `task_id` | Existing context reference | Verify ownership, lifecycle and revision provenance |

A recipient phrase such as «به کارت علی» does not by itself select the card-to-card rail under the agreed Niusha semantics. «کارت به کارت کن برام» in the appropriate context does. Do not infer a rail merely from the destination noun. Enum constraints do not prove the selection is grounded. The precise evidence contract for semantic enums remains OPEN; see §7.

Each banking tool accepts editable parameters directly. Omit `task_id` for a new task. Supply the original tool and exact editable task ID to apply changes or request alternatives with `clarify`. Intelligence selects historical values from `state_changes` and passes the exact value as a normal parameter. The backend checks the provenance and revalidates dependencies. An unresolved historical value still requires clarification.

The task transition records changed parameter values and validation statuses with revision, request, evidence, and restoration provenance. The model sees pending candidates separately and up to three prior entries per field on actionable tasks. During collection, the business tool can replace a candidate in a pending field. Financial confirmation remains choice-only.

Actionable tasks show current selections and scoped alternatives derived from current banking data. Intelligence may send an exact advertised value or use the business tool's `clarify` field. A recoverable rejection leaves the task editable. A change must pass normal preparation and receive new authorization. Eligible installment funding choices group cards and accounts by authoritative account ID, while an explicit card reference retains its card identity.

### 4.3 Common ToolResult

```json
{
  "call_id": "CALL_001",
  "task_id": "TASK_001",
  "status": "NEEDS_CLARIFICATION",
  "data": {"recipient": "علی"},
  "required_inputs": [
    {"field": "amount.scale", "reason": "AMBIGUOUS_SCALE",
     "options": ["۲۰ هزار تومان", "۲۰ میلیون تومان"]}
  ],
  "error": null
}
```

| Result status | Meaning |
|---|---|
| NEEDS_INPUT | Required information not provided |
| NEEDS_CLARIFICATION | Information is ambiguous or conflicting |
| NEEDS_CONFIRMATION | Prepared operation awaiting user approval |
| COMPLETED | Requested workflow operation completed, e.g. inquiry or verified transaction |
| CANCELLED | Cancellation accepted |
| REJECTED | Call not valid or authorized |
| FAILED | Processing or execution failed; distinguish known failure from uncertain financial outcome |

Tool result status is separate from transport status, call processing status and task lifecycle. A processed call can return NEEDS_CONFIRMATION; it does not mean payment succeeded. For an unknown banking outcome, add a safe explicit pending/reconciliation representation rather than labeling the transaction failed or completed. Exact enum naming is OPEN. Use typed operation-specific result data within the common envelope. Correlate all results to calls and tasks; never represent unverified model claims as banking results.

## 5. Hybrid task management (method C)

Banking tools start and resume tasks, fill or replace parameter values, and clarify ambiguity. `confirm_task` and `cancel_task` handle explicit lifecycle requests. All delegate to the underlying workflow for the task.

| Call / situation | Runtime action |
|---|---|
| Banking tool with legitimate existing `task_id` | Resume matching active task, if allowed |
| Banking tool without ID and clearly new operation | Create new task |
| Banking tool without ID responding to a specific pending question | Bind only if reference is reliably established by context and allowed arguments; otherwise clarify |
| Several plausible tasks or unclear new-versus-existing request | Ask which operation; no arbitrary merge |
| Explicit amendment | Original banking tool with `task_id`; validate editable fields and invalidate obsolete preparation |
| Explicit confirmation | `confirm_task`; independent checks in §7 |
| Cancellation before execution | `cancel_task`; verify target and lifecycle |
| Invalid, foreign, terminal or stale task reference | Reject or request valid clarification; do not reopen implicitly |

A single open task does not automatically mean every request of that tool type belongs to it. Task Focus is an aid, not proof of intent. A banking-tool resume must not silently overwrite a resolved field where the correction contract is required; clarify or reject the conflict. No generic conversion of arbitrary wrong tool calls to other tools; limited normalization of equivalent values is distinct from inventing semantic intent.

### 5.1 State model

```json
{
  "session_id": "SESSION_001",
  "version": 3,
  "tasks": [
    {"task_id": "TASK_001", "tool": "money_transfer",
     "status": "COLLECTING_INFORMATION", "revision": 2,
     "data": {"amount_rial": 200000000, "recipient": "علی",
              "transfer_method": null},
     "pending_input": {"field": "transfer_method"},
     "confirmation": null}
  ],
  "focus": {"task_id": "TASK_001", "task_revision": 2,
            "awaiting_field": "transfer_method", "assistant_message_id": "MSG_005"}
}
```

State is authoritative on the server. Keep raw/normalized values and reference resolution as appropriate inside typed domain data; the compact model projection may omit irrelevant fields. `version` protects session-level commits; task `revision` protects task updates and approval snapshots. Focus tracks the actual question delivered, not simply the most recently created task. If several prompts are produced in one response, target each explicitly or present a single unambiguous next question; selection policy is OPEN.

### 5.2 Lifecycle

```mermaid
stateDiagram-v2
    [*] --> CREATED
    CREATED --> COLLECTING_INFORMATION
    CREATED --> VALIDATING
    COLLECTING_INFORMATION --> VALIDATING
    VALIDATING --> COLLECTING_INFORMATION: missing or ambiguous
    VALIDATING --> AWAITING_CONFIRMATION: prepared write
    VALIDATING --> EXECUTING: permitted read
    AWAITING_CONFIRMATION --> VALIDATING: amend / invalidate approval
    AWAITING_CONFIRMATION --> EXECUTING: verified approval
    CREATED --> CANCELLED
    COLLECTING_INFORMATION --> CANCELLED
    AWAITING_CONFIRMATION --> CANCELLED
    EXECUTING --> COMPLETED: verified success
    EXECUTING --> FAILED: verified failure
    EXECUTING --> RECONCILIATION_REQUIRED: uncertain result
    RECONCILIATION_REQUIRED --> COMPLETED: verified success
    RECONCILIATION_REQUIRED --> FAILED: verified failure
```

This is a conceptual state machine, not a commitment to each enum name. A read-only inquiry may skip confirmation. The runtime must enforce legal transitions; terminal operations cannot be edited or repeated automatically. A recoverable missing-input or business-precondition result need not terminate the task. A pending external result is not cancellable just because the user says cancel; verified bank outcome or a separate authorized reversal process is required. Reversal is outside initial scope.

### 5.3 BaseWorkflow

A small common interface may expose `start`, `resume`, `amend`, `confirm`, `cancel`, `validate` and `get_required_inputs` capabilities. Use composition or capability-specific interfaces rather than forcing unsupported methods on simple workflows. Workflows receive trusted context and typed task/argument data, return a structured result and proposed legal transition, and delegate actual state writes to controlled runtime/store mechanisms. They must not retain a session in shared instance variables or wait on a live thread for user input.

## 6. Runtime orchestration and multiple calls

The runtime coordinates Session Manager, Context Builder, provider, Inference Controller, Registry, Dispatcher, Argument Validator, Task Manager, Workflow Manager, State Manager, Confirmation Manager, Execution Coordinator, History Manager, Response Generator and Trace Recorder. These are logical responsibilities, not a mandate for one class per name.

### 6.1 Turn sequence

1. Authenticate or resolve the synthetic local session; accept and correlate the request. Deduplicate transport replays and serialize turns within a session.
2. Load a consistent session snapshot, task revisions, relevant history and authorized tool definitions.
3. Build the actual provider request; capture permitted raw input before inference.
4. Perform one model generation; capture the actual provider response before adaptation, including tool calls and content.
5. Adapt to `LLMResponse`; validate shape, names, argument types, permissions and references. Record rejected or absent stages truthfully.
6. Preflight the call batch: identify conflicts, dependencies and target/lifecycle problems before financial execution.
7. Dispatch eligible independent calls in deterministic sequence; workflows may make multiple internal API calls. No second inference in this turn.
8. Commit valid state transitions and verified banking results using version checks and transaction/idempotency controls. If financial outcome is uncertain, persist a reconciliation state rather than claim failure.
9. Generate the final response from trusted results or safe direct answer; persist actual presented question/confirmation and focus.
10. Record user-facing history, tool results, correlation records and traces; release processing resources. On rejected calls, do not commit their unauthorized effects. Independent successful calls are not silently erased.

The exact transaction boundary between state, history and financial ledger requires implementation design. A runtime transaction cannot undo an already committed external financial operation. Persist intent/execution IDs before risky calls and use reconciliation on interruptions. Do not hold a financial database lock while waiting for the model or user.

### 6.2 Call batch policy

| Batch | Initial behavior |
|---|---|
| Two independent read calls | Execute both sequentially and aggregate results |
| Read and new financial task | Read and prepare independently; no write before confirmation |
| Two independent transfers | Create two tasks with separate confirmations |
| Update and confirm same task | Prevent execution; amend if valid, issue new confirmation |
| Confirm and cancel same task | Reject conflicting lifecycle actions; clarify before any write |
| Repeated confirm same task | Deduplicate/reject repeats; return known result if appropriate |
| Invalid call beside valid independent call | Record error for invalid call, preserve valid independent outcome |
| Dependent or conditional calls | Execute only if the supported workflow explicitly represents and enforces the dependency; otherwise clarify/decline |

V2 supports one balance predicate on a new transfer. The typed condition refers to an earlier native balance call by its one-based position and can compare only `balance_rial` from a verified single account or card to an unambiguous positive monetary threshold. An unmet predicate skips the transfer and preserves the verified read. A true predicate is bound to the task and prepared operation. The runtime refreshes its authorized source before execution, and the simulator rechecks it inside the same transaction as the write. A batch that combines a balance read and a financial workflow without a supported predicate is rejected for financial preparation while the read may finish. Aggregate balances, chained conditions, and arbitrary expressions are outside this contract.

## 7. Validation and confirmation protocol

### 7.1 Three validation layers

| Layer | Responsibility | Examples |
|---|---|---|
| Structural | Tool/adapter/runtime | Allowed tool, typed schema, required argument, unknown field, bounds, safe parsing |
| Semantic | Intelligence proposes; runtime checks available evidence and references | Raw amount/reference grounding, no invented ID, incompatible recipient vs rail, ambiguous task, explicit contradiction |
| Business | Workflow/banking service | Authorized account, valid recipient, sufficient funds including fees, limits, unpaid installment, card status |

Do not reimplement Persian language understanding as sentence-wide regular expressions, terminal-verb requirements or ever-expanding phrase whitelists. Use deterministic normalization for numbers, units, Unicode/whitespace and known references, and checks for unambiguous contradictions where justified. Use missing/ambiguous statuses rather than a generic server error for normal incomplete requests. A recognized enum or valid bank ID does not prove user intent. When evidence is insufficient, ask a question or reject the unsafe change; never fabricate a value or proceed to execution on uncertainty.

**Known open issue:** independent semantic verification of natural-language paraphrases without a second inference or a full rule-based parser is not solved by native tool calling. The implementation must specify what evidence is required for high-risk arguments and how ambiguous/negated requests fail closed. For amount and recipient, original evidence and resolved bank references should remain separate. For enums, a short explicit evidence span may be useful, but adding fields or changing the contract requires review. Confirmation of a concrete summary is essential but does not replace authorization, grounding and policy checks.

### 7.2 Amount policy

All stored monetary values are integer rial. Raw amount text is retained; normalize independently from the model. An unqualified colloquial «۲۰ تومن» remains ambiguous between 20 thousand and 20 million toman under the agreed product policy. Ask the user rather than selecting a scale. Explicit 20 thousand toman equals 200,000 rial; explicit 20 million equals 200,000,000 rial. Support Persian/Arabic/Latin digit equivalence as appropriate without changing numeric value. Written-number coverage, upper bounds, and exceptional amount expressions require design and tests; do not assume complete normalization exists.

### 7.3 Confirmation

A financial write MUST follow a previously presented, verified summary. It binds the authenticated customer/session, task ID, task revision, summary identity, material execution data (amount, currency, source, destination/loan, method, fees where applicable), and validity window. Runtime generates and stores the confirmation record. Model never creates trusted approval IDs or grants authorization.

1. Workflow completes and validates financial details, calculates fees/constraints from banking service, prepares immutable execution snapshot and enters AWAITING_CONFIRMATION.
2. Runtime renders that snapshot and records which summary was actually presented. No write occurs on the preparation turn.
3. In a subsequent user turn, native `confirm_task(task_id)` proposes confirmation. Verify actual affirmative user intent and association with the specific presented summary. A click can carry server-validated interaction metadata if designed, but the visible user reply still goes through one inference; a model tool call or UI-supplied ID alone is not authorization.
4. Verify customer/session ownership, task status/revision, summary identity, expiration, no conflict or edit in the same turn, and permission. Ambiguous, stale, conditional, negated or unrelated replies do not authorize writes. An affirmative response must not be silently rebound to a new summary.
5. Recheck material banking constraints immediately before execution. If material terms change, invalidate approval and present a fresh summary. Lock/check financial resources atomically at execution, not across the user wait.
6. Execute using a stable idempotency key scoped to the approved operation. Record actual outcome and receipt. Prevent duplicate financial effects even across separate sessions, transport retries or repeated approvals.

Any amendment invalidates the previous approval snapshot. Cancellation is allowed only in a safe lifecycle stage. No write on a turn that only fills or corrects information. No assumption that `confirm_task` is equivalent to user authentication or production transaction authorization. Exact TTL, approval UI evidence, free-text affirmation policy, stable key format and banking authorization method remain OPEN. Production authentication/strong customer authorization is outside this simulator-only version.

## 8. Banking service and stateful simulator

`BankingServiceInterface` is independent of LLM and provider. Workflows depend on it; a Mock Banking Adapter implements it over the simulator. A future Real Banking Adapter may implement the same boundary, subject to real bank requirements and workflow adjustments. Initial APIs may be Python methods; HTTP is not required.

### 8.1 Data model

| Entity | Core fields / relations (illustrative) |
|---|---|
| Customer | customer_id, name, status |
| Account | account_id, customer_id, alias, balance_rial, status |
| Card | card_id, account_id, alias, status; no independent balance |
| Recipient | recipient_id, owner customer_id, name/alias, destination references |
| Loan | loan_id, customer_id, alias, remaining_debt_rial, status |
| Installment | installment_id, loan_id, due amount_rial, due date/status |
| Transaction | transaction_id, customer scope, operation, amount_rial, fee, references, idempotency key, status, timestamps |

Customer owns accounts, loans and saved recipients. Account may have multiple cards; loan has installments. Transactions reference authorized sources and destinations or installments. Keep Banking State separate from Agent State. A customer's banking data is shared across that customer's sessions; session tasks and chat are isolated. Simulator reset is a privileged development operation distinct from ordinary conversation reset; precise reset/fixture policy is OPEN.

### 8.2 Example synthetic fixtures

Amounts below are integer rial. These are proposed test fixtures, not data from a real customer.

| Account ID | Alias | Balance (rial) |
|---|---|---:|
| ACC-001 | حساب اصلی | 250,000,000 |
| ACC-002 | حساب حقوق | 120,000,000 |
| ACC-003 | حساب پس‌انداز | 800,000,000 |

| Card ID | Alias | Account |
|---|---|---|
| CARD-001 | کارت اصلی | ACC-001 |
| CARD-002 | کارت حقوق | ACC-002 |
| CARD-003 | کارت دوم | ACC-001 |

| Recipient | Name |
|---|---|
| REC-001 | علی |
| REC-002 | مریم |
| REC-003 | رضا |

| Loan | Alias | Remaining debt (rial) |
|---|---|---:|
| LOAN-001 | وام ازدواج | 1,200,000,000 |
| LOAN-002 | وام مسکن | 4,500,000,000 |

| Installment | Loan | Amount (rial) | Status |
|---|---|---:|---|
| INS-001 | LOAN-001 | 30,000,000 | PAID |
| INS-002 | LOAN-001 | 30,000,000 | UNPAID |
| INS-003 | LOAN-002 | 70,000,000 | UNPAID |

Provide at least one additional synthetic customer to exercise access isolation. Ledger starts from known seed data; if a fixture includes a paid installment, debt and historical records must remain internally consistent with the fixture definition. All banking limits, fees and allowed methods are simulated policy, not claims about current real Iranian banking rules.

### 8.3 Internal APIs

| Method | Category | Contract intent |
|---|---|---|
| get_customer_accounts | Read | Authorized accounts |
| get_customer_cards | Read | Cards and associated accounts |
| get_account_balance | Read | Verified balance for authorized account |
| get_customer_recipients | Read | Authorized saved destinations |
| get_customer_loans | Read | Authorized loan records |
| get_loan_installments | Read | Installments for authorized loan |
| validate_transfer | Read | Check route/source/destination/amount feasibility |
| calculate_transfer_fee | Read | Compute simulated fee from policy |
| execute_transfer | Write | Authorized atomic transfer, idempotent |
| pay_installment | Write | Authorized atomic payment, idempotent |
| get_transaction_status | Read | Resolve known/uncertain transaction outcome |

These are not exposed as LLM tools. Signatures, typed response/error contracts and fixture policies are finalized in V2.2. Trusted customer context is required on all calls. Atomic write means checking available funds, applying all ledger changes (including fees and destination credit or explicit modeled external settlement), updating installment/debt when applicable and recording the idempotency result together. A card's balance follows its account. Failed or unauthorized writes must not alter financial data. If two sessions compete for the same balance, the banking service must ensure both cannot overspend.

### 8.4 Scenario profiles

`NORMAL`, `LOW_BALANCE`, `AMBIGUOUS_DATA`, `API_FAILURE`, `TRANSACTION_TIMEOUT`, `CONCURRENT_REQUESTS` are proposed controlled synthetic modes. Cover invalid recipient, blocked card, duplicate names, already paid installment, simulated limits and fees, outage, timeout before/after commit and duplicate requests. Scenario configuration belongs to development/runtime, never to model arguments. Timeouts after a possible write require status reconciliation with the same idempotency key, not a blind repeat.

## 9. Business workflows

| Workflow | Normal read/preparation path | Completion |
|---|---|---|
| Balance | Resolve one account/card or read one authorized aggregate snapshot → deduplicate by underlying account | Verified single, total, or itemized read with no confirmation |
| Transfer | Collect amount, recipient, method and required source → normalize/resolve → validate route and limits → calculate fees/check funds → prepare summary | After separate valid confirmation, revalidate and execute idempotent transfer |
| Installment | Resolve loan and installment → resolve source → read balance/validate payable status → prepare amount and summary | After separate valid confirmation, revalidate and execute payment; update ledger and debt |
| Loan inquiry | Resolve the query and its applicable references → read an owner-scoped snapshot of loans and installments → aggregate or select verified records | Complete as a read without a prepared operation, confirmation, grant, ledger write, or reconciliation |

A transfer tracks beneficiary identity independently from a registered destination reference. An explicit destination qualifier scopes reference resolution without selecting a transfer method. Prepared terms include the exact registered reference and a binding to its settlement route. Quote and execution revalidate customer scope, method compatibility, availability, and internal card linkage. The settlement target, rather than the display label, drives ledger postings.

For missing source, select only a trusted explicitly configured/default source if policy allows and it is shown in summary; otherwise ask. Do not silently choose among multiple loans, recipients, accounts or installments. Use domain-specific policies to determine next missing/ambiguous input. Balance inquiry can itself be a resumable task. Multiple cards for one account must not create inconsistent balances.

### 9.1 Illustrative conversation: transfer

| Turn | User | Expected native call (abbreviated) | Runtime outcome |
|---|---|---|---|
| 1 | ۲۰ تومن به علی بزن | money_transfer(amount="۲۰ تومن", recipient="علی") | Create task, ask scale |
| 2 | ۲۰ هزار تومان | money_transfer(task_id=T1, amount="۲۰ هزار تومان") | Resolve amount = 200,000 rial; ask method |
| 3 | کارت به کارت کن برام | money_transfer(task_id=T1, transfer_method=CARD_TO_CARD) | Resolve method, obtain required source if needed; prepare confirmation only when complete |
| 4 | آره انجام بده | confirm_task(task_id=T1) | Only with matching presented summary and valid approval: one simulated write |

Assume a valid default source, unique recipient, supported simulated rail and sufficient funds; otherwise more clarification turns occur. Each turn uses exactly one model generation in normal operation. An explicit correction «نه، برای مریم بفرست» uses the original banking tool with the editable task ID and must prepare a new summary before execution. «بیخیال» uses `cancel_task` when target and lifecycle are clear. This is a target behavior, not a tested output of the installed model.

### 9.2 Illustrative multi-tool request

User: «موجودی کارت حقوقم رو بگو و قسط ازدواجم رو پرداخت کن».

```json
{
  "answer": "",
  "tool_calls": [
    {"name": "balance", "arguments": {"source_type": "card", "source_reference": "کارت حقوقم"}},
    {"name": "installment_payment", "arguments": {"loan_reference": "وام ازدواج"}}
  ]
}
```

The first tool can return 120,000,000 rial verified balance. The second creates/resumes a separate installment task; it can return NEEDS_INPUT or NEEDS_CONFIRMATION. Runtime aggregates results; no payment occurs just because both calls appear in the same response. If a source is already validly specified, a later approval can result in one debit of the verified installment plus any simulated applicable fee.

## 10. Storage, history and observability

### 10.1 Separate stores and ownership

| Store | Contents | Logical scope |
|---|---|---|
| Session Store | Authenticated identity binding, session metadata, request ordering | Session |
| Chat History | Actual user messages and delivered assistant replies, with origin | Session |
| Task State | Active/terminal tasks, typed data, revisions, pending inputs, focus | Session |
| Confirmation Store | Prepared snapshots, validity, consumption, execution association | Customer + session + task |
| Tool History | Calls, accepted/rejected arguments, results and correlation | Session/request/task |
| Banking Data | Accounts, cards, loans, installments, saved recipients | Customer |
| Transaction Ledger | Atomic financial effects and idempotency outcomes | Banking service/customer |
| Trace Store | Provider I/O, adapter/validation/workflow/API diagnostics | Local development/request |

In-memory store implementations are sufficient for the initial local Playground. Define interfaces for replacement. Conversation state and simulator financial data are distinct. Do not assume process-local memory works across server instances; use a single-process configuration until shared stores and coordination are implemented. No stateful user data lives in tool singletons. Data retention, history pagination and reset behavior need explicit policies.

### 10.2 Tool History vs. API History

The complete permitted Tool History stays in backend storage; project only relevant verified results into the model context. One tool invocation may produce several internal API trace records and may leave a task waiting for another message. Distinguish model-proposed call, validated invocation, workflow result and actual transaction result.

```json
{
  "call_id": "CALL_001",
  "request_id": "REQ_001",
  "session_id": "SESSION_001",
  "task_id": "TASK_001",
  "tool": "installment_payment",
  "arguments": {"loan_reference": "وام ازدواج"},
  "call_status": "PROCESSED",
  "result": {"status": "NEEDS_CONFIRMATION"},
  "duration_ms": 120,
  "api_trace_refs": ["API_001", "API_002"]
}
```

A record of an attempted tool call is not evidence of successful execution. Trace children carry start/end times, result/error categories and correlation IDs. Do not feed raw internal traces, credentials or unrelated banking records to the model. Keep model-generated and runtime-generated assistant content distinguishable in storage.

### 10.3 Raw LLM Input / Output Inspector

Provide one dedicated local development UI section with two copyable panels:

- **LLM Input — Before Inference:** exact serialized provider request body actually sent, including full system prompt, ordered roles/messages, context, native tool definitions, model and actual generation settings.
- **LLM Output — After Inference:** exact provider response before adapter normalization; include the full response containing `message.content`, `message.tool_calls` and metadata. Native calls can be present with empty content. Retain malformed response text when available; do not reconstruct a supposedly raw result from parsed objects.

Both panels must refer to the same request attempt. Capture rejected attempts, not only the last successful turn. Clearly mark skipped/unavailable stages and provider failures; do not substitute previous successful output. Preserve actual request/response bytes or their faithful textual representation, including whitespace/order where applicable. The HTTP provider request is not necessarily the exact token sequence after application of the provider's internal chat template; label it accordingly. Do not claim access to hidden logits or reasoning.

For the synthetic, loopback-only local development Playground, exact I/O should be automatically visible without session acknowledgment or content screening that masks synthetic test strings. Do not expose HTTP authorization headers or unrelated secrets. Keep this unrestricted local inspection inaccessible from remote/production contexts, do not persist raw captures to disk or export externally by default, and bound session-scoped retention. Production traces require access controls, minimization and retention policy. Do not use real banking data in unrestricted local inspection mode. The inspector never calls the model again.

Additional UI diagnostics should distinguish raw provider output, adapted calls, validation failures, tool results, workflow/API trace, committed state and final assistant response. Capture timing and token usage where reported; do not fabricate values. Historical trace browsing is not required for initial I/O visibility, but trace IDs must permit correlation. Exact retention size and history UI are OPEN.

## 11. Concurrency, scalability and failure handling

### 11.1 Execution model

Use a modular monolith initially. Runtime, validators, registry, tools and workflow logic are stateless with respect to user/session data. Shared connections and immutable configuration are fine. Separate stores hold authoritative data. Different sessions may progress concurrently, subject to bounded provider capacity; within a session process user turns in arrival order with a coherent snapshot. Never hold a worker during a user-input wait: persist task status, finish response, resume on the next message.

Use session version and task revision checks to prevent stale commits. A reply to a confirmation must remain bound to the summary actually presented when the reply was made; queued requests must not accidentally confirm a newly edited task. Financial resources shared across sessions require independent banking-level atomicity, not just a session lock. Validate idempotency atomically with financial effects.

A future shared-store/multi-worker implementation must replace process-local locking with appropriate distributed ordering, transactional conflict control or equivalent guarantees. Store interfaces should not promise capabilities their implementation cannot provide.

### 11.2 Capacity planning (future)

70,000 concurrent sessions are not 70,000 simultaneous model generations. Under a purely illustrative steady workload where each active user sends one message per 60 seconds, arrival rate is about 1,167 requests/second. One inference per request with eight seconds average service time corresponds to approximately 9,333 in-flight model requests by Little's Law, under stable load and without additional queuing delay. This is not a GPU/worker count or capacity claim. Actual sizing requires workload measurements, model throughput, batching, queue behavior, hardware, latency targets and failure tolerance.

Future infrastructure may include admission control, rate limiting, bounded queues, backpressure, timeout budgets, load balancing, batching and separate inference service. Do not add Redis, Kafka, Kubernetes, microservices or a GPU cluster merely to satisfy this design document. Introduce technology when measured needs justify it. Runtime contracts should not depend on a specific deployment topology.

### 11.3 Error taxonomy and recovery

| Category | Expected behavior |
|---|---|
| Provider unavailable/timeout | Return honest service failure; no automatic model retry or fallback |
| Malformed provider response | Record raw response if available; no unsafe dispatch |
| Unknown tool/invalid args | Reject affected call; provide usable feedback where safe |
| Missing or ambiguous input | Ask a targeted question; preserve authorized task state |
| Invalid/stale/foreign task | Reject or clarify; no unauthorized state changes |
| Conflicting calls | Preflight and block affected writes; do not silently choose one |
| Business precondition failure | Explain verified reason, optionally collect alternative allowed input |
| Known execution failure | Return verified failure; no false success |
| Uncertain execution result | Persist reconciliation state; query banking outcome using execution/idempotency reference |
| Version conflict | Do not overwrite newer state; safe conflict response and explicit continuation |

Recoverable domain outcomes are not generic HTTP 502 errors. Preserve truthful diagnostics and safe user-facing responses. If a successful independent operation precedes an unrelated failure, report both; do not claim an all-or-nothing rollback unless the actual implementation guarantees it. Transport replays should return the known response or safe in-progress result without duplicate inference/financial effect where deduplication applies; exact deduplication retention is OPEN.

## 12. Response generation and UI

Hybrid response generation is agreed. The model's direct answer may be used for greetings and permitted general information under a response policy. Runtime templates and verified tool results generate banking responses, clarification questions, confirmation summaries, error messages and financial receipts. Never allow an unverified model claim of success, amount, balance or transaction reference to override the actual tool result. For a mixed answer + calls response, prefer verified runtime banking statements; suppress contradictory, premature or unsupported claims. Exact handling of useful nonbanking text in mixed responses is OPEN; conservative initial behavior is appropriate.

Response aggregation combines independent outcomes in a readable order and preserves the association with their tasks. UI may present choices or accept free text. In the current architecture, a clicked option sends its visible text through the same model path as typed input; if V2 adds trusted reply-to metadata it must be server validated and must not bypass inference. For multiple confirmations, prompt or label the target explicitly. No ambiguity about which task is being approved is permitted.

Examples:

- Missing/ambiguous amount: «۲۰ هزار تومان یا ۲۰ میلیون تومان؟»
- Verified balance: «موجودی حساب اصلی شما ۲۵ میلیون تومان است.»
- Prepared transfer: show actual source, amount, recipient, rail, applicable fee and relevant total; ask for confirmation.
- Unknown execution outcome: «وضعیت پرداخت هنوز قطعی نیست؛ نتیجه تراکنش باید بررسی شود.»
- Verified success: state simulated operation succeeded, with a reference issued by the simulator, not by the model.

Keep V1 UI behavior available on its explicitly selected path. V2 UI should reflect native calls, actual tool results, task state and inspector data without inventing legacy PlannerOutput fields. Exact endpoint names and UI layout are finalized after source inspection.

## 13. Provider integration and prompt policy

### 13.1 Provider interface

```text
LLMProvider
  capabilities() -> CapabilityDescription
  generate(LLMRequest) -> LLMResponse
```

Capabilities include native tool calling, multiple calls per response, structured output compatibility and supported context limits. A provider/model/template combination must be verified before enabling it for V2. Capability metadata is not proof of reliable semantic behavior. Start with an Ollama adapter; support other adapters later without changing workflow logic. A model without required capability must fail clearly rather than silently use V1 custom JSON. No fallback model is introduced.

### 13.2 Illustrative native Ollama request

This is a conceptual request shape, not a captured or tested payload. The real adapter must use the installed provider's contract and full registered tool definitions.

```json
{
  "model": "qwen2.5:14b-instruct",
  "messages": [
    {"role": "system", "content": "You are Niusha, a Persian banking assistant. Use the available tools for banking requests."},
    {"role": "user", "content": "۲۰ تومن به علی بزن"}
  ],
  "tools": [
    {"type": "function", "function": {
      "name": "money_transfer",
      "description": "Start or continue a money transfer requested by the user.",
      "parameters": {"type": "object", "properties": {
        "task_id": {"type": "string", "description": "Existing task reference, if applicable."},
        "amount": {"type": "string", "description": "User-expressed amount including unit and scale."},
        "recipient": {"type": "string", "description": "Recipient name or reference."},
        "transfer_method": {"type": "string", "enum": ["CARD_TO_CARD", "PAYA", "SATNA", "INTERNAL_TRANSFER"]},
        "source": {"type": "string"}
      }, "additionalProperties": false}
    }}
  ],
  "stream": false
}
```

Illustrative response fragment:

```json
{
  "message": {
    "role": "assistant",
    "content": "",
    "tool_calls": [
      {"function": {"name": "money_transfer", "arguments": {"amount": "۲۰ تومن", "recipient": "علی"}}}
    ]
  }
}
```

Do not use V1's `format: "json"` custom proposal mode as a substitute for native tool calling. Native schema constraints and structured-output features can differ by model/provider; use only verified compatible settings. The current V1 model is Qwen2.5 14B Instruct via local Ollama; V2 may initially reuse it after verifying actual native and multiple-call behavior. Model tag, inference settings, context budget and chat template compatibility are not yet V2 baselines. No new model download or configuration change is part of this document.

### 13.3 System prompt

The V2 prompt focuses on assistant role and safe behavior, not restating all tool schemas or implementing bank procedures in natural language. An illustrative seed prompt (not final):

```text
You are Niusha, a Persian banking assistant.
Understand the user's request in the context of the conversation and active banking tasks.
Use the available tools for banking operations.
Do not invent missing arguments or task references.
Use existing task references when continuing or modifying an operation.
Never claim a banking operation succeeded unless verified results confirm it.
Respond in Persian.
```

Descriptions and argument schema are the registry's responsibility. Clarify distinctions such as a recipient's card versus the explicitly selected rail in the appropriate tool definition. Prompt tuning is not a replacement for runtime authorization. Preserve V1's existing prompt/profile behavior (including P2.5.1) on the V1 path; V2 deliberately uses a new contract and prompt. Exact V2 prompt text is finalized during integration.

## 14. Project structure and coexistence with V1

The approved strategy is a parallel V2 architecture in the existing repository, not an immediate rewrite or automatic fallback. Only one explicitly selected architecture processes a message. Preserve V1 behavior and unrelated working-tree changes. Do not run V1 and V2 for the same user turn. Reuse proven generic components only when they preserve V2 contracts and do not bring in V1's custom semantic parser or brittle sentence-wide gates.

Illustrative physical layout, subject to inspecting `AGENTS.md`, `README.md`, actual package structure and `git status` before implementation:

```text
banking-assistant-core/
  app/
    ... existing V1 modules, preserved ...
    v2/
      contracts/       # Agent/LLM/Tool/Task contracts, enums, errors
      intelligence/    # provider interface, Ollama adapter, context builder, prompt
      tools/           # BaseTool, registry, three banking + three task tools
      runtime/         # orchestration, dispatch, task resolution, confirmation
      workflows/       # base, balance, transfer, installment
      banking/         # interface, mock adapter, models, fixtures, ledger
      state/           # task/session models, store interfaces and implementations
      history/         # chat and tool history
      observability/   # provider raw I/O and execution traces
      api/             # V2 endpoint wiring, if useful
  static/              # reuse or extend existing chat and inspector UI
  tests/               # isolated V2 tests plus existing V1 regression sources
  docs/architecture/
    NIUSHA_ARCHITECTURE_V2.md
  AGENTS.md
  README.md
```

This tree illustrates the approved modular organization, not verified existing paths. Merge packages or classes where simple; avoid unnecessary abstractions. Shared configuration, HTTP client, generic numeric normalization and UI/inspector components may be reused after reviewing their assumptions. Any V2-specific enablement mechanism must be explicit and documented, with V1 preserved until the user selects migration. Architecture selection is not semantic routing and never happens as a hidden response to a failed generation. The exact selection flag/endpoint remains OPEN.

## 15. Phased implementation roadmap

The order below is approved. Each phase delivers reviewable artifacts and has a local functional acceptance gate. Do not implement all phases as one unreviewed rewrite. Small regression test sources are part of each phase; formal evaluation, dataset and benchmarks remain deferred. For Codex tasks: read AGENTS.md/README.md, inspect repo and git status, preserve unrelated edits, implement source/test sources/docs only unless the user explicitly changes the execution policy. Do not run tests, syntax checks, backend/browser automation, provider calls or benchmarks; do not modify the local `.env`, commit or push. The user performs runtime verification separately. Report exact changes and what has not been run.

| Phase | Deliverables | Acceptance / exit condition |
|---|---|---|
| V2.0 Architecture Specification | Record agreed design, open decisions, migration boundary, source layout plan | User accepts baseline and authorizes a code phase; no application behavior changed |
| V2.1 Core Contracts | Agent/LLM contracts, BaseTool/ToolResult, registry, typed workflow/task/store interfaces, error categories | Coherent contracts, six initial tool schemas planned, no dependency on concrete Ollama/bank implementation |
| V2.2 Banking Simulator | Synthetic customer/account/card/recipient/loan/installment data, APIs, ledger, scenario modes | Verified local read/write invariants, balance/debt changes, customer isolation, duplicate prevention and timeout outcome behavior when user runs checks |
| V2.3 Tools & Workflows | Three banking tools, three task tools, dedicated stateful workflow logic and transition rules | With controlled inputs, workflows collect/clarify/amend/prepare/confirm/cancel correctly and do not execute prematurely |
| V2.4 Agent Runtime | Session/state/history stores, dispatcher, task focus/resolution, confirmation protocol, multiple-call preflight and aggregation | Mock-intelligence test sources and user-run checks demonstrate safe state changes, request ordering, independent call handling, no unauthorized writes |
| V2.5 Native Tool Calling Integration | Ollama adapter, capability checks, native tools projection, prompt, provider-neutral response adaptation | User verifies actual native single and multiple calls, incomplete arguments, answer-only path and one inference per message; incompatibility is reported, not bypassed |
| V2.6 Playground & Observability | Explicit V2 selection, chat UI, raw input/output panels and correlated traces | User can see exact local native request/response for successful and rejected turns, tool/history/state data and verified responses |
| V2.7 Functional Stabilization | Resolve implementation defects in architecture-consistent way; run manual smoke scenarios | All baseline gates below demonstrated; unresolved issues disclosed; explicit user approval before evaluation phase |

The exit conditions describe evidence to obtain, not work already performed. If a needed design decision blocks a phase, surface it rather than inventing a new architecture. Later phases may refine signatures but must preserve agreed ownership and safety boundaries. Keep V1 intact and explicitly selectable through V2 stabilization; any retirement of V1 is a separate user decision.

### 15.1 Functional baseline acceptance checklist

- [ ] Account and card balance inquiries return correct simulator-backed results; cards linked to the same account stay consistent.
- [ ] Complete and multi-turn money transfers work with required fields and explicit confirmation.
- [ ] Complete and multi-turn installment payments work with correct installment selection and balance checks.
- [ ] Missing inputs and colloquial amount ambiguity trigger clarification, not a fabricated value or generic error.
- [ ] Explicit amendment, cancellation and confirmation follow legal task transitions; stale approval is rejected.
- [ ] Multiple independent tasks can coexist; ambiguous references do not mutate a random task.
- [ ] Multiple native tool calls in one response are handled in controlled sequence and conflicts are blocked.
- [ ] Simulator balance, installment/debt and ledger actually change once for a successful write.
- [ ] No financial execution without verified confirmation; duplicate/stale/conflicting approvals never cause a duplicate write.
- [ ] Raw local provider request/response including native tool calls are visible and correctly correlated.
- [ ] Business failures, known service failures and uncertain outcomes are distinguished; no fabricated success.
- [ ] Sessions are isolated; customer-scoped shared bank state is consistent even under competing operations.

Manual smoke examples must use only synthetic data and check resulting state/ledger, not only chat wording. Include negative safety scenarios and duplicate approval. If a feature is not demonstrated, mark it unverified. The full evaluation framework is not required at this gate; no threshold such as 95% accuracy is declared by this specification. Stability is a user-approved milestone, not a production security certification.

## 16. Deferred evaluation and lightweight intelligence

All ten evaluation principles are agreed but formal implementation is postponed until the functional baseline is stable. Preserve interfaces and traces that make later evaluation possible; do not create the large dataset, runner, benchmark or teacher pipeline now.

Future layers of evaluation: raw intelligence (tool selection, arguments, task reference, paraphrases, multiple calls, hallucination), independent runtime with mock provider, workflow/simulator correctness, full multi-turn end-to-end outcomes, and later performance/safety under load. Use versioned fixed datasets independent of prompts, semantic and strict comparison, and independent expected results rather than treating the runtime validator as an oracle. Include negation, quotation, hypothetical language, ambiguous reference and semantically equivalent word orders. Safety-critical errors require zero observed occurrences in the chosen acceptance suite, not a claim of zero risk. Dataset size (previously discussed illustrative 200 single-turn / 50 multi-turn), thresholds and statistical confidence remain OPEN and deferred.

Record model/version, prompt version, schema/registry version, inference settings, code revision, dataset version and simulator fixtures for repeatability. Measure latency distributions, throughput, memory, token usage, queue wait and concurrent financial consistency only after functional stabilization.

The long-term teacher/student path uses independently reviewed model proposals as candidate labels, not every accepted tool call as truth. Keep teacher/training data separate from held-out evaluation data, including paraphrase-family leakage controls. Possible lightweight architecture: Persian encoder with intent/action heads, entity/span/role extraction, task-reference resolution and optional action ranking, plus deterministic normalization, state management and response templates. Adapt lightweight outputs into the same `Answer + Tool Calls` contract; they need not implement provider-native token generation. This is a deliberate future replacement of the intelligence component, not a fallback in V2. No training or fine-tuning is authorized now.

## 17. Open decisions and architecture change control

The high-level architecture, eight principle groups, hybrid method C, parallel V2 path, modular organization and roadmap are accepted. The following implementation details remain unresolved or are proposed defaults introduced to make this specification usable. They must not be treated as observed implementation facts.

| ID | Open decision | Target phase |
|---|---|---|
| O-01 | Actual repo package paths, reuse candidates, explicit V1/V2 selector and config integration | V2.0–1 |
| O-02 | Exact typed schemas, nullable/omitted input behavior, business-tool parameter representation and result enum names | V2.1 |
| O-03 | Model-facing enum evidence contract, independent semantic validation without sentence-wide pattern matching, written-number support | V2.1–3 |
| O-04 | Banking API signatures, fixture reset, seed customers, mock fees/limits, default source, installment selection rules | V2.2–3 |
| O-05 | New-versus-existing task reference policy and multiple outstanding questions; conservative Task Focus binding | V2.3–4 |
| O-06 | Confirmation identity, expiration, UI reply binding, typed affirmation safeguards and idempotency key format | V2.3–4 |
| O-07 | Transaction/state commit boundaries, uncertain outcome status, replay and concurrency semantics | V2.2–4 |
| O-08 | Exact native tool calling behavior of installed Qwen/Ollama, schema compatibility, V2 prompt/settings and context budgets | V2.5 |
| O-09 | Response aggregation for mixed model text, UI layout, trace retention and store reset behavior | V2.4–6 |
| O-10 | Conditional/dependent multi-tool plan representation (not supported by default), future agent-loop budgets | Future or explicitly scoped phase |
| O-11 | Dataset sizes, quantitative accuracy gates, benchmark design, SLA and actual capacity | Deferred after V2.7 |
| O-12 | Production security, real bank integration, durable/distributed stores and operational infrastructure | Future |

Proposed refinements explicitly introduced in this specification: a reconciliation-required lifecycle for unknown financial outcomes, separation of call processing status from workflow status, no automatic clearing of financial simulator data on conversation reset, and conservative handling of unsupported conditional plans. These reinforce the agreed safety boundaries but their exact representation requires implementation review.

For changes affecting native tool calling, inference budget, task management strategy, security invariants, state ownership, migration strategy or evaluation deferral, document the decision and request user approval before implementation. Do not weaken safety constraints just to make one example pass. Keep an architecture decision log and update the authoritative specification when a decision changes. Documentation alone does not constitute source-level or runtime verification.

## 18. Traceability — 80 agreed architectural principles

The following register preserves the eight approved groups. Section references identify where their consequences are described. Principles 71–80 are approved for later implementation, not current-phase work.

### Group I — Foundations

| ID | Agreed principle | Sections |
|---|---|---|
| A01 | Native Tool Calling | 3, 13 |
| A02 | BaseTool and independent tools | 4 |
| A03 | Tool Registry as single source of tool definitions | 4 |
| A04 | Answer and Tool Calls as the high-level model outputs | 3 |
| A05 | Multiple Tool Calls | 6 |
| A06 | Separate Tool from Workflow | 2, 4, 5 |
| A07 | Runtime-owned State | 5, 10 |
| A08 | Validation and confirmation independent of LLM | 7 |
| A09 | Independent stateful banking simulator | 8 |
| A10 | No direct LLM access to sensitive transaction execution | 7, 8 |

### Group II — Operations and history

| ID | Agreed principle | Sections |
|---|---|---|
| A11 | Independent Chat History, State, Tool History and Banking Data | 10 |
| A12 | One high-level banking tool per banking operation | 4, 9 |
| A13 | Multiple internal APIs within a tool's workflow | 8, 9 |
| A14 | Common task amendment, cancellation and confirmation tools | 4, 5 |
| A15 | Multiple independent tasks per session | 5, 6 |
| A16 | Suspend/resume workflows over multiple user turns | 5, 11 |
| A17 | Full permitted tool history in backend; relevant portion to model | 3, 10 |
| A18 | Hybrid response generation | 12 |
| A19 | One inference per user message initially; extensible agent-loop architecture | 1, 6, 13 |
| A20 | Financial responses based on verified backend results | 12 |

### Group III — Contracts and workflows

| ID | Agreed principle | Sections |
|---|---|---|
| A21 | Typed independent input contract for each tool | 4 |
| A22 | Common ToolResult envelope | 4 |
| A23 | BaseWorkflow for banking processes | 5 |
| A24 | Shared workflow across start/amend/confirm/cancel tools | 5, 9 |
| A25 | Runtime-controlled state machine | 5 |
| A26 | Multiple calls and result aggregation | 6, 12 |
| A27 | Tool dependency and execution interference control | 6 |
| A28 | Relevant limited context to LLM | 3 |
| A29 | Separate structural, semantic and business validation | 7 |
| A30 | Do not turn Runtime into a rule-based language recognizer | 2, 7 |

### Group IV — Banking infrastructure

| ID | Agreed principle | Sections |
|---|---|---|
| A31 | Independent Banking Service Interface | 8 |
| A32 | Mock adapter replaceable by future real banking adapter | 8 |
| A33 | Stateful simulator with customer/account/card/loan/installment/recipient/transaction data | 8 |
| A34 | No direct LLM access to low-level banking APIs | 4, 8 |
| A35 | Store all monetary values as integer rial | 7, 8 |
| A36 | Separate Agent State and Banking State | 8, 10 |
| A37 | Separate customer from session and isolate user data | 8, 10 |
| A38 | Task/revision-bound confirmation protocol | 7 |
| A39 | Atomic execution and idempotency | 7, 8, 11 |
| A40 | Success, failure, ambiguity and timeout scenarios in simulator | 8, 11 |

### Group V — Intelligence integration

| ID | Agreed principle | Sections |
|---|---|---|
| A41 | LLM Provider Interface independent of model/provider | 13 |
| A42 | Ollama adapter and future provider adapters | 13 |
| A43 | Verify model capabilities before native tool calling | 13 |
| A44 | Standard internal LLMRequest and LLMResponse | 3 |
| A45 | Behavior-focused prompt; tool definitions in registry | 4, 13 |
| A46 | Parameter representation appropriate to field (raw, enum, reference) | 4, 7 |
| A47 | Standard message history and relevant tool results | 3, 10 |
| A48 | Runtime-controlled agent loop and inference count | 1, 6 |
| A49 | Exact request/response observability including native tool calls | 10 |
| A50 | Independent intelligence/runtime/end-to-end evaluation | 16 (deferred) |

### Group VI — Runtime

| ID | Agreed principle | Sections |
|---|---|---|
| A51 | Runtime as orchestrator, not natural-language engine | 2, 6, 7 |
| A52 | Separate AgentRequest, LLMResponse, AgentResponse | 3 |
| A53 | Dispatcher independent of banking business logic | 2, 4, 6 |
| A54 | Separate Task Manager and Workflow Manager responsibilities | 5, 6 |
| A55 | Sequential controlled execution of multiple calls initially | 6 |
| A56 | Preflight tool conflicts and dependencies | 6 |
| A57 | Task Focus for context and references | 5 |
| A58 | Separate model, runtime, workflow and banking errors | 11 |
| A59 | Missing/ambiguous information is not a system failure | 4, 7, 11 |
| A60 | Separate result, state, history and trace records per request | 10 |

### Group VII — Concurrency and scaling

| ID | Agreed principle | Sections |
|---|---|---|
| A61 | Stateless processing vs stateful stores | 2, 10, 11 |
| A62 | No per-user mutable state in tool/workflow instances | 2, 5 |
| A63 | Independent concurrent sessions | 11 |
| A64 | Sequential controlled requests within a session | 6, 11 |
| A65 | State version and task revision control | 5, 7, 11 |
| A66 | Release worker while awaiting user input/confirmation | 5, 11 |
| A67 | Atomic control of shared financial resources by banking service | 8, 11 |
| A68 | Runtime independent of inference hardware/capacity | 2, 11, 13 |
| A69 | Modular monolith and store interfaces initially | 11, 14 |
| A70 | Introduce distributed infrastructure/queues/capacity control as future needs justify | 11 |

### Group VIII — Evaluation (deferred)

| ID | Agreed principle | Sections |
|---|---|---|
| A71 | Independent Intelligence, Runtime, Workflow and End-to-End evaluation | 16 |
| A72 | Fixed, versioned dataset independent of prompt | 16 |
| A73 | Paraphrase, negation, contradiction and ambiguity evaluation | 16 |
| A74 | Multi-turn and multiple-tool-call evaluation | 16 |
| A75 | Mock LLM for independent runtime evaluation | 15, 16 |
| A76 | Semantic comparison alongside exact matching | 16 |
| A77 | Financial correctness and safety over apparent success rate | 7, 15, 16 |
| A78 | Record model, prompt, tools and system versions for each report | 16 |
| A79 | Separate teacher and evaluation datasets | 16 |
| A80 | Performance and scalability evaluation after functional baseline | 1, 15, 16 |

### Additional approved decisions

| ID | Decision | Sections |
|---|---|---|
| D01 | Hybrid method C: business tool for start/resume; explicit task tool for amend/confirm/cancel | 4, 5 |
| D02 | Develop V2 in parallel with preserved V1; only one selected path per message | 14 |
| D03 | Modular project organization; final paths adapted after source inspection | 14 |
| D04 | Phase V2.0–V2.7 roadmap | 15 |
| D05 | Defer formal evaluation until a stable functional implementation | 1, 15, 16 |

**End of specification.** The next authorized activity is documenting/reviewing V2.0; application implementation begins only upon the user's explicit instruction. No runtime capability, performance or production readiness is asserted here.
