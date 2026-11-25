# Essential Banking Safety and Reliability

- Version: 0.1.1
- Status: Draft
- Jira: Task 03 — Research & Technical Investigation, Subtask 02 — Backend Architecture & Scalability Research

## Purpose and approved direction

Use **Minimal Essential Banking Safety Controls**, with typed contracts, trusted application context, deterministic policy, independent banking enforcement, transactions and constraints, safe configuration and telemetry, and focused automated verification. The simpler local deployment preserves all safety and privacy gates. The boundaries below are logical PoC boundaries. Production-grade network, process isolation and regulatory compliance require separate assessment.

## Trust and execution boundaries

User input → validated FastAPI request and trusted mock session → untrusted NLP/NLU candidates → deterministic state and policy → independent executor → controlled MCP mock server and capabilities → authoritative PostgreSQL records. Treat retrieved text, model candidates and tool responses as untrusted until validated. Mock authentication establishes a synthetic identity. Check session ownership and operation-level account/card permissions even when an identifier exists. Never infer identity from a message. Deny operations when prerequisites cannot be established.

Collect and validate complete transaction details, present method, source, destination, amount and currency/unit, then bind explicit confirmation and fresh mock OTP to the user, session, logical operation and exact transaction version. Prefer structured mock OTP handling outside NLU and never supply actual values to model context or telemetry. Revalidate independently before execution. Material corrections invalidate both gates, cancellation stops pending execution, and stale or mismatched gates and replay are rejected. A deliberately new transfer needs independent gates. No real OTP delivery or production identity infrastructure.

Redis session state requires ownership checks and atomic version updates, with stale transitions rejected and safe handling of expiry or loss. Execute banking tasks sequentially per session. FR-024 stops dependent tasks on prerequisite failure and pauses remaining financial operations after failure or cancellation until the user explicitly directs whether to continue independent work. Independent sessions can overlap on shared funds only under PostgreSQL transactional checks. Validate amounts exactly, reject insufficient funds, persist logical identities and outcomes, and prevent partial or duplicate effects. Conversation state cannot establish financial truth.

## Model and MCP safeguards

Validate schema, semantic consistency and financial values independently. Supply only necessary authorized context and bound token use, deadlines and concurrency. An NLU tier or LLM cannot invoke banking tools, access financial storage, invent required details, authorize transfers or mutate authoritative state. These controls limit the impact of prompt injection, indirect injection, hallucination, excessive agency, disclosure, malformed outputs and exhaustion. Schema validation alone cannot eliminate semantic errors or injection. A separate security model, guardrail service or AI firewall is outside the initial scope.

Use explicit MCP capability allowlists, typed request/result contracts, server-side authorization, operation validation, fixed trusted local configuration and safe errors. Avoid arbitrary invocation, blind token forwarding and unauthorized network access. Network transport would require reviewed transport protection and authentication. No custom gateway is required.

Use synthetic data only, minimize retained context, restrict storage access, use parameterized queries and keep credentials outside source control. Environment configuration is a candidate. Verify approved model/dependency sources and revisions. Limit services to the approved environment. Exposure beyond local use requires appropriate protection and authentication before exposure.

## Reliability and telemetry

| Condition | Safe response |
|---|---|
| Invalid input, missing session, Redis failure or competing update | Reject invalid input, recover trusted context where permitted, reject stale transitions and block execution without valid state and gates. |
| Model unavailable or inference timeout | Bounded fallback when justified, otherwise clarification for user-resolvable ambiguity or explicit unavailability. |
| PostgreSQL or MCP unavailable | Block actions without established prerequisites. Distinguish a definitive pre-execution failure from a result lost after possible execution. |
| Transfer timeout, interruption or restart | Preserve unknown outcome until authoritative evidence resolves it. Look up or reconcile the same durable operation identity. No unguarded retry and no fabricated success or definitive failure. |
| Duplicate submission | Recover the authoritative existing result where possible. Allow bounded retries only when demonstrably safe under persistent logical identity. |

Use Python structured logging and basic metrics: safe correlation IDs, tier and routing outcome, latency, task and error categories, inference/fallback counts and applicable resource measures. Exclude raw messages, full financial identifiers, credentials, OTP, tokens, session secrets and restricted fixture values. Avoid user/session IDs as metric labels and keep durable operation records separate. Prometheus is optional if useful. Grafana, distributed tracing, OpenTelemetry collectors, centralized logs and SIEM are deferred.

## Planned verification and deferred production work

Pytest is proposed for invalid input, mock authentication, account/card ownership, isolation, stale state and invalid transitions, confirmation/OTP bypass, mismatches and replay, duplicate effects, concurrent shared funds, FR-024, malicious or malformed model candidates, unauthorized MCP invocation, telemetry exposure, service failure, unknown outcomes and overload. Inspect authoritative records and test logs with synthetic markers. Preserve all independent baseline gates and numerical targets. No tests were executed for this research.

Defer enterprise identity/OAuth/OIDC, production TLS and service authentication, network segmentation, WAF, secret vaults, SIEM, intrusion detection, centralized audit, advanced DevSecOps, production penetration testing, recovery/high availability and formal compliance review. Any later exposure needs actual company and banking policy review. No production compliance claim is made.

BR-002, BR-005; FR-010, FR-012–FR-016, FR-019–FR-024; NFR-005–NFR-008, NFR-013–NFR-014; SC-066. The [banking integration design](../architecture/banking_integration_design.md) defines mock auth, confirmation, OTP, operation identity and recovery. Foundation owns approved tools and config. Testing owns fault fixtures and verification evidence. Production review owns actual policies and security requirements.

[Requirements](../requirements/requirements.md) · [Acceptance gates](../requirements/evaluation_metrics.md) · [Dialogue research](dialogue_management_and_nlg.md) · [Backend](backend_architecture.md). External references pending verification: [OWASP API Security](https://owasp.org/projects/api-security/), [OWASP GenAI Security](https://genai.owasp.org/llm-top-10/), [Python logging](https://docs.python.org/3/library/logging.html), [MCP](https://modelcontextprotocol.io/specification).
