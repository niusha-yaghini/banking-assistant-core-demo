# Persian Neural NLU Approach

- Version: 0.1.5
- Status: Draft
- Jira: Task 03 — Research & Technical Investigation, Subtask 01 — AI & Conversational Intelligence Research

## Purpose and direction

Specify the selected three-tier interpretation approach and its boundaries. Exact checkpoints, resource costs and quality remain unverified. Smaller inference cost and better selective coverage are hypotheses.

## Persian Banking Normalizer

Use a custom normalizer with Python standard-library Unicode handling and regex as proposed tools. Hazm remains a selective candidate. Normalize Persian and Arabic Yeh/Kaf and Persian, Arabic-Indic and Western digits. Handle Unicode and half-space variants without conflating token boundaries. Support formal and colloquial forms, embedded terms such as `card to card`, and Persian number expressions. Parse amounts deterministically into a value and explicit Rial/Toman unit. Preserve uncertainty about units and verify any conversion before execution. Preserve negation and controls such as «نکن» and «لغو». Track original-to-normalized spans, including expansions and deletions. Retain original text only as needed for processing under privacy constraints. Aggressive stemming, stopword removal and automatic spelling correction require safety evidence.

## Tiers and model status

| Tier | Selected responsibility | Selected implementation or open detail |
|---|---|---|
| 1 | Compact Transformer, common requests, joint intent and entity interpretation, structured candidates | Multilingual MiniLM is selected. `microsoft/Multilingual-MiniLM-L12-H384` is a checkpoint reference to verify and pin. Verify repository availability, Persian suitability, tokenizer, licensing and commercial terms, fine-tuning support, size and CPU/memory/latency empirically. |
| 2 | Advanced Transformer, deeper semantic analysis for recoverable linguistic uncertainty, same joint output | ParsBERT is selected. `HooshvareLab/bert-fa-base-uncased` is a checkpoint reference to verify and pin. Verify revision, license, tokenizer, resources and task performance. A distillation teacher is a future research option. |
| 3 | Constrained LLM interpretation for difficult requests, including compound candidates and unresolved ambiguity | Model, provider, runtime and deployment TBD. External API access needs explicit permission and data-handling review. |

All three tiers are planned with [bounded, replaceable inference workers](model_serving_and_scalability.md) off the FastAPI event loop. Dedicated distributed serving and simultaneous residency are optional design choices. Runtime activation of fallback paths depends on evaluation, licensing, resources and approval. No tier can execute actions or call banking tools directly. The LLM cannot access the banking database, mutate authoritative state, approve or authorize transfers, select ambiguous recipients without evidence, invent missing details, or override gates.

## Joint model and extraction

Tier 1 and Tier 2 each use their own shared Transformer encoder with a sequence-level multi-label intent head and token-level BIO entity head. The approved losses are BCEWithLogitsLoss for intent and token CrossEntropyLoss for BIO, both on raw logits. See [NLU Engine Design](../architecture/nlu_engine_design.md) for Integer IRR, alignment, NLUResult per model and CascadeResult per cascade. Use `L_total = alpha * L_intent + beta * L_slot`, weights TBD. Document subword alignment, for example labeling the first subword and masking continuations, padding and special tokens for loss. Reconstruct valid spans from source offsets and apply deterministic normalization. Retain conflicts, missing values and span confidence as evidence instead of filling them by guesswork.

Example BIO tokens for «از کارت الف به کارت ب ۲۰۰ هزار تومان بفرست» are `از/O کارت/O الف/B-SOURCE_CARD به/O کارت/O ب/B-DESTINATION_CARD ۲۰۰/B-AMOUNT هزار/I-AMOUNT تومان/B-CURRENCY بفرست/O`. For «لغوش کن», both words can be `O` with a cancellation intent. Entity extraction finds textual evidence, while dialogue slot filling combines verified values and context across turns. These labels follow the [provisional entity taxonomy](../architecture/nlu_engine_design.md), which Task 05 will finalize.

Neural semantics combine with regex recognition of structured identifiers and deterministic number/unit parsing. Check account and card references independently against trusted context. Resolve «همون حساب» from authorized dialogue state and authorized recipient history under policy. Never infer missing identifiers, recipients, values or units without adequate evidence.

For compound requests, represent separate task candidates, repeated instances of the same intent, per-task entity bindings, requested order, dependencies and material ambiguity. A multi-label set alone cannot express these. Score single-intent examples with one label under the baseline convention and compound labels separately. Grouping and annotation details are open.

## Common model-independent contract

The conceptual output includes intent candidates and scores, typed entity spans, raw and normalized candidate values, task candidates and per-task associations, transfer method, ordering/dependencies, contextual references, ambiguity indicators, OOD and consistency assessments, tier, version, calibration metadata and routing outcome. Raw values are scoped to processing. Candidates remain distinct from trusted identity, verified task state and authoritative results. Core Pydantic and async Protocol boundaries are defined in the NLU design. Final wire schemas and implementation configuration remain for later phases.

## Calibration and bounded routing

Calibrate encoder intent and entity/span confidence separately on held-out validation data. Evaluate multi-label thresholds by class and risk/coverage, with temperature scaling a candidate. Assess OOD, genuine ambiguity, invalid structure and conflicting semantic interpretations. Never tune on the independent final test set or equate LLM self-reported confidence with calibrated encoder confidence.

```mermaid
flowchart TD
  Input["Normalize text and scope authorized context"] --> T1["Tier 1 compact"]
  T1 --> A1{"Assess Tier 1"}
  A1 -->|Reliable| Accept["Accepted candidate"]
  A1 -->|Recoverable and budget available| T2["Tier 2 advanced"]
  T2 --> A2{"Assess Tier 2"}
  A2 -->|Reliable| Accept
  A2 -->|Recoverable and approved path available| T3["Tier 3 constrained LLM"]
  T3 --> A3{"Assess Tier 3"}
  A3 -->|Reliable| Accept
  A1 & A2 & A3 -->|Ambiguous or information missing| Clarify["Clarify or collect slots"]
  A1 & A2 & A3 -->|Known unsupported or conservative OOD decision| OOD["Unsupported or safe limitation"]
  A1 & A2 & A3 -->|Unavailable or budget exhausted| Safe["Safe unavailable outcome"]
  Accept & Clarify & OOD & Safe --> Contract["Common NLU contract"]
```

Validate schema, evidence and consistency at every tier. Exit early when reliable. Accepting an intent with missing slots allows policy to collect them without escalating. Actual ambiguity or unresolved recipient choice requires clarification. Known unsupported requests exit without unnecessary calls. Treat uncertain OOD and conflicting candidates conservatively. Allow at most one invocation per enabled tier within per-tier timeout and overall request budget. Stop on exhausted budget or disabled fallback with a safe outcome. No recursive fallback and no confidence-based execution authorization.

## Training, delivery and optimization

Fine-tune pretrained encoders on synthetic Persian banking data. Include intent/BIO labels, compound grouping, contextual turns, ambiguous, OOD and adversarial cases. Separate training, calibration/validation and independent test by source family, checking exact and near duplicates. Pin tokenizer and model revisions and record training configurations. The 66 scenarios are behavioral specifications. The 70,000 synthetic banking users are fixtures, separate from language datasets. The 10,000/2,000/2,000 utterance counts are preliminary planning estimates. Task 05 owns dataset design, sizes, balance, annotation and splitting.

Implementation order after approvals: common contract, normalizer, advanced joint encoder, compact joint encoder, LLM adapter, confidence calibration, OOD and uncertainty, cascade routing, and integrated evaluation. Advanced-first training may support distillation. Runtime always begins with compact NLU for requests admitted to the cascade. Distillation, ONNX Runtime, quantization, dynamic batching, sequence-length optimization, warm-up and efficient model loading/inference are conditional candidates. Validate accuracy, safety, memory and tail latency before adopting them.

## Traceability and references

FR-001–FR-003, FR-005, FR-008–FR-011, FR-018, FR-024; NFR-001, NFR-003–NFR-005, NFR-012. Checkpoints, thresholds, OOD method, routing budgets and licenses remain open.

[Requirements](../requirements/requirements.md) · [PoC scope](../requirements/poc_scope.md) · [Evaluation metrics](../requirements/evaluation_metrics.md) · [Architecture](task_oriented_dialogue.md).

Academic references independently checked for arXiv identifiers, titles, and topical relevance: [BERT for Joint Intent Classification and Slot Filling](https://arxiv.org/abs/1902.10909), [ParsBERT: Transformer-based Model for Persian Language Understanding](https://arxiv.org/abs/2005.12515), [MiniLM: Deep Self-Attention Distillation for Task-Agnostic Compression of Pre-Trained Transformers](https://arxiv.org/abs/2002.10957), [On Calibration of Modern Neural Networks](https://arxiv.org/abs/1706.04599), [Distilling the Knowledge in a Neural Network](https://arxiv.org/abs/1503.02531). This check does not establish project-specific model performance, commercial-use licensing, package compatibility, or production suitability.

External resources pending verification: [ParsBERT model card](https://huggingface.co/HooshvareLab/bert-fa-base-uncased), [Multilingual MiniLM model card](https://huggingface.co/microsoft/Multilingual-MiniLM-L12-H384), [Hazm](https://github.com/roshan-research/hazm).
