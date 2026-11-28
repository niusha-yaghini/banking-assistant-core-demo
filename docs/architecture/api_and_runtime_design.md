# API and Runtime Design

- Version: 0.1.2
- Status: Draft
- Jira: Task 04 — System Architecture Design, Subtask 02 — Backend, Data & Integration Design

## Scope and ownership

FastAPI validates ingress and establishes trusted context. The ConversationOrchestrator invokes the approved core through typed interfaces. Banking actions reach the independent executor and MCP boundary only through deterministic policy. Decisions 1–13 and 36–37 apply here with Redis details in [data design](data_storage_design.md). No public direct transfer execution endpoint.

## Endpoint contracts

All identifiers are opaque UUIDs unless a scoped action reference is specified. Bearer authentication derives trusted user/session context from Redis. Bodies cannot choose the trusted principal. Enforce strict types, size limits, owned-resource visibility and safe error responses.

| Method and path | Auth and validated request | Result and failure behavior |
|---|---|---|
| POST /api/v1/sessions | Restricted approved local synthetic-test context, with eligible synthetic user selector. Reject unknown/disabled fixture or unauthorized caller. | 201 SessionCreated with session_id, opaque token and expiry. 400/403/404/422/429/503 as applicable. Return token once and suppress caching and telemetry. |
| POST /api/v1/chat | Bearer; ChatRequest with request_id, session_id and nonempty bounded message. Check matching owned live session before normalization. | 200 AssistantResponse; 400/401/403/409/422/429/503 for invalid, auth, conflict or unavailable ingress. Expected dialogue and banking outcomes remain business responses. |
| POST /api/v1/chat/events | Bearer; discriminated StructuredEvent below; matching owned live session. | 200 AssistantResponse; 400/401/403/409/422/429/503 as applicable. Stale/replayed action does not create a new action. |
| DELETE /api/v1/sessions/{session_id} | Bearer; owned session ID, no body. | 204 when revoked; 401/403/404/409/503 for auth, visibility, conflict or failure. Revoke conversational access without claiming transfer cancellation. |
| GET /health/live | Local health endpoint; no body or user auth. | 200 while process responds; no private details. |
| GET /health/ready | Local health endpoint; no body or user auth. | 200 when required serving configuration is ready, 503 otherwise. Optional fallback may be unavailable. |
| GET /metrics | Optional restricted local diagnostics; no body. | 200 aggregate measurements if enabled; otherwise unavailable (404); reject unauthorized access. |
| GET /docs | Restricted local Swagger UI; no body. | 200 approved API/event schemas; reject external/unauthorized access. |

Create sessions by checking fixture eligibility, generating a synthetic session ID and a high-entropy token via Python secrets, and establishing consistent initial Redis state and digest binding before returning. A partial create fails closed. Termination revokes access before removing or expiring session state. Pending/prepared operations cannot execute without a live bound session. An in-progress action may commit; a committed or unknown result is recoverable via authorized operation lookup. Session deletion never undoes a committed transfer or deletes authoritative records.

## Request, response and structured events

ChatRequest(request_id, session_id, message). A client request ID identifies a retryable ingress submission scoped to the session. Internal request correlation may use a separate safe ID. Task ID identifies dialogue work. Operation ID identifies durable banking work. A message retry is not a new transfer.

AssistantResponse(request_id, session_id, message, response_type, task_id?, options, input_requirement?, safe_operation_reference?) follows [dialogue design](dialogue_engine_design.md). Response types cover prompt, verified result, definitive rejection/failure, unknown outcome, safe unavailable and informational response. Each ResponseOption has an opaque scoped id and display label; each InputRequirement specifies supported input type, safe task/action reference and permitted display metadata. After authoritative preparation and before execution, Simple Chat UI presents the optional safe operation reference, preferably with the full confirmation details. It is only an identifier and never an authorization credential. The existing chat interface may accept an authorized status request that resolves the reference through get_operation_status after independent owner verification, including in a new valid session of the same user; no new public endpoint or conversational memory is implied. Never expose internal traces, authorization references, raw OTP, secrets or unrelated banking details. If session state and reference are both lost, recovery discoverability remains a PoC limitation. Task 05 should cover authorized status requests in taxonomy and evaluation data without fixing intent labels here.

Typed events share required request_id, session_id, event_type, action_ref, expected_state_version, and, for task-bound actions, task_id and expected_task_version. A transfer-specific event also requires expected_detail_revision when it targets current transfer details or gates. All values name server-side expectations and are checked independently. No event accepts a trusted user ID.

| Event discriminator | Required variant payload | Server check and effect |
|---|---|---|
| SELECT_OPTION | option_id; task and detail versions when option is task/transfer bound | Resolve only current authorized options and their server-owned values. |
| CONFIRM_TRANSACTION | task_id, task version, detail revision, explicit approve: true | Resolve exact persisted operation and approved summary; mutate authoritative confirmation/challenge metadata through confirm_transfer before synchronizing Redis. |
| SUBMIT_MOCK_OTP | task_id, task version, detail revision, challenge_ref, otp (strict string) | Verify expected challenge and authorized bindings through verify_mock_otp. Process raw value transiently only; synchronize Redis only after authoritative outcome. |
| CANCEL_TASK | task_id and task version; detail revision for pending transfer | Cancel locally only before a financial operation exists. If persisted, invoke cancel_transfer and report only established outcome; reconcile uncertainty. |
| RESUME_TASK | task_id and task version; detail revision for a retained transfer | Verify owned suspended task and revalidate state/details and gates. |
| CONTINUE_TASKS | continuation_ref and explicit decision boolean; task reference only when action requires one | Bind to current eligible independent task set and continuation state; scope via FR-024. |

Structured events bypass NLU. Stale, mismatched, consumed, expired or unauthorized references are rejected, except a compatible retried ingress ID can recover an existing safe result. Text confirmation, correction, cancellation and resumption remain supported through deterministic policy after NLU, but authoritative confirmation, OTP verification, correction invalidation and persisted-operation cancellation use confirm_transfer, verify_mock_otp, typed validate_transfer modes and cancel_transfer respectively. Synchronize Redis only after the authoritative mutation is established. If mock OTP is expected, route OTP-like text deterministically to the structured path without normalization/model processing or telemetry. Arbitrary secrets in free text cannot always be detected. Never grant OTP authorization from text or persist raw OTP. Redact request bodies and validation failures at ingress.

## Outcomes and deduplication

ErrorEnvelope contains request_id, correlation_id when useful, safe code and safe message. HTTP 200 is successful processing, which may carry insufficient funds or another definitive rejection, expected clarification, or UNKNOWN_OUTCOME. HTTP errors cover schema, auth, conflict, overload or service failure; none proves a financial rollback. When a dispatched mutation cannot be established, return or recover an explicit uncertain outcome with a safe owned reference if available. Distinguish expected business rejection from task and unexpected system failures for evaluation.

Redis request records are scoped by session/request ID. Claim through a conditional create or CAS. Store type, keyed request fingerprint over canonical content, processing/safe completion status, safe response or outcome reference and expiry. Do not save raw OTP or an unkeyed OTP digest. A compatible repeat returns existing safe response when available. Different content for the same scoped ID gives 409. An unresolved request returns a recoverable conflict or uncertainty and cannot issue a fresh operation. Redis expiry is never financial idempotency.

## Single-process runtime and workers

Use Python 3.12 and one FastAPI/Uvicorn application process with AsyncIO for I/O. Run synchronous CPU-bound inference off the event loop in a bounded `ThreadPoolExecutor` behind the replaceable inference-worker interface. Reuse controlled model instances in evaluation/inference mode. Keep LLM runtime replaceable. Bounded admission and queue capacity precede submission. Set per-tier and overall deadlines. Reject excess work promptly with the existing safe overload response or degrade only where policy permits within the remaining budget. Async syntax alone cannot make synchronous inference non-blocking. Defer ONNX Runtime, INT8 quantization, process-based inference workers, GPU scheduling, dynamic batching, dedicated model serving and multiple API replicas. Revisit these after measurement. [External review record](external_architecture_review.md).

| Contract | Role and I/O |
|---|---|
| InferenceDispatcher | Takes tier, NLURequest and deadline; admits bounded jobs or reports overload/unavailability; returns validated result or safe timeout/failure. |
| InferenceWorker | Owns admitted runtime invocation and completion accounting. Produces candidate result/error; has no access to dialogue mutation or banking. |
| ModelRegistry | Maps tier to reusable named adapter and lifecycle state; rejects disabled/unready runtime. |
| ModelLifecycle | Controls initialization, readiness and teardown. UNLOADED → LOADING → READY or UNAVAILABLE; DISABLED is an explicit configuration state. No per-request weight loading. |

A queued job may be removed before it starts. A timed-out caller detaches; an executing synchronous job retains capacity until actual completion or verified termination. Release capacity exactly on that event and discard late results. Track waiting requests, queued jobs, executing jobs, detached callers and completion separately. Do not require all three tiers to be simultaneously resident. Preserve the planned full cascade with safe degradation.

## Coordination, observability and deployment

Serialize turns per session with bounded in-process coordination and idle cleanup. Independent sessions may progress concurrently. Redis CAS guards state after async work. No open Redis or PostgreSQL transaction across inference or remote MCP calls. Client disconnect does not prove banking cancellation. Preserve unresolved dispatch so a later turn cannot repeat or bypass the authoritative operation guard. An in-process lock cannot coordinate future workers or replace PostgreSQL operation locks.

Startup: approved config → logs and metrics → Redis → persistent MCP child/client and owning-component storage checks → enabled model runtimes → readiness. Shutdown: stop admission, bound drain, retain uncertain identities, close MCP and child safely, release workers and storage. No inferred rollback on process exit.

```mermaid
flowchart LR
  UI["Persian Simple Chat UI / local Swagger"] --> API["One FastAPI worker and AsyncIO"]
  API --> Threads["Bounded inference threads and reused models"]
  API --> Redis["Redis session / auth / dedup"]
  API -->|STDIO| MCP["Persistent mock MCP child"]
  MCP --> PG["PostgreSQL mock financial state"]
  MCP -->|Scoped auth check| Redis
```

Windows, Python 3.12, existing venv, CPU-first and optional Docker Compose for supporting services. No distributed broker, gateway, service mesh or Kubernetes. The UI supports synthetic session creation/termination, Persian RTL, text and typed choices, confirmation, OTP, cancellation/resume, continuation, and explicit success/rejection/failure/uncertainty. Frontend library remains open.

Use structured Python logging and basic measurements with monotonic durations for request, normalization, per-tier inference, queue, dialogue and MCP. Track tier counts, early exits, escalation/fallback, outcome, timeout/error and resource categories. Exclude raw messages, OTP, credentials, financial identifiers and high-cardinality user/session labels. Optional metrics backend subject to approval.

## Traceability and planned verification

FR-004–FR-016, FR-019–FR-024; NFR-001–NFR-009, NFR-013–NFR-015. Test endpoint/auth/schema boundaries, stale/duplicate events, OTP exclusion, session deletion during dispatch, queue exhaustion, late inference and shutdown. Keep approved acceptance thresholds. Foundation verifies Windows/SDK/dependencies and startup. Later evaluation selects runtime limits and frontend implementation. The initial read-path implementation is described below.

[Core architecture](system_architecture.md) · [Dialogue](dialogue_engine_design.md) · [Data](data_storage_design.md) · [Banking](banking_integration_design.md) · [Evaluation](../requirements/evaluation_metrics.md). Existing external technology references remain pending verification.

## Mock SMS delivery for the Simple Chat UI

The replaceable MockSmsProvider delivers a synthetic challenge issued after authoritative explicit confirmation. It exposes a transient structured event containing a delivery ID and the current session/task/operation/revision/challenge bindings plus the OTP. The application checks that the event still matches the pending challenge and submits it through SUBMIT_MOCK_OTP on the existing structured ingress. Duplicate delivery uses the same stable request identity. The verifier independently checks expiry, attempt limits, one-time use, current detail revision and authorization. Correction, cancellation and expiry invalidate stale delivery.

The dedicated Persian sidebar ?????????? ?????? is a transient demonstration view in the authorized synthetic session. The OTP value is isolated from assistant messages, NLU, LLM, logs, telemetry and persistent UI state. The structured provider event drives verification directly. DOM scraping and manual entry into chat are outside this flow. A replacement authorized mobile adapter can implement the same event boundary during native integration.

Successful verification permits only independently guarded execution. After an authoritative commit, refresh balance and recent transaction history from their read paths. A verification success, failure or uncertain execution never triggers an optimistic financial update. Reconcile uncertain dispatch through the existing operation lookup before stating a terminal result.

## Implemented read-flow slice

The local demo implements synthetic session creation, chat, health endpoints and the Persian Simple Chat UI. The process-local session adapter uses a dialogue version, per-session serialization and bounded request receipts. The STDIO child and MiniLM load during lifespan. Loopback-only ingress and masked developer diagnostics apply to this demo. Redis coordination, structured mutation events and the full runtime remain future work.
