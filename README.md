# Banking Assistant Core

## Document Information

- Version: 0.1.8
- Status: Draft
- Phase: System Architecture Design — Complete; Synthetic Dataset Development Next.
- Target Customer: Bank Sepah

## 1. Product Overview

The product is a Persian-language, task-oriented
banking assistant integrated into a mobile banking
application.

The assistant is intended to support both banking
information inquiries and banking operations through
natural language conversations.

The system must be extensible to support additional
banking services in the future.

## 2. Business Context

- Target channel: Mobile banking application.
- Primary language: Persian.
- Approved production requirement: sustain 70,000 concurrent in-flight requests for the banking assistant and design for sudden spikes. Duration and spike parameters remain TBD.
- Estimated total production user population: approximately 5–10 million, unverified and not a confirmed requirement.
- Initial PoC fixture population: 70,000 synthetic banking users. Fixture size does not establish production data capacity.
- Production peak request arrival rate, sustained throughput, response latency targets, SLA, availability targets, infrastructure and deployment topology: TBD.
- User authentication: Existing mobile banking session.
- Interaction types: Information inquiries and banking
  operations.
- Existing solution: LLM-based MVP, reportedly insufficient for target concurrency; independent evidence and cause remain TBD.
- Production deployment environment: TBD.

The reported in-flight request count is distinct from RPS, concurrent sessions, and registered users. See the [evaluation specification](docs/requirements/evaluation_metrics.md) for measurement boundaries.

## 3. Business Requirements

This is a non-canonical summary. The [requirements specification](docs/requirements/requirements.md) is the canonical BR, FR and NFR source.

### BR-001 - Natural Language Banking

Enable users to interact with banking services through
natural Persian-language conversations.

### BR-002 - Banking Task Completion

Enable accurate and reliable completion of supported
banking operations.

### BR-003 - Banking Information Assistance

Provide relevant and reliable answers to supported
banking-related questions.

### BR-004 - Scalability

Measure performance and scalability under defined workloads. The reported production concurrency requires future validation under confirmed workload and deployment conditions.

### BR-005 - Security and Reliability

Ensure secure user context handling, operation
validation, authorization, and session isolation.

### BR-006 - Extensibility

Enable integration of additional banking services
without extensive redesign of the assistant core.

### BR-007 - Operational Efficiency

Balance response latency, accuracy, infrastructure
cost, and computational resource utilization.

### BR-008 - Architecture Evaluation

Evaluate and compare the proposed architecture
against the existing LLM-based MVP using measurable
technical criteria.

## 4. Initial Constraints

- Persian-language support.
- FastAPI and MCP integration requirements.
- Model-agnostic architecture.
- Synthetic data for PoC development.
- Mock banking APIs.
- No real financial transactions.
- No real customer data.
- Text-based PoC.
- CPU-first local development environment.

## 5. Open Questions

- Production deployment environment.
- Sustained validation duration, spike parameters, and workload characteristics.
- Peak request rate and traffic patterns.
- Required response latency and availability targets.
- Production authentication and authorization contracts.
- Transaction confirmation and OTP policies.
- Available production infrastructure.
- Existing MVP architecture and performance metrics.
- Banking API contracts.
- Banking knowledge sources.
- Regulatory and security requirements.

## 6. Requirements Status

The requirements in this document represent the
current project understanding.

They are subject to stakeholder review, validation,
and refinement.

## 7. Requirements baseline documents

- [Requirements](docs/requirements/requirements.md)
- [PoC scope](docs/requirements/poc_scope.md)
- [Use cases](docs/requirements/use_cases.md)
- [Reference conversation scenarios](docs/requirements/conversation_scenarios.md)
- [Evaluation metrics](docs/requirements/evaluation_metrics.md)

The synthetic PoC covers balance inquiry, card-to-card and account-to-account transfers, limited Banking Q&A (Should), stateful fee-free mock banking, FastAPI, MCP, Swagger UI and Simple Chat UI. Compare non-LLM and LLM candidates. Independent quality targets are 95% intent accuracy, 95% overall end-to-end task success and 95% positive banking task success. Safety, privacy, financial and mandatory integration gates remain independent. Local benchmarks do not certify production capacity.

## 8. Research & Architecture

Current phase: System Architecture Design — Complete; Synthetic Dataset Development Next. Existing System & Architecture Analysis awaits authorized evidence about the existing MVP.

The selected logical direction is the **Optimized Neural Hybrid Pipeline with Deterministic Dialogue Management**. The planned NLU cascade starts with a compact Transformer, escalates eligible uncertainty to an advanced encoder, and uses constrained LLM interpretation as a bounded fallback. MiniLM and ParsBERT are research-stage candidates. Deterministic policy manages dialogue. Independent execution and mock banking controls enforce permissions, transaction gates and financial consistency.

Detailed architecture and foundation approvals precede incremental implementation. The research documents describe design decisions and planned verification.

- [Task-oriented dialogue and logical architecture](docs/research/task_oriented_dialogue.md)
- [Persian NLU and three-tier routing](docs/research/nlu_approaches.md)
- [Dialogue management and Persian NLG](docs/research/dialogue_management_and_nlg.md)
- [AI approach comparison and evaluation strategy](docs/research/ai_approach_comparison.md)
- [Editable Draw.io target architecture](docs/architecture/banking_assistant_optimized_architecture.drawio)

### Approved backend research direction

The **NLP-First Modular Monolith** prioritizes Persian NLP, three-tier neural NLU and deterministic dialogue. The approved approach uses FastAPI and AsyncIO with bounded replaceable inference workers, Redis with atomic session versioning, PostgreSQL ACID transactions for authoritative mock balances and outcomes, and a simple MCP client and mock server. Essential banking safeguards, structured logging and basic metrics apply throughout.

Start with local development and optional Docker Compose. Microservices, Kubernetes, WAF, SIEM and advanced distributed infrastructure are deferred. This is the approved logical research direction. Task 04 architecture design and corrections are complete; formal Jira closure remains subject to final correction review and the authorized Git commit/push. Task 05 — Synthetic Dataset Development requires its own approved scope. Application implementation requires Project Foundation approval.

- [Backend architecture](docs/research/backend_architecture.md)
- [Model serving and scalability](docs/research/model_serving_and_scalability.md)
- [Security and reliability](docs/research/security_and_reliability.md)

## 9. System Architecture Design

The approved NLP-First Modular Monolith uses five logical responsibility layers: Interface, Language Intelligence, Conversation Management, Banking Integration, and Response Generation. A lightweight ConversationOrchestrator coordinates the full three-tier NLU, independent joint Intent and Entity Heads for the two encoders, model-independent Pydantic contracts and Protocol interfaces, and per-task FSMs with deterministic policy and typed actions. Dynamic Persian NLG renders validated results. The banking executor and mock service remain independent of NLU.

- [System architecture](docs/architecture/system_architecture.md)
- [NLU engine design](docs/architecture/nlu_engine_design.md)
- [Dialogue engine design](docs/architecture/dialogue_engine_design.md)

Task 05 — Synthetic Dataset Development is next and requires its own approved scope. Application implementation remains subject to Project Foundation approval.

### Final backend, data and integration design

The five-layer NLP-first Modular Monolith retains the lightweight ConversationOrchestrator, three-tier NLU, joint intent/entity models and deterministic dialogue. The local design uses a versioned REST API and typed UI events, a single FastAPI/AsyncIO process with bounded replaceable inference threads, Redis JSON with WATCH / MULTI / EXEC atomic conditional updates, and an authoritative eight-table PostgreSQL mock financial store. The controlled persistent STDIO MCP child uses durable logical operation identity, independent safety gates, atomic effects and request-driven reconciliation. Local services remain simple. Enterprise infrastructure is deferred.

- [API and runtime](docs/architecture/api_and_runtime_design.md)
- [Data and storage](docs/architecture/data_storage_design.md)
- [Banking integration](docs/architecture/banking_integration_design.md)
- [Final ten-page editable Draw.io architecture](docs/architecture/banking_assistant_optimized_architecture.drawio)
