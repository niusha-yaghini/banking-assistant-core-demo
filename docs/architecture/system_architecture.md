# System Architecture

- Version: 0.1.0
- Status: Draft
- Jira: Task 04 — System Architecture Design, Subtask 01 — Core Architecture & Component Design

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

Package boundaries are approved. Individual filenames may be consolidated during Foundation. Backend package internals are Subtask 02. Generated datasets, weights, venv, local artifacts and secrets stay outside Git.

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

Illustrative contracts use Pydantic for validated data and Protocol at interchangeable boundaries. Domain definitions are in [NLU design](nlu_engine_design.md) and [dialogue design](dialogue_engine_design.md). TrustedSession is a validated identity/permission reference created at ingress, TurnEvent is a validated text or structured event discriminator, and UpdateResult distinguishes applied, stale and unavailable. Session loading, execution coordination and final wire details belong to Subtask 02.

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
    E->>M: Scoped invocation with logical identity if eligible
    M-->>E: Authoritative result or uncertain return
    E-->>O: Validated BankingResult
    O->>D: Guarded result application and policy re-evaluation
    D->>N: Render permitted outcome or continuation question
  end
```

If result application conflicts after execution may have occurred, reconcile the same authoritative logical operation, reload current state, and do not re-execute. Coordination denotes a Subtask 02 boundary, not an additional deployment component. Redis version checks alone cannot guarantee safe banking effects.

### Structured mock OTP

```mermaid
sequenceDiagram
  participant A as API
  participant O as Orchestrator
  participant V as Mock verifier
  participant D as State and Policy
  A->>O: Validated structured OTP event and trusted session
  O->>V: OTP and exact permitted operation binding
  V-->>O: Safe reference or rejection
  O->>D: Apply safe status on current task/version
  D-->>O: Permit guarded execution or request fresh authorization
```

The verifier consumes raw OTP transiently. NLU, logs, responses and state never receive it. The transfer still follows independent execution checks.

## Decision coverage, traceability and next work

Approved decision register: 1–3 five layers, src layout and Orchestrator are above. 4–16 normalization, integer IRR, joint encoder heads/losses, taxonomies, hybrid extraction, Task Parser, routing, async interface, scoped context and Pydantic/span contracts are in [NLU design](nlu_engine_design.md). 17–20 context, separate results, typed candidates, integer IRR are defined there. 21–31 typed slots, versioned state, FSM, single active queue/suspensions, policy, versioned actions, FR-024, structured OTP, Python NLG, typed response options and lightweight modules are in [dialogue design](dialogue_engine_design.md).

BR-001–BR-008, FR-001–FR-024 and NFR-001–NFR-015 remain governed by the [requirements baseline](../requirements/requirements.md), [scope](../requirements/poc_scope.md) and [evaluation specification](../requirements/evaluation_metrics.md). No target changes. Independent gates retain ≥95% intent accuracy, overall and positive task success, all mandatory functional/integration checks and all zero-observed safety, unauthorized operation, leakage, telemetry, duplicate and financial consistency checks. FR-017 remains Should. Synthetic fixture population (70,000) differs from future sustained 70,000 concurrent in-flight requests and spikes, and from registered/active users, sessions, virtual users, RPS, queued or executing counts. The 5–10 million production user estimate is unverified.

| Phase | Remaining decisions |
|---|---|
| Subtask 02 | FastAPI endpoints and HTTP/event schemas, mock auth/session ownership, Redis keys/expiry/atomic updates, same-session and cancellation coordination, session/task version mechanics, PostgreSQL schema/exact storage/isolation/locking, durable operation identity/idempotency/reconciliation, confirmation binding/OTP/authorization refs, banking contracts, MCP transport/capabilities, bounded worker architecture, local topology, safe logging/metrics and final Draw.io alignment. |
| Task 05 | Intent/entity taxonomy freeze, BIO/subword annotation, compound/task association and context representation, sizes/distribution/generation, independent splits and ambiguous/OOD/adversarial coverage. |
| Task 06 | Dependency versions and compatibility, local startup, package initialization, configuration, test setup, authorized source/license verification. |
| Model implementation/evaluation | Encoder checkpoints, LLM/runtime, tokenizer/pooling, training hyperparameters and loss weights, calibration/thresholds/OOD, worker tuning and fallback activation, distillation/ONNX/quantization/batching and comparative configurations. |
| External/production | Authorized MVP evidence, real banking APIs and identity contracts, security policies, confirmed infrastructure and workload, SLA/SLO and production capacity validation. |

The [Draw.io diagram](banking_assistant_optimized_architecture.drawio) remains the earlier conceptual artifact. Its pages 01 and 04–06 cover the major flow but omit explicit Orchestrator/layer ownership, validated UI events, state/task/detail-version coordination and the OTP bypass. Pages 07–08 still depict earlier storage/serving choices. Align in Subtask 02 without treating conceptual worker boxes as dedicated production services. Core design is not deployment, training, implementation or benchmark evidence. See [backend research](../research/backend_architecture.md).
