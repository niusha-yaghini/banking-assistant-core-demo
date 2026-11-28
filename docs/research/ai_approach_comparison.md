# AI Approach Comparison and Implementation Direction

- Version: 0.1.6
- Status: Draft
- Jira: Task 03 — Research & Technical Investigation, Subtask 01 — AI & Conversational Intelligence Research

## Purpose and research findings

Record the stakeholder decision and a qualitative comparison. No project benchmark, accuracy ranking or measured resource claim is available.

| Approach | Potential strengths | Limitations and banking fit |
|---|---|---|
| Rule-based NLU | Predictable structured patterns and small serving footprint | High rule maintenance and limited coverage of colloquial variants. Useful for identifiers and amounts with independent validation. |
| Classical ML | Reproducible lightweight intent baseline | Requires feature and label design. Contextual spans and compound grouping need extra work. |
| Single Transformer NLU | Shared linguistic features for joint intent and extraction | One serving cost and coverage profile. Uncertainty still requires explicit handling. |
| Multi-tier Transformer cascade | Conditional encoder effort and early exits | Calibration and routing maintenance, possible error propagation and tail latency. |
| LLM-based NLU | Flexible interpretation and compound analyses | Structured output remains untrusted. Resource, latency, privacy, license and operational availability must be verified. |
| Optimized Neural Hybrid Pipeline | Combines conditional neural interpretation with testable deterministic control and independent banking checks | Coordination, task association, calibration and fallback capacity need evidence. Benefits remain hypotheses. |

## Approved direction and selected implementation

Proceed with the selected architecture. Use Persian preprocessing, Multilingual MiniLM as the compact joint encoder at Tier 1, ParsBERT as the advanced joint encoder at Tier 2, and constrained LLM Tier 3. A common model-independent contract carries intent, entities and task associations. Calibrated uncertainty governs bounded routing. Deterministic state, per-task FSM, sequential orchestration and policy govern permitted actions. The executor independently validates banking actions through MCP and a stateful mock service. Dynamic Persian templates use trusted fields and established results, with controlled knowledge for optional Q&A. Task 04 architecture and runtime decisions are approved and documented; Project Foundation and implementation own executable setup and verification.

No initial separate implementations for TF-IDF plus Logistic Regression, CNN, BiLSTM, unrelated Transformer stacks or alternative complete dialogue systems. During Testing & Performance Evaluation, compare encoder-only configurations, LLM NLU through the same contract and the integrated three-tier cascade. Use equivalent held-out data, criteria and safeguards. Match hardware and runtime when feasible and document differences. Final experiment configuration remains open. These approved evaluation comparisons do not require a broad pre-implementation model or runtime selection exercise. Preserve authorized and comparable MVP evaluation when evidence becomes available. Existing System Analysis is blocked on authorized MVP evidence and the LLM has no verified causal attribution for reported scaling limits.

The approved [NLP-first modular backend](backend_architecture.md) uses FastAPI and AsyncIO, bounded workers, Redis sessions, PostgreSQL financial records, and simple MCP. [Essential banking safety](security_and_reliability.md) is mandatory. Distributed serving and enterprise security platforms are deferred.

## Technology status

| Status | Items |
|---|---|
| Established or approved | Windows and Python 3.12, CPU-first with optional GPU evaluation, FastAPI and MCP. Locust remains the planned load tool. |
| Selected approach with proposed tools | Custom normalizer using standard-library Unicode and regex, deterministic policy/FSM and template NLG. |
| Candidate | PyTorch, Hugging Face Transformers, selective Hazm use, Pytest. Tier 3 checkpoint, provider and runtime TBD. Pydantic contracts and Protocol interfaces are approved architecture decisions; exact dependency versions and compatibility remain open. |
| Selected initial encoder families | Multilingual MiniLM and ParsBERT. Verify exact revisions, licenses, tokenizers and compatibility during implementation. |
| Future research and optimization | FaBERT and other encoders, LoRA, knowledge distillation, ONNX Runtime, INT8 quantization and batching. |

Verify exact revisions, licenses, commercial rights, compatibility and deployment restrictions, and obtain dependency approval.

## Evaluation and scale

Preserve three independent baseline gates: Intent Accuracy (MET-001) ≥ 95%, Overall End-to-End Task Success Rate (MET-007) ≥ 95%, and Positive Banking Task Success Rate (MET-026) ≥ 95%. Scenario Pass Rate (MET-006) measures behavioral scenario observations, which may end with expected clarification. MET-007 measures predefined terminal scenarios, and MET-026 measures initiated logical banking tasks expected to succeed. The defined acceptance tests retain zero observed critical safety violations, unauthorized operations, session leakage and prohibited sensitive telemetry, duplicate execution and financial effects, and financial state inconsistencies. Preserve mandatory functional and integration checks. SC-065 and SC-066 scoring and FR-024 remain unchanged.

Proposed diagnostic measurements, with no new MET identifiers or thresholds: per-tier intent accuracy, macro F1, entity and slot F1, compound exact match, task-grouping and association errors, latency and throughput, escalation and early-exit rates, LLM invocation, clarification, unsupported/OOD performance, calibration error and risk–coverage, model memory footprint, CPU/GPU usage and calls per NLU request. Report accepted predictions separately from clarification, unsupported, timeout and rejection. Early exit is not task success.

For incoming NLU rate R, assume every admitted request invokes Tier 1 once, optional tiers at most once each, no recursive calls/retries and sequential escalation. With p2 and p3 defined as fractions of the **total** incoming NLU population invoking Tier 2 and Tier 3, invocation rates are R, R × p2, and R × p3. Total is R × (1 + p2 + p3). This is call accounting, not a latency, capacity or completion estimate. Measure actual fractions, per-tier resources and latencies, queues, overload and fallback saturation. Test safe degradation without bypassing banking gates.

The 70,000 synthetic users are fixture population. Sustained 70,000 in-flight requests plus spikes require future production validation and are distinct from RPS, active users, sessions and virtual users. The 5–10 million user estimate remains unverified. Preserve all baseline workload profiles, arrival patterns and local, conditional infrastructure and production validation levels.

## Open decision register

Subtask 01 established the common NLU interfaces and logical task and dependency contracts. See [system architecture](../architecture/system_architecture.md), [NLU engine design](../architecture/nlu_engine_design.md), and [dialogue engine design](../architecture/dialogue_engine_design.md). The register tracks remaining implementation details.

| Resolving phase | Decisions |
|---|---|
| AI research and dependency review | Exact compact and advanced checkpoint revisions, Tier 3 model and runtime, licensing and commercial use, compatibility, distillation need, quantization and ONNX suitability. |
| Project Foundation and model evaluation | Exact dependency versions and compatibility, runtime budgets, worker sizing and serving configuration under the approved API, data and banking designs. |
| Task 05 Synthetic Dataset Development | Dataset size, labels, grouping annotation, class balance and independent splits. |
| Training, calibration and Testing & Performance Evaluation | Calibration method, confidence thresholds, OOD checks, final comparison configurations and measured resources. |
| Future deployment and production validation | Serving infrastructure, topology, concurrency strategies, workload and SLA/SLO. |
| Existing System Analysis and authorized banking review | MVP evidence and actual banking API contracts. |

## Traceability and evidence

BR-004–BR-008; FR-001–FR-003, FR-012–FR-016, FR-019–FR-024; NFR-001–NFR-015. This is a selected architecture direction and a delivery strategy. No training, benchmarks, security or integration testing, or production evidence exists from this activity.

[Requirements](../requirements/requirements.md) · [PoC scope](../requirements/poc_scope.md) · [Evaluation plan](../requirements/evaluation_metrics.md) · [NLU design](nlu_approaches.md) · [Dialogue design](dialogue_management_and_nlg.md). External documentation pending verification: [Transformers](https://huggingface.co/docs/transformers/), [PyTorch](https://docs.pytorch.org/), [ONNX Runtime](https://onnxruntime.ai/docs/), [MCP](https://modelcontextprotocol.io/specification).
