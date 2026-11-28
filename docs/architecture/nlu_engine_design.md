# NLU Engine Design

- Version: 0.1.2
- Status: Draft
- Jira: Task 04 — System Architecture Design, Subtask 01 — Core Architecture & Component Design

## Initial MVP neural outputs

Use the [five ordered capability outputs](../dataset/intent_taxonomy.md) for both joint encoders. Dialogue control and unsupported handling remain deterministic routing and policy evidence. An ambiguous rail requires clarification. Both distinct rail outputs enter the unified banking transfer task with a typed method. Account/card inquiry uses scoped resource listing independent of balance. Keep the shared encoder, two heads and five routing decisions. Tier 3 is provisional and can be removed after comparative evaluation.

## Scope and architecture

Preserve the full three-tier neural NLU cascade and common async model interface in the modular monolith. Tier 1 uses Multilingual MiniLM as the compact encoder. Tier 2 uses ParsBERT for recoverable uncertainty. Tier 3 uses bounded constrained LLM interpretation through a validated structured schema. During implementation, verify and pin exact encoder checkpoint revisions, tokenizer and dependency compatibility, and verify license and usage terms. Tier 3 model, runtime/provider, operating approval and fallback budget remain open. Models produce untrusted candidates. They cannot invoke tools, authorize banking actions, access PostgreSQL or mutate dialogue state.

## Persian NLP and alignment

PersianNormalizer normalizes Unicode, Persian/Arabic Yeh and Kaf, Persian/Arabic-Indic/Western digits, whitespace and half-spaces while retaining negation and dialogue-control words. Controlled lexical rules cover formal, colloquial and embedded English terms. No aggressive stemming, stopword dropping or unverified autocorrection. PersianNumberParser and CurrencyNormalizer handle exact amounts. BankingPatternExtractor recognizes structured candidates; EntityPostProcessor merges evidence; ContextBuilder supplies scoped state. Reject malformed/unsupported input safely when normalization cannot preserve meaning. Original text is transient and is excluded from telemetry.

Illustrative Pydantic field specifications. `TextSpan(start: int, end: int)` is zero-based, half-open Unicode code-point indexing, not byte or tokenizer indexing. `TextAlignmentSegment(original_span: TextSpan, normalized_span: TextSpan)` explicitly names the two coordinate spaces. `NormalizedText(original_text: str, normalized_text: str, alignment: tuple[TextAlignmentSegment, ...])` contains ordered, bounded mappings. Equal spans cover one-to-one changes; unequal widths preserve one-to-many/many-to-one. A zero-width normalized or original span represents deletion or insertion respectively. Synthetic insertions cannot prove user evidence. Reconstruct a covering original span via overlapping source mappings; if mapping or boundary cannot be established, flag ambiguity and retain provenance instead of guessing.

Example `كي ۲۵۰` → `کی 250`. Digits map original [3,6) to normalized [3,6), despite changed characters. In `الف  ب` → `الف ب`, original [3,5) maps normalized [3,4), and original [5,6) maps normalized [4,5). Tokenizer subword offsets must be translated into normalized coordinates and then original coordinates. Context tokens are excluded from current-text spans.

## Exact money

Use Integer IRR for validated operations. Synthetic PoC convention: **1 Toman = 10 IRR**. The [data design](data_storage_design.md) specifies BIGINT Integer IRR and exact overflow checks. Preserve original exact amount and stated unit for confirmation. Use Decimal or exact rational computation before strict integer conversion. Reject bool/coercion as authoritative integers, invalid or nonfinite values, zero or negative transfer amounts, and out-of-range or nonrepresentable results. Do not infer a unit from magnitude.

| Input | Candidate treatment |
|---|---|
| «۲۵۰ هزار تومان» or «دویست و پنجاه هزار تومن» | 250000 Toman → 2500000 IRR; still requires independent validation. |
| «یک میلیون و نیم تومان» | 1500000 Toman → 15000000 IRR. |
| «پانصد هزار ریال» | 500000 IRR. |
| «۵۰۰ هزار» | Exact magnitude, unresolved currency; no executable IRR. |
| «منفی دویست تومان» | Negative candidate; reject at transfer validation. |

`MoneyValue(original_amount: Decimal, currency: Currency | None, amount_irr: StrictInt | None)` is candidate evidence; Currency is IRR or TOMAN. Incomplete or ambiguous candidates may have no exact value at all, represented by their text/ambiguity rather than inventing a MoneyValue. ValidatedMoney in [dialogue design](dialogue_engine_design.md) requires positive strict IRR, exact consistency with display amount/unit and approved bounds.

## Two heads per encoder

Each encoder separately instantiates the joint design, with its own weights and tokenizer. IDs and attention masks enter that tier's encoder; source offsets remain parallel metadata.

```mermaid
flowchart LR
  Text["Normalized text and scoped context"] --> Tok["Tokenizer: input IDs / masks / offsets"]
  Tok --> Enc["Shared encoder within one tier"]
  Enc --> Pool["Sequence pooling and dropout"]
  Pool --> Intent["Linear intent head / raw logits"]
  Enc --> Ent["Linear token entity head / raw logits"]
  Intent --> Out["Sigmoid inference and deterministic postprocessing"]
  Ent --> Out2["Softmax inference / BIO reconstruction"]
  Out --> Parse["Compound Task Parser and structured result"]
  Out2 --> Parse
  Tok -->|Source offset mapping| Out2
```

Multi-label intents train with `BCEWithLogitsLoss` against multi-hot targets on raw logits, without a pre-loss sigmoid. At inference use sigmoid and calibrated multi-label thresholds. For examples labeled single-intent, score the one predicted label under the evaluation baseline. Pooling, dropout, weighting and thresholds remain open. Entities train with token `CrossEntropyLoss` on raw logits, using an ignore index for padding, special tokens, irrelevant context and other non-target positions. Softmax is for inference. Use a consistent subword label/merge policy in training, inference and evaluation. An illustrative first-subword policy masks continuations and reconstructs spans across them. Invalid BIO strings need explicit safe repair or rejection according to annotation policy; confidence and original/normalized span recovery remain explicit. Joint objective `L_total = alpha * L_intent + beta * L_slot`, weights TBD.

Example «از کارت الف به کارت ب ۲۰۰ هزار تومان بفرست»: `از/O کارت/O الف/B-SOURCE_CARD به/O کارت/O ب/B-DESTINATION_CARD ۲۰۰/B-AMOUNT هزار/I-AMOUNT تومان/B-CURRENCY بفرست/O`. Token labels identify evidence, while dialogue fills and validates slots across turns.

## Earlier pilot taxonomy and hybrid extraction

Historical pilot banking labels (3): BALANCE_INQUIRY, MONEY_TRANSFER, BANKING_QUESTION (FR-017 Should). Dialogue/other labels (8): PROVIDE_INFORMATION, AFFIRM, DENY, CORRECT_INFORMATION, CANCEL_TASK, RESUME_TASK, GREETING, UNSUPPORTED. Transfer method is separate: CARD_TO_CARD, ACCOUNT_TO_ACCOUNT, UNSPECIFIED. AFFIRM is linguistic evidence, not authorization. Scope denial, cancellation and changes to a current valid task. OOD is a separate assessment. The earlier pilot used this 11-label taxonomy; check dedicated interruption/suspension and continuation coverage via contextual interpretations without silently adding mandatory labels.

| Entity types | Persian examples and evidence |
|---|---|
| AMOUNT, CURRENCY | «۲۵۰ هزار»، «تومن» — hybrid lexical/numeric parsing and semantic spans. |
| RECIPIENT_NAME, CONTEXT_REFERENCE, TASK_REFERENCE | «رضا»، «همون حساب»، «انتقال قبلی» — primarily neural/contextual, scoped resolution under policy. |
| SOURCE_CARD, DESTINATION_CARD, SOURCE_ACCOUNT, DESTINATION_ACCOUNT | «از کارت الف به کارت ب»، «از حساب ج به حساب د» — hybrid regex syntax candidates and semantic roles. Syntax cannot establish ownership. |
| TRANSFER_METHOD, ORDINAL | «کارت‌به‌کارت»، «دوم» — hybrid lexical evidence and semantic context. |

Keep neural and deterministic provenance. Preserve conflicts and incomplete references rather than silently overwriting. Authorized recipient matches and banking identities are resolved only via controlled boundaries. Standard flat BIO cannot encode arbitrary overlap. Task 05 defines priority, projection or separate evidence for overlapping spans.

## Compound Task Parser

A dedicated deterministic Task Parser combines multi-label predictions, segmentation, spans, association rules, ordering markers, typed dependency and condition evidence, and scoped semantics. Preserve repeated intents as separate candidates, each with separate identifiers and entity associations. Escalate recoverable grouping uncertainty within budget; clarify unresolved user intent.

- «صد هزار تومن به علی بده، دویست هزار هم به رضا بفرست و بعد موجودیمو بگو.» gives transfer T1 (Ali, 100000 Toman), transfer T2 (Reza, 200000, unit unresolved), then balance T3. T2 is not authorized and currency carryover requires supported evidence and annotation policy. Ordering alone does not create a success dependency.
- «اول موجودی حسابم رو بگو، اگه کافی بود سیصد هزار تومن برای رضا بفرست.» gives balance B1, then transfer T1 with an explicit success dependency on B1 and a typed sufficient-balance condition referencing B1 and the proposed transfer amount. Confirm the relevant account and currency. Independent funds validation still occurs at execution. No executable model expressions or unrestricted predicates.

## Pydantic contract inventory

Illustrative field specifications, with domain validators required. Optional fields use `| None`. Safe references are opaque identifiers with ownership checked by application logic. Taxonomy names above are provisional closed enums, not arbitrary dictionaries.

| Contract | Fields and invariants |
|---|---|
| DialogueContext | active_intent, task_state, expected_slots, relevant_slots, task_references, last_dialogue_action. Optional active fields when no task. Relevant slots are typed/scoped, no secrets, OTP, unrestricted records or history. |
| NLURequest | request_id, text: NormalizedText, context: DialogueContext. Current text is separate from context for labels and offsets. |
| IntentPrediction | intent, raw_score, calibrated_confidence. Scores optional when unavailable; raw model-specific score is not probability; calibrated confidence is an optional finite probability with calibration provenance. |
| EntityCandidate | entity_id, entity_type, text, original_span, normalized_span, normalized_value, confidence, source. Use optional typed EntityValue, finite confidence when meaningful, and validated span bounds. ExtractionSource: NEURAL, RULE_BASED, HYBRID, LLM. |
| EntityValue | Tagged union of exact number/money candidates, currency, transfer method, ordinal, text/name, structured identifier candidate and scoped context/task reference. None on missing or unsafe normalization. Evidence is not a trusted ID. |
| TaskCandidate | candidate_id, intent, entity_ids, source_span, requested_order, depends_on, conditions, referenced_task_id, confidence. Order and task references optional when absent. Explicit transfer method evidence appears via associated entity or unresolved UNSPECIFIED. |
| DependencyCandidate | predecessor_candidate_id, kind: REQUIRES_SUCCESS. Ordering alone uses requested_order. Validate references, reject cycles and map to trusted task IDs only after policy checks. |
| ConditionCandidate | kind: BALANCE_AT_LEAST, balance_candidate_id, amount_entity_id. Limited vocabulary; validate relevant account, normalized amount and established result. Unknown conditions clarify or safely return unsupported. |
| NLUAssessment | schema_valid, evidence_consistent, ood_status, ambiguity_type, ambiguity_reasons, missing_information, reliability. OODStatus: IN_DOMAIN, OUT_OF_DOMAIN, UNCERTAIN. Typed ambiguity categories: INTENT, ENTITY, RECIPIENT, TRANSFER_METHOD, TASK_ASSOCIATION, TASK_ORDERING. Missing items are typed slots. Reasons and reliability are controlled summaries/categories. Routing trusts assessor output, not model claims. |
| ModelMetadata | model_tier, model_identifier, model_revision, calibration_metadata. Calibration metadata gives optional method/revision and validation scope. |
| NLUResult | intents, entities, tasks, assessment, model_metadata for one invocation only. IDs must be unique, task entity/dependency references valid; inconsistent proposals clarify or fail. Malformed responses cannot become accepted results. |
| CascadeResult | outcome, result, accepted_tier, attempted_tiers, reason. Ordered unique attempted tiers; reason is a safe structured routing reason, never raw model text. |

| Final outcome | Required meaning |
|---|---|
| ACCEPTED | Valid NLUResult and accepted_tier present and consistent with metadata and attempted tiers. Accepted interpretation may still need user slots. |
| CLARIFICATION_REQUIRED | No accepted tier. Optional validated evidence with explicit ambiguity/missing context; clarification reason required. |
| UNSUPPORTED | No accepted tier. Optional validated explanatory evidence; established unsupported reason required. Uncertain OOD alone is insufficient. |
| UNAVAILABLE | No accepted tier and no accepted result. Safe reason distinguishes unavailable, timeout, invalid response or exhausted budget. |

The following sketch shows the nesting and separation of model and cascade contracts. Supporting field types are described in the tables. Cross-field invariants need explicit validators.

```python
class NLUResult(BaseModel):
    intents: tuple[IntentPrediction, ...]
    entities: tuple[EntityCandidate, ...]
    tasks: tuple[TaskCandidate, ...]
    assessment: NLUAssessment
    model_metadata: ModelMetadata

class CascadeResult(BaseModel):
    outcome: CascadeOutcome
    result: NLUResult | None
    accepted_tier: ModelTier | None
    attempted_tiers: tuple[ModelTier, ...]
    reason: RoutingReason
```

ModelTier identifies the compact, advanced or LLM tier. CascadeOutcome is the final enum above. RoutingReason is a closed safe category distinguishing acceptance, clarification, unsupported, unavailable, timeout, invalid output or exhausted budget.


```python
class NLUModel(Protocol):
    async def predict(self, request: NLURequest) -> NLUResult: ...

class NLUEngine(Protocol):
    async def interpret(self, request: NLURequest) -> CascadeResult: ...
```

CompactTransformerNLU, AdvancedTransformerNLU and LLMFallbackNLU implement the common contract. Adapters validate model responses and assess evidence. Invalid output or runtime failure produces a controlled error for the engine, not a forged NLUResult. Async declarations alone do not prevent blocking; dispatch heavy work to bounded workers.

## Calibration, routing and context

Calibrate Tier 1 and 2 separately on held-out validation data. Measure span and intent confidence, multi-label thresholds, evidence consistency, ambiguity and OOD risk/coverage. LLM self-assessments are not calibrated encoder probabilities. No numeric thresholds or final OOD method are approved. Never tune on the independent final test split.

```mermaid
flowchart TD
  Input["Normalized text and minimal context"] --> T1["Tier 1 compact"]
  T1 --> V1{"Validate and assess"}
  V1 -->|ESCALATE: recoverable with budget| T2["Tier 2 advanced"]
  T2 --> V2{"Validate and assess"}
  V2 -->|ESCALATE: recoverable with budget| T3["Tier 3 constrained LLM"]
  T3 --> V3{"Validate and assess"}
  V1 & V2 & V3 -->|ACCEPT: reliable| A["ACCEPTED"]
  V1 & V2 & V3 -->|CLARIFY: user can resolve| C["CLARIFICATION_REQUIRED"]
  V1 & V2 & V3 -->|UNSUPPORTED: established| U["UNSUPPORTED"]
  V1 & V2 & V3 -->|UNAVAILABLE: invalid without safe fallback, timeout or budget| F["UNAVAILABLE"]
```

Use one invocation per enabled tier, per-tier timeout and an overall deadline. ESCALATE is internal only. Invalid output, conflicts or unavailability can proceed only by an approved bounded path if useful; otherwise return safe outcome. No recursion. Missing fields alone do not cause escalation. Treat uncertain OOD conservatively with clarification or safe unavailability. Accepted model confidence never authorizes execution.

«می‌خوام برای علی پول بفرستم.» → «چه مبلغی می‌خواهید انتقال دهید؟» → «دویست هزار» yields PROVIDE_INFORMATION and AMOUNT for existing MONEY_TRANSFER, with currency unresolved unless trusted prior context establishes it. Do not create a new transfer or expose raw history, OTP or credentials.

## Traceability, boundaries and open decisions

BR-001, BR-002; FR-001–FR-003, FR-005, FR-008–FR-011, FR-018, FR-024; NFR-003–NFR-005, NFR-012. Preserve domain-specific fine-tuning, synthetic Persian examples (including compound, contextual, ambiguous, OOD and adversarial), separate training, validation and test splits with near-duplicate leakage controls, a human-written held-out evaluation set kept apart from training and augmentation, and approved comparison configurations and MET-026. The 66 scenarios specify behavior and the 70,000 synthetic banking-user fixtures are separate from language training. No dataset, training or benchmark delivered. See [requirements](../requirements/requirements.md), [eval](../requirements/evaluation_metrics.md), [NLU research](../research/nlu_approaches.md) and [system open decisions](system_architecture.md). Task 05 owns labels and data. The [runtime design](api_and_runtime_design.md) selects the initial bounded `ThreadPoolExecutor` and its replaceable worker contract. Verify the selected implementation and preserve the approved evaluation comparisons. FaBERT, alternative encoders, LoRA and knowledge distillation are future research. See the [external review record](external_architecture_review.md).

## Long turns and task extraction

Keep five capability logits and the BIO head. A long turn may contain preamble, quoted examples, negation, gratitude and multiple banking requests. The deterministic Task Parser grounds each actionable span, attaches only its local entity evidence, and emits distinct ordered candidates even when several share one capability bit. Retain required slots, a typed expected operation, context references and explicit dependencies. Resolve repeated labels into distinct tasks. A sufficient span and scoped intent are required before dispatch. Quotes, hypothetical statements and negated commands cannot authorize an operation. Transaction history and balance use different capabilities and read contracts.

## Implemented read-flow slice

The v0.2 checkpoint is loaded once by the local FastAPI lifespan. A bounded executor reuses both heads and returns scores and original/normalized entity spans. The supported deterministic parser grounds latest-transaction and balance requests in ordered clauses and requires model evidence for each. It ignores surplus ungrounded predictions and prompts for clarification when evidence is insufficient. The experiment cutoff is provisional. The remaining parser vocabulary, cascade and calibration are future work.
