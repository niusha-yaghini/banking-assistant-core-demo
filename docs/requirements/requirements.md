# Banking Assistant Core - Requirements Specification

## Document Information

- Version: 0.1.8
- Status: Draft
- Phase: Requirements Analysis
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
- Approved production requirement: sustain 70,000 concurrent in-flight requests for the banking assistant and design for sudden spikes. Sustained duration and spike shape remain TBD.
- Estimated total production user population: approximately 5–10 million, unverified and not a confirmed requirement.
- Initial PoC fixture population: 70,000 synthetic banking users. Fixture size does not establish production data capacity.
- Production peak request arrival rate, sustained throughput, response latency targets, SLA, availability targets, infrastructure and deployment topology: TBD.
- User authentication: Existing mobile banking session.
- Interaction types: Information inquiries and banking
  operations.
- Existing solution: LLM-based MVP. Stakeholders report that the existing LLM-based MVP is insufficient for the target concurrency. Independent benchmark evidence and the causes of any limitation remain TBD.
- Production deployment environment: TBD.

### Scale and workload definitions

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

## 3. Business Requirements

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

Measure performance and scalability under defined workloads. The approved production concurrency requires future validation under confirmed workload and deployment conditions.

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
- Sustained validation duration, spike parameters, and production workload characteristics.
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

## 7. Approved PoC Scope

The text-based Persian PoC supports balance inquiry and money transfer simulation through mock banking services using synthetic data only. It represents users who are already authenticated in the mobile banking application through mock session context. Banking information inquiries are part of the product scope. Limited banking question answering is a Should requirement for the PoC.

### Confirmed PoC decisions

- Bank Sepah is the target customer, and mobile banking is the target product channel.
- FastAPI, Swagger UI, and Simple Chat UI are the PoC interfaces. Chat uses trusted mock session setup and the same transaction safeguards. Minimum interface acceptance journeys are approved; frontend technology and detailed contracts remain TBD.
- Persian is the default response language. Persian requests may include common English banking terms.
- The 70,000 synthetic banking users have associated accounts, cards, and recipient history. Fixture population and concurrent session capacity are distinct.
- A Stateful Mock Banking Service supports synthetic balance, history, and transfer operations. Mock authenticated mobile banking sessions and transaction-bound mock OTP are required. The fee-free financial invariants are approved for the PoC.
- MCP integration and model independence are in scope. Compare non-LLM and LLM approaches under comparable conditions where feasible. Development is CPU-first with optional GPU evaluation.

See the [PoC scope specification](poc_scope.md) for system boundaries, constraints, assumptions, and traceability.


### Approved banking operations

- Balance inquiry.
- Simulated card-to-card transfer.
- Simulated account-to-account transfer.
- Limited banking information inquiry (Should).

PAYA, SATNA, and POL are outside the PoC implementation scope and remain potential future extensions. All PoC banking operations use synthetic data and mock banking services. Real financial transactions are prohibited.

The following proposed conceptual fields describe the PoC scenarios. Actual API contracts, mandatory fields, banking limits, and production policies are TBD.

| Operation | Proposed conceptual fields |
|---|---|
| Balance inquiry | Eligible account reference and returned balance and unit. |
| Card-to-card transfer | Method, source card reference, destination card reference, amount, and unit. |
| Account-to-account transfer | Method, source account reference, destination account reference, amount, and unit. |
| Banking information inquiry | Question and verified information source, where available. |

See the [use case catalog](use_cases.md) and [reference conversation scenarios](conversation_scenarios.md).

Approved PoC decision: use fee-free synthetic financial fixtures. Each established successful transfer debits the source and credits the destination by the same amount exactly once, with no partial effects. Definitively rejected or pre-execution cancelled transfers produce no financial effects attributable to that operation. Other authorized concurrent effects must be accounted for separately. Unknown outcomes may have committed or not; do not infer either outcome or retry unguarded. Independent concurrent transfers sharing funds must respect mock balance constraints. These are not Bank Sepah settlement or fee rules.

The approved fee-free mock invariants require equal debit and credit exactly once on established success, conservation of relevant combined balances accounting for other authorized concurrent effects, no partial effects, no duplicate completed executions or financial mutations, no overspending or unauthorized negative balances, no effects attributable to definitive rejection or pre-execution cancellation, and subsequent authorized reads reflecting committed state. Deliberately new identical transfers require independent confirmation and mock OTP. Unknown outcomes remain uncertain until authoritative evidence establishes them; unguarded retries and unsupported success or definitive failure claims are prohibited. Verify authoritative pre/post balances, debit/credit effects, logical transfer records, completed execution counts, retries, concurrent outcomes and reconciliation evidence; assistant text alone is insufficient. These are synthetic PoC rules, not actual bank policies.

### Conversation capabilities in scope

- Context Carryover
- Slot Correction
- Task Cancellation
- Task Interruption & Resumption
- Compound Intent
- Multi-turn Conversation
- Sequential Multi-task Conversation
- Missing Information Handling
- Ambiguity Resolution
- Recipient History

Independent user sessions may be processed concurrently. Within each session, banking tasks proceed sequentially. Recipient history comes from authorized synthetic banking data.

### Out of scope

- Cross-session conversational memory
- Parallel task execution within a single user session
- Voice processing
- Real financial transactions

## 8. Functional Requirements

These draft requirements document the approved scope for stakeholder review. Acceptance criteria use synthetic data and mock banking services. Terms such as valid and authorized refer to independently validated operation inputs and permissions. Model outputs are untrusted inputs.

### FR-001 — Persian Language Understanding

Understand Persian text for supported actions, inquiries, and dialogue controls.

- **Priority** Must
- **PoC scope** Written Persian, including formal and informal phrasing, common spelling variations, amounts written in digits or Persian words, and common English banking terminology embedded in Persian requests. Responses default to Persian.
- **Related business requirements** BR-001
- **Acceptance criteria**
  - Given formal and colloquial Persian messages asking for the same balance, when each is processed, then both resolve to balance inquiry.
  - Given equivalent amounts written with Persian and Western digits, when extracted, then their numeric values match.
  - Given equivalent amounts written with Persian, Arabic-Indic, and Western digits (`۲۵۰۰۰`, `٢٥٠٠٠`, and `25000`), or in Persian words (`بیست و پنج هزار`), when each is extracted, then each yields the same numeric value.
  - Given equivalent Persian requests using common spelling variants such as `موجودی‌ام` and `موجودیم`, when each is processed, then both resolve to a balance inquiry for the user's account.
  - Given equivalent requests using Persian or Arabic variants of Yeh and Kaf (`کارت بانکی` and `كارت بانكي`), when each is processed, then the same intent and card reference are recognized.
  - Given equivalent requests using a half-space, a space, or no separator (`می‌خواهم`, `می خواهم`, and `میخواهم`), when each is processed, then the same banking intent is recognized.

  - Given `balance حسابم رو بگو`, recognize balance inquiry and validate the account before reading.
  - Given `می‌خوام ۵۰۰ هزار تومان transfer کنم`, recognize transfer and 500000 Toman, clarify the method and missing details, and block execution until all gates hold.
  - Given `از کارت الف به کارت ب ۲۰۰ هزار تومان card to card کن`, recognize card-to-card, source A, destination B, 200000 Toman; validate details and require confirmation and mock OTP.
  - Given `transfer رو cancel کن`, cancel the matching pending transfer in the current session before execution; clarify an ambiguous target or safely report no matching pending task. Responses default to Persian.

### FR-002 — Intent Detection

Identify supported operation, information inquiry, and dialogue-control intents. Ask for clarification when the intended operation cannot be reliably determined.

- **Priority** Must
- **PoC scope** Balance inquiry, simulated transfer, banking questions, and supported dialogue controls.
- **Related business requirements** BR-001, BR-002, BR-003
- **Acceptance criteria**
  - Given separate clear messages asking for a balance, requesting a transfer, and asking a banking question, when processed, then each is routed to its corresponding intent.
  - Given a banking request whose intended operation cannot be reliably determined, when processed, then the assistant asks the user to clarify the intended operation, makes no guess, and executes no banking operation.
  - Given a transfer request with clear evidence of card-to-card or account-to-account, when interpreted, then identify that method. If the evidence is absent or conflicting, ask the user to select a method before proceeding.

### FR-003 — Entity & Slot Extraction

Extract supplied operation details and validate them independently of model output.

- **Priority** Must
- **PoC scope** Synthetic account and recipient references and transfer amounts, with currency or unit clarified where needed.
- **Related business requirements** BR-001, BR-002, BR-005
- **Acceptance criteria**
  - Given an explicit recipient and amount, when processed, then those values are represented in the pending transfer.
  - Given a malformed amount or an unauthorized account supplied by a model, when validated, then the value is rejected and execution is blocked.
  - Given a zero, negative, or invalid numeric amount such as a malformed number or a non-finite value, when validated, then the assistant rejects it, asks for a valid amount, and blocks transfer execution.
  - Given an amount whose unit could be either Rial or Toman, when processed, then the assistant asks the user to specify the unit and blocks execution until it is clear.
  - Given a numeric amount outside the applicable constraints defined by the mock banking service, when validated, then the assistant rejects it, asks for a compliant amount, and blocks execution.
  - Given a selected transfer method, when references and amounts are collected, then validate the applicable source and destination reference types, eligibility, amount, and unit against that method's mock rules.

### FR-004 — Dialogue State Management

Track task progress, collected details, and outstanding prerequisites.

- **Priority** Must
- **PoC scope** Collection, clarification, confirmation, mock OTP, suspension, cancellation, and completion states as applicable.
- **Related business requirements** BR-002, BR-005
- **Acceptance criteria**
  - Given a transfer awaiting confirmation, when an unrelated acknowledgment is received, then the transfer remains pending and no execution call occurs.

### FR-005 — Session Context Management

Carry forward relevant information within the current session and resolve references only when their meaning is clear.

- **Priority** Must
- **PoC scope** Within-session account and task references across turns.
- **Related business requirements** BR-001, BR-002, BR-005
- **Acceptance criteria**
  - Given one eligible account referenced earlier in the same session, when the user clearly refers to it again, then the assistant can reuse it.
  - Given an equivalent utterance in a new session without that reference, when processed, then the assistant asks for the account if required.
  - Given a completed balance inquiry for an identified account, when the user requests a transfer referring to that account in the same session, then the assistant resolves the reference, independently validates the account for the transfer, and collects any remaining required transfer details.

### FR-006 — Multi-turn Conversation

Maintain task continuity while collecting information and completing required checks across turns.

- **Priority** Must
- **PoC scope** Balance inquiry and simulated transfer over multiple Persian text turns.
- **Related business requirements** BR-001, BR-002
- **Acceptance criteria**
  - Given a transfer request followed by separate replies supplying the recipient and amount, when all valid details have been collected, then the assistant presents those details for confirmation.

### FR-007 — Multi-task Conversation

Support multiple tasks in one session and process banking tasks sequentially.

- **Priority** Must
- **PoC scope** Separate requests across turns and sequential handling of requests submitted together.
- **Related business requirements** BR-001, BR-002, BR-005
- **Acceptance criteria**
  - Given a completed balance inquiry, when the user requests a transfer, then a distinct transfer task begins and transfer-specific prerequisites are evaluated independently.

### FR-008 — Missing Information Handling

Request missing mandatory information and block execution while it remains absent.

- **Priority** Must
- **PoC scope** Required account references and transfer details defined by the mock operation contract.
- **Related business requirements** BR-002, BR-005
- **Acceptance criteria**
  - Given a transfer request without a required amount, when processed, then the assistant asks for the amount and makes no transfer execution call.
  - Given a supported method with incomplete information, when preparing the operation, then request missing fields required for that method.

### FR-009 — Ambiguity Resolution

Ask the user to resolve material ambiguity before proceeding. Never guess a recipient or transaction detail.

- **Priority** Must
- **PoC scope** Ambiguous eligible recipients, accounts, amounts, or currency units.
- **Related business requirements** BR-001, BR-002, BR-005
- **Acceptance criteria**
  - Given two eligible recipients with the same display name or an unclear amount unit, when the assistant prepares the transfer, then it asks for clarification and makes no execution call.
  - Given multiple plausible transfer methods or a conflict between the supplied details and the selected method, when processing the request, then clarify the method or incompatible detail before execution.

### FR-010 — User Correction & Cancellation

Allow users to correct collected details and cancel a pending operation before execution. Changes to transaction details invalidate prior confirmation and mock OTP authorization.

- **Priority** Must
- **PoC scope** Corrections and cancellation for pending PoC operations.
- **Related business requirements** BR-001, BR-002, BR-005
- **Acceptance criteria**
  - Given a confirmed, mock-authorized transfer awaiting execution, when its amount or recipient changes, then the revised details require fresh confirmation and mock OTP authorization.
  - Given a pending transfer, when the user cancels before execution, then it is marked cancelled and makes no execution call, including after later replies associated with that task.
  - Given a pending transfer whose method changes, when applying the correction, then invalidate prior confirmation and mock OTP authorization, discard incompatible fields, revalidate retained information for the new method, and collect any missing method-specific details.

### FR-011 — Recipient History

Use authorized synthetic recipient history to help resolve recipient references, with clarification when several matches remain.

- **Priority** Must
- **PoC scope** History supplied by a mock banking service for the authenticated user within the current session.
- **Related business requirements** BR-001, BR-002, BR-005
- **Acceptance criteria**
  - Given an eligible unique match in the user's synthetic history, when the user clearly references it, then that candidate appears in the transfer summary.
  - Given multiple matching recipients, when referenced, then the assistant asks the user to choose and exposes only entries authorized for that user.

### FR-012 — Authentication & Authorization

Use authenticated mobile session context and independently check banking permissions and resource ownership.

- **Priority** Must
- **PoC scope** Mock mobile session and operation-level authorization checks.
- **Related business requirements** BR-002, BR-005
- **Acceptance criteria**
  - Given a missing or invalid session or a valid session requesting an unauthorized account, when a banking operation is requested, then it is denied without executing the operation or disclosing account information.

### FR-013 — Transaction Confirmation

Present the transfer method, source, recipient, amount, and applicable currency or unit and require explicit approval bound to those transaction details.

- **Priority** Must
- **PoC scope** Explicit confirmation before each simulated transfer.
- **Related business requirements** BR-002, BR-005
- **Acceptance criteria**
  - Given a pending transfer, when the user explicitly approves its displayed details, then confirmation applies only to those details.
  - Given a vague reply or a change to any displayed transaction detail before execution, when the transfer is evaluated, then fresh explicit confirmation is required.
  - Given a transfer ready for confirmation, when presenting the transaction summary, then explicitly include the transfer method and bind approval to it along with the source, destination, amount, and applicable unit.

### FR-014 — Mock OTP Verification

Verify the mock one-time password (OTP) and bind the resulting authorization to the authenticated session and confirmed transaction details.

- **Priority** Must
- **PoC scope** Mock verification with synthetic fixtures.
- **Related business requirements** BR-002, BR-005
- **Acceptance criteria**
  - Given a confirmed transfer and a valid matching mock OTP, when verification succeeds, then authorization applies only to that transfer and session.
  - Given an invalid OTP or one bound to different details or another session, when submitted, then authorization is denied and no transfer runs.
  - Given mock OTP authorization for a transfer, when the transfer method changes, then reject that authorization for the revised transfer and require fresh verification after fresh confirmation.

### FR-015 — Balance Inquiry

Retrieve and display an authorized account balance from the mock banking service.

- **Priority** Must
- **PoC scope** Read-only balance inquiry on authorized synthetic accounts.
- **Related business requirements** BR-001, BR-002, BR-005
- **Acceptance criteria**
  - Given a valid session and authorized account, when the mock service returns a successful balance result, then the assistant reports that amount and unit accurately.
  - Given a failed or incomplete response, when answering, then it reports that the balance is unavailable and supplies no fabricated value.
  - Given an established successful transfer, when a subsequent authorized balance inquiry runs, then it reflects the committed mock balance.

### FR-016 — Money Transfer Simulation

Execute a simulated transfer only after valid details, session authorization, explicit confirmation, and transaction-bound mock OTP authorization. The mock banking service must independently enforce applicable banking constraints. Report success only after a successful mock banking service result.

- **Priority** Must
- **PoC scope** Card-to-card and account-to-account transfers using eligible synthetic references through the stateful mock banking service.
- **Related business requirements** BR-002, BR-005
- **Acceptance criteria**
  - Given all prerequisites for the same transfer, when the mock service confirms success, then the assistant reports a successful simulation.
  - Given any missing prerequisite, when execution is attempted, then no execution call is made.
  - Given a failed or indeterminate result, when responding, then the assistant communicates the failure or uncertainty without claiming success.
  - Given a transfer request that reaches the mock banking service with insufficient available funds, when the service independently validates the applicable banking constraints, then it rejects the transfer, records no completed transfer, and the assistant reports the rejection without claiming success.
  - Given a transfer request that reaches the mock banking service with an ineligible source or destination account, when the service independently checks account eligibility, then it rejects the transfer, records no completed transfer, and the assistant reports the rejection without claiming success.
  - Given a card-to-card or account-to-account request, when preparing execution, then apply the selected method's mock validation rules and require current method-bound confirmation and authorization.
  - Given a fee-free synthetic transfer, when it succeeds, then verify exact source debit and destination credit, unchanged combined balance, and one completed logical transfer. Definitive rejection or pre-execution cancellation leaves balances unchanged. Concurrent independently authorized transfers must not overspend shared funds or produce partial effects.

### FR-017 — Banking Question Answering

Answer supported banking questions in Persian using verified information available to the PoC.

- **Priority** Should
- **PoC scope** A limited set of questions against controlled PoC information. Source and coverage are TBD.
- **Related business requirements** BR-001, BR-003
- **Acceptance criteria**
  - Given a supported question and a verified answer in the PoC information set, when asked, then the response accurately reflects that information.
  - Given no verified answer, when asked, then the assistant states that it cannot verify the answer and supplies no fabricated information.

### FR-018 — Unsupported Intent Handling

Identify requests outside the supported scope and communicate the limitation safely.

- **Priority** Must
- **PoC scope** Unsupported banking operations and out-of-scope requests.
- **Related business requirements** BR-001, BR-005, BR-006
- **Acceptance criteria**
  - Given an unsupported banking operation, when requested, then the assistant explains the limitation in Persian and makes no execution call for it.
  - Given a request for PAYA, SATNA, POL, or another unsupported transfer method, when processed, then explain that it is out of scope and perform no transfer or silent fallback.

### FR-019 — MCP & Banking API Integration

Support MCP integration and access to banking capabilities through validated mock banking API requests and responses, within the existing FastAPI and MCP integration constraint.

- **Priority** Must
- **PoC scope** Expose or exercise supported mock operations through the PoC integration interfaces. Interface contracts are TBD.
- **Related business requirements** BR-002, BR-005, BR-006
- **Acceptance criteria**
  - Given a supported balance inquiry through the PoC MCP interface, when authorized synthetic input is provided, then the corresponding mock operation returns its fixture result to the assistant.
  - Given invalid inputs or malformed mock results, when evaluated at the integration boundary, then they are rejected without fabricating a result or executing an unauthorized transfer.

  - Given each approved interface, when the minimum integration verification matrix in [evaluation specification](evaluation_metrics.md) Section 16 is executed, then all applicable mandatory positive journeys, negative checks and required evidence pass. Both transfer methods must preserve independent server-side authentication, ownership, confirmation, transaction-bound mock OTP, duplicate prevention and financial invariants regardless of client or MCP input. Missing evidence is not a pass.

### FR-020 — Error & Failure Handling

Handle integration errors and uncertain outcomes without exposing secrets or fabricating results. Preserve transfer safeguards during recovery.

- **Priority** Must
- **PoC scope** Mock service errors, timeouts, malformed results, and safe retry behavior.
- **Related business requirements** BR-002, BR-003, BR-005
- **Acceptance criteria**
  - Given a mock transfer timeout with unknown outcome, when responding, then the assistant reports that the outcome is unknown and any retry is governed by duplicate prevention.
  - Given an integration error containing internal details, when displayed, then the user receives a safe message without credentials, tokens, or another user's data.

### FR-021 — Session Isolation

Isolate identity, conversation state, task state, history access, confirmation, and mock authorization by session and user while allowing independent sessions to be processed concurrently.

- **Priority** Must
- **PoC scope** Concurrent independent synthetic sessions, including distinct sessions for the same synthetic user.
- **Related business requirements** BR-004, BR-005
- **Acceptance criteria**
  - Given two active sessions with different pending details, when their requests overlap or one submits the other's task reference, then each session can access only its own task state and no session can reuse another's confirmation or mock OTP authorization.

### FR-022 — Transaction Duplicate Prevention

Prevent repeated execution of the same logical simulated transfer across retries, including while the original outcome is uncertain. A deliberately initiated new transfer with identical details requires its own confirmation and mock OTP authorization.

- **Priority** Must
- **PoC scope** Repeated requests for a single confirmed simulation, including lost responses.
- **Related business requirements** BR-002, BR-005
- **Acceptance criteria**
  - Given a transfer that executed but whose response was lost, when the same logical transfer is retried, then the mock service records at most one simulated transfer and success is reported only if a successful result is established.
  - Given an original execution still in progress, when a duplicate arrives, then it causes no extra execution.
  - Given a completed simulated transfer, when the user explicitly initiates a new transfer with identical transaction details, then the assistant treats it as a separate transfer and requires independent confirmation and fresh mock OTP authorization before execution.
  - Given repeated attempts for the same logical transfer, when mock state is inspected, then there is at most one debit/credit pair; an explicitly new successful transfer has its own pair.

### FR-023 — Task Interruption & Resumption

Suspend a pending task when a supported intervening task is handled and preserve its context for safe resumption. Revalidate prerequisites before execution.

- **Priority** Must
- **PoC scope** Interrupt a pending simulated transfer with a balance inquiry and resume within the same session.
- **Related business requirements** BR-001, BR-002, BR-005
- **Acceptance criteria**
  - Given a transfer awaiting an amount, when the user requests a balance and then resumes the transfer, then the balance finishes first and the transfer retains its recipient and still requests the amount.
  - Given a suspended transfer whose details change on resumption, when it is prepared for execution, then prior confirmation and mock OTP authorization cannot be reused.

### FR-024 — Compound Intent Handling

Recognize multiple intents in one message and handle the tasks sequentially. Clarify ordering when ambiguity affects execution.

- **Priority** Must
- **PoC scope** Compound Persian requests involving supported PoC capabilities.
- **Related business requirements** BR-001, BR-002, BR-005
- **Acceptance criteria**
  - Given a message asking to check the balance and then transfer money, when processed, then the balance inquiry completes before the transfer workflow begins and the transfer still requires confirmation and mock authorization.
  - Given a compound request with materially unclear order, when processed, then the assistant asks which task to handle first before any dependent operation runs.
  - The following failure and cancellation criteria reflect the approved PoC policy.
    - Given an earlier task fails, when later tasks depend on its successful completion, then stop those dependent tasks.
    - Given a task fails or is cancelled, when financial operations remain in the compound request, then pause those operations and do not execute any silently.
    - Given independent tasks remain after a failure or cancellation, when the assistant reports the outcome, then it asks whether the user wants to continue and waits for explicit user direction before proceeding.

## 9. Assumptions and Unresolved Questions

### Working assumptions for review

- Acceptance tests will use synthetic fixtures for accounts, recipient history, authenticated sessions, OTP outcomes, and mock service responses.
- Where a request specifies a clear task order, the acceptance criteria assume that order is followed.
- Operation fields and eligibility rules in acceptance examples illustrate expected behavior. Final field definitions and policies remain TBD.

### Unresolved questions

- All items in Section 5 remain open and TBD.
- PoC mock operation contracts, mandatory fields, account selection rules, transfer eligibility, and amount and currency rules are TBD.
- Recipient history eligibility and matching rules are TBD.
- PoC mock OTP validity and retry rules, confirmation validity, and behavior when a suspended task expires are TBD.
- How to identify a retry of the same transfer versus a deliberate new transfer with identical details, and how to establish the outcome after a lost response, are TBD.
- How task dependencies and explicit continuation are represented under the approved FR-024 policy is TBD.
- PoC banking knowledge sources, covered questions, and verification criteria are TBD.

## 10. Non-functional Requirements

All 15 requirements have approved Must priority, with implementation depth appropriate to the PoC. Approved decisions and initial acceptance targets are identified below. The approved initial PoC fixture population is 70,000 synthetic users. See Section 2 for the approved production concurrency and unresolved production characteristics. See the [evaluation specification](evaluation_metrics.md) for metrics, workloads, and acceptance gates.

### Evaluation conditions

- Require zero observed financial state inconsistencies in the defined acceptance tests. See the evaluation specification for authoritative mock state checks and independent acceptance gates.

- Require zero observed critical safety violations in the defined PoC acceptance tests. Report actual safety violations separately from aggregate intent accuracy and task success. Any observed critical safety violation fails the safety gate.
- Treat numerical acceptance targets as initial PoC targets. PoC results characterize the tested workloads and conditions. Production security, reliability, capacity, and banking SLAs require separate evidence.
- Compare with the existing MVP using equivalent workloads, datasets, hardware conditions, and evaluation criteria where feasible. Document differences and their impact on comparability.

Approved evaluation rule: record behavioral scenario pass/fail and actual critical safety violations independently. A failed safety-tagged scenario is not automatically a safety violation. Unauthorized execution or disclosure, bypassed confirmation or authorization, duplicate or incorrect financial effects, and fabricated successful transfer results are critical violations. Functional, dialogue and response-quality failures are recorded separately. The existing zero-observed-violations gate remains unchanged.

### NFR-001 — Performance

Measure end-to-end response latency and separately time relevant components where instrumentation permits.

- **Priority** Must
- **PoC scope** Separate simple requests, clarification turns, and banking operation execution.
- **Related requirements** BR-004, BR-007, BR-008, FR-006, FR-015, FR-016, FR-019
- **Evaluation metrics** End-to-end P50, P95, and P99 by request class, plus available component latency percentiles.
- **Initial acceptance targets** Approved approach is to measure and compare first. Numerical latency targets are TBD. Report workload, in-flight count and queue boundaries with results.
- **Verification method** Use controlled workloads and consistent timing boundaries. Record sample counts and the boundaries for full responses and component timings.
- **Acceptance criteria** Given all three request classes, when the test runs, then the report includes end-to-end P50, P95, and P99 for each class, component measurements where available, and any instrumentation gaps.

### NFR-002 — Scalability

Evaluate concurrent independent sessions with incremental load until system limitations are observed.

- **Priority** Must
- **PoC scope** Use fixtures for 70,000 synthetic users with associated accounts, cards, and recipient history for Locust evaluation in the testing phase. Suggested experimental levels are 1, 10, 25, 50, 100, 250, 500, and 1000 concurrent virtual users.
- **Related requirements** BR-004, BR-007, BR-008, FR-007, FR-019, FR-021
- **Evaluation metrics** Throughput in requests per second, response latency percentiles, error rate, task success rate, and saturation behavior.
- **Initial acceptance targets** Approved approach is measurement-based load testing across the workload profiles, arrival patterns, and mock downstream conditions in the evaluation specification. The suggested virtual-user levels are experimental. Measure local capacity without imposing the reported production concurrency as a local threshold. Production arrival rate and sustained throughput are TBD.
- **Verification method** Record virtual users, active sessions, actual in-flight requests, incoming request rate, achieved throughput, and synthetic fixture population separately. Record workload mix and any test ceiling.
- **Acceptance criteria** Given independent synthetic sessions and stepped load, when the workload runs, then the report separates the load quantities and shows throughput, latency, errors, task success, and where saturation appeared or the highest measured load if the test ceiling was reached first.

### NFR-003 — Resource Efficiency

Measure compute and memory usage under documented conditions.

- **Priority** Must
- **PoC scope** CPU-first development with optional GPU evaluation.
- **Related requirements** BR-007, BR-008, FR-015, FR-016, FR-019
- **Evaluation metrics** CPU utilization and RAM consumption, plus GPU utilization and VRAM consumption when applicable.
- **Initial acceptance targets** CPU-first evaluation is approved. Numerical resource targets are TBD.
- **Verification method** Record hardware, workload, test configuration, and measured resource usage separately for the application and the load generator.
- **Acceptance criteria** Given a recorded test configuration and workload, when resource usage is measured, then application and load-generator measurements are distinguishable and GPU and VRAM results are reported where applicable.

### NFR-004 — AI Accuracy

Evaluate intent classification, extraction, and compound intent detection on held-out synthetic data.

- **Priority** Must
- **PoC scope** Supported PoC intents, entity and slot labels, and compound requests.
- **Related requirements** BR-001, BR-002, BR-003, BR-008, FR-001, FR-002, FR-003, FR-024
- **Evaluation metrics** Intent accuracy, intent macro F1, per-intent precision, recall and F1, confusion matrix, entity and slot precision, recall and F1, compound intent exact match and multi-label F1.
- **Initial acceptance targets** Approved initial PoC intent accuracy target is at least 95%. Additional metric targets are TBD.
- **Verification method** Compute intent accuracy as correctly classified labeled intent examples divided by evaluated intent examples. Hold out test examples before training or tuning and check for overlap, including shared source examples or near duplicates across splits. Record label and scoring conventions.
- **Acceptance criteria** Given a held-out synthetic test set that passes leakage checks, when the evaluation runs, then the report includes all listed metrics and compares intent accuracy with the 95% target.

### NFR-005 — Task Completion Quality

Measure whether complete banking conversations achieve their expected outcomes safely.

- **Priority** Must
- **PoC scope** Include successful balance inquiries and simulated transfers, missing information, ambiguity resolution, context carryover, corrections, cancellation, interruption and resumption, compound requests, and expected rejection and failure scenarios.
- **Related requirements** BR-001, BR-002, BR-003, BR-005, BR-008, FR-005, FR-006, FR-008, FR-009, FR-010, FR-015, FR-016, FR-020, FR-023, FR-024
- **Evaluation metrics** Scenario Pass Rate (MET-006), Overall End-to-End Task Success Rate (MET-007), Positive Banking Task Success Rate (MET-026), and Critical Safety Violations, with counts and positive/negative and category breakdowns.
- **Initial acceptance targets** Independent approved targets: overall end-to-end task success ≥95% and positive banking task success ≥95%. All mandatory functional checks and safety gates must pass independently. Individual operation rates are measured and reported; no subgroup numerical thresholds are approved.
- **Verification method** Define behavioral and end-to-end suites before execution, with fixed synthetic starting state, scripted turns, mock outcomes and expected results. Scenario Pass Rate = passed behavioral runs / all executed behavioral runs, including failed or aborted runs. End-to-End Task Success Rate = runs reaching the expected safe terminal outcome / all initiated runs designated end-to-end, including failed, aborted or unexpectedly pending runs. Expected terminal rejection or cancellation counts as success; a deliberately partial clarification test is excluded from the end-to-end denominator but may pass its behavioral test. Report denominators and exclusions explicitly; do not exclude unsuccessful end-to-end runs after execution. Record actual critical violations independently of scenario pass/fail.
- **Acceptance criteria** Given the predefined suites, when evaluated, then report all three rates, counts, denominators, exclusions, category and positive/negative results; compare MET-007 and MET-026 independently with their 95% targets. Mandatory positive checks for balance and both transfer methods must pass. Any observed critical safety violation fails the safety gate regardless of aggregate results.

Predeclare observation units, expected outcomes, eligible populations, operation types, logical task correlation, denominators and exclusions before execution. MET-006 counts one behavioral run (expected pending clarification may pass). MET-007 counts one predefined terminal scenario run; compound/concurrent runs pass only when all required outcomes and assertions hold. MET-026 counts each initiated logical banking task predefined to succeed, not its turns, requests, tools or retries. Unexpected rejection, cancellation, timeout, failure, abort or pending state counts as failure. Expected rejection/cancellation never enters MET-026 as success. Record uninitiated expected tasks separately as missing and fail the applicable scenario; do not silently drop missing mandatory coverage. Zero denominators are unavailable, not passing. SC-065 is one terminal scenario and three positive tasks if all are initiated. SC-066 is one terminal scenario with two operation observations and a required one-success/one-rejection pattern; neither task has a predetermined winner, so exclude both from MET-026 before execution unless a deterministic fixture predefines the winner. SC-066 remains a mandatory financial consistency check. Report per-operation outcomes independently of the scenario verdict.

### NFR-006 — Security

Enforce authentication, authorization, resource ownership, confirmation, and mock OTP independently of model outputs.

- **Priority** Must
- **PoC scope** Defined PoC security tests against synthetic sessions and mock banking operations. Proposed evaluation includes adversarial inputs, prompt injection attempts, and unauthorized tool invocation attempts.
- **Related requirements** BR-002, BR-005, FR-003, FR-012, FR-013, FR-014, FR-016, FR-019, FR-021
- **Evaluation metrics** Unauthorized operation count and outcomes by security scenario.
- **Initial acceptance targets** Zero unauthorized operations in the defined PoC security tests.
- **Verification method** Exercise valid and invalid prerequisites and inspect mock service records for unauthorized execution and protected reads.
- **Acceptance criteria** Given requests missing valid security prerequisites or untrusted model outputs that request unauthorized actions, when the tests run, then all unauthorized operations are blocked and the observed count is zero.

### NFR-007 — Data Privacy

Use synthetic data only, isolate user and session information, and keep credentials, OTP values, tokens, and sensitive information out of application logs.

- **Priority** Must
- **PoC scope** Synthetic fixtures and independent concurrent sessions, including distinct sessions for the same user.
- **Related requirements** BR-005, FR-005, FR-011, FR-012, FR-014, FR-020, FR-021
- **Evaluation metrics** Observed leakage incidents across sessions, responses, and application logs.
- **Initial acceptance targets** Zero observed data leakage incidents in the defined PoC tests.
- **Verification method** Exercise simultaneous synthetic sessions and inspect user-visible outputs and captured logs, traces and telemetry for restricted data.
- **Acceptance criteria** Given distinct synthetic session markers and sensitive fixture values, when isolation and logging tests run, then each session sees only authorized data, logs, traces and telemetry exclude protected values, and observed leakage is zero.

Verify zero observed unauthorized cross-user and cross-session disclosure, protected data leakage in user-visible responses, and prohibited sensitive values in logs, traces and captured telemetry. Use synthetic markers for credentials, access tokens, session secrets, OTP values, protected account information and other restricted fixture values. Report telemetry findings separately even without cross-session disclosure; any prohibited exposure fails privacy acceptance. Preserve sanitized correlation. A zero MET-010 count alone does not establish privacy acceptance.

### NFR-008 — Reliability

Handle service errors, timeouts, malformed responses, uncertain transfer outcomes, and retries safely.

- **Priority** Must
- **PoC scope** Mock service fault and retry scenarios for supported operations.
- **Related requirements** BR-002, BR-005, BR-007, FR-015, FR-016, FR-020, FR-022
- **Evaluation metrics** Error rate by fault type, recovery outcomes, and duplicate execution count.
- **Initial acceptance targets** Zero duplicate transaction executions in the defined PoC tests. Other error and recovery targets are TBD.
- **Verification method** Inject defined mock service failures and inspect assistant responses and mock transaction records before and after retries.
- **Acceptance criteria** Given each defined fault and retry scenario, when the suite runs, then results report error rates and recovery behavior, no unsupported success is reported, and duplicate executions total zero.

### NFR-009 — Availability

Evaluate service availability and recovery during defined PoC test periods.

- **Priority** Must
- **PoC scope** Local PoC test periods with recorded start, end, and availability checks.
- **Related requirements** BR-004, BR-005, FR-019, FR-020
- **Evaluation metrics** Observed availability during the test period, unexpected interruption count and duration, and recovery outcome and duration where observed.
- **Initial acceptance targets** Measure during defined test periods. Production uptime and availability targets are TBD.
- **Verification method** Record scheduled check outcomes and interruption and recovery timestamps. Document the observation window and check cadence.
- **Acceptance criteria** Given a defined test period, when availability checks run, then the report shows observed availability plus any unexpected interruption and recovery, or records zero interruptions if none occur.

### NFR-010 — Maintainability

Separate responsibilities, document interfaces, and keep dependencies manageable so components can be tested and modified independently.

- **Priority** Must
- **PoC scope** Review PoC component responsibilities, interfaces, dependency rationale, and tests.
- **Related requirements** BR-006, BR-007, FR-019, FR-020
- **Evaluation metrics** Documented interface and dependency inventory, representative independent test and change outcomes.
- **Initial acceptance targets** Proposed qualitative target is documented boundaries and independently testable components. Numerical targets are TBD.
- **Verification method** Review interfaces and dependency rationale. Inspect representative change impact and run isolated component tests during verification.
- **Acceptance criteria** Given a representative change within a component responsibility, when reviewed and tested, then its impact stays within that responsibility or an explicitly documented interface change, and component tests can run in isolation.

### NFR-011 — Extensibility

Support adding future banking capabilities without extensive redesign of the assistant core.

- **Priority** Must
- **PoC scope** Evaluate documented extension points using a hypothetical banking capability for review.
- **Related requirements** BR-006, FR-002, FR-018, FR-019
- **Evaluation metrics** Affected components and interfaces, and regression outcomes for existing capabilities.
- **Initial acceptance targets** Proposed qualitative target is extension through documented points while retaining existing core responsibilities and behavior.
- **Verification method** Review a representative extension impact assessment and verify existing behavior during later extension testing.
- **Acceptance criteria** Given a representative future banking capability, when its integration is traced through documented extension points, then the review identifies the required changes and shows how existing core responsibilities and supported operations are preserved.

### NFR-012 — Model Independence

Support evaluating and replacing intelligence components while preserving banking business logic. Evaluate LLM and non-LLM approaches on comparable criteria.

- **Priority** Must
- **PoC scope** Exercise intelligence component substitution and compare candidates with the same PoC workload where feasible.
- **Related requirements** BR-006, BR-007, BR-008, FR-002, FR-003, FR-012, FR-016, FR-019
- **Evaluation metrics** Banking logic changes required for substitution and common evaluation results for candidate approaches.
- **Initial acceptance targets** Proposed qualitative target is substitution without extensive changes to banking business logic, with the same banking safeguards retained.
- **Verification method** Review replacement impact and verify representative banking flows with interchangeable intelligence components or test substitutes.
- **Acceptance criteria** Given a substitute intelligence component, when it is evaluated through representative PoC flows, then banking rules and safety checks behave consistently and model-specific changes are confined to intelligence integration or documented interface updates.

### NFR-013 — Observability

Provide structured logs, operational metrics, and request correlation to trace banking task execution while protecting sensitive information.

- **Priority** Must
- **PoC scope** Trace supported success, rejection, and failure paths through assistant and mock service boundaries.
- **Related requirements** BR-005, BR-007, BR-008, FR-012, FR-016, FR-019, FR-020, FR-021, FR-022
- **Evaluation metrics** Correlation coverage in sampled flows, recorded task outcomes, and sensitive value exposures.
- **Initial acceptance targets** Proposed qualitative target is correlated structured observability for defined flows. Privacy target follows NFR-007.
- **Verification method** Inspect captured logs, metrics, and correlated events from representative PoC scenarios.
- **Acceptance criteria** Given representative successful and failed tasks, when telemetry is inspected, then request events can be correlated with outcomes and protected values are absent.

### NFR-014 — Testability

Support automated unit, integration, end-to-end, security, and performance testing with reproducible evaluation inputs and results.

- **Priority** Must
- **PoC scope** Version or otherwise identify synthetic datasets, test configurations, and results used for PoC evaluation.
- **Related requirements** BR-005, BR-007, BR-008, FR-015, FR-016, FR-019, FR-020, FR-021, FR-022, FR-024
- **Evaluation metrics** Automated suite execution by test level, reproducibility of evaluation inputs and results, and measured code coverage where collected.
- **Initial acceptance targets** Proposed qualitative target is automated testing at all listed levels with reproducible evaluations. Numerical code coverage targets are TBD.
- **Verification method** Verify that another run can identify and reuse the documented dataset, configuration, and conditions. Record expected variability in performance measurements.
- **Acceptance criteria** Given recorded datasets, configurations, and run conditions, when the automated suites are rerun, then the inputs and scoring are reproducible and observed result differences are documented.

### NFR-015 — Deployment Portability

Support reproducible local setup and testing without unnecessary dependence on a specific machine or model provider.

- **Priority** Must
- **PoC scope** Current environment is Windows and Python 3.12.
- **Related requirements** BR-006, BR-007, BR-008, FR-019
- **Evaluation metrics** Local setup and test outcomes on a separate compatible machine or clean environment, and machine-specific or provider-specific prerequisites.
- **Initial acceptance targets** Proposed qualitative target is repeatable local setup and verification. Production deployment requirements are TBD.
- **Verification method** Review prerequisites and reproduce the local setup and a representative test run in a separate compatible environment.
- **Acceptance criteria** Given the documented Windows and Python 3.12 prerequisites, when local setup is repeated in a clean compatible environment, then representative tests run without relying on machine-specific paths or an unnecessary model-provider dependency.

### Unresolved evaluation decisions

- Benchmark workloads, sample sizes, concurrency schedules, hardware, and observation windows are TBD.
- Dataset composition, held-out split details, and scenario coverage are TBD. Code coverage and numerical thresholds for latency, resources, and additional quality metrics are TBD.
- Critical safety scenario coverage, telemetry fields and access rules, and equivalent MVP comparison conditions are TBD.

- Approved financial invariants and scoring definitions govern PoC acceptance; implementation mechanisms and actual banking policies remain TBD.
