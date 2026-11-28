# Banking Assistant Core

## Document Information

- Version: 0.1.9
- Status: Draft
- Phase: Read-only banking and synthetic transfer flow implemented.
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

The initial MVP covers balance inquiry, card-to-card and account-to-account mock transfers, limited Banking Q&A (Should), and owned account/card listing, identification and recent transaction inquiry. See the [active capability taxonomy](docs/dataset/intent_taxonomy.md). The synthetic PoC retains stateful fee-free mock banking, FastAPI, MCP, Swagger UI and Simple Chat UI. Compare non-LLM and LLM candidates. Independent quality targets are 95% intent accuracy, 95% overall end-to-end task success and 95% positive banking task success. Safety, privacy, financial and mandatory integration gates remain independent. Local benchmarks do not certify production capacity.

## 8. Research & Architecture

Current phase: Read-only banking and synthetic transfers with the trained MiniLM checkpoint. Existing System & Architecture Analysis awaits authorized evidence about the existing MVP.

The selected logical direction is the **Optimized Neural Hybrid Pipeline with Deterministic Dialogue Management**. The planned NLU cascade starts with a compact Transformer, escalates eligible uncertainty to an advanced encoder, and uses constrained LLM interpretation as a bounded fallback. Multilingual MiniLM and ParsBERT are selected for Tier 1 and Tier 2 respectively. Exact revisions, licenses and compatibility are implementation checks. Deterministic policy manages dialogue. Independent execution and mock banking controls enforce permissions, transaction gates and financial consistency.

Architecture decisions are complete. Task 05 dataset development requires its own approved scope, and application implementation requires Project Foundation approval. Delivery proceeds with the selected NLP and runtime approaches without another broad technology comparison. The research documents describe design decisions and planned verification.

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
- [External architecture review](docs/architecture/external_architecture_review.md)
- [Dialogue engine design](docs/architecture/dialogue_engine_design.md)

Task 05 produced the v0.2 MiniLM checkpoint used by the initial read-only runtime. Application implementation remains subject to Project Foundation approval.

### Final backend, data and integration design

The five-layer NLP-first Modular Monolith retains the lightweight ConversationOrchestrator, three-tier NLU, joint intent/entity models and deterministic dialogue. The local design uses a versioned REST API and typed UI events, a single FastAPI/AsyncIO process with a bounded `ThreadPoolExecutor` behind the replaceable inference-worker interface, Redis JSON with WATCH / MULTI / EXEC atomic conditional updates, and an authoritative eight-table PostgreSQL mock financial store. The controlled persistent STDIO MCP child uses durable logical operation identity, independent safety gates, atomic effects and request-driven reconciliation. Local services remain simple. Enterprise infrastructure is deferred.

- [API and runtime](docs/architecture/api_and_runtime_design.md)
- [Data and storage](docs/architecture/data_storage_design.md)
- [Banking integration](docs/architecture/banking_integration_design.md)
- [Final ten-page editable Draw.io architecture](docs/architecture/banking_assistant_optimized_architecture.drawio)


## First executable read-only flow

The local FastAPI demo uses the trained v0.2 MiniLM checkpoint, deterministic source-grounded candidates, a versioned read-only dialogue queue, a persistent STDIO MCP child, and a Persian chat page. It supports the compound latest-transaction and balance flow, single reads given sufficient model evidence, owned resource clarification, and partial results. Startup loads the checkpoint once. The experiment's 0.5 label cutoff is provisional. Conflicting or insufficient evidence yields clarification.

Session state and request receipts are process-local for this demo. The child independently verifies short-lived signed synthetic session evidence and ownership. Set `NIUSHA_PG_CONTAINER` or `NIUSHA_PSQL` for the PostgreSQL read adapter. With neither set, the child uses the explicit in-memory synthetic fixture adapter. Redis, broader parser coverage, and the remaining banking MCP tools are later work.

From the repository root, use an environment with the existing FastAPI, Uvicorn, PyTorch and Transformers. The trained v0.2 checkpoint must be present under `models/weights/niusha_mvp/v0.2/stage_b/`.

```powershell
$env:USE_TF = '0'
$env:PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION = 'python'
$env:HF_HUB_OFFLINE = '1'
$env:NIUSHA_DEBUG = '1'
python -B -m uvicorn niusha.api:app --host 127.0.0.1 --port 8765 --no-access-log
```

Open the local chat at `http://127.0.0.1:8765/`. Omit `NIUSHA_DEBUG` for ordinary user-facing responses. Use the single-card fixture for the compound scenario. The multiple-card fixture exercises selection by masked identifier or ordinal. Tokens remain in page memory.

### PostgreSQL fixture and tests

The tested PostgreSQL 16 container was created from the locally available `pgvector/pgvector:pg16` image. The demo uses PostgreSQL only and requires no vector extension. Provision the isolated container once. The SQL file adds synthetic data to the approved read subset of the schema.

```powershell
docker run --name niusha-read-pg --detach --network none -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=niusha_demo pgvector/pgvector:pg16
Get-Content -Raw tests/read_fixtures.sql | docker exec -i niusha-read-pg psql -U postgres -d niusha_demo -v ON_ERROR_STOP=1
$env:NIUSHA_PG_CONTAINER = 'niusha-read-pg'
$env:NIUSHA_RUN_SMOKE = '1'
python -B -m pytest -q tests
```

Apply the model environment variables above for the smoke test. Without `NIUSHA_RUN_SMOKE=1`, tests run without loading the checkpoint. The smoke test writes local execution evidence to `artifacts/niusha_read_flow.json`. Tests verify the supported read path and scope denials. Use an isolated synthetic database only.


### Persian banking dashboard

The RTL dashboard opens to the banking overview. It shows recent activity and the balance of the selected card's linked account using the same authenticated read APIs as Cards and Transactions. Use the right sidebar on desktop or the bottom tabs on mobile. The profile control switches between the existing one-card and multi-card synthetic fixtures. Shabnam v5.0.1 is bundled in the dashboard stylesheet as upstream WOFF2 faces for weights 400, 500 and 700. See the upstream project at https://github.com/rastikerdar/shabnam-font and its license in the fonts directory.

- **Chat** uses the existing session and chat APIs, supports the working compound read, and keeps recent conversations in page memory. The developer panel is collapsed and appears only when diagnostics are enabled on the server. It separates uncalibrated intent scores, extracted spans, ordered tasks, and authoritative banking resolution. Its expandable technical view includes timings and the redacted structured payload.
- **Transactions** uses the authenticated `GET /api/v1/banking/transactions` endpoint. It displays the latest 20 terminal outgoing records at most, with local search, filters and details. The outgoing total covers successful records in that result window. Incoming totals are unavailable from the current read model.
- **Bank Cards** lists owned cards through `GET /api/v1/banking/cards` and saved destinations through `GET /api/v1/banking/recipients`. An eligible destination appears once after a successful card transfer, with a mask, synthetic provider cardholder name, last successful transfer date, and bank name if supplied. The successful PostgreSQL ledger provides persistence across restarts. Saved destinations stay separate from source-card selection.
- **SMS** shows server-issued synthetic transfer challenges after explicit confirmation. The separate simulation button creates a visual-only demo message. The inbox, unread count and sidebar preview share in-page state. Reloading or switching synthetic profiles clears it. Verification of a bound transfer challenge runs on the server.

Both banking endpoints require the current session bearer token and use the existing signed MCP read channel. Set `NIUSHA_PG_CONTAINER` before starting Uvicorn to show PostgreSQL data. The development fixture adapter is available when PostgreSQL is unconfigured.

With the PostgreSQL demo running at `http://127.0.0.1:8765/`, run:

```powershell
node --check niusha/dashboard.js
node tests/dashboard_interactions.mjs
```

The Node interaction check uses live API responses in a lightweight DOM harness. Browser layout and accessibility still need a visual pass.


### Synthetic transfer demo

The PostgreSQL demo can now prepare and execute a synthetic transfer. The persistent STDIO MCP child owns recipient lookup, revision-bound confirmation, keyed mock OTP verification, and atomic execution. The Transactions page derives previous recipients from durable outgoing history. Use the single-card fixture to send `۵۰ هزار تومن برای علی بزن`, review the summary, and enter `آره تأیید می‌کنم`. Open the dedicated SMS inbox and enter the delivered code in that message's verification form. The standalone simulator's manual generation button remains a visual demo and creates no authorization.

Prepare or reuse the isolated local Docker instance described above, then apply these scripts in order:

```powershell
docker start niusha-read-pg
foreach ($file in @('tests/read_fixtures.sql','niusha/sql/transfers.sql','tests/transfer_fixtures.sql')) {
  Get-Content -Raw $file | docker exec -i niusha-read-pg psql -U postgres -d niusha_demo -v ON_ERROR_STOP=1
  if ($LASTEXITCODE -ne 0) { throw "Failed to apply $file" }
}
$env:USE_TF = '0'
$env:PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION = 'python'
$env:HF_HUB_OFFLINE = '1'
$env:NIUSHA_PG_CONTAINER = 'niusha-read-pg'
$env:NIUSHA_DEBUG = '1'
python -B -m uvicorn niusha.api:app --host 127.0.0.1 --port 8765 --no-access-log
```

The owner-scoped status endpoint uses the operation reference returned by preparation or completion. In the current dialogue, asking for the status reconciles an uncertain result. Keep the full synthetic workflow tests on a separate PostgreSQL container named `niusha-transfer-e2e` (same image, network isolation and setup scripts). Set `NIUSHA_PG_CONTAINER=niusha-transfer-e2e` and `NIUSHA_RUN_TRANSFER_SMOKE=1`, then run `python -B -m pytest -q tests/test_transfer_workflow.py`. The test commits synthetic transfers in that separate database.

Session and SMS delivery state are process-local. Restarting the application invalidates the synthetic UI session and prevents reusing a pending challenge. The operation record and its terminal outcome remain in PostgreSQL. Write operations require the migrated PostgreSQL adapter. A follow-up can refer to the last completed destination in the same authenticated session. The dialogue rechecks the destination and starts a fresh operation with its own confirmation and mock OTP.

The dialogue distinguishes transfer commands from fee and general transfer-status questions. It can resolve an explicit pair of owned account ordinals against the banking resource list. For balance queries with a valid MiniLM result, the parser supports additional Persian word orders and owned card or account ordinals. Collective balance requests ask the user to specify a resource.
