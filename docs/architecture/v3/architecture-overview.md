# Niusha V3 — Architecture baseline

Status: Approved design; implementation not started. M00 documentation only.

## Objective
Build a Persian banking-specific agent that discovers and composes authorized capabilities for previously unseen requests, rather than enumerating dialogue scenarios. Correctness, security and goal completion precede latency, token and resource efficiency. V2 remains frozen; V3 is independently versioned.

## Logical architecture
```mermaid
flowchart TD
 UI[Playground V3] --> API[REST and SSE]
 API --> R[Run coordinator and request router]
 R --> A[Agent]
 R --> W[Workflow and interaction handlers]
 A --> C[Adaptive context builder]
 C --> L[Ollama provider interface]
 A --> G[Execution graph and tool executor]
 W --> G
 G --> S[Security and policy gateway]
 S --> D[Semantic data access and computation]
 S --> B[Financial workflows]
 S --> M[Conversation memory]
 D --> P[Banking port]
 B --> P
 P --> K[Mock or approved bank adapter]
 M --> DB[PostgreSQL]
 R --> DB
 R --> RED[Redis cache and coordination]
 A --> RESP[Response engine]
 W --> RESP
 RESP --> UI
 R --> O[Observability and audit]
 G --> O
```

The diagram expresses logical responsibilities, not mandatory network hops. Use a modular monolith, single FastAPI process and AsyncIO initially. Keep domain interfaces independent of infrastructure. No external graph framework is mandated. Graph nodes record actual decisions, data dependencies, tool calls, observations, interactions and outcomes; chronological ordering alone is not data dependency. The agent can iteratively extend a run graph. Reject cycles in executable dependencies; repeated inference is a bounded runtime loop, not a cyclic data graph. Independent read-only nodes may execute in parallel. Financial effects remain under trusted sequential execution.

## Execution modes
Natural-language messages invoke the agent. Validated structured events use a deterministic handler when available; otherwise return control to the agent. Workflows own business rules and execution, not interpretation of language. Agent planning is adaptive; no mandatory separate planner, intent classifier or per-scenario routing. Tool failures are structured observations; recoverable failures may lead to alternate plans. Stop at a validated final response, pending interaction, cancellation or bounded failure. Preserve original user goal and constraints. Never assume every run needs a task or every tool needs an inference.

## Boundaries
- LLM: understanding, tool selection, data discovery, planning, natural explanation and UI proposals.
- Backend: schema and reference validation, permissions, deterministic computations, financial preparation, confirmation, execution and reconciliation.
- Frontend: rendering approved components and submitting typed events; never a source of financial truth.
- PostgreSQL: authoritative durable application state; bank service: authoritative banking facts and postings. Redis: disposable cache, temporary authentication sessions and coordination.
- Conversation memory is permanently isolated by authenticated customer and conversation. Banking records may be shared across that customer's authorized chats, but not observations, tasks, facts or history.
- Agent sees only actual supported capabilities. Handle unsupported banking requests, unauthorized requests and unrelated questions naturally; process supported portions of mixed requests. Social conversation is allowed. Never fabricate information or capability.

## Scope
Stage A: V3 core with isolated Mock Banking, including read-only reasoning, transfers, installment payments, destination registration, revision/cancellation, conditional and batch operations, persistent chat history, dynamic UI and inspector. Stage B: bank API integration. Stage C: security, stability and production readiness. Stage D: adaptive workflow learning after bank integration and stabilization.

## Target packages
`app/v3/{api,runtime,agent,intelligence,context,graph,tools,data_access,computation,workflows,banking,state,memory,storage,conversations,interactions,response,security,observability,config}/`, `app/v3/bootstrap.py`, `static/v3/`, `tests/v3/`. Create only what a milestone needs. Shared application wiring changes require explicit review and V2 regression checks. Never import V2 internals from V3.

Read [decisions](architecture-decisions.md), [contracts](component-contracts.md), [invariants](security-invariants.md), [roadmap](implementation-roadmap.md), [testing](testing-strategy.md), [future development](future-development.md) and [repository preparation](repository-preparation.md).
