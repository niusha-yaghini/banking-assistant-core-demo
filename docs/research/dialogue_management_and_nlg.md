# Deterministic Dialogue Management and Persian NLG

- Version: 0.1.4
- Status: Draft
- Jira: Task 03 — Research & Technical Investigation, Subtask 01 — AI & Conversational Intelligence Research

## Purpose and selected approach

Use a structured State Manager, a conceptual per-task FSM, deterministic policy, an independent Banking Operation Executor, and Dynamic Template-Based Persian NLG. This separates language ambiguity from allowed operational transitions and provides testable boundaries. Maintaining state versions, transition coverage and templates adds engineering effort. These findings are qualitative.

## State, lifecycle and policy

Session state contains trusted identity, current conversation context, active task, sequential queue, suspended tasks, dependencies, validated slots, task state version, confirmation and authorization status, and established or unknown operation outcome. Keep authoritative financial records separate. The Session State Store contract remains independent of the approved Redis adapter. Atomic versioned updates must prevent stale turns from executing old actions. The [data specification](../architecture/data_storage_design.md) defines Redis JSON, versioned updates and session coordination. PostgreSQL holds authoritative mock financial records. See [backend architecture](backend_architecture.md).

```mermaid
stateDiagram-v2
  [*] --> CREATED
  CREATED --> COLLECTING_SLOTS
  COLLECTING_SLOTS --> VALIDATING
  VALIDATING --> COLLECTING_SLOTS: missing or corrected details
  VALIDATING --> AWAITING_CONFIRMATION: valid details
  AWAITING_CONFIRMATION --> AWAITING_AUTHORIZATION: explicit confirmation
  AWAITING_AUTHORIZATION --> AWAITING_CONFIRMATION: confirmation invalid
  AWAITING_AUTHORIZATION --> AWAITING_AUTHORIZATION: OTP absent invalid or expired
  AWAITING_AUTHORIZATION --> EXECUTING: fresh bound OTP and independent checks
  AWAITING_CONFIRMATION --> CORRECTION_PENDING: authoritative correction-begin invalidates gates
  AWAITING_AUTHORIZATION --> CORRECTION_PENDING: authoritative correction-begin invalidates gates
  CORRECTION_PENDING --> CORRECTION_PENDING: collect revised details; old snapshot cannot execute
  CORRECTION_PENDING --> AWAITING_CONFIRMATION: complete revised details independently validated
  COLLECTING_SLOTS --> SUSPENDED
  AWAITING_CONFIRMATION --> SUSPENDED
  AWAITING_AUTHORIZATION --> SUSPENDED
  SUSPENDED --> VALIDATING: resume and revalidate
  CREATED --> CANCELLED: local before operation exists; otherwise cancel_transfer
  COLLECTING_SLOTS --> CANCELLED: local before operation exists; otherwise cancel_transfer
  VALIDATING --> CANCELLED: local before operation exists; otherwise cancel_transfer
  AWAITING_CONFIRMATION --> CANCELLED: cancel_transfer established cancellation
  AWAITING_AUTHORIZATION --> CANCELLED: cancel_transfer established cancellation
  SUSPENDED --> CANCELLED: local before operation exists; otherwise cancel_transfer
  CORRECTION_PENDING --> CANCELLED: authoritative cancel_transfer
  EXECUTING --> COMPLETED: established success
  EXECUTING --> REJECTED: definitive rejection
  EXECUTING --> FAILED: established failure
  EXECUTING --> UNKNOWN_OUTCOME: result uncertain
  UNKNOWN_OUTCOME --> COMPLETED: reconciled success
  UNKNOWN_OUTCOME --> REJECTED: reconciled rejection
  UNKNOWN_OUTCOME --> FAILED: reconciled failure
  UNKNOWN_OUTCOME --> CANCELLED: cancellation committed and no effects authoritatively established
```

```mermaid
stateDiagram-v2
  [*] --> ResolveAccount
  ResolveAccount --> ResolveAccount: clarify when needed
  ResolveAccount --> ValidateRead
  ValidateRead --> AuthorizedRead: ownership and permission
  ValidateRead --> Denied
  AuthorizedRead --> VerifiedBalance
  AuthorizedRead --> SafeUnavailable
```

These diagrams describe representative transfer and balance paths. A balance read has no transfer OTP. Reject invalid transitions and stale actions. Material correction first calls validate_transfer in correction-begin mode to lock the authoritative row, verify ownership/revision/pending state, advance its revision and invalidate confirmation, authorization and challenges before collecting new fields. CORRECTION_PENDING is non-executable even though the old details remain stored. Correction-completion independently validates the full revised details and requires a fresh complete summary, confirmation and bound mock OTP. Before a financial operation exists, cancellation is local; after persistence it uses cancel_transfer. If an outcome is uncertain, reconcile through authoritative status. UNKNOWN_OUTCOME may become CANCELLED only on evidence of committed cancellation and no financial effects; a missing row, timeout or disconnect is not evidence. Committed transfers cannot be cancelled retroactively. Resume revalidates state and gates.

Policy selects the next permitted typed action independently of any model. Representative actions: CLARIFY_INTENT, CLARIFY_METHOD, REQUEST_SLOT, RESOLVE_AMBIGUITY, REQUEST_CORRECTION, REQUEST_CONFIRMATION, REQUEST_AUTHORIZATION, EXECUTE_BANKING_OPERATION, CANCEL_TASK, SUSPEND_TASK, RESUME_TASK, HANDLE_UNKNOWN_OUTCOME, HANDLE_SERVICE_FAILURE, UNSUPPORTED_REQUEST and PROVIDE_RESPONSE. Dialogue actions can collect details or respond without bank calls. Transaction decisions are deterministic, independent of LLM-driven or reinforcement-learning action selection.

## Session and compound orchestration

Group candidates into ordered tasks with dependencies. Carry verified information across turns within the authorized session. Ask about missing slots, ambiguous recipients or ordering. Suspend and resume with revalidation, and safely cancel pending work. FR-024 requires dependent tasks in the required order, stopping dependents after failure, pausing remaining financial operations after failure or cancellation, asking whether independent tasks should continue, and waiting for explicit direction. Sequence banking tasks within one session. Independent sessions can operate concurrently while sharing resources only under the approved financial invariants.

## Banking execution and result feedback

The executor independently validates typed inputs, trusted authentication, ownership and operation permissions, explicit transaction confirmation, bound mock OTP and duplicate prevention. Confirmation, OTP, correction and cancellation mutate authoritative metadata through applicable controlled MCP capabilities; Redis synchronizes only after established authoritative changes. It invokes applicable MCP capabilities, validates results and handles failure or reconciliation without unsafe retries. Policy and NLU cannot authorize execution. The mock service independently validates permissions, same-underlying-account rejection, available funds and atomic fee-free financial effects. Session isolation alone cannot establish shared-funds consistency. PostgreSQL ACID transactions are approved. The [banking specification](../architecture/banking_integration_design.md) defines row locking and request-driven reconciliation.

Banking Operation Executor → Validated Operation Result → Dialogue State Manager → Dialogue Policy Engine. Use established outcomes to advance, reject or finish tasks and feed NLG. Unknown results stay unknown pending authoritative reconciliation. Prevent prior confirmation or OTP from being reused after changes or on a deliberately new transfer. Apply FR-024 to downstream tasks before continuation.

## Dynamic template-based response generation

Render typed actions and permitted fields in Persian. Financial fields come from validated task details or authoritative banking results. Illustrative synthetic responses:

| Situation | Persian response |
|---|---|
| Missing amount | «چه مبلغی می‌خواهید منتقل کنید؟» |
| Missing currency unit | «مبلغ به ریال است یا تومان؟» |
| Method clarification | «کارت‌به‌کارت یا حساب‌به‌حساب؟» |
| Recipient ambiguity | «دو گیرندهٔ مجاز با این نام پیدا شد. کدام را انتخاب می‌کنید؟» |
| Complete confirmation | «کارت‌به‌کارت از کارت الف به کارت ب، ۲۵۰۰۰ ریال. تأیید می‌کنید؟» |
| Mock OTP | «احراز آزمایشی این انتقال را تکمیل کنید.» |
| Verified balance | «موجودی حساب الف ۱۰۰۰ ریال است.» |
| Established simulated success | «انتقال آزمایشی انجام شد.» |
| Definitive insufficient funds | «موجودی کافی نیست. انتقال انجام نشد.» |
| Pre-execution cancellation | «انتقال لغو شد.» |
| Service failure | «موجودی در دسترس نیست.» |
| Unknown transfer outcome | «نتیجهٔ انتقال هنوز مشخص نیست.» |
| Unsupported operation | «این عملیات در نسخهٔ آزمایشی پشتیبانی نمی‌شود.» |

Complete revised confirmation repeats method, source, destination, value and unit. Templates cannot invent recipients, amounts, balances, status or policy. Neural rewriting is a future candidate and must preserve financial facts and never control outcomes. Use deterministic or controlled retrieval from approved, verified FAQ content for FR-017 (Should). State when verified information is unavailable. No unauthorized data access or mandatory vector database or complex RAG.

## Traceability and limitations

FR-004–FR-024, particularly FR-010, FR-013, FR-014, FR-021, FR-022 and FR-024; NFR-005–NFR-008, NFR-012–NFR-014. SC-031, SC-032, SC-038, SC-039, SC-065 and SC-066 provide reference behaviors. Task 04 selected the state and recovery architecture; concrete implementation details and verification remain for their designated phases. No executed verification.

[Requirements](../requirements/requirements.md) · [Reference scenarios](../requirements/conversation_scenarios.md) · [Logical architecture](task_oriented_dialogue.md).

Academic references independently checked for arXiv identifiers, titles, and topical relevance: [“Do you follow me?”: A Survey of Recent Approaches in Dialogue State Tracking](https://arxiv.org/abs/2207.14627). This check does not establish project-specific model performance, commercial-use licensing, package compatibility, or production suitability.

External resources pending verification: [MCP specification](https://modelcontextprotocol.io/specification).
