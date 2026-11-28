# NLP-First Backend Architecture

- Version: 0.1.4
- Status: Draft
- Jira: Task 03 — Research & Technical Investigation, Subtask 02 — Backend Architecture & Scalability Research

## Purpose and research findings

Keep the PoC focused on Persian preprocessing, joint intent and entity extraction, calibrated cascading inference, compound interpretation, dialogue state and deterministic policy. The stakeholder approved an **NLP-First Modular Monolith with Replaceable Inference Workers**. This is a research-level direction. No measured deployment evidence is available.

| Alternative | Trade-off |
|---|---|
| Traditional monolith | Simple deployment, but loosely defined responsibilities can make banking controls and model replacement harder to test. |
| Modular monolith | Explicit module contracts and one primary application limit deployment and network overhead while preserving seams for later scaling. Requires discipline to keep those seams intact. |
| Microservices | Independent deployment and scaling come with additional network, operations and failure coordination costs. Deferred. |
| Hybrid distributed | Selectively externalizes expensive components. Useful if measured bottlenecks justify the added coordination burden. Deferred beyond the initial worker and required MCP boundaries. |

## Logical architecture and request flow

FastAPI validates requests and establishes trusted mock session context. Retrieve authorized dialogue state, normalize Persian input, and invoke the compact, advanced and constrained LLM cascade as applicable. Validate structured candidates through the common NLU interface and update state conditionally. The Dialogue State Manager, per-task FSM, sequential orchestration and deterministic policy select the next permitted action. Clarification, collection and cancellation before an operation is persisted can proceed locally. Cancellation of a persisted operation requires the authoritative MCP mutation. The independent executor validates banking actions and invokes the controlled MCP adapter. The authoritative mock result returns through the executor into dialogue state and policy, which drive controlled Persian NLG and the final response. Controlled knowledge serves verified optional Q&A. Storage adapters, essential banking safety, structured logging and basic metrics span the application.

```mermaid
flowchart TD
  Client["Mobile client / Simple Chat UI / Swagger"] --> API["FastAPI validation and trusted session"]
  API --> State["Dialogue state and per-task FSM"]
  State <--> Redis["Redis versioned session data"]
  State --> NLP["Persian preprocessing"]
  NLP --> NLU["Bounded workers: three-tier NLU"]
  NLU --> Contract["Validated candidate contract"]
  Contract --> State
  State <--> Policy["Deterministic policy and sequential tasks"]
  Policy --> Exec["Independent banking executor"]
  Exec <--> MCP["Controlled MCP client / mock server"]
  MCP <--> Bank["Stateful mock banking service"]
  Bank <--> PG["Authoritative PostgreSQL records"]
  Exec -->|Validated outcome| State
  Policy -->|Dialogue action or verified outcome| NLG["Persian template NLG"]
  Knowledge["Controlled knowledge"] --> NLG
  NLG --> Response["Final Persian response"]
```

Logical Python module areas are `api`, `core`, `nlp`, `nlu`, `dialogue`, `policy`, `banking`, MCP integration, `nlg`, `storage`, and minimal security utilities. These names are illustrative. Redis, PostgreSQL, the simple mock MCP server and replaceable workers support the primary app without requiring a separate service per module or model.

## FastAPI, AsyncIO and bounded inference

Use AsyncIO for supported I/O-bound storage and network calls, with explicit timeouts, bounded resource concurrency and controlled connection pools. Uvicorn is the proposed ASGI server. Heavy synchronous CPU inference must run off the event loop. GPU inference also needs bounded dispatch and attention to host-side preparation and device contention. Async syntax alone does not move blocking work. Keep model adapters replaceable and allow later process or service separation without rewriting policy or banking logic. The [runtime design](../architecture/api_and_runtime_design.md) selects a single process and bounded `ThreadPoolExecutor`; counts, queues and pool sizing remain open. The initial PoC requires no distributed message broker.

## Redis session state and ownership

Redis is approved for session-scoped conversational state and atomic versioning. Store a trusted session reference, authorized context, active task and validated slots, queue, suspensions and dependencies, state version, confirmation and authorization status or safe references, operation outcome references and expiry metadata. Check identity and ownership before access. Apply optimistic conditional updates, reject stale versions and make simultaneous turns safe. The selected conditional update mechanism is WATCH / MULTI / EXEC over a pinned connection with ownership/version recheck and bounded safe reconstruction. Detailed coordination prevents stale gates and competing same-session executions crossing the banking boundary. Redis key naming and state versioning alone do not provide authorization or financial guarantees.

Block execution when Redis is unavailable or required state is missing. Recover from authoritative operation evidence where permitted, or resume through fresh validation and gates. State loss or expiry must never permit duplicate effects. Redis holds conversational state only.

## PostgreSQL mock financial truth

PostgreSQL is approved as the authoritative store for synthetic users, accounts, cards, authorized recipient history, balances, transfer records, durable outcomes, persistent operation identities and applicable safe confirmation or authorization references. Use ACID transactions, primary and foreign keys, uniqueness and applicable check constraints, and exact monetary values such as integer base units or exact decimals. Avoid floating-point money. The [core design](../architecture/system_architecture.md) uses Integer IRR at the application boundary. The [data design](../architecture/data_storage_design.md) specifies eight authoritative tables, BIGINT IRR, and READ COMMITTED with row locks. SQLAlchemy, an async PostgreSQL driver and Alembic are proposals pending foundation review.

Inside the mock service, independently revalidate funds and use row-level locking or equivalent transactional concurrency control with consistent ordering where applicable. Commit atomic debit and credit with the logical identity and durable outcome within the appropriate transaction boundary. Keep transactions short, outside user interaction, inference, OTP collection and remote calls. SC-066 illustrates shared funds across independently authorized sessions: at most one competing transfer can succeed when funds permit only one. Preserve equal debit and credit, no partial or duplicate effects, and no unauthorized negative balance.

A repeated message is not automatically a new operation. A retry or duplicate request for the same logical operation must not create another effect. A deliberately new identical transfer needs independent confirmation and authorization. A timeout or lost response leaves the outcome uncertain until authoritative lookup or reconciliation resolves it. Target at-most-once effects per logical operation and safe recovery. Network delivery can repeat.

## MCP and deployment

Deterministic policy → executor → controlled MCP client → mock MCP server → stateful mock banking service → PostgreSQL. Validate results and feed them back into state and policy. Keep capabilities explicit and small. Models cannot invoke tools directly. The server independently checks permissions, inputs and financial constraints. The [banking design](../architecture/banking_integration_design.md) selects a persistent STDIO child, ten capabilities and opaque mock sessions. Streamable HTTP remains conditional; SDK compatibility requires Foundation verification. Defer gateways, dynamic discovery and service meshes.

Support existing Windows, Python 3.12 and virtual environment with local FastAPI, Redis, PostgreSQL, mock MCP, bounded workers, Simple Chat UI and Swagger UI. Develop CPU-first. GPU scheduling is deferred. Docker Compose is optional, without requiring Docker, WSL2 or a Linux migration. Multiple API instances, externalized inference and independent replicas, shared session state, traffic balancing and high availability are later options. Microservices and Kubernetes are deferred.

## Alignment, traceability and open decisions

The ten-page Draw.io design reflects approved Redis/PostgreSQL ownership and local serving decisions. Its model-serving blocks remain conceptual. The initial PoC uses bounded replaceable workers and simple in-app limits rather than dedicated distributed serving or infrastructure. Session versioning, expiry and coordination are selected designs; exact TTL values are configurable PoC proposals. Runtime tuning and production topology remain open. No project benchmark evidence is implied.

BR-002, BR-004–BR-008; FR-004, FR-007, FR-012–FR-016, FR-019–FR-024; NFR-001–NFR-003, NFR-006–NFR-015; SC-066. Task 04 architecture decisions and contracts are approved in the API, data and banking designs. Project Foundation owns exact dependency versions, compatibility and local startup. Future implementation/evaluation owns verified runtime behavior; production review owns actual banking contracts, topology and capacity.

[Requirements](../requirements/requirements.md) · [Scenarios](../requirements/conversation_scenarios.md) · [Draw.io](../architecture/banking_assistant_optimized_architecture.drawio) · [Serving](model_serving_and_scalability.md) · [Safety](security_and_reliability.md).

External references pending verification: [FastAPI concurrency](https://fastapi.tiangolo.com/async/), [FastAPI deployment](https://fastapi.tiangolo.com/deployment/concepts/), [AsyncIO](https://docs.python.org/3/library/asyncio.html), [Redis transactions](https://redis.io/docs/latest/develop/using-commands/transactions/), [PostgreSQL isolation](https://www.postgresql.org/docs/current/transaction-iso.html), [PostgreSQL locking](https://www.postgresql.org/docs/current/explicit-locking.html), [SQLAlchemy](https://docs.sqlalchemy.org/), [MCP](https://modelcontextprotocol.io/specification), [Docker Compose](https://docs.docker.com/compose/).
