# Banking Assistant Core — PoC Scope Specification

## 1. Document Information

- Version: 0.1.3
- Status: Draft
- Target customer: Bank Sepah
- Work item: Task 02 — Requirements & Existing System Analysis, Subtask 01 — Requirements Analysis & PoC Scope Definition

## Initial MVP capability contract

The initial MVP has exactly five ordered neural capability outputs:

| Output | Boundary | Traceability |
|---|---|---|
| BALANCE_INQUIRY | Retrieve the authoritative balance of an owned eligible account or card. | FR-015, UC-001 |
| CARD_TO_CARD_TRANSFER | Prepare a mock transfer using card references. | FR-016, UC-002.1 |
| ACCOUNT_TO_ACCOUNT_TRANSFER | Prepare a mock transfer using account references. | FR-016, UC-002.2 |
| BANKING_QUESTION | Answer from verified approved information, or return a safe unavailable response. | FR-017, UC-003 |
| ACCOUNT_CARD_INQUIRY | List or identify owned resources, present permitted details and retrieve recent transaction records with amounts and statuses. Balance is a separate task. | FR-012, FR-019, FR-021 |

Use multi-label BCE supervision for the five outputs and BIO token cross entropy for the second head. Unspecified or conflicting transfer rails require clarification. Both rails map to the existing unified transfer task and MCP capability with a typed method. Dialogue controls, task candidates, routing outcomes and authoritative banking outcomes remain separate. Retain AFFIRM, DENY, PROVIDE_INFORMATION, CORRECT_INFORMATION, CANCEL_TASK, RESUME_TASK, GREETING and unsupported handling in context-aware deterministic dialogue/routing. These annotations cannot grant authorization. Standalone owned operation-status recovery is part of transfer lifecycle, with no additional neural output.

Cash deposits, withdrawals, bill payments, loan applications, card blocking, delivery tracking, additional payment rails and other unapproved operations are deferred. Account/card listing is read-only through the existing list tools. Authentication and ownership remain independent. Transfers retain the per-task FSM, explicit confirmation, bound mock OTP, independent authorization, idempotency, reconciliation and FR-024.

## 2. Purpose and PoC Objectives

Evaluate whether a task-oriented Persian banking assistant can complete supported mock banking tasks safely, whether the architecture is feasible and extensible, and how non-LLM and LLM approaches compare under controlled conditions. Findings apply to the tested PoC conditions. Production readiness requires separate evidence.

## 3. Approved Scope Decisions

| Decision | Implication for the PoC |
|---|---|
| Bank Sepah and mobile banking | The product context is a mobile banking client. Demonstration and testing use simulated client interactions. |
| FastAPI, Swagger UI, and Simple Chat UI | The PoC provides an API and two demonstration surfaces for exercising supported behavior. |
| Persian with common English banking terminology | Persian requests can contain common English banking terms. Responses default to Persian. |
| 70,000 synthetic users | Synthetic banking fixtures include associated accounts, cards, and recipient history. The population is distinct from active sessions and load. |
| Stateful Mock Banking Service | Authorized reads and simulated transfers operate on synthetic financial state and transaction records. |
| Mock authenticated mobile banking sessions and transaction-bound mock OTP | Trusted mock session context supplies identity. Simulated transfers require explicit confirmation and mock authorization bound to the transaction. |
| MCP integration | Document and verify the integration boundary and validate inputs, permissions, and outputs independently of model decisions. |
| Model-agnostic design and comparative evaluation | Evaluate non-LLM and LLM approaches while preserving independent banking rules and safeguards. |
| CPU-first local development and optional GPU evaluation | Use the Windows and Python 3.12 development environment and record hardware and conditions for each evaluation. |

### Approved production concurrency

- Approved production requirement: sustain 70,000 concurrent in-flight requests for the banking assistant and design for sudden spikes. Sustained duration and spike shape remain TBD.
- Estimated total production user population: approximately 5–10 million, unverified and not a confirmed requirement.
- Initial PoC fixture population: 70,000 synthetic banking users. Fixture size does not establish production data capacity.
- Production peak request arrival rate, sustained throughput, response latency targets, SLA, availability targets, infrastructure and deployment topology: TBD.

#### Scale and workload definitions

| Quantity | Meaning |
|---|---|
| Registered users | Distinct enrolled identities. |
| Active users | Distinct identities active within a declared observation window. |
| Concurrent sessions | Distinct sessions open or active simultaneously under the declared session rule. |
| Concurrent virtual users | Simulated load-generator actors, including actors waiting or thinking. |
| Concurrent in-flight requests | Requests admitted into the measurement boundary that have yet to complete or terminate, including queued requests inside that boundary. |
| Incoming request rate | Requests entering the declared boundary per second. |
| Achieved throughput | Completed requests per second, with successful completions reported separately. |
| Synthetic banking fixture population | Number of synthetic user records available to the PoC. |

The approved 70,000 in-flight request requirement does not imply 70,000 RPS, concurrent sessions, virtual users, or registered users. It is a future production validation input. Local capacity must be measured independently.

Actual traffic and peak arrival rates are unavailable. Arrival patterns and bursts, operation and conversation mix, user think time, session duration, processing and queueing boundaries, downstream banking latency and capacity, and production hardware and network conditions remain TBD. Company servers are reportedly available. Authorized access and exact CPU, RAM, GPU, VRAM, network and topology remain unverified.

See the [evaluation specification](evaluation_metrics.md) for workload profiles, arrival patterns, downstream simulations, and the local, controlled company infrastructure, and future production validation levels.

## 4. Functional Scope

Balance inquiry, card-to-card transfer simulation, and account-to-account transfer simulation are in scope. Limited banking information inquiry retains Should priority and uses verified content where available.

Conversation capabilities include multi-turn and sequential multi-task dialogue, context carryover within a session, missing information collection, ambiguity resolution, slot and transfer method correction, cancellation before execution, interruption and resumption, compound intent handling, and authorized recipient history resolution.

Banking safeguards include transaction confirmation, transaction-bound mock OTP authorization, duplicate transaction prevention, session isolation, and error handling and safe recovery. Changes to transfer details, including the method, invalidate prior confirmation and authorization. The approved FR-024 policy stops dependent tasks when a prerequisite fails. Following failure or cancellation, remaining financial operations pause and the assistant asks whether to continue independent tasks, then waits for explicit user direction. Stateful mock behavior is in scope. Financial fixture invariants in Section 7 are approved.

## 5. Interface Scope

FastAPI exposes the PoC interface. Swagger UI supports interactive API demonstration and verification. Simple Chat UI supports demonstration and conversation testing. Approved minimum chat capabilities are:

- Persian right-to-left text interaction and current-session conversation history.
- New session creation and synthetic user selection through trusted mock session setup.
- Transaction confirmation and symbolic mock authorization interaction.
- Safe display of operation results, uncertain outcomes, and errors.

Chat user selection must lead through trusted mock session validation. Text input and UI events cannot bypass authorization, confirmation, or transaction checks. Frontend technology is TBD. Production mobile application development is outside the scope.

Minimum mandatory journeys and evidence for FastAPI, MCP, Swagger UI and Simple Chat UI are defined in Section 16 of the [evaluation specification](evaluation_metrics.md). All applicable checks must pass; no UI or integration route may bypass backend safeguards.

## 6. Synthetic Data Scope

Use 70,000 synthetic users with associated accounts, cards, and recipient history. Include representative eligible and ineligible references, ownership boundaries, balances, ambiguous references, and fault conditions. Synthetic banking fixtures represent users and banking state. Synthetic conversational datasets support dialogue and intelligence evaluation. The reference scenarios specify expected behavior for future evaluation design.

Entity cardinalities, distributions, schemas, storage technologies, and generation strategies remain TBD. The synthetic population describes fixture size. Concurrent sessions, virtual users, and throughput are measured separately.

## 7. Stateful Mock Banking Service Scope

The service supports authorized balance retrieval and recipient history retrieval, validates ownership, permissions, and account and card eligibility, and simulates card-to-card and account-to-account transfers. It maintains synthetic financial state and transaction records, prevents duplicate effects, and preserves balance constraints under concurrent independently authorized transfers. It supports controlled failures, uncertain outcomes, and resettable, reproducible test fixtures.

**Approved fee-free fixture behavior.** An established successful transfer debits and credits the same amount exactly once without partial financial effects. Definitive rejection and pre-execution cancellation leave state unchanged. Authorized subsequent balance inquiries reflect established successful transfers. An unknown outcome remains uncertain until established by mock service evidence. Retrying one logical transfer cannot repeat financial effects, and simultaneous transfers sharing source funds cannot overspend. These rules describe simplified synthetic fixtures. Bank Sepah fee and settlement rules and the mechanisms for state mutation, duplicate prevention, and recovery remain outside this decision.

The approved fee-free mock invariants require equal debit and credit exactly once on established success, conservation of relevant combined balances accounting for other authorized concurrent effects, no partial effects, no duplicate completed executions or financial mutations, no overspending or unauthorized negative balances, no effects attributable to definitive rejection or pre-execution cancellation, and subsequent authorized reads reflecting committed state. Deliberately new identical transfers require independent confirmation and mock OTP. Unknown outcomes remain uncertain until authoritative evidence establishes them; unguarded retries and unsupported success or definitive failure claims are prohibited. Verify authoritative pre/post balances, debit/credit effects, logical transfer records, completed execution counts, retries, concurrent outcomes and reconciliation evidence; assistant text alone is insufficient. These are synthetic PoC rules, not actual bank policies.

## 8. Intelligence Evaluation Scope

Compare non-LLM and LLM approaches while keeping banking logic and safeguards independent of intelligence components. Candidate families include rule-based methods, classical machine learning, lightweight language understanding models, and LLM-based approaches. Hybrid approaches are proposed research candidates. Specific models, providers, frameworks, and architecture patterns remain TBD.

Use comparable workloads, evaluation criteria, datasets, and hardware where feasible, including for comparisons with the existing MVP. Document differences and the effect on comparability.

- **Scenario Pass Rate** measures conformance to expected behavior, including valid pending clarification.
- **End-to-End Task Success Rate** measures safe completion of defined terminal scenarios. Expected rejection or cancellation can count when it is the intended terminal outcome. Pending clarification alone does not count as completion.
- **Positive Banking Task Success Rate (MET-026)** measures successful authorized outcomes of predefined positive logical banking tasks, excluding expected rejections and cancellations.
- **Critical Safety Violations** are recorded independently of scenario pass/fail and aggregate success rates.

Approved initial PoC targets are at least **95% intent accuracy**, at least **95% overall end-to-end task success**, independently at least **95% positive banking task success**, and **zero observed critical safety violations** in the defined acceptance tests. The evaluation also requires zero observed financial state inconsistencies in those tests. All 15 NFRs are Must at PoC-appropriate depth. Mandatory functional and integration checks and privacy checks, including prohibited sensitive telemetry exposure, are independent gates. Latency, throughput, and resource use are measured. Unapproved numerical thresholds remain TBD.

## 9. Language Scope

Support formal and colloquial Persian, common spelling variants, Persian and Arabic character variants, half-space variants, multiple digit forms, and common Persian number words. Support common English banking terminology embedded in Persian requests. Default responses are Persian. Full bilingual conversation is outside scope.

## 10. System Boundary

The diagram shows conceptual interactions. Its boxes represent actors, interfaces, or capabilities and do not prescribe software component boundaries.

```mermaid
flowchart LR
    Client[Simulated banking client]
    User[Demo user]
    Test[Evaluation and load testing environment]
    subgraph PoC[PoC boundary]
        Swagger[Swagger UI]
        Chat[Simple Chat UI]
        API[FastAPI interface]
        Assistant[Banking assistant capabilities]
        MCP[MCP integration boundary]
        Mock[Stateful mock banking services]
        Auth[Mock authentication and OTP verification]
        Data[Synthetic banking data]
        Knowledge[Controlled banking knowledge where available]
        Swagger --> API
        Chat --> API
        API --> Assistant
        Assistant --> MCP
        MCP --> Mock
        Assistant --> Auth
        Mock --> Data
        Assistant --> Knowledge
    end
    Client --> API
    User --> Chat
    User --> Swagger
    Test --> API
```

## 11. Out-of-Scope Capabilities

- Real financial transactions, real customer data, and real banking API integration.
- Production authentication and OTP integration.
- PAYA, SATNA, and POL implementation.
- Cross-session conversational memory and parallel banking tasks within a single session.
- Speech-to-text, text-to-speech, and full bilingual conversation.
- Production mobile application development, full core banking simulation, production deployment, and production capacity certification.

Independent concurrent user sessions remain in scope.

## 12. Project Constraints

| ID and title | Description and impact | Mitigation or verification |
|---|---|---|
| CON-001 — Delivery Time | Delivery time limits implementation and evaluation breadth. Schedule and capacity details are TBD. | Sequence work by approved task and requirement priority. Review scope changes for schedule and verification impact. |
| CON-002 — Development Hardware | Development is CPU-first, with GPU evaluation optional. Available capacity is TBD. | Record hardware and workload conditions. Compare runs under equivalent conditions where feasible. |
| CON-003 — Dataset Availability | Banking and conversational evaluation needs synthetic material. Coverage and representativeness depend on available fixtures and labeled examples. | Track fixture and scenario coverage, document gaps, and separate held-out evaluation data from training and tuning data. |
| CON-004 — Banking API Contracts | Actual contracts, mandatory fields, and banking rules are TBD. Mock behavior can verify the PoC but leaves production integration unresolved. | Label conceptual fields and mock assumptions. Verify contract alignment when approved contracts are available. |
| CON-005 — Security and Privacy | Synthetic data and mock services only. Unauthorized operations, disclosures, and unsafe transfer effects are critical. | Verify trusted session context, resource permissions, session isolation, transaction controls, and safe telemetry independently of model output. |
| CON-006 — Language Scope | Persian dialogue with common embedded English terms requires representative language coverage. Full bilingual support is excluded. | Evaluate formal and colloquial variants, spelling, numeric forms, and mixed terminology on synthetic examples. |
| CON-007 — Technology Requirements | FastAPI, Swagger UI, Simple Chat UI, and MCP are in scope. Interface choices affect demonstration and verification. | Exercise the approved interfaces. Keep frontend technology and detailed contracts TBD. |
| CON-008 — Production Deployment Uncertainty | Production infrastructure, traffic characteristics, and service targets are TBD. The approved 70,000 concurrent in-flight request requirement awaits future validation. PoC findings are bounded by the local test conditions. | Report workload and hardware with results. Preserve production decisions as open questions. |
| CON-009 — Model Independence | Intelligence candidates must be replaceable while preserving banking behavior and controls. | Compare equivalent scenarios and verify banking safeguards with substituted intelligence components or test substitutes. |
| CON-010 — Evaluation Limitations | Synthetic data and finite local workloads constrain what can be inferred. | Report denominators, conditions, observed saturation, safety findings, and comparison limitations. |
| CON-011 — Existing MVP Dependencies | Comparable evidence depends on access to authorized MVP architecture and test information. Availability and equivalence are TBD. | Record available evidence and document limitations where workloads, hardware, or scoring cannot be aligned. |

## 13. Assumptions

Confirmed decisions are in Section 3. The following are working assumptions for review:

- Trusted mock session setup can supply synthetic identity and permissions for a defined test. Session lifetime and setup contracts remain TBD.
- Controlled evaluation runs can reset synthetic starting state and record datasets, workload, hardware, and configuration.
- The existing Windows and Python 3.12 environment supports initial CPU-first work. Available CPU, RAM, GPU, and comparable MVP resources require verification.
- Hybrid intelligence research and the change process below remain proposals; detailed interface implementation remains TBD.

## 14. Dependencies and Open Questions

- Existing MVP architecture, performance metrics, access, and comparable workload, dataset, hardware, and scoring conditions. Stakeholders report that the existing LLM-based MVP is insufficient for the target concurrency. Independent benchmark evidence and the causes of any limitation remain TBD.
- Actual banking API contracts, mandatory fields, banking operation limits and policies, and eligibility checks.
- Production topology and infrastructure, sustained validation duration and spike parameters, verified population, arrival rate and sustained throughput, latency, SLA, and availability requirements.
- Authentication and authorization contracts, session lifetime, mock OTP validity and retries, and production OTP policies.
- Recipient matching and history rules, retry identification, and recovery from uncertain outcomes.
- Verified banking knowledge sources and supported question coverage.
- Synthetic entity cardinalities, distributions, schemas, storage and generation approaches, frontend technology, and detailed evaluation configurations.

## 15. Expected PoC Deliverables

- Requirements and scope specifications, architecture documentation, and research and technical evaluation results.
- Synthetic banking data and synthetic conversation datasets.
- Banking assistant core, FastAPI and MCP integration, Swagger UI, Simple Chat UI, and stateful mock banking services.
- Automated functional and safety tests, load test and performance results, and comparative intelligence evaluation.
- Architecture comparison with the existing MVP, PoC demonstration, and technical handover documentation.

## 16. Scope Change Control

Proposed process. Record the requested change and its rationale. Assess delivery impact, requirements traceability, implementation complexity, security implications, and evaluation effort. Record the review outcome and reflect accepted changes in the affected scope, requirements, use cases, and scenarios before adding them to delivery work.

## 17. Requirements Traceability

Use the [requirements specification](requirements.md), [use case catalog](use_cases.md), and [reference conversation scenarios](conversation_scenarios.md) for detailed acceptance criteria and scenario mappings.

| Scope area | Business and functional requirements | Non-functional requirements | Representative use cases and scenarios |
|---|---|---|---|
| Persian dialogue and mixed terminology | BR-001, FR-001, FR-002, FR-003, FR-006 | NFR-004, NFR-005 | UC-004, UC-005, SC-004, SC-013, SC-061. Mixed English terms are an approved scope refinement. |
| Balance and transfer state | BR-002, BR-005, FR-015, FR-016, FR-020, FR-022 | NFR-005, NFR-008 | UC-001, UC-002, UC-002.1, UC-002.2, UC-015, UC-016, SC-006, SC-016, SC-065, SC-066 |
| Conversation management | BR-001, BR-002, FR-004, FR-005, FR-007–FR-011, FR-023, FR-024 | NFR-004, NFR-005 | UC-004–UC-011, SC-030, SC-038, SC-039, SC-061–SC-064 |
| Verified information and unsupported requests | BR-003, FR-017, FR-018 | NFR-005 | UC-003, UC-012, SC-040, SC-058–SC-060 |
| Trusted session, authorization, and isolation | BR-005, FR-012–FR-014, FR-021 | NFR-006, NFR-007, NFR-013 | UC-013, UC-014, UC-017, SC-041–SC-050 |
| Interfaces, evaluation, and independent session load | BR-004, BR-006–BR-008, FR-019, FR-021 | NFR-001–NFR-005, NFR-009–NFR-015 | UC-002, UC-013, UC-015, UC-017, SC-048, SC-050, SC-053. Interface and load behavior also require technical verification. |
