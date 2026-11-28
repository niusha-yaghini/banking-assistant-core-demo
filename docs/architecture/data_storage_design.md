# Data and Storage Design

- Version: 0.1.2
- Status: Draft
- Jira: Task 04 — System Architecture Design, Subtask 02 — Backend, Data & Integration Design

## Scope and ownership

Decisions 9–19 and 35 define Redis conversational coordination and PostgreSQL financial truth. The assistant has no financial SQL access. The mock banking package owns PostgreSQL and can read only narrowly scoped trusted Redis authorization evidence. Model output cannot establish either identity or money.

## Redis contracts

Use ordinary strings containing JSON. Keys: `ba:session:{session_id}`, `ba:request:{session_id}:{request_id}`, `ba:auth:{token_digest}`, and optional `ba:coord:{session_id}` only if justified. No RedisJSON or distributed lock initially.

| Record | Logical JSON fields |
|---|---|
| Session | schema_version, session_id, user_reference, state_version, turn_index, active_task_id, tasks keyed by task ID, pending_task_ids, suspended_task_ids, continuation_pending, last_action, scoped_actions, expires_at. |
| Task entry | task_id, intent, status, version, detail_revision, typed slots and evidence IDs, dependencies, conditions, requested_order, safe confirmation/authorization refs, operation_id, safe outcome. Use the canonical TaskState fields. |
| Scoped action | action_ref, permitted kind, task/option references, expected session/task/detail versions, expiry and consumption state. Continuation includes the eligible independent task set. |
| Auth | user_reference, session_id, expires_at, active flag and scoped internal validation evidence. No plaintext token. |
| Request | event_type, keyed fingerprint and key version if needed, processing state, safe reply or outcome/operation reference, expiry. |

Use schema-versioned strict decoding, UUID strings, enum strings, UTC timestamps, exact decimal strings for original amounts, integer IRR where applicable, arrays for ordered queues, and explicit null for absent optional fields. Verify key-to-body scope, reference ownership, valid versions, membership and enums. Keep no raw OTP, credentials, unrestricted transcripts or authoritative balance snapshot. Safe outcome summaries cannot authorize transactions.

Session version advances on accepted state mutation and task version on task change. Detail revision advances on a material change as confirmed by PostgreSQL. Redis never predicts authoritative revision success. Changes invalidate confirmation, authorization and challenge references for old details. Distinguish pending intent from confirmed banking state.

Read authorized snapshot, perform work outside Redis transaction, WATCH keys on one pinned connection, re-read trusted ownership/current version, MULTI, queue validated update with incremented versions and correct TTL, EXEC. Return applied, stale or unavailable. Abort/unwatch on early exit. Use bounded retry only for safe reconstruction; never redispatch a stale banking action after conflict. Reconcile a possibly dispatched action by durable ID.

```mermaid
sequenceDiagram
  participant A as Assistant
  participant R as Redis
  A->>R: Load owned snapshot
  A->>A: Evaluate outside transaction
  A->>R: WATCH and re-read current state
  alt Current owned versions
    A->>R: MULTI, queue update and TTL, EXEC
    R-->>A: Applied or stale if watched value changed
  else Changed or invalid owner
    A->>R: Abort and unwatch
  end
```

Configurable PoC proposals: session inactivity 30 min, confirmation 5 min, challenge 2 min, ingress dedup 30 min. Check effective authorization expiry separately from challenge expiry and no later than session, confirmation or operation validity. Redis TTL does not erase or infer a financial result. Revoke execution on expired/revoked prerequisites and keep authoritative financial retention distinct.

## PostgreSQL schema specification

Exactly eight core tables. Representative UUID PKs are generated at the owning boundary except the stable caller-assigned operation ID. Columns below are NOT NULL unless marked optional. All tables use created_at TIMESTAMPTZ default CURRENT_TIMESTAMP. Mutable rows have updated_at TIMESTAMPTZ default CURRENT_TIMESTAMP, advanced by owning writes. Lifecycle timestamps are authoritative DB time. Status fields use closed checked TEXT values. No cascading deletion of financial history.

| Table | Columns, keys and constraints |
|---|---|
| users | id UUID PK; display_name TEXT; status TEXT default ACTIVE, ACTIVE/INACTIVE. Synthetic identities only. |
| accounts | id UUID PK; user_id UUID FK users; account_number TEXT UNIQUE; balance_irr BIGINT default 0 CHECK nonnegative; status TEXT default ACTIVE, ACTIVE/INACTIVE. An owner has many accounts. |
| cards | id UUID PK; account_id UUID FK accounts; card_number TEXT UNIQUE; status TEXT default ACTIVE, ACTIVE/INACTIVE. Many cards may map to one account, with no separate card balance. |
| recipients | id UUID PK; owner_user_id UUID FK users; destination_account_id UUID FK accounts; destination_card_id UUID optional FK cards; display_alias TEXT; normalized_alias TEXT; status TEXT default ACTIVE, ACTIVE/INACTIVE. Optional card must match destination account. Alias can be ambiguous within a user. |
| financial_operations | id UUID PK; user_id UUID FK users; session_reference UUID; task_reference UUID; method TEXT CARD_TO_CARD/ACCOUNT_TO_ACCOUNT; source_account_id and destination_account_id UUID FK accounts; source_card_id and destination_card_id UUID optional FK cards; amount_irr BIGINT CHECK positive; display_amount NUMERIC CHECK positive; display_currency TEXT IRR/TOMAN; detail_revision BIGINT default 1 CHECK positive; status TEXT constrained to PREPARED/CORRECTION_PENDING/CONFIRMED/AUTHORIZED/SUCCEEDED/REJECTED/FAILED/CANCELLED; CORRECTION_PENDING is non-executable; outcome_code TEXT optional; finalized_at TIMESTAMPTZ optional. EXECUTING and UNKNOWN_OUTCOME are transient/observer states, not durable financial outcomes. Version, binding, status and detail checks below. Session/task references are opaque scoped references, not Redis FKs. |
| transaction_authorizations | id UUID PK; operation_id UUID FK financial_operations; user_id UUID FK users; session_reference UUID; detail_revision BIGINT CHECK positive; confirmation_reference UUID UNIQUE; authorization_reference UUID optional UNIQUE; confirmation_state TEXT ACTIVE/INVALIDATED/EXPIRED; authorization_state TEXT default PENDING, PENDING/AUTHORIZED/CONSUMED/INVALIDATED/EXPIRED; confirmed_at and confirmation_expires_at TIMESTAMPTZ; authorized_at, authorization_expires_at, consumed_at, invalidated_at TIMESTAMPTZ optional; invalidation_code TEXT optional. A partial UNIQUE on operation_id, detail_revision for ACTIVE confirmation and PENDING/AUTHORIZED authorization permits only one live set. Material corrections invalidate old sets. |
| mock_otp_challenges | id UUID PK; authorization_id UUID FK transaction_authorizations; verifier BYTEA (keyed); status TEXT default ACTIVE, ACTIVE/VERIFIED/INVALIDATED/EXPIRED/EXHAUSTED; attempt_count INTEGER default 0; attempt_receipts JSONB default empty object (bounded by max_attempts, stores request IDs, keyed fingerprints and safe outcomes only); max_attempts INTEGER CHECK positive; expires_at TIMESTAMPTZ; verified_at and invalidated_at TIMESTAMPTZ optional. CHECK 0 ≤ attempts ≤ max. At most one active challenge per authorization via partial unique index. |
| transfers | id UUID PK; operation_id UUID UNIQUE FK financial_operations; source_account_id and destination_account_id UUID FK accounts; source_card_id and destination_card_id UUID optional FK cards; amount_irr BIGINT CHECK positive; method TEXT CARD_TO_CARD/ACCOUNT_TO_ACCOUNT; executed_at TIMESTAMPTZ. Immutable committed effect record. |

Row-local CHECKs enforce status and method, method/card presence, exact NUMERIC display conversion to IRR, positive ranges, timestamp ordering and terminal finalized_at consistency where applicable. A row-level source_account_id <> destination_account_id constraint rejects same-underlying-account transfers for both transfer methods. FKs and uniqueness ensure identity and existence. Cross-row owner and card/account consistency, current revision/gate validity, CORRECTION_PENDING non-executability, source funds, recipient eligibility, lifecycle transitions, effect/result consistency and timestamp expiry require transactional service logic. Independently resolve both card references to their authoritative accounts and reject equality during preparation and execution, including different cards linked to the same account. This is an approved synthetic PoC rule and creates no effects. Index account owner, card account, recipient owner + alias, operation user + created_at, auth operation + revision and challenge authorization. Unique account/card numbers, reference keys and transfer operation uniqueness back lookups and replay prevention. Use primary and foreign keys without adding an enterprise ledger.

Integer IRR uses BIGINT, synthetic 1 Toman = 10 IRR. Validate exact representability, bounds on conversion and resulting credit, positive amount and source funds. Avoid floating-point. Storage bounds do not create banking limits. The approved synthetic banking rule permits eligible different accounts, including same-owner accounts, and card transfers across different eligible accounts; it rejects account or card references resolving to the same authoritative account with typed reason SAME_UNDERLYING_ACCOUNT and no financial effects. This is not a claim about actual Bank Sepah policy. Card mappings to one account remain representable.

## Transactions and invariants

READ COMMITTED and explicit row locks: financial operation first for all operation-specific mutations, then authorization/challenge records in consistent order, then accounts in deterministic ID order. Recheck owners, resource relationships/status, revision, gates, expiry, bounds and funds after obtaining locks. Keep no remote calls or user/model work inside locks. Mutating authorization, correction/cancellation and execute serialize on the same operation row. Shared accounts serialize across different operations. Deadlock/rollback handling may use bounded retries only when rollback is established and preconditions revalidated. A lost commit acknowledgment means uncertainty. See [execution and reconciliation](banking_integration_design.md).

Durable states: PREPARED → CONFIRMED → AUTHORIZED → SUCCEEDED, REJECTED, FAILED or CANCELLED as appropriate. Material correction first advances the revision, invalidates all prior gates and enters CORRECTION_PENDING, which cannot execute any previously stored details. Only complete independently validated revision returns to PREPARED for fresh confirmation and authorization. Expired gates prevent execution and require explicit current confirmation/authorization. EXECUTING is a transient locked phase, not a committed state. UNKNOWN_OUTCOME belongs to observers; reconciliation may establish CANCELLED only with authoritative committed cancellation evidence and proof of no effects. Status changes never duplicate effects.

SC-066 uses two authorized sessions of one synthetic user, A=40000 IRR and B=C=50000 IRR, with two 25000 IRR transfers. Either may win. Exactly one succeeds and the other is definitively rejected for insufficient funds; A=15000, winner=75000, other=50000 and total=140000. No partial debit/credit, duplicate, negative balance or cross-session authorization reuse. Preserve canonical scoring: one terminal scenario, two operation reports, nondeterministic pair excluded from the predefined positive denominator. SC-065 scoring and post-transfer reads are unchanged. Planned synthetic fixtures also cover account and card references that resolve to the same underlying account, expecting SAME_UNDERLYING_ACCOUNT and zero financial effects.

```mermaid
erDiagram
  USERS ||--o{ ACCOUNTS : owns
  ACCOUNTS ||--o{ CARDS : backs
  USERS ||--o{ RECIPIENTS : scopes
  ACCOUNTS ||--o{ RECIPIENTS : destination
  CARDS o|--o{ RECIPIENTS : optional_destination
  USERS ||--o{ FINANCIAL_OPERATIONS : authorizes
  ACCOUNTS ||--o{ FINANCIAL_OPERATIONS : source
  ACCOUNTS ||--o{ FINANCIAL_OPERATIONS : destination
  CARDS o|--o{ FINANCIAL_OPERATIONS : optional_source
  CARDS o|--o{ FINANCIAL_OPERATIONS : optional_destination
  FINANCIAL_OPERATIONS ||--o{ TRANSACTION_AUTHORIZATIONS : versions
  USERS ||--o{ TRANSACTION_AUTHORIZATIONS : binds
  TRANSACTION_AUTHORIZATIONS ||--o{ MOCK_OTP_CHALLENGES : issues
  FINANCIAL_OPERATIONS ||--o| TRANSFERS : commits
  ACCOUNTS ||--o{ TRANSFERS : debits
  ACCOUNTS ||--o{ TRANSFERS : credits
  CARDS o|--o{ TRANSFERS : optional_source
  CARDS o|--o{ TRANSFERS : optional_destination
```

## PoC audit and reconciliation traceability

The eight tables support current outcome reconciliation and committed-effect traceability by operation ID. The operation row captures current revision and outcome, authorization rows retain revision-bound gate states and lifecycle timestamps, challenges retain bounded safe attempt receipts, and the unique transfer row records the committed effect. Verify these joins in duplicate, correction, cancellation and lost-response tests. Use privacy-safe structured telemetry for request and race diagnosis.

The schema does not retain an immutable history of every intermediate operation state or every prior detail snapshot. Confirm any future full-history audit or retention requirement before proposing a schema change. The current PoC reconciliation contract uses the existing tables.

## Fixtures, verification and open work

70,000 synthetic banking users, linked accounts/cards, scoped recipient aliases, seeded balances and recovery/fault fixtures are separate from the Persian NLP dataset. Task 05 owns ratios, population generation and test reset. Proposed OTP settings are six synthetic digits, 120 seconds and three atomic attempts. Keyed verification, expiration, consumption and replay controls apply. No plaintext or unkeyed low-entropy digest, external delivery or committed secret.

Verify Redis stale updates and loss, schema and exact arithmetic, relationship checks, SC-065/066, rollback, competing transfers and expiry. FR-004, FR-012–FR-016, FR-019–FR-024; NFR-005–NFR-008. Foundation and implementation verify dependencies, concrete schema/DDL, bounds and configured expiration. No migrations, tables or tests executed.

[API](api_and_runtime_design.md) · [Banking](banking_integration_design.md) · [Scenario baseline](../requirements/conversation_scenarios.md) · [Requirements](../requirements/requirements.md).
