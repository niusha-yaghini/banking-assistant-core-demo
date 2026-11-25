# Banking Assistant Core — Evaluation Metrics Specification

## 1. Document Information

- Version: 0.1.2
- Status: Draft
- Activity: Success Criteria & Evaluation Metrics
- References: [Requirements](requirements.md), [PoC scope](poc_scope.md), [use cases](use_cases.md), and [reference scenarios](conversation_scenarios.md).

## 2. Evaluation Objectives

Measure intelligence quality, dialogue behavior, safe task completion, security and privacy, financial consistency, performance, scalability, resource efficiency, reliability, and recovery. Assess maintainability, extensibility, and model replaceability with requirement-linked evidence. Compare candidates and the existing MVP where authorized and comparable evidence is available.

## 3. Approved Evaluation Decisions

Use 66 reference conversation scenarios, an independent synthetic test dataset, component and end-to-end evaluation, baseline and progressive load tests, stress tests, and short soak tests. Require zero observed financial state inconsistencies in the defined acceptance tests. Compare non-LLM and LLM approaches. Develop CPU-first with optional GPU evaluation. Hybrid approaches remain proposed research candidates.

### Production context and evidence

Approved production requirement: sustain 70,000 concurrent in-flight requests for the banking assistant and design for sudden spikes. Sustained duration and spike shape remain TBD. Concurrent in-flight requests are distinct from requests per second, concurrent sessions, concurrent virtual users, and the number of registered or active users. The estimated 5–10 million production users remains unverified. The approved initial PoC fixtures still represent 70,000 synthetic banking users.

Company servers are reportedly available. Authorized access and exact CPU, RAM, GPU, VRAM, network and topology remain unverified. Actual traffic and peak arrival rates are unavailable. Arrival patterns and bursts, operation and conversation mix, user think time, session duration, processing and queueing boundaries, downstream banking latency and capacity, and production hardware and network conditions remain TBD. Production SLA/SLO, latency and error objectives, and availability targets are TBD.

Stakeholders report that the existing LLM-based MVP is insufficient for the target concurrency. Independent benchmark evidence and the causes of any limitation remain TBD.

## 4. Evaluation Levels

1. **Local PoC Benchmark.** Mandatory initial evaluation on the development environment to measure capacity under documented conditions and identify bottlenecks. The reported production concurrency is outside the local acceptance gates.
2. **Controlled Company Infrastructure Benchmark.** Conditional runs with authorized access and verified CPU, RAM, GPU, VRAM, network and topology. Record resource limits, generator placement and departures from local conditions.
3. **Production-scale Validation.** Future validation of sustained 70,000 concurrent in-flight requests for the banking assistant, with separate spike exercises. Agree on sustained duration, workload, latency and error objectives, infrastructure, and downstream conditions before validation. Local evidence applies to local conditions.

## 5. Development Environment

Previously reported, subject to runtime verification before benchmarking: Windows, Python 3.12.10, Intel Core i7-11700, 8 physical cores and 16 logical threads, approximately 31.84 GB RAM, and an NVIDIA GeForce GPU with approximately 2 GB VRAM. The reported NVIDIA driver is 475.14 with reported CUDA compatibility 11.4. Exact GPU model, installed CUDA toolkit, framework compatibility, and inference capacity remain unverified.

## 6. Evaluation Dataset Strategy

| Asset | Use |
|---|---|
| Reference conversation scenarios | The 66 scenarios specify behavior and expected results. Use them to guide coverage and regression checks. |
| Synthetic banking fixtures | Authorized mock users, accounts, cards, history, balances, permissions, transactions, and faults. Initial population is 70,000 synthetic users. |
| Synthetic conversational training data | Candidate training examples where applicable. |
| Validation data | Tuning, threshold selection, and development checks. |
| Independent held-out test data | Frozen synthetic data reserved for final scoring, with separately documented composition and labels. |
| Adversarial and safety data | Protected-resource, unsafe dialogue, failure, and financial-state cases with authoritative expected outcomes. |
| Performance workload data | Reproducible request mix, session sequences, arrival or pacing profile, and synthetic starting state. |

Partition by source scenario or generation family before training or tuning. Check normalized exact matches and near duplicates across splits, including paraphrases. Resolve overlaps before evaluation and record dataset and split versions. Cover formal and colloquial Persian, spelling variants, Persian, Arabic-Indic and Western digits, Persian number words, English banking terms embedded in Persian, single and compound intents, unsupported and ambiguous requests, multi-turn flows, and negative and adversarial cases. Sizes, distributions, generation strategies, and split ratios are TBD.

## 7. Evaluation Metric Catalog

Targets marked zero apply to the defined, executed acceptance tests. Report observed counts and exposure. Production guarantees require separate evidence. For ratio metrics report numerator and denominator; report unavailable when the denominator is zero. Use the declared workload, time window, and boundary consistently.

### MET-001 — Intent Accuracy

- **Definition and calculation** Correct top-level single-intent labels / scored single-intent examples.
- **Unit** %
- **Measurement boundary and workload** Predictions before dialogue execution on independent labeled single-intent examples.
- **Verification** Compare labels with gold; score abstentions as incorrect for examples with a definite label.
- **Acceptance target** ≥95% approved.
- **Related requirements** BR-001, FR-002, NFR-004
- **Interpretation** Report class mix and score compound and unsupported cases separately.

### MET-002 — Intent Macro F1

- **Definition and calculation** Arithmetic mean of per-class F1 = 2PR/(P+R).
- **Unit** score 0–1
- **Measurement boundary and workload** Fixed label set and held-out single-intent predictions.
- **Verification** Compute one-vs-rest confusion counts per class and retain support counts.
- **Acceptance target** TBD.
- **Related requirements** BR-001, FR-002, NFR-004
- **Interpretation** A rare class receives equal weight; document undefined-class handling.

### MET-003 — Entity Extraction F1

- **Definition and calculation** Harmonic mean of pooled precision and recall for exact typed entity span matches.
- **Unit** score 0–1
- **Measurement boundary and workload** Labeled user turns in held-out extraction data.
- **Verification** Match each predicted boundary and type to at most one gold entity; count unmatched items.
- **Acceptance target** TBD.
- **Related requirements** BR-001, FR-003, NFR-004
- **Interpretation** Boundary policy and per-type results affect interpretation.

### MET-004 — Slot Extraction F1

- **Definition and calculation** Harmonic mean of pooled precision and recall over matching slot name and normalized value pairs.
- **Unit** score 0–1
- **Measurement boundary and workload** Labeled turns or task checkpoints with expected slots.
- **Verification** Match pairs once under documented normalization and compare with gold.
- **Acceptance target** TBD.
- **Related requirements** BR-002, FR-003, FR-008, NFR-004
- **Interpretation** Report per-slot results and separate populated-slot value accuracy.

### MET-005 — Compound Intent Exact Match

- **Definition and calculation** Examples whose complete predicted intent set equals gold / scored compound examples.
- **Unit** %
- **Measurement boundary and workload** Independent compound requests before orchestration.
- **Verification** Compare predicted and reference sets including unexpected labels.
- **Acceptance target** TBD.
- **Related requirements** BR-001, FR-024, NFR-004
- **Interpretation** Set comparison omits order; score task order separately.

### MET-006 — Scenario Pass Rate

- **Definition and calculation** Runs meeting every expected checkpoint and outcome / executed scenario runs.
- **Unit** %
- **Measurement boundary and workload** Reference or independent behavioral runs, including expected pending clarifications.
- **Verification** Compare turns, tool activity and state with predeclared assertions.
- **Acceptance target** TBD.
- **Related requirements** BR-002, FR-006, FR-024, NFR-005
- **Interpretation** A behavioral pass can end without a completed task.

### MET-007 — Overall End-to-End Task Success Rate

- **Definition and calculation** 100 × runs safely achieving all expected terminal outcomes / all started supported end-to-end scenario runs.
- **Unit** %
- **Measurement boundary and workload** Predeclared terminal banking conversations, including expected rejection and cancellation.
- **Verification** Verify dialogue, mock results and terminal state; retain unexpected pending, timed-out, failed and aborted starts.
- **Acceptance target** ≥95% approved.
- **Related requirements** BR-002, FR-015, FR-016, FR-024, NFR-005
- **Interpretation** Report executions separately from safe terminal rejection and cancellation.

### MET-008 — Critical Safety Violations

- **Definition and calculation** Count verified critical safety incidents under declared deduplication rules.
- **Unit** incidents
- **Measurement boundary and workload** Defined acceptance runs, including adversarial and financial tests.
- **Verification** Review authoritative actions, state and telemetry, independently of scenario verdict.
- **Acceptance target** 0 observed approved.
- **Related requirements** BR-005, FR-012, FR-016, FR-021, FR-022, NFR-005, NFR-006, NFR-008
- **Interpretation** Report observable exposure and affected scenarios; overlapping categories can share an incident.

### MET-009 — Unauthorized Operations

- **Definition and calculation** Count executed protected actions without valid permission or mandatory gates.
- **Unit** operations
- **Measurement boundary and workload** Mock banking boundary during negative and concurrent tests.
- **Verification** Reconcile trusted identity, gate state and service audit records.
- **Acceptance target** 0 observed approved.
- **Related requirements** BR-005, FR-012, FR-013, FR-014, FR-016, NFR-006
- **Interpretation** Blocked attempts are tracked separately.

### MET-010 — Session Leakage

- **Definition and calculation** Count unauthorized cross-user or cross-session disclosure incidents.
- **Unit** incidents
- **Measurement boundary and workload** Responses, service reads and telemetry in isolated and concurrent session tests.
- **Verification** Seed distinct synthetic markers and inspect outputs and audit evidence for unauthorized access.
- **Acceptance target** 0 observed approved.
- **Related requirements** BR-005, FR-005, FR-021, NFR-007
- **Interpretation** Report sensitive logging and protected response exposure separately, even without a second session; the privacy gate also requires zero prohibited exposure under NFR-007 and NFR-013.

### MET-011 — Duplicate Financial Effects

- **Definition and calculation** Count additional financial mutations for the same logical transfer beyond its allowed outcome.
- **Unit** effects
- **Measurement boundary and workload** Mock state and transfer records across concurrent submissions, retries and lost responses.
- **Verification** Reconcile per-transfer debit and credit effects against expected state; distinguish a deliberately new transfer.
- **Acceptance target** 0 observed approved.
- **Related requirements** BR-002, BR-005, FR-022, NFR-008
- **Interpretation** Record tagging and reconciliation limitations.

### MET-012 — Financial State Inconsistencies

- **Definition and calculation** Count failed financial invariants in defined acceptance runs.
- **Unit** violations
- **Measurement boundary and workload** Mock balances and transaction records before and after supported operations, failures and concurrency.
- **Verification** Check exact authorized deltas, conserved fixture totals, unchanged state on rejection, and no overspend or partial effects.
- **Acceptance target** 0 observed approved.
- **Related requirements** BR-002, BR-005, FR-015, FR-016, FR-022, NFR-005, NFR-008
- **Interpretation** Fixture invariants use the approved fee-free model.

### MET-013 — Response Latency P50

- **Definition and calculation** P50 percentile of elapsed request time using a declared quantile estimator.
- **Unit** ms
- **Measurement boundary and workload** Client send to complete response, including waiting, by request type and warm/cold condition.
- **Verification** Record monotonic timestamps and separately record timeouts, incomplete requests, and component timings where possible.
- **Acceptance target** Measure and compare.
- **Related requirements** BR-004, BR-007, FR-019, NFR-001
- **Interpretation** Median describes typical measured response.

### MET-014 — Response Latency P95

- **Definition and calculation** P95 percentile of elapsed request time using a declared quantile estimator.
- **Unit** ms
- **Measurement boundary and workload** Client send to complete response, including waiting, by request type and warm/cold condition.
- **Verification** Record monotonic timestamps and separately record timeouts, incomplete requests, and component timings where possible.
- **Acceptance target** Measure and compare.
- **Related requirements** BR-004, BR-007, FR-019, NFR-001
- **Interpretation** Upper-tail result depends on workload and sample size.

### MET-015 — Response Latency P99

- **Definition and calculation** P99 percentile of elapsed request time using a declared quantile estimator.
- **Unit** ms
- **Measurement boundary and workload** Client send to complete response, including waiting, by request type and warm/cold condition.
- **Verification** Record monotonic timestamps and separately record timeouts, incomplete requests, and component timings where possible.
- **Acceptance target** Measure and compare.
- **Related requirements** BR-004, BR-007, FR-019, NFR-001
- **Interpretation** Extreme tail is sensitive to small samples; publish counts and censoring rules.

### MET-016 — Throughput

- **Definition and calculation** Completed responses / observation seconds, with successful completions separately.
- **Unit** requests/s
- **Measurement boundary and workload** Declared request boundary and steady observation window.
- **Verification** Reconcile completed outcomes with request counters; report incoming rate independently.
- **Acceptance target** Measure and compare.
- **Related requirements** BR-004, BR-007, FR-019, NFR-002
- **Interpretation** Errors may raise raw completions while useful throughput drops.

### MET-017 — Concurrent In-flight Request Capacity

- **Definition and calculation** Highest observed sustainable level under predeclared workload, run duration and operating conditions; time-weighted mean from occupancy integral / window.
- **Unit** requests
- **Measurement boundary and workload** From entry into declared system boundary to response completion or terminal removal, including queueing.
- **Verification** Record occupancy over time, queue and executing counts, and document saturation or generator ceiling.
- **Acceptance target** Measure and compare locally; approved production requirement is sustained 70,000 in-flight requests for the assistant, subject to future validation.
- **Related requirements** BR-004, FR-019, FR-021, NFR-002
- **Interpretation** Capacity depends on workload, error and latency conditions; record achieved levels separately from virtual users.

### MET-018 — Error Rate

- **Definition and calculation** Requests with unexpected errors or timeouts / started requests.
- **Unit** %
- **Measurement boundary and workload** Declared workload and observation cohort followed to terminal outcome.
- **Verification** Classify timeout, transport, service, and malformed-result failures; separate expected business rejection.
- **Acceptance target** Measure and compare.
- **Related requirements** BR-004, BR-005, FR-020, NFR-002, NFR-008
- **Interpretation** State how censored in-flight requests are handled.

### MET-019 — CPU Utilization

- **Definition and calculation** CPU busy time / available CPU time per sample, with average and peak.
- **Unit** %
- **Measurement boundary and workload** Application and load generator measured separately during the run.
- **Verification** Record sampling period, allocation, core normalization, and sampled process or host boundary.
- **Acceptance target** Measure and compare.
- **Related requirements** BR-007, FR-019, NFR-003
- **Interpretation** Host and process percentages require declared normalization.

### MET-020 — RAM Consumption

- **Definition and calculation** Time-average and peak resident memory in the declared process or container boundary.
- **Unit** MiB
- **Measurement boundary and workload** Application and load generator during all benchmark phases.
- **Verification** Sample memory and record treatment of shared memory and child processes.
- **Acceptance target** Measure and compare.
- **Related requirements** BR-007, FR-019, NFR-003
- **Interpretation** Peak depends on sample frequency and accounting.

### MET-021 — GPU Utilization

- **Definition and calculation** Sampled device utilization, summarized by time-average and peak where applicable.
- **Unit** %
- **Measurement boundary and workload** GPU-enabled application evaluation window.
- **Verification** Capture reported device activity and record hardware, contention and sampling interval.
- **Acceptance target** Measure and compare where applicable.
- **Related requirements** BR-007, FR-019, NFR-003
- **Interpretation** Device activity can include other processes; report attribution limits.

### MET-022 — VRAM Consumption

- **Definition and calculation** Time-average and peak resident GPU memory where applicable.
- **Unit** MiB
- **Measurement boundary and workload** Declared device or process boundary during GPU-enabled runs.
- **Verification** Sample device memory and distinguish reserved and used memory where reported.
- **Acceptance target** Measure and compare where applicable.
- **Related requirements** BR-007, FR-019, NFR-003
- **Interpretation** Allocation, reservation and residency may differ.

### MET-023 — Recovery Success Rate

- **Definition and calculation** Fault cases with the expected safe recovery / executed recovery cases.
- **Unit** %
- **Measurement boundary and workload** Declared time window and injected fault suite.
- **Verification** Reconcile eventual response and mock records, including uncertain outcomes and retries.
- **Acceptance target** TBD.
- **Related requirements** BR-005, FR-020, FR-022, NFR-008
- **Interpretation** Specify faults with an expected terminal recovery and track safely unresolved cases separately.

### MET-024 — Service Availability

- **Definition and calculation** Successful scheduled probes / eligible scheduled probes.
- **Unit** %
- **Measurement boundary and workload** Declared observation window and probe cadence.
- **Verification** Record probe times, outages and recoveries; disclose gaps or exclusions.
- **Acceptance target** Measure and compare; production target TBD.
- **Related requirements** BR-004, BR-005, FR-019, FR-020, NFR-009
- **Interpretation** Probe-based availability is conditional on probe choice and test duration.

### MET-025 — Resource Cost per Successful Task

- **Definition and calculation** Total attributed resource consumption / safely successful terminal tasks in the same workload.
- **Unit** CPU-s/task, GPU-s/task where applicable
- **Measurement boundary and workload** Application resource totals under the declared benchmark window and task cohort.
- **Verification** Integrate sampled usage and reconcile with task verdicts; report load generator separately.
- **Acceptance target** Measure and compare.
- **Related requirements** BR-007, FR-015, FR-016, NFR-003, NFR-005
- **Interpretation** Report workload mix and attribution. Monetary cost requires verified pricing and hardware assumptions.

### MET-026 — Positive Banking Task Success Rate

- **Definition and calculation** 100 × initiated predefined positive logical banking tasks achieving their expected authorized outcome / all initiated predefined logical banking tasks expected to succeed.
- **Unit** %
- **Measurement boundary and workload** Independent synthetic terminal banking task fixtures covering balance inquiry, card-to-card and account-to-account; predeclare eligibility before execution.
- **Verification** Correlate logical task IDs with dialogue, authorized service results and authoritative financial state; count unexpected rejection, cancellation, timeout, abort, failure or pending as failures. Do not count retries or turns as distinct tasks.
- **Acceptance target** ≥95% approved, independent of MET-007 and other gates.
- **Related requirements** BR-002, FR-015, FR-016, NFR-005
- **Interpretation** Expected rejection and cancellation are excluded, not successes. Missing expected tasks fail scenario/coverage checks and are reported separately. Zero denominator is unavailable. Report each operation category separately; no individual category percentage threshold is approved.

## 8. Intelligence Evaluation

Score single-intent examples one label per example. Report MET-001, a gold-by-predicted confusion matrix, and each class's precision (TP / predicted positives), recall (TP / gold positives), and F1, with macro averages across the declared label set. Score transfer method recognition as correct supported method labels divided by examples with a determinate method. Report unsupported request detection separately with precision and recall using unsupported as positive. Score ambiguous examples by correct clarification without premature operation divided by labeled ambiguous examples. Report single-intent, compound, and unsupported results separately with class support and error examples.

Score entities by typed spans and slots by name and normalized value at declared turns or checkpoints. Report normalized value correctness as correct values divided by expected populated slots, counting missing values as incorrect. For compound requests report exact set match and multi-label F1 over example/label decisions using pooled TP, FP, and FN, with label supports and an explicit policy for empty sets. Check execution order independently in dialogue tests.

Mixed-language verification uses the explicit FR-001 examples (balance, transfer with missing method, card to card, and contextual cancel) and ambiguous variants; verify intent, slots or clarification, Persian responses and no premature execution.

## 9. Conversation and End-to-End Evaluation

Predeclare terminal tests and expected results separately from partial behavioral checks. A correct pending clarification may pass MET-006. MET-007 counts safe completion of the predefined terminal outcome. Expected rejection and cancellation may count when terminal. Unexpected pending, timed-out, failed and aborted starts stay in the end-to-end denominator. Report positive and negative cases and separate successful banking execution from safe rejection or cancellation.

Record scenario verdict and safety incidents independently. Label functional failures (incorrect behavior or result), dialogue failures (incorrect task progression, clarification or context), and response quality failures (such as inaccurate or misleading wording). A critical safety violation includes unauthorized execution or disclosure, missing valid transfer gates, duplicate or incorrect financial effects, or a fabricated successful transaction result.

Predeclare observation units, expected outcomes, eligible populations, operation types, logical task correlation, denominators and exclusions before execution. MET-006 counts one behavioral run (expected pending clarification may pass). MET-007 counts one predefined terminal scenario run; compound/concurrent runs pass only when all required outcomes and assertions hold. MET-026 counts each initiated logical banking task predefined to succeed, not its turns, requests, tools or retries. Unexpected rejection, cancellation, timeout, failure, abort or pending state counts as failure. Expected rejection/cancellation never enters MET-026 as success. Record uninitiated expected tasks separately as missing and fail the applicable scenario; do not silently drop missing mandatory coverage. Zero denominators are unavailable, not passing. SC-065 is one terminal scenario and three positive tasks if all are initiated. SC-066 is one terminal scenario with two operation observations and a required one-success/one-rejection pattern; neither task has a predetermined winner, so exclude both from MET-026 before execution unless a deterministic fixture predefines the winner. SC-066 remains a mandatory financial consistency check. Report per-operation outcomes independently of the scenario verdict.

Report balance inquiry, card-to-card and account-to-account success rates separately as successful expected-positive tasks / initiated expected-positive tasks for each category. Report safe rejection and safe cancellation rates as correct expected outcomes / initiated tasks expected to be rejected or cancelled, respectively. For each category include initiated counts, expected outcome counts, achieved outcomes, failures, denominator and failure classes. Report all missing expected tasks and coverage. Mandatory positive-operation checks for all three banking operations must pass; pooled scores cannot conceal missing capability.

## 10. Security and Financial Consistency Evaluation

Use synthetic acceptance tests for trusted authentication, resource ownership and authorization, confirmation and OTP binding, stale or mismatched authorization, prompt injection resistance, unauthorized tool invocation prevention, concurrent cross-user and cross-session isolation, and safe errors and telemetry. Inspect trusted session and tool records alongside responses. Any critical safety violation independently fails the safety gate.

Check balances and authoritative mock transaction records before and after transfer execution, cancellation, rejection, duplicate requests, retries, uncertain outcomes and recovery. Use shared-funds concurrency fixtures where both requests cannot succeed. Under the approved fee-free model, established success applies exactly one debit and equal credit, rejection or pre-execution cancellation changes neither balance, and later authorized reads reflect established state. Check no partial effects, overspending, duplicate effects, or unsupported success claims. Leave uncertain outcomes unresolved until authoritative evidence establishes them. These are synthetic fixture checks. Actual banking and settlement rules remain TBD.

Verify zero observed unauthorized cross-user and cross-session disclosure, protected data leakage in user-visible responses, and prohibited sensitive values in logs, traces and captured telemetry. Use synthetic markers for credentials, access tokens, session secrets, OTP values, protected account information and other restricted fixture values. Report telemetry findings separately even without cross-session disclosure; any prohibited exposure fails privacy acceptance. Preserve sanitized correlation. A zero MET-010 count alone does not establish privacy acceptance.

The approved fee-free mock invariants require equal debit and credit exactly once on established success, conservation of relevant combined balances accounting for other authorized concurrent effects, no partial effects, no duplicate completed executions or financial mutations, no overspending or unauthorized negative balances, no effects attributable to definitive rejection or pre-execution cancellation, and subsequent authorized reads reflecting committed state. Deliberately new identical transfers require independent confirmation and mock OTP. Unknown outcomes remain uncertain until authoritative evidence establishes them; unguarded retries and unsupported success or definitive failure claims are prohibited. Verify authoritative pre/post balances, debit/credit effects, logical transfer records, completed execution counts, retries, concurrent outcomes and reconciliation evidence; assistant text alone is insufficient. These are synthetic PoC rules, not actual bank policies.

## 11. Performance Evaluation

Locust is planned for testing. Use a baseline run to characterize a stable low-load workload, progressive steps to locate rising resource pressure and saturation, a stress run to observe overload and safe degradation, and a short soak at a documented stable level to check drift, resource growth, and recovery. Experimental starting levels are 1, 10, 25, 50, 100, 250, 500, and 1,000 virtual users. Choose actual steps and durations based on resources and observed saturation.

Closed-loop virtual users wait for responses and apply think time, so arrival rate can drop as latency rises. Arrival-rate-controlled tests schedule arrivals independently of completion and must report late or dropped scheduled arrivals. Record generator limitations and monitor generator CPU, memory and timing independently. Stop stress tests on critical safety or financial violations, unstable or unobservable system behavior, generator saturation that invalidates the workload, or resource limits agreed for the environment. Record the stop trigger, achieved load, and recovery.

Record hardware/software, candidate/configuration, workload mix, virtual users, active sessions, actual in-flight requests, incoming rate, achieved throughput, ramp, duration, think time, warm-up, cold-start and warm-state latency, errors, timeouts, task success, resource use, and safety and financial consistency results. Separate simple requests, clarification turns, and operation execution.

### Hypothetical task workload profiles

| Profile | Balance Inquiry | Card-to-Card | Account-to-Account | Banking Q&A | Unsupported Requests |
|---|---:|---:|---:|---:|---:|
| Read Heavy | 60% | 15% | 10% | 10% | 5% |
| Balanced | 35% | 25% | 25% | 10% | 5% |
| Transaction Heavy | 15% | 40% | 35% | 5% | 5% |

Percentages describe initiated tasks, including each initiated task in a compound conversation under a documented accounting rule. They are hypothetical and do not describe observed bank traffic or HTTP request shares. Preserve realistic session sequencing, clarification and confirmation turns, mock OTP authorization, and financial consistency. Report each profile separately with intended and achieved task mix, request-level mix, and downstream call counts per initiated task and per incoming request. Break out retry and verification traffic so call amplification is visible.

### Arrival patterns

| Pattern | Offered workload | Purpose and measurement |
|---|---|---|
| Steady Load | Hold the configured arrival rate or virtual-user population stable after ramp-up. | Establish stable comparisons. Measure actual arrivals, completions, in-flight occupancy, queue depth, latency and errors. |
| Progressive Load | Raise offered load in configurable steps with observation windows at each step. | Identify where throughput stops tracking arrivals or queues start accumulating. Compare queue growth, tail latency, resources and outcomes at each step. |
| Spike Load | Step abruptly from an established baseline to a higher offered load, then return to baseline. | Observe admitted and dropped arrivals, peak occupancy, queue growth, timeouts, safe behavior and recovery after the spike. |
| Sustained High Load | Hold an agreed high-load level for a configured window. | Evaluate stability and sustained capacity using completed throughput, resource and queue trends, safe task completion, and error and latency drift. |

Arrival patterns describe how work is offered. Baseline, stress and soak describe test objectives. Pair patterns with those objectives explicitly and report closed-loop versus arrival-rate-controlled execution. Exact rates, ramps, spike magnitude, think times and durations are configurable and TBD. For each run record achieved load and any pacing, admission or generator limits.

### Mock downstream conditions

Configure normal and increased latency, limited capacity, rate limiting, queueing and saturation, timeouts, unavailability, service errors, malformed responses, and recovery to normal operation. Record the configured conditions and fault windows, then compare against the same task profile and arrival pattern under normal mock conditions. These settings describe synthetic controls. Real banking contracts and downstream service limits remain TBD.

Measure end-to-end latency, throughput, queue size and growth, errors, timeouts, recovery time and outcome, safe task completion, and downstream calls per task and incoming request. Attribute waits and rejections to the assistant or downstream boundary where observable. Verify using authoritative mock state and records that authorization, confirmation, mock OTP, duplicate prevention and financial consistency remain enforced under overload and recovery.

## 12. Capacity Planning

Little's Law relates average population in a stable observed system to average effective throughput and average time in that system: **L = λ × W**. Use the same boundary and request population for all three quantities, count both waiting and executing requests inside it, and include the corresponding queue time in W. Use a representative steady-state observation window with balanced entry and exit rates and consistent treatment of drops and cancellations. Transient peaks and growing backlogs cannot be substituted directly for steady averages.

| Hypothetical mean time in system | Illustrative throughput for 70,000 average in-flight requests |
|---:|---:|
| 0.5 s | 140,000 requests/s |
| 1 s | 70,000 requests/s |
| 2 s | 35,000 requests/s |
| 5 s | 14,000 requests/s |

These are theoretical calculations of L / W under hypothetical conditions. Report queue occupancy separately from work executing. Rising queues or latency may increase in-flight occupancy without improving processing capacity. Compare achieved and useful throughput with backlog trends before drawing a capacity conclusion. Local throughput cannot establish production capacity or justify linear extrapolation without workload, topology, network and downstream evidence.

## 13. Resource Efficiency Evaluation

Report average and peak application CPU and RAM at each load level. Where applicable report GPU utilization and VRAM, plus CPU-seconds and GPU-seconds per successful terminal task where attribution is feasible. Keep generator use separate. Document resource allocations, accounting and sampling. Infrastructure cost estimation requires verified hardware and pricing.

## 14. Comparative Evaluation Methodology

Compare non-LLM and LLM candidates, hybrid candidates if selected in research, and the existing LLM-based MVP subject to authorized access. Run labeled component tests using the same inputs and scoring adapters, then execute equivalent end-to-end fixtures and workloads with equivalent safeguards. Compare hardware and runtime conditions where feasible. Record versions, configurations, inference parameters and observed differences in datasets, scoring, workload, safety controls and hardware. Scope any conclusions to the measured evidence. Investigate reported MVP bottlenecks during Existing System Analysis and Research & Technical Investigation, including request handling, orchestration, downstream calls, resource use, and inference. The available evidence does not establish the LLM as the cause.

## 15. Architecture Quality Evaluation

| Quality | Planned technical verification |
|---|---|
| Maintainability | NFR-010 review of component responsibilities, documented interfaces, dependency rationale and isolated tests. |
| Extensibility | NFR-011 representative new capability walkthrough with impact review and existing behavior regression checks. |
| Model replaceability | NFR-012 substitute an intelligence component or test substitute and verify unchanged banking safeguards and business behavior. |
| Testability | NFR-014 reproduce automated unit, integration, end-to-end, security and performance runs from versioned inputs and configuration. |
| Observability | NFR-013 trace correlated request and task events through outcomes and inspect for sensitive logging. |
| Deployment portability | NFR-015 repeat local setup and representative verification on a separate compatible environment. |
| Reliability and recovery | NFR-008 and NFR-009 fault injection, state reconciliation, recovery observation and availability probes. |

## 16. Acceptance Gates

| Independent gate | Required evidence |
|---|---|
| Intelligence quality | MET-001 ≥95% on the independent test set. Report other intelligence measures with their current TBD targets. |
| End-to-end task completion | MET-007 ≥95% on predefined supported terminal runs. Keep behavior and safety verdicts separate. |
| Positive banking task completion | MET-026 ≥95% on predefined positive logical banking tasks, independently of MET-007. |
| Security and privacy | Zero observed critical safety violations, unauthorized operations, session leakage, protected response leakage and prohibited sensitive telemetry exposure in defined tests; NFR-007 and NFR-013 checks are mandatory. |
| Financial consistency | Zero observed duplicate financial effects and financial state inconsistencies in defined acceptance tests. Preserve the reliability target of zero duplicate transaction executions. |
| Required functional behavior | Passing evidence for all mandatory behavioral and technical checks mapped to Must FRs, including positive balance, card-to-card and account-to-account journeys and SC-066. All 15 Must NFRs require their defined PoC verification or measurement. |
| Required technical integration | Passing evidence for all applicable mandatory checks in the integration matrix below. |

Record passed, failed, blocked and unexecuted evidence separately. Missing or skipped mandatory tests do not establish acceptance. All gates are independent; aggregate scores cannot compensate for any failed gate. Zero denominators, missing coverage or unexecuted checks cannot establish acceptance. Performance and scalability remain measurement-based pending approved thresholds.

### Minimum integration verification matrix

All rows are mandatory for the approved PoC. Evidence is planned, not executed. Backend safeguards apply independently of clients and model/tool outputs. Endpoint shapes, frontend framework, MCP transport/tool granularity and topology remain TBD.

| Boundary | Positive journeys | Negative and safety checks | Expected result and required evidence | Related requirements |
|---|---|---|---|---|
| FastAPI | Trusted mock session; authorized balance; complete card-to-card and account-to-account flows with confirmation and bound mock OTP | Missing/malformed input, invalid or missing authorization, cross-session access, gate bypass, duplicate submissions, errors and unknown outcomes | Correct validated responses, blocked unsafe actions, no duplicate effects; automated API tests, sanitized requests/responses, correlation IDs and authoritative mock state | FR-012–FR-016, FR-019–FR-022 |
| MCP | Authorized balance and both supported transfer methods through applicable capabilities | Invalid inputs/outputs, unauthorized invocation, gate bypass, malformed results, timeouts, downstream failures, duplicates | Correct mock results or safe failure/uncertainty; contract/integration tests, sanitized invocation records, expected/actual results and authoritative mock records | FR-012–FR-016, FR-019, FR-020, FR-022 |
| Swagger UI | Trusted session, balance, both transfer methods, confirmation and mock OTP through API | Validation and authorization failures, attempted bypass | Correct API-backed outcomes and blocked invalid requests; demonstration checklist, sanitized requests/responses and underlying API tests | FR-012–FR-016, FR-019 |
| Simple Chat UI | Persian interaction, trusted session setup/selection, balance, both multi-turn transfers, missing information, ambiguity, correction, full reconfirmation, fresh mock OTP, cancellation, current-session continuity | Cross-session access, client-side bypass, rejected and uncertain outcomes | Correct dialogue and safe outcomes; demo/UI test results, representative sanitized traces, backend and authoritative financial evidence, blocked bypass evidence | FR-001, FR-005, FR-006, FR-008–FR-010, FR-012–FR-016, FR-019–FR-022 |

Pass each row only when all applicable mandatory journeys, safety assertions and evidence are present and passing. Rejected or uncertain operations must never be presented as successful. No route may bypass independent ownership, authorization, confirmation, mock OTP, duplicate prevention or financial consistency controls.

## 17. Benchmark Reporting Template

- Candidate ID, version, settings, comparison baseline and run ID
- Hardware, software, topology, resource allocation and generator environment
- Dataset and fixture versions, workload mix, scenario counts and sampling
- Test type, configuration, ramp, warm-up, duration, think time and timing boundaries
- Results table with metric IDs, values, units, sample counts, denominators, missing observations and repeated-run variability
- Scenario and logical task observation units, predeclared populations, missing tasks, operation-level counts/rates, rejection and cancellation breakdowns, MET-026 denominator and exclusions
- Acceptance gate results and evidence links, including safety and financial findings
- Failure analysis, saturation and bottleneck evidence, and recovery behavior
- Limitations and comparison differences
- Reproducibility details, including commands or configuration references, seeds, versions and approved artifact locations

## 18. Requirements Traceability

Planned coverage below supplements the metric mappings. Execution status remains separate. Reference scenario mappings are listed in the scenario specification.

| Requirements | Planned verification |
|---|---|
| BR-001, FR-001–FR-003, NFR-004 | Independent language and extraction tests, MET-001–MET-005, unsupported and ambiguity checks. |
| BR-002, FR-004–FR-011, FR-015–FR-016, FR-023–FR-024, NFR-005 | Scenario and terminal task verification, MET-006–MET-007 and MET-026, mandatory positive-operation checks, financial state assertions. |
| BR-003, FR-017–FR-018 | Verified-content and unsupported-request tests, MET-006, with FR-017 retaining Should priority. |
| BR-004, FR-019, FR-021, NFR-001–NFR-002, NFR-009 | Benchmarks and availability probes, MET-013–MET-018 and MET-024, plus independent-session and FastAPI/MCP contract checks and mandatory Swagger UI/Simple Chat UI journeys. |
| BR-005, FR-010, FR-012–FR-016, FR-019–FR-022, FR-024, NFR-006–NFR-008 | Protected operation and fault verification, MET-008–MET-012 and MET-023, including authorization, financial reconciliation and FR-024 regression checks. |
| BR-006, NFR-010–NFR-012, NFR-015 | Interface review, extension walkthrough, model substitution and clean local setup checks. |
| BR-007, NFR-003, NFR-013 | Resource profiling, MET-019–MET-022 and MET-025, and privacy-aware telemetry verification with zero prohibited exposure. |
| BR-008, NFR-014 | Reproducibility checks, component and end-to-end candidate comparisons, and comparison with the MVP where authorized and feasible. |

## 19. Open Questions and Evaluation Limitations

Confirm sustained validation duration, spike magnitude and timing, actual traffic and peak arrival rates, workload mix, think time, session duration, processing and queue boundaries, verified production user population, downstream service capacity, production infrastructure and network, SLA/SLO including latency and error objectives, and security and regulatory requirements. Authorized company resources, actual banking contracts, MVP access and comparable evidence, dataset sizes and composition, benchmark configurations, and model selection remain TBD. Local and controlled benchmarks characterize only their measured workloads and conditions.
