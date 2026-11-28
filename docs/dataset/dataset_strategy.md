# Dataset strategy

- Version: 0.1.4
- Status: Draft
- Scope: Task 05, Subtask 01

## Initial MVP training release

The active [five-capability taxonomy](intent_taxonomy.md) governs the derived custom release. Reuse the validated pilot and supplement direct listing, balance, Q&A and rail-specific transfer requests. Preserve original pilot artifacts and transfer fixtures. Group complete conversations and lexically similar families before assigning seeded train, validation and test splits. The 66 reference scenarios remain separate.

Banking77 source-task adaptation uses up to five original publisher labels with individual Codex reviews. Preserve ACCEPT, REJECT and UNCERTAIN decisions, source IDs, exact text, publisher splits and revision. Stage A evaluates a temporary source classifier using publisher validation after excluding verified overlap. Stage B uses only custom supervision with five outputs and BIO. Source diagnostics do not estimate custom intent quality. Store generated reports/data and checkpoints in the ignored versioned project directories.

Tier 3 remains provisional and may be removed after comparative evaluation. Offline LLM authoring and review remain approved independently. No records carry human verification.

## Persian-Banking77 inspection

Loaded `salioneme/persian-banking77` through `from datasets import load_dataset` and `load_dataset("salioneme/persian-banking77")` with the existing Conda Datasets 3.5.1 installation. The project venv was absent and the installed Python 3.12 lacked Datasets. The downloaded Hub revision was `d68a6a04d93b2372ca306993bcff5f676c497e7a`. Use this corpus offline only. [Publisher dataset card](https://huggingface.co/datasets/salioneme/persian-banking77)

| Split | Rows | Unique IDs within split | Unique labels |
|---|---:|---:|---:|
| train | 9,003 | 9,003 | 77 |
| validation | 1,000 | 1,000 | 77 |
| test | 3,080 | 3,080 | 77 |

All splits contain `id` (int64) and `intent`, `text_en`, `text_fa` (string). Retain revision, split and ID as the source key. There are no BIO tags or dialogue annotations. See the [mapping of all 77 labels](intent_taxonomy.md).

| Match key | Duplicate groups | Rows beyond first in each group | Cross-split groups | Conflicting-label groups |
|---|---:|---:|---:|---:|
| Exact Persian | 654 | 1,018 | 378 | 35 |
| Persian after NFKC, Yeh/Kaf and digit folding, and whitespace/ZWNJ folding | 654 | 1,018 | 378 | 35 |
| Exact English | 11 | 11 | 7 | 0 |

| Source row | Persian sample and observation |
|---|---|
| train/1 | «من یک واریز نقدی به حسابم انجام دادم ولی توی حسابم نمیبینمش». A missing deposit complaint, distinct from a current balance inquiry. |
| train/6 | «روال شارژ کارت مجازی چیه؟». The English also discusses a deposit, while the label says getting a disposable virtual card. |
| train/21 | «آیا انتقالی من به زودی انجام میشه؟». Awkward wording and no scoped operation reference. |
| train/36 | «انتقال وجه چقدر کارمزد داره؟». Generic transfer fee wording under a top-up fee label. |
| train/51 | «باید آدرسم را بهروزرسانی کنم.» Spacing artifact around the verb. |

The same Persian question about getting a new card was labeled `order_physical_card` and `contactless_not_working` (train/1113 and train/4191). The bilingual quality review was targeted; translation error prevalence is unmeasured. The publisher declares CC BY 4.0. Sharing under this license requires attribution, a license link and indication of changes. Verify attribution and usage terms for the translated and underlying material before redistribution. [Publisher card](https://huggingface.co/datasets/salioneme/persian-banking77) · [License terms](https://creativecommons.org/licenses/by/4.0/)

## Custom corpus and pilot

Use versioned JSONL turns with synthetic fixture references. Assign the custom dataset ID `niusha_custom` and release revisions independently of the schema. Record the release revision, frozen split manifest and annotation revision together. Vary formal and colloquial Persian, spelling, Persian/Arabic/Western digits, Persian number words, ZWNJ and spacing, English banking terms, typos and incomplete requests. Include missing slots, ambiguous amounts/units or recipients, incorrect references, conflicting context, unsupported banking and OOD. Keep complete flows for carryover, slot completion, disambiguation, correction, cancellation, interruption/resumption, compounds, uncertainty and recovery. Model structured confirmation/OTP as separate replay events outside neural input and keep raw OTP out of the corpus.

Start with a provisional pilot of 150–250 reviewed turns across banking, dialogue controls, negative cases and complete multi-turn flows. Reserve separate human-written evaluation before template authoring. Measure annotation effort, disagreement and coverage before deciding final size. Treat the pilot as a coverage and schema exercise. Keep the 70,000 mock banking-user fixtures and all 66 reference scenarios separate from training. [Annotation format](annotation_specification.md) · [Evaluation baseline](../requirements/evaluation_metrics.md)

## Mixing, splitting and quality

1. Preserve raw sources and publisher splits. Merge only approved derived external train and custom train rows via a versioned manifest with source and mapping provenance. Compare both languages across all external splits and quarantine derived train overlaps with validation/test, including near duplicates. Review conflicting labels. Preserve original rows and IDs.
2. Group conversations, paraphrases, templates and near-duplicate families transitively before assigning splits. Scan across both sources and against independent human-written examples and reference acceptance scenarios. Record group IDs, split assignments and quarantine reasons. Keep test out of training, augmentation and tuning. Tune thresholds, routing and OOD on validation only.
3. Evaluate intent by class and exact label set, entities by exact type/span and normalized values, compounds by ordered tasks, bindings and dependencies, dialogue by scoped references, updates and outcomes, and OOD separately from unsupported or ambiguous banking. Use the custom held-out test and approved acceptance suites as primary evidence. Report external evaluation separately with exclusions. Preserve MET-001, MET-007, MET-026 and independent safety gates.
4. Automate schema/provenance checks, duplicates and near duplicates, BIO and alignment, exact money conversion, task references and dependency cycles. Flag repeated templates and distribution skew. Human reviewers adjudicate translation artifacts and mappings, verify critical financial spans, units, values and context, and review any LLM-generated example before it can become verified training data.


## External training ceiling and review

Plan for a soft ceiling of approximately 2,000–3,000 eligible publisher train rows. Use fewer whenever the number of independently eligible rows is lower. Preserve publisher validation and test for source diagnostics. The initial bilingual LLM-assisted review retains the original 0/1/11/65 dispositions and admits zero rows. Candidate rows require individual semantic verification, any applicable approved content or scoped context, and cross-split leakage checks before selection. Preserve IDs, original splits, label, revision and adjudication evidence. Future mixing uses only approved derived train rows and explicitly masked auxiliary intent supervision. The pilot contains custom rows exclusively.

The cached revision was rechecked offline. Among the 9,003 train rows, 555 match a publisher validation or test row by exact English or folded Persian text. Quarantine overlapping groups before future selection and run near-duplicate review before any external training release.

## Custom pilot and offline assistance

Pilot files reside under `data/generated/niusha_custom/pilot_v0.1/`, consistent with the repository's ignored generated datasets. They include source annotations, JSONL, synthetic replay fixtures, reproducible standard-library validation, summary, and quality report. Keep conversations intact and preserve the 66 acceptance scenarios as independent assets. The pilot has no training split or release approval.

Offline LLM-assisted drafting and semantic review are approved. Deterministic checks validate identifiers, offsets, BIO, references, money, fixture outcomes and duplicates. Semantic review is advisory and human spot review remains separately recorded. Human-verified and gold-standard status require actual review.

The approved runtime retains constrained Tier 3 LLM fallback provisionally. Comparative evaluation can retain it, constrain it further, or remove it if the two encoder tiers are sufficient. Offline LLM assistance is independent of this runtime decision. The approved runtime design remains in place for implementation and comparative evaluation.

## Continuation release v0.2

Reuse v0.1 and the original 181-turn pilot. Prioritize four groups: natural Persian, long compound requests, distracting or non-actionable context, and contextual multi-turn cases. Target approximately 65/25/10 colloquial/semi-formal/formal among reviewed additions. The target is provisional. Keep task spans, repeated-capability candidates, operation bindings, scoped antecedents, review provenance and symbolic provider fixtures. Banking77 and its source-task diagnostics remain separate. Preserve the legacy checkpoint and start continuation Stage B from the approved base unless Stage A proves suitable.


## Niusha v0.4 balanced five-capability training release

The v0.4 training target is **500 positive training examples per active capability**. The frozen v0.3 train split contained 457 turns and the following positive-label counts: BALANCE_INQUIRY 135, CARD_TO_CARD_TRANSFER 51, ACCOUNT_TO_ACCOUNT_TRANSFER 43, BANKING_QUESTION 42, and ACCOUNT_CARD_INQUIRY 90. The v0.4 release adds 2,139 single-label turns and retains every v0.3 train row, producing 2,596 training turns and exactly 500 supervised positive examples for each active output. Counts are per positive label; the inherited 22 multi-label turns remain multi-label and are counted in each applicable class.

The v0.3 validation (32 turns), test (29 turns), and challenge set (25 turns) are preserved byte-for-byte. New v0.4 examples are assigned only to train as separate one-turn conversations. The split manifest retains the original v0.3 assignments and adds the new conversation IDs to train. The 66 reference scenarios remain separate. A separate 12-utterance manual failure-probe file is provided for post-training evaluation only and is excluded from all training and frozen evaluation splits.

The new additions are approximately 65% colloquial, 25% semi-formal, and 10% formal Persian. They cover balance wording and owned-resource references; card-to-card and account-to-account transfer requests with complete and missing slots, amounts and currencies; verified-definition and unverified-policy questions; and account/card listing and recent-transaction inquiries. Money spans preserve the complete numeric expression (for example, «۵۰۰ هزار») as one AMOUNT entity; explicit currency is annotated separately. Ambiguous or missing currency remains unresolved rather than receiving an inferred unit.

No Persian-Banking77 rows are added. No model training or checkpoint replacement is performed by the dataset package. `train.py` already accepts `--data-dir`, so the v0.4 split can be selected without modifying the training script or `nlu.py`.

**Review and limitations:** The 2,139 additions are assistant-authored synthetic examples with structural validation and assistant self-check. They have not received independent human review or independent second-model review; `annotation_status` remains `DRAFT`. The existing training loader does not filter DRAFT rows, so it will train on them as it currently trains on v0.3 rows. This is a PoC training release, not a gold-standard corpus. The package validator checks schema, spans, BIO consistency, amount normalization, task associations, split assignments, and per-intent counts. It does not perform the pinned MiniLM tokenizer projection; `train.py` performs that projection check when training starts.

The active v0.4 implementation uses five intent-mask positions and the two-element per-normalized-code-point alignment emitted by `prepare.normalize`. Older examples in this document that show the historical eleven-position mask or `MONEY_TRANSFER` are retained for historical traceability only.
