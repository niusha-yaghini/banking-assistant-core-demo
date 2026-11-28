# External Architecture Review

- Version: 0.1.0
- Status: Draft
- Scope: Task 04 closeout and initial implementation decisions

## Purpose and evidence

Record the independent Grok, Gemini and Claude reviews as advisory inputs to Niusha's Persian banking assistant design. The Task 04 specifications, REV-001 through REV-006 and the requirements baseline govern implementation.

The individual reports were unavailable in the repository and supplied attachments. The accompanying *Niusha Final Architecture Decisions & Implementation Roadmap*, section 4, is the secondary source for the summaries below. Reviewer wording, detailed rationale and individual agreement remain unverified pending access to the reports.

## Executive summary and comparison

| Reviewer | Recommendation reported in the consolidated roadmap | Niusha's approved design and disposition |
|---|---|---|
| Grok | Persian model candidates, fine-tuning, augmentation and distillation. | The baseline already calls for domain-specific training and evaluation. Multilingual MiniLM and ParsBERT are the selected encoder families. Alternative checkpoints and encoders, LoRA and distillation remain future research. |
| Gemini | Clear module boundaries, isolated inference concerns, async runtime and separation of state. | Keep the five-layer modular monolith, replaceable inference-worker interface and Redis/PostgreSQL ownership split. The selected first deployment uses a single FastAPI application process. |
| Claude | Persian normalization and currency ambiguity, ONNX/INT8, hybrid knowledge retrieval, transaction race tests, priority and overload controls. | Retain exact financial validation and explicit unit clarification. Add targeted race verification and document safe overload and hybrid retrieval. Defer ONNX/INT8 and advanced scheduling. |

The roadmap reports broad alignment on modular boundaries, compact-first hybrid NLU, deterministic dialogue and banking controls, separation of static knowledge from live financial state, and measurement-led scaling. It does not establish that all three reviewers endorsed each technology or optimization.

## Approved baseline and adopted actions

The [system architecture](system_architecture.md) records the approved layers, orchestration, contracts and six final revisions. The [dialogue design](dialogue_engine_design.md), [data design](data_storage_design.md) and [banking integration design](banking_integration_design.md) retain structured events, deterministic task transitions, versioned session state, persistent operation identity, independent authorization, transaction-bound mock OTP, atomic effects and request-driven reconciliation.

| Disposition | Decision or action |
|---|---|
| Selected for implementation | Aligned Persian normalization and deterministic extraction, Multilingual MiniLM, ParsBERT, bounded schema-constrained LLM interpretation, deterministic Task Parser and dialogue policy. Keep all five routing outcomes and both joint encoder heads. [NLU design](nlu_engine_design.md) |
| Selected for implementation | Python 3.12, one FastAPI process, AsyncIO and bounded ThreadPoolExecutor with controlled model reuse. A running job retains its capacity after caller timeout until it completes or termination is established. Measure queue wait and per-stage durations. [Runtime design](api_and_runtime_design.md) |
| Confirmed from the baseline | Clarify ambiguous Rial/Toman and validate and convert amounts exactly. Deterministically validate financial identifiers and resolve ownership independently before execution. [NLU design](nlu_engine_design.md) |
| Adopted for evaluation | Keep human-written evaluation examples held out from training and augmentation. Maintain independent training, validation and test splits. Cover compound intents, context, ambiguity and out-of-domain requests. [NLU design](nlu_engine_design.md) |
| Adopted for verification | Exercise concurrent confirmation/cancellation, cancel/execute races, duplicate submission, stale confirmation and OTP, immediate correction invalidation and uncertain outcomes. Check operation, gate, attempt and effect traceability through the existing tables. [Banking integration](banking_integration_design.md) |
| Adopted for optional Banking Q&A | Use verified static documents, hybrid lexical and dense retrieval where useful, and approved content or deterministic Persian templates by default. Generation is optional. Live balances and transaction history use authorized authoritative capabilities within approved scope. [Dialogue design](dialogue_engine_design.md) |

## Deferred and rejected for the initial PoC

| Disposition | Topics and rationale |
|---|---|
| Future evaluation | FaBERT, other encoders, LoRA, distillation and alternative training methods require measured benefit. |
| Future evaluation | ONNX Runtime, INT8 quantization, process-based inference, GPU scheduling, dynamic batching, dedicated serving and multiple API replicas require evidence of a bottleneck and verification of quality and safety. |
| Rejected from initial scope | Broad model or runtime bake-offs as delivery gates. Approved evaluation comparisons remain in scope. |
| Rejected from initial scope | Mandatory generative synthesis or a dedicated vector database for static Q&A, new audit tables without a documented requirement, and microservices, Kubernetes, Kafka, service mesh, WAF or SIEM as local PoC dependencies. The approved contracts support the local PoC. |
| Rejected from initial scope | Model-authorized financial actions and any substitution of retrieved content for live banking state conflict with the approved trust boundary. This is Niusha's scope decision. |

## Verdict and remaining questions

Architecture decisions are complete. Proceed with the selected NLU and runtime, subject to the separate Task 05 scope and Project Foundation approval gates. Preserve approved PoC comparisons and independent acceptance criteria. The 70,000 synthetic banking-user fixtures, active conversational sessions, requests per second and the production target of 70,000 sustained concurrent in-flight requests are distinct measures. Production capacity remains unverified. [Evaluation baseline](../requirements/evaluation_metrics.md)

- Pin exact encoder revisions and verify tokenizer behavior, license terms and dependency compatibility. Establish Tier 3 runtime/provider approval, schema integration and fallback budget.
- Finalize dataset sizes, taxonomy, annotation and splits in Task 05. Measure calibration, queue and worker limits, deadlines and overload behavior in implementation and evaluation.
- Confirm knowledge sources and ownership, MCP SDK compatibility and any future need for immutable audit history. The current tables support reconciliation by operation ID. [Data design](data_storage_design.md)
- Establish the production workload mix, sustained duration, spike shape, objectives and infrastructure before capacity validation.
- Obtain the individual reports to verify reviewer-level attributions and any recommendations absent from the consolidated roadmap.
