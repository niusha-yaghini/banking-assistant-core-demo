# System Architecture

- Version: 0.1.3
- Status: Draft
- Jira: Task 04 — System Architecture Design, Subtask 01 — Core Architecture & Component Design

## Initial MVP capability alignment

The [five capability contract](../dataset/intent_taxonomy.md) separates neural transfer rails and owned resource listing from balance inquiry. Both rails use the unified MCP transfer capability and existing safeguards. Keep the modular monolith, two neural heads, deterministic task/dialogue control and approved three-tier cascade. Tier 3 is provisional pending comparative evaluation.

## Scope and approved decisions

The Optimized Neural Hybrid Pipeline and Deterministic Dialogue Management run in an NLP-First Modular Monolith. Five layers are responsibility boundaries within the primary app. Supporting processes do not imply a microservice per module. Core protocols are lightweight Python interfaces and validated Pydantic contracts. Examples specify design only.

| Layer | Ownership |
|---|---|
| Interface | FastAPI, request validation, trusted mock session context, structured user events, and response adaptation for API, Swagger UI and Simple Chat UI. |
| Language Intelligence | Persian normalization and alignment, scoped context input, three-tier NLU, structured candidate contracts, bounded inference. |
| Conversation Management | ConversationOrchestrator coordinates authorized state, ContextBuilder, TaskManager, SlotManager, per-task FSM, and deterministic policy. |
| Banking Integration | Independent Banking Operation Executor and controlled MCP client. The mock MCP server delegates to the stateful mock banking service, which owns PostgreSQL and financial rules. |
| Response Generation | Dynamic Persian NLG, typed UI options and verified controlled banking knowledge for optional FR-017. |

```mermaid
flowchart TD
  API["FastAPI / validation / trusted mock session"] --> Orch["ConversationOrchestrator"]
  Orch --> State["Dialogue State Manager / TaskManager / SlotManager / FSM"]
  State <--> Store["SessionStore interface and Redis adapter"]
  State -->|Authorized state first| Context["ContextBuilder: minimum context"]
  Orch --> Norm["Persian Text Normalizer"]
  Norm --> NLU["Three-tier NLU and bounded workers"]
  Context --> NLU
  NLU --> Contract["Common NLU contract"]
  Contract --> State
  State <--> Policy["Deterministic Dialogue Policy"]
  API -->|Structured mock OTP bypasses NLU| Verifier["Mock OTP verifier"]
  Verifier -->|Safe bound reference| State
  Policy -->|Versioned banking action| Exec["Independent Banking Operation Executor"]
  Exec <--> MCP["Controlled MCP client and mock MCP server"]
  MCP <--> Bank["Stateful mock banking service"]
  Bank <--> PG["Authoritative PostgreSQL"]
  Exec -->|Validated authoritative result| State
  Policy -->|Dialogue action or verified outcome| NLG["Dynamic Persian NLG"]
  Knowledge["Controlled banking knowledge"] --> NLG
  NLG --> API
```

Structured logging and basic metrics use safe correlation. FastAPI/AsyncIO, guarded Redis state, PostgreSQL ACID effects, simple MCP and replaceable inference workers remain the approved baseline. CPU-first local development and optional Docker Compose apply. Scope excludes a separate service per logical module, brokers, workflow engines, Kubernetes and enterprise security platforms.

## Intended repository layout

```text
banking-assistant-core/
  docs/
    requirements/
    research/
    architecture/
  src/
    banking_assistant/
      api/
      core/
        contracts/
          nlp.py
          nlu.py
          dialogue.py
          banking.py
          response.py
        enums.py
        config.py
        errors.py
      nlp/
        normalizer.py
        alignment.py
        number_parser.py
        currency.py
        patterns.py
      nlu/
        interfaces.py
        models/
          joint_encoder.py
          compact.py
          advanced.py
          llm.py
        routing/
          cascade.py
          uncertainty.py
          calibration.py
        extraction/
          entity_merger.py
          task_parser.py
      dialogue/
        state_manager.py
        context_builder.py
        task_manager.py
        slot_manager.py
        fsm.py
        task_definitions.py
      policy/
        engine.py
        rules.py
      banking/
      integration/
      nlg/
        generator.py
        templates.py
        formatter.py
      storage/
      security/
      orchestrator.py
      main.py
    mock_banking/
  tests/
    unit/
    integration/
    e2e/
    performance/
  scripts/
  data/
  artifacts/
  pyproject.toml
  README.md
  AGENTS.md
```

Package boundaries are approved. Individual filenames may be consolidated during Foundation. The backend layout below completes the intended package boundaries. Generated datasets, weights, venv, local artifacts and secrets stay outside Git.

## Responsibilities, interfaces and permitted dependencies

| Component | Input → output | Dependency and failure boundary |
|---|---|---|
| FastAPI and trusted session validation | HTTP or structured event → validated turn and trusted session | Uses shared contracts and Orchestrator. Reject malformed or unauthorized requests before state access. Text cannot establish identity. |
| ConversationOrchestrator | Validated turn and session → AssistantResponse | Coordinates public interfaces only. No model-specific logic, policy ownership, financial DB access or discretionary authorization. Stops safely on deadline, stale action or unavailable prerequisite. |
| Normalizer and ContextBuilder | Original text → NormalizedText; authorized state → DialogueContext | Pure shared NLP/state contracts. Preserve source spans and reject unsafe normalization. Build only needed scoped context. |
| NLUEngine and model adapters | NLURequest → NLUResult per model, CascadeResult per run | Use NLP and bounded worker interfaces. Malformed or unavailable models cannot produce accepted evidence. No banking dependencies. |
| DialogueStateManager with TaskManager/SlotManager/FSM | Authorized state and interpretation/event/result → validated state and guarded update | Uses state contracts, scoped validators and SessionStore interface. Reject invalid transitions, unknown references and stale versions. No financial mutation. |
| DialoguePolicy | Validated state and event → typed DialogueAction | Pure state/action logic. Clarify or block when prerequisites are absent. No direct tool execution. |
| SessionStore / Redis adapter | Trusted session and versions → state or conditional update result | Ownership check and compare-and-set semantics. Stale or unavailable state blocks stale execution. Never establishes financial truth. |
| Banking Executor | Guarded BankingOperation and trusted context → validated BankingResult | Controlled integration only. Independently checks permission, exact details, transfer gates and duplicate safety. Preserve uncertain outcomes. |
| MCP client/server and mock service | Validated capability invocation → authoritative mock result | Narrow allowlist, typed contracts and independent server checks. Mock banking alone owns PostgreSQL and ACID financial effects. Report unavailable or unknown according to boundary evidence. |
| ResponseGenerator and controlled knowledge | Typed action plus validated fields or verified FAQ → AssistantResponse | No free-form financial invention or execution. Missing verified data yields controlled limitation. |

Shared contracts do not import concrete models, databases or FastAPI objects. Policy depends on dialogue/action contracts, executor on banking/integration contracts, and NLG on permitted response data. Adapters implement ports. Wire concrete dependencies at application composition, avoiding circular imports and DI frameworks. Budget synchronous pure work separately from asynchronous I/O and bounded model execution.

Illustrative contracts use Pydantic for validated data and Protocol at interchangeable boundaries. Domain definitions are in [NLU design](nlu_engine_design.md) and [dialogue design](dialogue_engine_design.md). TrustedSession is a validated identity/permission reference created at ingress, TurnEvent is a validated text or structured event discriminator, and UpdateResult distinguishes applied, stale and unavailable. The [API](api_and_runtime_design.md), [data](data_storage_design.md) and [banking](banking_integration_design.md) specifications define the wire, ownership and coordination semantics.

```python
class TextNormalizer(Protocol):
    def normalize(self, text: str) -> NormalizedText: ...
class ContextBuilder(Protocol):
    def build(self, state: DialogueState, session: TrustedSession) -> DialogueContext: ...
class NLUModel(Protocol):
    async def predict(self, request: NLURequest) -> NLUResult: ...
class NLUEngine(Protocol):
    async def interpret(self, request: NLURequest) -> CascadeResult: ...
class DialogueStateManager(Protocol):
    def apply(self, state: DialogueState, event: TurnEvent | CascadeResult | BankingResult) -> DialogueState: ...
class DialoguePolicy(Protocol):
    def select(self, state: DialogueState, event: TurnEvent | CascadeResult | BankingResult) -> DialogueAction: ...
class SessionStore(Protocol):
    async def load(self, session: TrustedSession) -> DialogueState: ...
    async def compare_and_set(self, session: TrustedSession, expected_state_version: int, state: DialogueState) -> UpdateResult: ...
class BankingExecutor(Protocol):
    async def execute(self, operation: BankingOperation, session: TrustedSession) -> BankingResult: ...
class ResponseGenerator(Protocol):
    def render(self, action: DialogueAction, data: ResponseData) -> AssistantResponse: ...
```

ResponseData consists of the validated template parameters permitted for the selected action. Any validators requiring banking reads use the controlled executor outside pure state transitions. Heavy asynchronous model methods must dispatch bounded workers off the event loop.

## Orchestration and turn sequences

For each turn: receive trusted input, load authorized state, build context, normalize text and invoke NLU only for text, then apply candidate evidence and evaluate policy. Coordinate the next permitted action. If it needs a banking operation, reserve or coordinate against expected state/task versions, execute independently, apply validated authoritative results with guarded state update, then re-evaluate and render. Budget internal actions, policy evaluations, deadlines and model attempts. Stop on response, wait state, stale state, unknown result, or budget exhaustion. Never run an unbounded internal loop. The Orchestrator is an internal Python component. MCP server ownership is confined to the mock integration boundary.

### Clarification

```mermaid
sequenceDiagram
  participant A as API
  participant O as Orchestrator
  participant S as Session Store
  participant L as NLU
  participant D as State and Policy
  participant N as NLG
  A->>O: Validated text and trusted session
  O->>S: Load authorized state
  S-->>O: Versioned snapshot
  O->>L: Normalized text and minimal context
  L-->>O: Clarification required
  O->>D: Apply evidence and select question
  D-->>O: Versioned clarification action
  O->>S: Conditional update for current turn
  O->>N: Render safe question or stale-state response
  N-->>A: Persian response
```

### Authorized balance inquiry

```mermaid
sequenceDiagram
  participant O as Orchestrator
  participant D as State and Policy
  participant E as Executor
  participant M as Mock MCP bank
  participant N as NLG
  O->>D: Apply validated candidate to authorized snapshot
  D-->>O: Versioned balance read action
  O->>E: Current action and trusted session
  E->>M: Authorized scoped account/card read
  M-->>E: Authoritative balance or safe error
  E-->>D: Validated result feedback
  D->>N: Verified balance or safe limitation
  N-->>O: AssistantResponse
```

### Transfer execution and authoritative feedback

```mermaid
sequenceDiagram
  participant O as Orchestrator
  participant S as Execution coordination
  participant E as Executor
  participant M as Controlled MCP mock service
  participant D as State and Policy
  participant N as NLG
  O->>S: Check state/task/detail versions and reserve permitted action
  alt Stale state or reservation conflict
    S-->>O: Stop or reload safely
    O->>N: Render stale or unavailable response
  else Coordinated action
    S-->>O: Current action reference
  O->>E: Validated details and trusted gate references
    E->>E: Check permissions, versions, confirmation, OTP, duplicate safety
    E->>M: Prepare, confirm, verify, correct, cancel or execute via approved capability
    M-->>E: Authoritative result or uncertain return
    E-->>O: Validated BankingResult
    O->>D: Guarded result application and policy re-evaluation
    D->>N: Render permitted outcome or continuation question
  end
```

After authoritative preparation, expose a safe operation reference before execution for confirmation and later owner-verified status recovery. If result application conflicts after execution may have occurred, reconcile the same authoritative logical operation, reload current state, and do not re-execute. Confirmation, OTP verification, material correction and persisted-operation cancellation mutate authoritative operation/gate metadata through controlled MCP capabilities; Redis reflects an established authoritative change and is never the sole mutation boundary. Local cancellation applies only before a financial operation exists. Committed transfers cannot be cancelled retroactively. Coordination uses Redis CAS, single-process sequencing, and authoritative PostgreSQL operation locking as defined in the backend specifications. Redis version checks alone cannot guarantee safe banking effects.

### Structured mock OTP

```mermaid
sequenceDiagram
  participant A as API
  participant O as Orchestrator
  participant M as Controlled MCP mock service
  participant V as Mock verifier
  participant D as State and Policy
  A->>O: Validated structured OTP event and trusted session
  O->>M: OTP and exact permitted operation binding via verify_mock_otp
  M->>V: Validate authoritative challenge, revision and operation scope
  V-->>M: Safe authorization reference or rejection
  M-->>O: Established verifier result
  O->>D: Apply safe status on current task/version
  D-->>O: Permit guarded execution or request fresh authorization
```

The verifier consumes raw OTP transiently. NLU, logs, responses and state never receive it. The transfer still follows independent execution checks.

## Selected implementation and review

Task 04 architecture decisions are complete. Implement the approved [hybrid neural NLU](nlu_engine_design.md) with Multilingual MiniLM, ParsBERT and bounded constrained LLM interpretation, and the [single-process async runtime](api_and_runtime_design.md) with bounded threaded inference. The [external review record](external_architecture_review.md) documents advisory input and dispositions. Broad model or runtime comparisons are outside the implementation roadmap. Approved PoC evaluation comparisons remain in scope.

| Final revision | Approved decision |
|---|---|
| REV-001 | Align dialogue actions with authoritative MCP mutations. |
| REV-002 | Represent reconciled cancellation in the task FSM. |
| REV-003 | Invalidate prior gates when material correction begins. |
| REV-004 | Expose a safe operation reference before execution. |
| REV-005 | Reject transfers resolving to the same underlying account in the synthetic PoC. |
| REV-006 | Align outdated research decision statuses. |

## Decision coverage, traceability and next work

Approved decision register: 1–3 five layers, src layout and Orchestrator are above. 4–16 normalization, integer IRR, joint encoder heads/losses, taxonomies, hybrid extraction, Task Parser, routing, async interface, scoped context and Pydantic/span contracts are in [NLU design](nlu_engine_design.md). 17–20 context, separate results, typed candidates, integer IRR are defined there. 21–31 typed slots, versioned state, FSM, single active queue/suspensions, policy, versioned actions, FR-024, structured OTP, Python NLG, typed response options and lightweight modules are in [dialogue design](dialogue_engine_design.md).

BR-001–BR-008, FR-001–FR-024 and NFR-001–NFR-015 remain governed by the [requirements baseline](../requirements/requirements.md), [scope](../requirements/poc_scope.md) and [evaluation specification](../requirements/evaluation_metrics.md). No target changes. Independent gates retain ≥95% intent accuracy, overall and positive task success, all mandatory functional/integration checks and all zero-observed safety, unauthorized operation, leakage, telemetry, duplicate and financial consistency checks. FR-017 remains Should. Synthetic fixture population (70,000) differs from future sustained 70,000 concurrent in-flight requests and spikes, and from registered/active users, sessions, virtual users, RPS, queued or executing counts. The 5–10 million production user estimate is unverified.

| Phase | Remaining decisions |
|---|---|
| Project Foundation and implementation | Resolve exact dependency versions and compatibility, package/configuration, local startup, UI details, test fixtures and implementation contracts within the approved architecture. |
| Task 05 | Intent/entity taxonomy freeze, BIO/subword annotation, compound/task association and context representation, sizes/distribution/generation, independent splits and ambiguous/OOD/adversarial coverage. |
| Task 06 | Dependency versions and compatibility, local startup, package initialization, configuration, test setup, authorized source/license verification. |
| Model implementation/evaluation | Encoder checkpoints, LLM/runtime, tokenizer/pooling, training hyperparameters and loss weights, calibration/thresholds/OOD, worker tuning and fallback activation, distillation/ONNX/quantization/batching and comparative configurations. |
| External/production | Authorized MVP evidence, real banking APIs and identity contracts, security policies, confirmed infrastructure and workload, SLA/SLO and production capacity validation. |

The [editable Draw.io architecture](banking_assistant_optimized_architecture.drawio) aligns eight retained pages and adds the data ERD and transaction safety flows.

## Final backend layout and decision register

```text
src/
  banking_assistant/
    api/
      routes/
        chat.py
        sessions.py
        events.py
        health.py
      schemas.py
      dependencies.py
    runtime/
      inference_workers.py
      model_registry.py
    storage/
      interfaces.py
      redis_store.py
    security/
      mock_auth.py
    banking/
      executor.py
      validators.py
    integration/
      mcp_client.py
  mock_banking/
    server.py
    tools.py
    service.py
    database.py
    models.py
    repositories.py
    authorization.py
    transactions.py
```

Foundation may consolidate filenames while preserving boundaries. The 31 core decisions above and the 39 below form the 70 approved architecture decisions.

| Backend ID | Approved decision | Specification |
|---|---|---|
| 1 | Versioned REST | [API](api_and_runtime_design.md) |
| 2 | Single chat endpoint | [API](api_and_runtime_design.md) |
| 3 | Typed event endpoint | [API](api_and_runtime_design.md) |
| 4 | Swagger and Simple Chat | [API](api_and_runtime_design.md) |
| 5 | Separate HTTP/business outcomes | [API](api_and_runtime_design.md) |
| 6 | Single FastAPI and AsyncIO | [API](api_and_runtime_design.md) |
| 7 | Bounded replaceable `ThreadPoolExecutor` | [API](api_and_runtime_design.md) |
| 8 | Controlled initialization and reuse | [API](api_and_runtime_design.md) |
| 9 | One Redis JSON session document | [Data](data_storage_design.md) |
| 10 | WATCH / MULTI / EXEC | [Data](data_storage_design.md) |
| 11 | In-process session coordination | [Data](data_storage_design.md) |
| 12 | Configurable expiry | [Data](data_storage_design.md) |
| 13 | Session/task/detail versions | [Data](data_storage_design.md) |
| 14 | PostgreSQL owned by mock banking | [Data](data_storage_design.md) |
| 15 | Eight tables | [Data](data_storage_design.md) |
| 16 | BIGINT Integer IRR | [Data](data_storage_design.md) |
| 17 | Cards link to account balances | [Data](data_storage_design.md) |
| 18 | READ COMMITTED and row locking | [Data](data_storage_design.md) |
| 19 | Separate NLP and banking datasets | [Data](data_storage_design.md) |
| 20 | STDIO initially | [Banking](banking_integration_design.md) |
| 21 | Persistent child and reusable client | [Banking](banking_integration_design.md) |
| 22 | Eleven typed tools, including authorized recent transaction reads | [Banking](banking_integration_design.md) |
| 23 | Unified transfer | [Banking](banking_integration_design.md) |
| 24 | Typed results and inputs | [Banking](banking_integration_design.md) |
| 25 | Opaque auth and Redis context | [Banking](banking_integration_design.md) |
| 26 | Independent authorization checks | [Banking](banking_integration_design.md) |
| 27 | Persist before confirmation | [Banking](banking_integration_design.md) |
| 28 | Bind confirmation to revision | [Banking](banking_integration_design.md) |
| 29 | Structured OTP challenge | [Banking](banking_integration_design.md) |
| 30 | Same pending ID on correction | [Banking](banking_integration_design.md) |
| 31 | Cancel/execute lock operation | [Banking](banking_integration_design.md) |
| 32 | Unique durable idempotency | [Banking](banking_integration_design.md) |
| 33 | Atomic effects and outcome | [Banking](banking_integration_design.md) |
| 34 | Request-driven lookup | [Banking](banking_integration_design.md) |
| 35 | Explicit eight-table constraints and indexes | [Data](data_storage_design.md) |
| 36 | Simple local topology | [API](api_and_runtime_design.md) |
| 37 | Structured logging and basic metrics | [API](api_and_runtime_design.md) |
| 38 | Ten-page Draw.io architecture alignment | [Draw.io](banking_assistant_optimized_architecture.drawio) |
| 39 | No additional enterprise services | [Banking](banking_integration_design.md) |

### Remaining work after architecture review

Task 05 is next, subject to its own scope approval. It owns taxonomy, annotation, independent splits, human-written held-out evaluation, near-duplicate controls and synthetic accounting, distribution, shared-funds and failure fixtures. Application implementation remains subject to Project Foundation approval. Task 06 owns exact approved dependencies, MCP SDK, Windows/Redis/PostgreSQL setup, optional Compose, package/config/test setup and source/license verification. Task 07 and model evaluation own checkpoints, tokenizer/pooling, training/loss weights, calibration/OOD/thresholds, resource tuning, queue/deadline/worker sizes, and bounded fallback activation. Distillation and runtime optimizations are future evaluation topics. Banking and workflow implementation owns verified transaction, locking, OTP, configuration, error and recovery behavior. Task 11 owns independent functional, NLU/overall/positive, safety, financial and integration tests plus Locust workloads and measured comparisons. Future production validation requires authorized MVP and bank policies/APIs/auth evidence, actual workloads, infrastructure, SLA/SLO and security review, then sustained in-flight and spike validation.

## History and Mock SMS boundaries

Authorized recent transaction reads belong to ACCOUNT_CARD_INQUIRY and use the typed read-only MCP contract. Long or compound turns remain sequential through the Task Parser and dialogue FSM. The replaceable MockSmsProvider feeds trusted structured ingress after confirmation and bypasses language processing. The demonstration sidebar is a display of transient provider delivery. Only established commit triggers re-reads of authoritative balance and history.
