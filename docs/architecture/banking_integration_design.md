# Banking Integration and Execution Design

- Version: 0.1.2
- Status: Draft
- Jira: Task 04 — System Architecture Design, Subtask 02 — Backend, Data & Integration Design

## Boundaries and lifecycle

Decisions 20–34 and 39 define the controlled banking path. Policy → ConversationOrchestrator → independent Banking Operation Executor → controlled MCP adapter → persistent local MCP child over STDIO → stateful mock banking service → PostgreSQL. Validated authoritative results return through executor, state manager and policy into Persian NLG. The MCP child owns no NLP, task selection, orchestration, dialogue or NLG. Models cannot access tools or PostgreSQL. Streamable HTTP is a future reviewed network option.

Use fixed trusted child configuration, initialized reusable client/session, validation of the capability inventory, bounded dispatch, deadlines and supervised shutdown. Keep diagnostic logging off protocol stdout. On disconnect or child failure stop new work until reinitialized. A timed-out dispatched mutation may still execute. Reconnection does not permit blind retries. Verify SDK behavior under Foundation and serialize dispatch if concurrency is unverified.

## Trusted context and typed tool contracts

BankingContext(request_id, user_reference, session_id, internal_session_evidence) accompanies every call. The approved local synthetic-user bootstrap generates a random opaque bearer token using Python secrets, storing only its scoped digest mapping in Redis. The ingress provider validates token, expiry and owner, issuing trusted scoped context. The client sends server-created, narrowly scoped session validation evidence verifiable against trusted Redis auth records, never arbitrary forwarded user headers. The server independently checks live binding, scope and resource ownership. Raw credential/OTP is excluded from state, logs and NLU. Missing evidence fails closed. Recovery status allows a valid new session of the same owner without restoring old conversation or granting mutation permission.

Each capability takes typed arguments and BankingContext. Outputs are discriminated by capability and status. A resource ref is opaque, typed account/card, and resolved against owned scope when a source is read or debited. Destination eligibility may include authorized recipients. An authorized read requires neither confirmation nor OTP.

| Capability | Required input beyond context | Output, checks and effects |
|---|---|---|
| list_user_accounts | No extra fields | Accounts with safe aliases and scoped references only. Active owned resources. Read-only, safe repeat. |
| list_user_cards | No extra fields | Cards with safe aliases and scoped references only. Verify linked account ownership/status. Read-only, safe repeat. |
| get_recent_transactions | Optional owned account/card reference; strict limit 1?20, default 5 | Authorize scope before reading. Return recent permitted synthetic records, newest first with a stable tie-break, including integer IRR amount, timestamp, type and authoritative status. Return only masked identifiers and permitted safe references. No mutations. |
| get_balance | typed resource reference | Canonical balance_irr and currency IRR from linked account, after ownership and eligibility. Read-only, fresh observation on repeat. |
| resolve_recipient | normalized alias, optional method filter | No match, one match or multiple scoped authorized options. No silent selection. Read-only. |
| validate_transfer | operation_id, task_ref, typed mode (INITIAL_PREPARATION, CORRECTION_BEGIN, CORRECTION_COMPLETION), TransferDetails as available, expected_detail_revision for correction | INITIAL_PREPARATION persists PREPARED before confirmation. CORRECTION_BEGIN requires a persisted current pending operation and complete ownership/revision/state checks under operation-row lock; atomically advances authoritative detail revision and invalidates prior confirmation, authorization and challenges before asking for changed fields. Retain the same logical operation ID and enter non-executable CORRECTION_PENDING. CORRECTION_COMPLETION independently validates the complete revised details and makes the revision eligible for fresh confirmation. Conflicting or terminal/unresolved state fails. No balance effects. |
| confirm_transfer | operation_id, detail_revision, scoped current confirmation evidence | Confirm authoritative details for owned PREPARED operation and issue bound challenge when appropriate. Repeated bound event recovers existing confirmation/challenge, cannot extend expiry or create unlimited challenges. |
| verify_mock_otp | operation_id, detail_revision, confirmation_reference, challenge_ref, otp; stable verification request identity via context | Verify exact scope, freshness, attempt limit and keyed verifier in transaction. Atomic attempts and replay exclusion. Compatible recorded verification returns safe stored status/reference; a new attempt cannot reuse a verified challenge. |
| execute_transfer | operation_id, detail_revision, confirmation_reference, authorization_reference | One unified transfer capability. The authoritative row supplies amount and destination. Revalidate all gates and funds and atomically commit. Compatible repeats return existing owned terminal result without new effects. |
| cancel_transfer | operation_id and expected detail_revision | Lock owned pending operation; invalidate gates and record cancellation if it wins before execution. Repeats recover actual outcome, including already committed success. No balance mutation. |
| get_operation_status | operation_id | Owner-scoped durable phase, revision and safe result. A pending row provides no proof an earlier invocation cannot still execute. Read-only; valid new session may recover same user's own result. |

TransferDetails(method, source_reference, destination_reference, amount_irr: strict int, display_amount: exact decimal, display_currency) requires method-compatible references, positive representable BIGINT IRR and exact display conversion. Transfers between different eligible authoritative accounts are allowed, including same-owner accounts; card-to-card across different eligible accounts is allowed. If source and destination resolve to the same authoritative account, reject with typed safe reason SAME_UNDERLYING_ACCOUNT for either account or card references, with no debit, credit, transfer success record or financial effects. This is an approved synthetic PoC rule, not a Bank Sepah policy claim. Enforce during preparation and independently at execution. Only execute_transfer changes balances. validate, confirm, OTP and cancel mutate operation/gate metadata only. Errors across capabilities use typed safe codes. Reads may time out safely; any dispatched mutation with missing or malformed result requires scoped authoritative lookup instead of inferred success/failure.

## Operation identity, confirmation and challenge

Assign a stable operation UUID server-side and record its association with the current logical task through guarded dialogue coordination **before first preparation dispatch**. Persist operation ID, owned session/task scope and validated exact details in PostgreSQL before presenting a confirmation. Return a safe operation reference to the user after authoritative preparation and before execution. It is an identifier, not an authorization credential; every lookup independently verifies owner. Recover the existing ID on compatible request retry. If coordination fails before dispatch, do not send a new mutation. If a dispatched preparation response is lost, reconcile or safely replay the same ID and compatible preparation; never generate a replacement automatically. A repeated message does not by itself define a new operation. Deliberately new identical details require a new logical ID and fresh gates.

Material correction only applies to a known pending operation. CORRECTION_BEGIN locks the authoritative operation row, verifies owner, current detail revision and permitted pending state, atomically advances the authoritative detail revision and invalidates all previous confirmation, authorization and OTP challenges before any revised fields are collected. Set CORRECTION_PENDING, a non-executable lifecycle state in the existing operation schema. Previously stored details cannot execute in this state. CORRECTION_COMPLETION validates complete revised method/source/destination/value/unit and applicable account eligibility independently before returning to a prepared-for-confirmation phase. Synchronize Redis only after the authoritative change is established. If invalidation is uncertain, block execution and reconcile the same operation. Require fresh full confirmation and mock OTP. Do not correct terminal or unresolved potentially executed operations.

Confirmation is server-side evidence bound to user, session, task, operation, revision, method, source, destination, canonical amount and display amount/unit. An AFFIRM label passes only through deterministic current-action checks. The server independently verifies trusted evidence, current record and expiry. A row references the authoritative exact snapshot for that revision. Challenge creation with confirmation uses controlled local test delivery separate from production-facing responses. OTP enters only the structured event and verifier path. Keyed verifier, attempts, expiration and challenge consumption are atomic. Inside the same lock scope, compare the request ID and keyed fingerprint with the bounded attempt receipts. A compatible retry returns the recorded safe outcome without consuming another attempt. Conflicting reuse is rejected; never store the submitted OTP. The safe authorization reference is transaction/revision bound and expires independently of the challenge within confirmation/session validity. Neither gate alone can execute.

## Execution, cancellation and idempotency

1. Validate application action, expected session/task/detail versions and trusted context. Coordinate the permitted action before dispatch. The executor independently checks the typed scope and gates.
2. The mock service resolves eligible trusted session evidence before opening the transaction, then begins READ COMMITTED and locks the operation row. Validate owner and compatible logical identity. Recover authorized existing terminal outcomes without effects.
3. Verify revision, lock applicable authorization/challenge rows, verify confirmation, authorization, expiry and consumption under locks, then lock accounts in deterministic identifier order. Recheck resource relationships/status, ownership, exact amount, funds, credit overflow and validity at execution. Do not call a remote service under financial locks. A fresh trusted session check admits the dispatch before financial locks. Revocation blocks later admissions. An action already admitted may commit; preserve that possibility and reconcile. Recheck the admitted session binding and deadline under the operation lock without a remote call. Verify this admission boundary and cancellation races during implementation.
4. Debit source, credit destination, insert unique transfer record, consume authorization and persist success in one ACID transaction. A definitive business rejection records rejection and invalidates the gates with no balance changes. A transient rollback preserves safe authoritative state. A missing commit acknowledgment remains unknown.
5. Validate the capability-specific result and apply it to current dialogue state through guarded CAS. Never retry execution to repair Redis.

Before a financial operation exists, cancellation is a local dialogue transition. Once an operation is persisted, cancellation must use cancel_transfer, which locks the same operation row before auxiliary rows. If cancellation commits first, gates are invalidated and execution cannot proceed. If execution commits first, cancel returns the established outcome and cannot reverse it. A committed transfer cannot be cancelled retroactively. After a verified rollback, cancellation or a safe retry may race again subject to current guards. If cancellation or execution outcome is uncertain, use get_operation_status and reconcile before claiming cancellation or success. UNKNOWN_OUTCOME → CANCELLED is permitted only when authoritative evidence establishes committed cancellation and no financial effects. A missing record, timeout, disconnect or observer uncertainty is not evidence. Redis CAS and process-level coordination alone do not prevent financial races. The persisted primary operation ID and UNIQUE transfers.operation_id enforce at-most-once effects, not exactly-once network delivery.

```mermaid
sequenceDiagram
  participant A as Assistant executor
  participant M as Persistent STDIO MCP
  participant P as PostgreSQL
  A->>M: Prepare stable ID and validated details
  M->>P: Persist owned operation and revision
  P-->>A: Authoritative prepared details via MCP
  A->>M: Explicit bound confirmation and structured OTP
  M->>P: Persist bound gates
  A->>M: Guarded execution with safe gate refs
  M->>P: Lock operation, gates, ordered accounts
  P->>P: Atomic debit credit unique record consume authorization outcome
  alt Result established
    P-->>A: Validated result via MCP into dialogue and policy
  else Acknowledgment uncertain
    A->>M: Bounded status lookup under same logical ID
    M-->>A: Terminal result or preserve uncertainty
  end
```

## Results, reconciliation and partial failure

BankingResult(status, operation_id?, typed_data?, safe_error_code?, safe_reference?) uses ESTABLISHED_SUCCESS, DEFINITIVE_REJECTION, ESTABLISHED_FAILURE, UNKNOWN_OUTCOME and UNAVAILABLE. Typed result variants cover account/card lists, balance, recipient matches, prepared details, confirmation and challenge status, authorization, transfer outcome, cancellation and operation status. Only a validated authoritative committed transfer variant or reconciled equivalent licenses transfer success wording. Preparation and authorization success are not execution success.

Safe codes: INVALID_REQUEST, INVALID_SESSION, UNAUTHORIZED_RESOURCE, RESOURCE_UNAVAILABLE, INVALID_AMOUNT, INSUFFICIENT_FUNDS, SAME_UNDERLYING_ACCOUNT, INVALID_OPERATION_STATE, REVISION_MISMATCH, INVALID_CONFIRMATION, EXPIRED_CONFIRMATION, INVALID_OTP, EXPIRED_OTP, ATTEMPT_LIMIT_REACHED, INVALID_AUTHORIZATION, EXPIRED_AUTHORIZATION, AUTHORIZATION_CONSUMED, OPERATION_CONFLICT, OPERATION_CANCELLED, OPERATION_FINALIZED, SERVICE_UNAVAILABLE, TIMEOUT, UNKNOWN_OUTCOME. Avoid leaking resource existence. Internal diagnostics are separate.

Request-driven reconciliation only. Retain operation identity and block unsafe execution while unresolved. Query status with bounded recovery. Durable states can be pending or terminal; in-flight is transient or observer-side, and a missing/nonterminal record does not by itself settle a dispatch. Recover by owned safe operation reference presented earlier, including through an approved later chat/status intent under a new valid session of the same user. If that reference is unavailable after state loss, do not guess identity or add an approved capability. A discoverability enhancement requires stakeholder review. If lookup cannot establish a result, preserve uncertainty and apply FR-024.

| Stage | Ordering and partial failure |
|---|---|
| Preparation | Reserve identity and guarded task association, persist in PostgreSQL, then apply safe references to Redis. A failed or uncertain prepare cannot yield confirmation. Retry compatible identity or recover. |
| Correction | CORRECTION_BEGIN applies revision/invalidation in PostgreSQL first and sets CORRECTION_PENDING before collecting fields; CORRECTION_COMPLETION establishes complete revised details. Synchronize Redis only after each authoritative change. A speculative Redis change cannot approve new details. |
| Confirmation and OTP | Persist the bound confirmation/challenge or verifier outcome first, then update safe refs. If Redis fails, recover authoritative current gates without extending validity or reusing challenge. |
| Execution and cancellation | Database transaction establishes the effect or cancellation before Redis reflects it. Conflicting Redis version after dispatch requires authoritative reconciliation, not compensation or repetition. |
| Final state | Verify authoritative record, reload owned session and apply guarded update, or return authorized status on a later request without restoring unrelated state. |

No distributed transaction coordinator or background scheduler. All mutations remain independently guarded. Use synthetic data, parameterized database access, stable trusted configuration and redacted telemetry. Enterprise identity, real OTP delivery, unauthorized network access and production compliance claims remain outside scope.

## Planned verification and remaining work

FR-010, FR-012–FR-016, FR-019–FR-024; NFR-005–NFR-008, NFR-013. Verify ownership, cross-session isolation, hostile/malformed candidates, tool allowlisting, missing/stale/mismatched gates, expiry and replay, correction-begin with incomplete details and blocked old snapshot, correction revision race, concurrent confirmation/cancellation and cancellation/execution contention, UNKNOWN_OUTCOME reconciliation to CANCELLED only with authoritative no-effect evidence, duplicate prepare/execute, explicitly new identical transfers, same-account and same-underlying-card-account rejection with zero effects, rollback and lost commit, Redis state loss and MCP disconnect, operation-to-gate/challenge/committed-effect traceability, no sensitive telemetry, overload, FR-024 and SC-065/066. Check official SDK/runtime compatibility during Foundation and transaction/recovery behavior during implementation and evaluation. The mutation tests are planned. The implemented read slice is described below.

[Core](system_architecture.md) · [Dialogue](dialogue_engine_design.md) · [Data](data_storage_design.md) · [Requirements](../requirements/requirements.md) · [Scenarios](../requirements/conversation_scenarios.md). The prior MCP technical reference remains pending authorized verification.

## Recent transaction read contract

This is the eleventh tool. It serves the existing ACCOUNT_CARD_INQUIRY output. Validate a live BankingContext and resolve filters within the caller's eligible owned resources before querying. Bind the query to the authorized user in PostgreSQL and apply the count after filtering. When both account and card references are absent, return only that user's permitted records. Foreign or invalid scope fails without revealing resource existence. Order by descending authoritative timestamp and stable operation ID. Use durable operation/transfer records and expose only sanctioned status variants. Observer uncertainty does not establish either success or failure. Use get_operation_status for reconciliation of one scoped logical operation. The transfer mutation and accounting contract are unchanged.

## Implemented read-flow slice

The persistent STDIO child exposes get_recent_transactions and get_balance. The PostgreSQL adapter reads the approved users, accounts, cards and financial_operations tables in read-only transactions. The synthetic demo uses a short-lived HMAC-scoped context from authenticated local sessions, and the child rechecks ownership before returning any data. The local fixture adapter and PostgreSQL path share the typed read contracts. Transactions are limited to the authorized owner's terminal outgoing fixture operations and display masked references. Remaining tools and Redis-backed evidence are future work.


## Synthetic transfer implementation

The local STDIO child serves previous-recipient lookup and the unified transfer methods. PostgreSQL owns the prepared operation, detail revision, keyed challenge verifier, attempt receipts, authorization consumption and one transfer row per logical operation. The execution function locks the operation, then accounts and cards in stable order. Operational recovery reads by owner and operation reference. An authorized pending operation can be retried through the same guarded execution function. The separate, process-local synthetic session and SMS delivery are demo boundaries.
