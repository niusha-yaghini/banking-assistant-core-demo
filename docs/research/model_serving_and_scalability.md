# Model Serving and Scalability

- Version: 0.1.1
- Status: Draft
- Jira: Task 03 — Research & Technical Investigation, Subtask 02 — Backend Architecture & Scalability Research

## Purpose and approved direction

Preserve the full three-tier Neural NLU architecture within the NLP-first modular monolith. Tier 1 is a compact Transformer, with Multilingual MiniLM a candidate. Tier 2 is an advanced Transformer, with ParsBERT the primary candidate. Tier 3 is constrained LLM-based NLU with model and runtime TBD. Tier 1 and 2 use a shared encoder with joint intent and entity/slot heads. All tiers return the model-independent contract with task associations, ordering and ambiguity. Keep deterministic extraction/postprocessing, calibrated confidence, OOD checks, early exits at every tier, conditional escalation, bounded fallback and safe unavailable outcomes. Compact-first routing may reduce expensive inference. This is a hypothesis, with no project benchmark evidence.

## Initial runtime and routing

Use replaceable adapters and bounded inference workers off the FastAPI event loop. PyTorch and Hugging Face Transformers are proposed. Initialize models deliberately and reuse weights across requests where supported. Avoid per-request loading, needless weight duplication across API processes and unbounded workers. Process selection depends on measured CPU, memory, VRAM, runtime and initialization behavior. CPU-first is approved. GPU is optional with approval. Dedicated per-model network services and simultaneous residency of all tiers are not required. Resource-limited or disabled tiers return explicit safe degradation. Full target tiers remain planned, with activation conditional on evaluation, licenses, resources and operating approval.

Assess schema, per-tier confidence, OOD, ambiguity and consistency at each step. Exit on reliable interpretation or known unsupported input, and only escalate recoverable linguistic uncertainty. Missing details and genuine ambiguity lead to collection or clarification rather than speculative interpretation. Bound calls, per-tier timeouts and overall deadlines. High confidence never confers authorization.

## Conditional optimization and overload

Potential optimizations are distillation, ONNX Runtime, quantization, dynamic batching, sequence-length tuning, warm-up, CPU thread tuning, efficient loading and optional GPU acceleration. Evaluate effects on quality, task completion, latency, memory and safety. Triton and vLLM are future candidates only if measurements justify them. Dedicated serving clusters are deferred.

Use bounded queues and worker pools, request size limits, deadlines, controlled data connections, simple concurrency limits and basic rate limiting when needed. Keep optional expensive fallback from consuming the common path's capacity. Return explicit overload or unavailable outcomes and retain authorization, confirmation, mock OTP, duplicate prevention and financial integrity. Neither a broker nor distributed admission platform is initially required.

## Capacity reasoning and growth

Keep 70,000 initial synthetic banking users separate from the future requirement for sustained 70,000 concurrent in-flight assistant requests and spikes. The 5–10 million production-user estimate is unverified. Active users, sessions, virtual users, RPS, queued and executing requests are distinct. Extensibility does not demonstrate capacity. Little's Law, **L = λ × W**, relates mean in-flight count, stable throughput and mean time inside the same boundary. Count waiting time and queued requests inside that boundary. An accumulating queue is not evidence of sustainable throughput.

For admitted Tier 1 requests at rate R, p2 and p3 are fractions of this same population reaching Tiers 2 and 3. Under sequential routing with at most one invocation per tier and no retries, invocation rates are R, R × p2, and R × p3, totaling R × (1 + p2 + p3). Assistant request rate can differ from NLU request rate. Early exits are not banking completions.

Measure the modular system, locate component bottlenecks, optimize inference, tune workers and pools, externalize expensive inference only with evidence, add independent replicas if needed, then scale API and storage and validate actual production topology. Horizontal scaling need not be linear. Production server counts and SLA/SLOs require future evidence. Microservices and Kubernetes remain deferred.

## Evaluation and traceability

Preserve Read Heavy, Balanced and Transaction Heavy task profiles, steady/progressive/spike/sustained-high arrival patterns, downstream fault controls, and closed-loop and arrival-rate-controlled testing. Use planned Locust workloads for baseline, progressive, stress and short soak runs. Retain component and end-to-end evaluation, mandatory local characterization, conditional company-server tests and future production validation. Compare encoder-only, LLM and full cascade configurations with the same safeguards and datasets where feasible. Authorized MVP evidence remains a dependency.

Proposed diagnostics include per-tier latency and invocation counts, P50/P95/P99 response latency, throughput, in-flight count, queue occupancy, CPU/RAM and applicable GPU/VRAM, early exit, escalation and LLM invocation rates, errors/timeouts, and resource use per successful task. Neither metrics nor thresholds are added to the approved baseline. No benchmark was performed.

BR-004, BR-007, BR-008; FR-001–FR-003, FR-019, FR-021, FR-024; NFR-001–NFR-005, NFR-008, NFR-012–NFR-015. The [API and runtime design](../architecture/api_and_runtime_design.md) selects one FastAPI process and a bounded replaceable Thread Executor. Concrete timeout, queue and resource settings require measurement. Foundation owns dependency compatibility and startup. Model research and evaluation own checkpoints, license review, calibration, confidence/OOD and experimental configurations. Company resources, actual workloads, and production topology and SLOs require authorized evidence.

[Evaluation baseline](../requirements/evaluation_metrics.md) · [NLU research](nlu_approaches.md) · [Backend](backend_architecture.md). External references pending verification: [ONNX Runtime](https://onnxruntime.ai/docs/), [Locust](https://docs.locust.io/), [AsyncIO](https://docs.python.org/3/library/asyncio.html).
