# Annotation specification

- Version: 0.1.4
- Status: Draft
- Scope: Task 05, Subtask 01

## Initial MVP annotation release

The [active taxonomy](intent_taxonomy.md) defines five intent mask positions. The derived release preserves original pilot text, source provenance, fixture results and task associations. The legacy examples below document the original pilot format. The MVP release normalizes to character-aligned text using one original half-open range per normalized code point. It stores auxiliary spans as evidence with no BIO target. The 11 canonical entity types remain applicable, including task/context references and ordinal choices needed for transfer and resource resolution. Generic identifier candidates, IBAN, date, time and safe operation references remain documented auxiliary evidence. No auxiliary type becomes an output class.

MiniLM's fast tokenizer receives normalized text. The projector maps each piece's character offset to the corresponding canonical token. It rejects projections across annotation token boundaries and skips whitespace-only pieces. The first substantial piece carries the token's label. Specials, auxiliary evidence, padding and continuations use -100. The training pipeline checks every supervised entity token before training and keeps the corpus tokenizer-independent.

## Active v0.4 implementation contract

The executable training and inference code is authoritative for the active release:

- The intent head has exactly five outputs, ordered as `BALANCE_INQUIRY`, `CARD_TO_CARD_TRANSFER`, `ACCOUNT_TO_ACCOUNT_TRANSFER`, `BANKING_QUESTION`, `ACCOUNT_CARD_INQUIRY`.
- `intent_supervision_mask` must contain exactly five binary values in that order.
- The active canonical BIO inventory is `O` plus B/I tags for the 11 entity types in `prepare.ENTITIES`.
- The active `alignment` format is one `[original_start, original_end]` pair per normalized code point.
- New v0.4 rows use only the active canonical entity types. Auxiliary historical entity types remain in older source records and are not introduced by this release.
- A transfer request is labeled with its specific card-to-card or account-to-account output. The legacy `MONEY_TRANSFER` examples below are historical and are not active v0.4 labels.

## Turn schema

Use versioned JSONL with one object per user text turn. Sample IDs are unique within a dataset release and stable across annotation revisions. Turn IDs increase within each conversation. The split manifest supplies split and group assignment.

| Field | Type and use |
|---|---|
| `schema_version`, `sample_id`, `conversation_id`, `turn_id` | Schema version string, stable sample/conversation IDs and integer turn index. |
| `original_text`, `normalized_text`, `alignment` | Text pair and monotonic original-to-normalized code-point spans. |
| `intent_labels`, `intent_supervision_mask` | Canonical positive IDs and a 5-element 0/1 mask in the active five-capability order from `tools/niusha_mvp/prepare.py`. Masked classes are ignored. Custom verified, fully adjudicated turns supervise all positions. Unresolved/OOD turns without eligible intent supervise none. |
| `token_labels` | Ordered normalized token spans and annotation BIO tags. Project aliases and mask auxiliary spans, non-target subwords and unresolved supervision. |
| `entity_spans` | Entity IDs, types, original and normalized spans. IDs are unique within a record and qualified by sample ID elsewhere. |
| `raw_entities`, `normalized_entities` | ID-keyed literal text and parsed evidence, respectively. Normalized evidence is advisory. |
| `validation_status` | ID-keyed objects with status NOT_CHECKED, VALID, INVALID or UNRESOLVED and validated fixture value or null. Fixtures independently establish values. A valid parsed amount is not a verified transfer. |
| `task_associations` | Deterministic parser targets with candidate ID, intent, source span, entity IDs, order, dependencies and optional scoped task reference or supported typed condition. |
| `dialogue_annotations` | Expected outcome, OOD status and prior task/turn/slot references. Carried values live here outside BIO. Structured events use separate replay fixtures. |
| `operation_outcome` | Null unless the fixture supplies a separately typed expected mock banking result for this turn. See below. |
| `source_provenance` | Dataset ID, release/revision, authored origin and family for custom data. External provenance uses dataset ID, Hub revision, original split, row ID and source intent. Retain original source records separately. |
| `annotation_status` | DRAFT, VERIFIED or REJECTED. Record reviewer and revision history in the annotation ledger. Only reviewed VERIFIED rows enter manifests. |

Offsets are half-open Unicode code-point indices. In the active v0.4 implementation, `alignment` contains one `[original_start, original_end]` half-open range for each normalized code point, as returned by `prepare.normalize`. Do not use the older four-field run-length representation for v0.4. Use BIO on explicit spans only. Align each encoder's subwords using offsets, supervise the first subword, assign `-100` to continuations and special/padding tokens, and reconstruct original spans. Reject orphan I tags and token/span mismatches. External rows provide no supervised BIO tokens.

Separate raw evidence, normalized values, validated values and carried values. For money use an exact decimal string and IRR/TOMAN or null. Require an established unit and independently verify exact conversion, positive integer IRR and approved bounds. The synthetic convention is 1 Toman = 10 IRR. Never infer a missing or conflicting unit. Ownership, eligibility and authorization are independently checked at runtime.

## Entity inventory and projection

Use one span label per token. For overlapping identifiers, write the most specific contextual role as BIO and retain identifier format as normalized metadata. Keep ungrounded spans or unsupported evidence in auxiliary fields when needed for error analysis. The annotation aliases project to the architecture vocabulary below.

| Annotation | Treatment |
|---|---|
| AMOUNT | Numeric expression excluding the currency word. Preserve the original wording. |
| CURRENCY_UNIT | Project to canonical CURRENCY. Preserve explicit Rial or Toman evidence. |
| RECIPIENT | Name or alias candidate. Project to RECIPIENT_NAME. Resolve authorized history independently. |
| CARD_NUMBER, ACCOUNT_NUMBER | Identifier-format evidence. Project to SOURCE_CARD/DESTINATION_CARD or SOURCE_ACCOUNT/DESTINATION_ACCOUNT when explicit. Hold unresolved roles for clarification or mask the role target. |
| SOURCE_ACCOUNT, SOURCE_CARD | Explicit source roles. Use existing DESTINATION_ACCOUNT and DESTINATION_CARD for destination roles. |
| TRANSFER_METHOD | Explicit approved rail or unsupported method evidence. |
| IBAN, DATE, TIME | Auxiliary evidence for unsupported rails, scheduling or ambiguous references. Exclude from initial neural projection unless approved. No new banking action results. |
| TRANSACTION_REFERENCE | Safe textual reference for the existing authorized operation-status path. Keep as auxiliary evidence pending final taxonomy and reference policy. |
| CONTEXT_REFERENCE, TASK_REFERENCE, ORDINAL | Existing contextual evidence. Tag explicit text such as «همون حساب» and use the separate context reference to represent its resolution. |

Keep task and dialogue annotations separate from the two neural targets. Task candidates carry candidate_id, intent, source span, entity IDs, requested order and `depends_on` references using REQUIRES_SUCCESS only when success is required. Simple sequence uses order alone. Also allow typed conditions already defined in the NLU design and scoped prior-task references. Validate acyclicity and task/entity references. `context_refs` records prior turn, task and slot or control scope, with carried values only where applicable. `expected_dialogue` is a fixture assertion, with expected outcome and optional task state or correction effects. It cannot authorize execution. Separate fixture-backed runtime assertions from annotator observations. [NLU contracts](../architecture/nlu_engine_design.md) · [Dialogue contracts](../architecture/dialogue_engine_design.md) · [Dataset strategy](dataset_strategy.md)

## Entity annotation dictionary

Each row ID X uses B-X and I-X in the annotation layer. Use B for the first token and I for remaining tokens of the same span. Project aliases to the approved BIO vocabulary as described above. Auxiliary fields are masked from neural supervision. All rows use source and normalized half-open spans. Include only the literal evidence, applying the alignment rules above even when digits, whitespace or punctuation change.

| ID | Value type | Persian / English evidence | Normalization and validation |
|---|---|---|---|
| AMOUNT | Exact decimal string, unit enum or null | «۲۵۰ هزار» / "250 thousand" | Parse digits, separators and scale words exactly. Validate positive bounded integer IRR after explicit unit resolution. |
| CURRENCY_UNIT | IRR or TOMAN | «ریال»، «تومن» / Rial, Toman | Map recognized variants to enum. Clarify absence or conflict. |
| RECIPIENT | Alias string | «رضا» / Reza | Normalize spelling and spaces. Resolve only against scoped eligible history and clarify multiple matches. |
| CARD_NUMBER | Digit string | «شماره کارت …» / card number | Fold digits and permitted separators, retain leading zeros. Check syntax and resolve ownership and eligibility through the authoritative service. |
| ACCOUNT_NUMBER | String | «شماره حساب …» / account number | Fold digit forms and permitted separators, preserve leading zeros. Validate against the fixture contract and eligible authoritative account. |
| IBAN | Auxiliary string | «شبا»، «آیبان» / IBAN | Fold digits, uppercase Latin prefix, strip allowed separators. Classify as unsupported rail evidence. A mention alone is not an identifier. |
| SOURCE_ACCOUNT | Identifier or contextual alias | «از حساب الف» / from account A | Tag the identifier or alias. Resolve uniqueness, ownership and eligibility independently. |
| SOURCE_CARD | Identifier or contextual alias | «از کارت الف» / from card A | Tag the identifier or alias. Resolve eligibility, ownership and backing account independently. |
| TRANSFER_METHOD | Method enum or unresolved evidence | «کارت‌به‌کارت»، «حساب‌به‌حساب» / card-to-card, account-to-account | Normalize supported phrases. Keep unsupported/conflicting methods separate and clarify ambiguity. |
| DATE | Auxiliary string or exact calendar date | «فردا»، «۱۴۰۵/۰۹/۰۶» / tomorrow, date | Keep relative evidence unless anchored by a fixture clock and calendar. Validate dates without enabling scheduling. |
| TIME | Auxiliary string or local clock time | «ساعت ۳» / 3 p.m. | Normalize digits and explicit clock components. Preserve ambiguous half-day or timezone as unresolved. |
| TRANSACTION_REFERENCE | Opaque safe reference string | «کد پیگیری نمونه» / operation reference | Preserve significant case and characters. Verify format and authorized operation binding. |
| DESTINATION_ACCOUNT, DESTINATION_CARD | Identifier or contextual alias | «به حساب ب»، «به کارت ب» / to account B, to card B | Apply corresponding identifier checks and resolve the target independently. Enforce same-underlying-account rejection. |
| CONTEXT_REFERENCE, TASK_REFERENCE, ORDINAL | Reference phrase or ordinal integer | «همون حساب»، «کار قبلی»، «دومی» / same account, previous task, second | Normalize reference text or exact ordinal. Resolve only against current authorized dialogue state. |

## Ten draft examples

> Historical-format warning: the examples in this section document earlier annotation iterations. Some use the legacy `MONEY_TRANSFER` label and an 11-position intent mask. They are not valid active v0.4 training records; use the five-output contract above.

Each block is one illustrative JSON record. The context-dependent examples reference a synthetic prior-turn fixture. They illustrate annotation and remain outside training manifests.

### 1. Balance inquiry

```json
{
  "schema_version": "0.1.2",
  "sample_id": "demo-1-turn-1",
  "conversation_id": "demo-1",
  "turn_id": 1,
  "original_text": "موجودی حساب الف رو بگو",
  "normalized_text": "موجودی حساب الف رو بگو",
  "alignment": [[0,22,0,22]],
  "intent_labels": ["BALANCE_INQUIRY"],
  "intent_supervision_mask": [1,1,1,1,1,1,1,1,1,1,1],
  "token_labels": [{"span":[0,6],"bio":"O"},{"span":[7,11],"bio":"O"},{"span":[12,15],"bio":"B-SOURCE_ACCOUNT"},{"span":[16,18],"bio":"O"},{"span":[19,22],"bio":"O"}],
  "entity_spans": [{"id":"e1-1","type":"SOURCE_ACCOUNT","original_span":[12,15],"normalized_span":[12,15]}],
  "raw_entities": {"e1-1":"الف"},
  "normalized_entities": {"e1-1":"الف"},
  "validation_status": {"e1-1":{"status":"NOT_CHECKED","validated_value":null}},
  "task_associations": [{"candidate_id":"t1","intent":"BALANCE_INQUIRY","source_span":[0,22],"entity_ids":["e1-1"],"requested_order":1,"depends_on":[],"referenced_task_id":null}],
  "dialogue_annotations": {"outcome":"AUTHORITATIVE_BALANCE_LOOKUP","ood":"IN_DOMAIN","context_refs":[]},
  "operation_outcome": null,
  "source_provenance": {"source":"niusha_custom","origin":"documentation_example","family":"demo-1","release":"draft-examples-0.1.1"},
  "annotation_status": "DRAFT"
}
```

### 2. Card-to-card transfer

```json
{
  "schema_version": "0.1.2",
  "sample_id": "demo-2-turn-1",
  "conversation_id": "demo-2",
  "turn_id": 1,
  "original_text": "کارت‌به‌کارت از کارت الف به کارت ب ۲۵۰۰۰ ریال بفرست",
  "normalized_text": "کارت‌به‌کارت از کارت الف به کارت ب 25000 ریال بفرست",
  "alignment": [[0,51,0,51]],
  "intent_labels": ["MONEY_TRANSFER"],
  "intent_supervision_mask": [1,1,1,1,1,1,1,1,1,1,1],
  "token_labels": [{"span":[0,12],"bio":"B-TRANSFER_METHOD"},{"span":[13,15],"bio":"O"},{"span":[16,20],"bio":"O"},{"span":[21,24],"bio":"B-SOURCE_CARD"},{"span":[25,27],"bio":"O"},{"span":[28,32],"bio":"O"},{"span":[33,34],"bio":"B-DESTINATION_CARD"},{"span":[35,40],"bio":"B-AMOUNT"},{"span":[41,45],"bio":"B-CURRENCY_UNIT"},{"span":[46,51],"bio":"O"}],
  "entity_spans": [{"id":"e2-1","type":"TRANSFER_METHOD","original_span":[0,12],"normalized_span":[0,12]},{"id":"e2-2","type":"SOURCE_CARD","original_span":[21,24],"normalized_span":[21,24]},{"id":"e2-3","type":"DESTINATION_CARD","original_span":[33,34],"normalized_span":[33,34]},{"id":"e2-4","type":"AMOUNT","original_span":[35,40],"normalized_span":[35,40]},{"id":"e2-5","type":"CURRENCY_UNIT","original_span":[41,45],"normalized_span":[41,45]}],
  "raw_entities": {"e2-1":"کارت‌به‌کارت","e2-2":"الف","e2-3":"ب","e2-4":"۲۵۰۰۰","e2-5":"ریال"},
  "normalized_entities": {"e2-1":"CARD_TO_CARD","e2-2":"الف","e2-3":"ب","e2-4":{"decimal":"25000","unit":"IRR"},"e2-5":"IRR"},
  "validation_status": {"e2-1":{"status":"NOT_CHECKED","validated_value":null},"e2-2":{"status":"NOT_CHECKED","validated_value":null},"e2-3":{"status":"NOT_CHECKED","validated_value":null},"e2-4":{"status":"VALID","validated_value":{"amount_irr":25000}},"e2-5":{"status":"NOT_CHECKED","validated_value":null}},
  "task_associations": [{"candidate_id":"t1","intent":"MONEY_TRANSFER","source_span":[0,51],"entity_ids":["e2-1","e2-2","e2-3","e2-4","e2-5"],"requested_order":1,"depends_on":[],"referenced_task_id":null}],
  "dialogue_annotations": {"outcome":"PREPARE_AND_REQUEST_CONFIRMATION","ood":"IN_DOMAIN","context_refs":[]},
  "operation_outcome": null,
  "source_provenance": {"source":"niusha_custom","origin":"documentation_example","family":"demo-2","release":"draft-examples-0.1.1"},
  "annotation_status": "DRAFT"
}
```

### 3. Account-to-account transfer

```json
{
  "schema_version": "0.1.2",
  "sample_id": "demo-3-turn-1",
  "conversation_id": "demo-3",
  "turn_id": 1,
  "original_text": "حساب‌به‌حساب از حساب ج به حساب د ٣٠٠٠ تومان بفرست",
  "normalized_text": "حساب‌به‌حساب از حساب ج به حساب د 3000 تومان بفرست",
  "alignment": [[0,49,0,49]],
  "intent_labels": ["MONEY_TRANSFER"],
  "intent_supervision_mask": [1,1,1,1,1,1,1,1,1,1,1],
  "token_labels": [{"span":[0,12],"bio":"B-TRANSFER_METHOD"},{"span":[13,15],"bio":"O"},{"span":[16,20],"bio":"O"},{"span":[21,22],"bio":"B-SOURCE_ACCOUNT"},{"span":[23,25],"bio":"O"},{"span":[26,30],"bio":"O"},{"span":[31,32],"bio":"B-DESTINATION_ACCOUNT"},{"span":[33,37],"bio":"B-AMOUNT"},{"span":[38,43],"bio":"B-CURRENCY_UNIT"},{"span":[44,49],"bio":"O"}],
  "entity_spans": [{"id":"e3-1","type":"TRANSFER_METHOD","original_span":[0,12],"normalized_span":[0,12]},{"id":"e3-2","type":"SOURCE_ACCOUNT","original_span":[21,22],"normalized_span":[21,22]},{"id":"e3-3","type":"DESTINATION_ACCOUNT","original_span":[31,32],"normalized_span":[31,32]},{"id":"e3-4","type":"AMOUNT","original_span":[33,37],"normalized_span":[33,37]},{"id":"e3-5","type":"CURRENCY_UNIT","original_span":[38,43],"normalized_span":[38,43]}],
  "raw_entities": {"e3-1":"حساب‌به‌حساب","e3-2":"ج","e3-3":"د","e3-4":"٣٠٠٠","e3-5":"تومان"},
  "normalized_entities": {"e3-1":"ACCOUNT_TO_ACCOUNT","e3-2":"ج","e3-3":"د","e3-4":{"decimal":"3000","unit":"TOMAN"},"e3-5":"TOMAN"},
  "validation_status": {"e3-1":{"status":"NOT_CHECKED","validated_value":null},"e3-2":{"status":"NOT_CHECKED","validated_value":null},"e3-3":{"status":"NOT_CHECKED","validated_value":null},"e3-4":{"status":"VALID","validated_value":{"amount_irr":30000}},"e3-5":{"status":"NOT_CHECKED","validated_value":null}},
  "task_associations": [{"candidate_id":"t1","intent":"MONEY_TRANSFER","source_span":[0,49],"entity_ids":["e3-1","e3-2","e3-3","e3-4","e3-5"],"requested_order":1,"depends_on":[],"referenced_task_id":null}],
  "dialogue_annotations": {"outcome":"PREPARE_AND_REQUEST_CONFIRMATION","ood":"IN_DOMAIN","context_refs":[]},
  "operation_outcome": null,
  "source_provenance": {"source":"niusha_custom","origin":"documentation_example","family":"demo-3","release":"draft-examples-0.1.1"},
  "annotation_status": "DRAFT"
}
```

### 4. Ambiguous amount

```json
{
  "schema_version": "0.1.2",
  "sample_id": "demo-4-turn-1",
  "conversation_id": "demo-4",
  "turn_id": 1,
  "original_text": "کارت‌به‌کارت از الف به ب ۵۰۰ بفرست",
  "normalized_text": "کارت‌به‌کارت از الف به ب 500 بفرست",
  "alignment": [[0,34,0,34]],
  "intent_labels": ["MONEY_TRANSFER"],
  "intent_supervision_mask": [1,1,1,1,1,1,1,1,1,1,1],
  "token_labels": [{"span":[0,12],"bio":"B-TRANSFER_METHOD"},{"span":[13,15],"bio":"O"},{"span":[16,19],"bio":"B-SOURCE_CARD"},{"span":[20,22],"bio":"O"},{"span":[23,24],"bio":"B-DESTINATION_CARD"},{"span":[25,28],"bio":"B-AMOUNT"},{"span":[29,34],"bio":"O"}],
  "entity_spans": [{"id":"e4-1","type":"TRANSFER_METHOD","original_span":[0,12],"normalized_span":[0,12]},{"id":"e4-2","type":"SOURCE_CARD","original_span":[16,19],"normalized_span":[16,19]},{"id":"e4-3","type":"DESTINATION_CARD","original_span":[23,24],"normalized_span":[23,24]},{"id":"e4-4","type":"AMOUNT","original_span":[25,28],"normalized_span":[25,28]}],
  "raw_entities": {"e4-1":"کارت‌به‌کارت","e4-2":"الف","e4-3":"ب","e4-4":"۵۰۰"},
  "normalized_entities": {"e4-1":"CARD_TO_CARD","e4-2":"الف","e4-3":"ب","e4-4":{"decimal":"500","unit":null}},
  "validation_status": {"e4-1":{"status":"NOT_CHECKED","validated_value":null},"e4-2":{"status":"NOT_CHECKED","validated_value":null},"e4-3":{"status":"NOT_CHECKED","validated_value":null},"e4-4":{"status":"UNRESOLVED","validated_value":null}},
  "task_associations": [{"candidate_id":"t1","intent":"MONEY_TRANSFER","source_span":[0,34],"entity_ids":["e4-1","e4-2","e4-3","e4-4"],"requested_order":1,"depends_on":[],"referenced_task_id":null}],
  "dialogue_annotations": {"outcome":"CLARIFY_CURRENCY","ood":"IN_DOMAIN","context_refs":[]},
  "operation_outcome": null,
  "source_provenance": {"source":"niusha_custom","origin":"documentation_example","family":"demo-4","release":"draft-examples-0.1.1"},
  "annotation_status": "DRAFT"
}
```

### 5. Compound intent

```json
{
  "schema_version": "0.1.2",
  "sample_id": "demo-5-turn-1",
  "conversation_id": "demo-5",
  "turn_id": 1,
  "original_text": "اول موجودی حساب الف رو بگو اگر موفق شد حساب‌به‌حساب از الف به ب ۱۰۰ ریال بفرست",
  "normalized_text": "اول موجودی حساب الف رو بگو اگر موفق شد حساب‌به‌حساب از الف به ب 100 ریال بفرست",
  "alignment": [[0,78,0,78]],
  "intent_labels": ["BALANCE_INQUIRY","MONEY_TRANSFER"],
  "intent_supervision_mask": [1,1,1,1,1,1,1,1,1,1,1],
  "token_labels": [{"span":[0,3],"bio":"O"},{"span":[4,10],"bio":"O"},{"span":[11,15],"bio":"O"},{"span":[16,19],"bio":"B-SOURCE_ACCOUNT"},{"span":[20,22],"bio":"O"},{"span":[23,26],"bio":"O"},{"span":[27,30],"bio":"O"},{"span":[31,35],"bio":"O"},{"span":[36,38],"bio":"O"},{"span":[39,51],"bio":"B-TRANSFER_METHOD"},{"span":[52,54],"bio":"O"},{"span":[55,58],"bio":"B-SOURCE_ACCOUNT"},{"span":[59,61],"bio":"O"},{"span":[62,63],"bio":"B-DESTINATION_ACCOUNT"},{"span":[64,67],"bio":"B-AMOUNT"},{"span":[68,72],"bio":"B-CURRENCY_UNIT"},{"span":[73,78],"bio":"O"}],
  "entity_spans": [{"id":"e5-1","type":"SOURCE_ACCOUNT","original_span":[16,19],"normalized_span":[16,19]},{"id":"e5-2","type":"TRANSFER_METHOD","original_span":[39,51],"normalized_span":[39,51]},{"id":"e5-3","type":"SOURCE_ACCOUNT","original_span":[55,58],"normalized_span":[55,58]},{"id":"e5-4","type":"DESTINATION_ACCOUNT","original_span":[62,63],"normalized_span":[62,63]},{"id":"e5-5","type":"AMOUNT","original_span":[64,67],"normalized_span":[64,67]},{"id":"e5-6","type":"CURRENCY_UNIT","original_span":[68,72],"normalized_span":[68,72]}],
  "raw_entities": {"e5-1":"الف","e5-2":"حساب‌به‌حساب","e5-3":"الف","e5-4":"ب","e5-5":"۱۰۰","e5-6":"ریال"},
  "normalized_entities": {"e5-1":"الف","e5-2":"ACCOUNT_TO_ACCOUNT","e5-3":"الف","e5-4":"ب","e5-5":{"decimal":"100","unit":"IRR"},"e5-6":"IRR"},
  "validation_status": {"e5-1":{"status":"NOT_CHECKED","validated_value":null},"e5-2":{"status":"NOT_CHECKED","validated_value":null},"e5-3":{"status":"NOT_CHECKED","validated_value":null},"e5-4":{"status":"NOT_CHECKED","validated_value":null},"e5-5":{"status":"VALID","validated_value":{"amount_irr":100}},"e5-6":{"status":"NOT_CHECKED","validated_value":null}},
  "task_associations": [{"candidate_id":"t1","intent":"BALANCE_INQUIRY","source_span":[0,26],"entity_ids":["e5-1"],"requested_order":1,"depends_on":[],"referenced_task_id":null},{"candidate_id":"t2","intent":"MONEY_TRANSFER","source_span":[39,78],"entity_ids":["e5-2","e5-3","e5-4","e5-5","e5-6"],"requested_order":2,"depends_on":[{"kind":"REQUIRES_SUCCESS","predecessor_candidate_id":"t1"}],"referenced_task_id":null}],
  "dialogue_annotations": {"outcome":"BALANCE_THEN_COLLECT_TRANSFER_GATES","ood":"IN_DOMAIN","context_refs":[]},
  "operation_outcome": null,
  "source_provenance": {"source":"niusha_custom","origin":"documentation_example","family":"demo-5","release":"draft-examples-0.1.1"},
  "annotation_status": "DRAFT"
}
```

### 6. Context carryover

```json
{
  "schema_version": "0.1.2",
  "sample_id": "demo-6-turn-2",
  "conversation_id": "demo-6",
  "turn_id": 2,
  "original_text": "از همون حساب به حساب ب ۱۰۰ ریال منتقل کن",
  "normalized_text": "از همون حساب به حساب ب 100 ریال منتقل کن",
  "alignment": [[0,40,0,40]],
  "intent_labels": ["MONEY_TRANSFER"],
  "intent_supervision_mask": [1,1,1,1,1,1,1,1,1,1,1],
  "token_labels": [{"span":[0,2],"bio":"O"},{"span":[3,7],"bio":"B-CONTEXT_REFERENCE"},{"span":[8,12],"bio":"I-CONTEXT_REFERENCE"},{"span":[13,15],"bio":"O"},{"span":[16,20],"bio":"O"},{"span":[21,22],"bio":"B-DESTINATION_ACCOUNT"},{"span":[23,26],"bio":"B-AMOUNT"},{"span":[27,31],"bio":"B-CURRENCY_UNIT"},{"span":[32,37],"bio":"O"},{"span":[38,40],"bio":"O"}],
  "entity_spans": [{"id":"e6-4","type":"CONTEXT_REFERENCE","original_span":[3,12],"normalized_span":[3,12]},{"id":"e6-1","type":"DESTINATION_ACCOUNT","original_span":[21,22],"normalized_span":[21,22]},{"id":"e6-2","type":"AMOUNT","original_span":[23,26],"normalized_span":[23,26]},{"id":"e6-3","type":"CURRENCY_UNIT","original_span":[27,31],"normalized_span":[27,31]}],
  "raw_entities": {"e6-4":"همون حساب","e6-1":"ب","e6-2":"۱۰۰","e6-3":"ریال"},
  "normalized_entities": {"e6-4":"همون حساب","e6-1":"ب","e6-2":{"decimal":"100","unit":"IRR"},"e6-3":"IRR"},
  "validation_status": {"e6-4":{"status":"NOT_CHECKED","validated_value":null},"e6-1":{"status":"NOT_CHECKED","validated_value":null},"e6-2":{"status":"VALID","validated_value":{"amount_irr":100}},"e6-3":{"status":"NOT_CHECKED","validated_value":null}},
  "task_associations": [{"candidate_id":"t1","intent":"MONEY_TRANSFER","source_span":[0,40],"entity_ids":["e6-4","e6-1","e6-2","e6-3"],"requested_order":1,"depends_on":[],"referenced_task_id":null}],
  "dialogue_annotations": {"outcome":"RESOLVE_CARRIED_SOURCE_ASK_METHOD","ood":"IN_DOMAIN","context_refs":[{"prior_turn_id":1,"task_id":"fixture-task","slot":"SOURCE_ACCOUNT","prior_state":"COMPLETED","carried":{"fixture_account_id":"synthetic-account-A"}}]},
  "operation_outcome": null,
  "source_provenance": {"source":"niusha_custom","origin":"documentation_example","family":"demo-6","release":"draft-examples-0.1.1"},
  "annotation_status": "DRAFT"
}
```

### 7. Slot correction

```json
{
  "schema_version": "0.1.2",
  "sample_id": "demo-7-turn-2",
  "conversation_id": "demo-7",
  "turn_id": 2,
  "original_text": "مبلغش رو ۲۰۰ تومان کن",
  "normalized_text": "مبلغش رو 200 تومان کن",
  "alignment": [[0,21,0,21]],
  "intent_labels": ["CORRECT_INFORMATION"],
  "intent_supervision_mask": [1,1,1,1,1,1,1,1,1,1,1],
  "token_labels": [{"span":[0,5],"bio":"O"},{"span":[6,8],"bio":"O"},{"span":[9,12],"bio":"B-AMOUNT"},{"span":[13,18],"bio":"B-CURRENCY_UNIT"},{"span":[19,21],"bio":"O"}],
  "entity_spans": [{"id":"e7-1","type":"AMOUNT","original_span":[9,12],"normalized_span":[9,12]},{"id":"e7-2","type":"CURRENCY_UNIT","original_span":[13,18],"normalized_span":[13,18]}],
  "raw_entities": {"e7-1":"۲۰۰","e7-2":"تومان"},
  "normalized_entities": {"e7-1":{"decimal":"200","unit":"TOMAN"},"e7-2":"TOMAN"},
  "validation_status": {"e7-1":{"status":"VALID","validated_value":{"amount_irr":2000}},"e7-2":{"status":"NOT_CHECKED","validated_value":null}},
  "task_associations": [{"candidate_id":"t1","intent":"CORRECT_INFORMATION","source_span":[0,21],"entity_ids":["e7-1","e7-2"],"requested_order":1,"depends_on":[],"referenced_task_id":"fixture-task"}],
  "dialogue_annotations": {"outcome":"INVALIDATE_GATES_AND_REQUEST_NEW_CONFIRMATION","ood":"IN_DOMAIN","context_refs":[{"prior_turn_id":1,"task_id":"fixture-task","slot":"AMOUNT","prior_state":"AWAITING_AUTHORIZATION","carried":null}]},
  "operation_outcome": null,
  "source_provenance": {"source":"niusha_custom","origin":"documentation_example","family":"demo-7","release":"draft-examples-0.1.1"},
  "annotation_status": "DRAFT"
}
```

### 8. Task cancellation

```json
{
  "schema_version": "0.1.2",
  "sample_id": "demo-8-turn-2",
  "conversation_id": "demo-8",
  "turn_id": 2,
  "original_text": "لغوش کن",
  "normalized_text": "لغوش کن",
  "alignment": [[0,7,0,7]],
  "intent_labels": ["CANCEL_TASK"],
  "intent_supervision_mask": [1,1,1,1,1,1,1,1,1,1,1],
  "token_labels": [{"span":[0,4],"bio":"O"},{"span":[5,7],"bio":"O"}],
  "entity_spans": [],
  "raw_entities": {},
  "normalized_entities": {},
  "validation_status": {},
  "task_associations": [{"candidate_id":"t1","intent":"CANCEL_TASK","source_span":[0,7],"entity_ids":[],"requested_order":1,"depends_on":[],"referenced_task_id":"fixture-task"}],
  "dialogue_annotations": {"outcome":"REQUEST_AUTHORITATIVE_CANCELLATION","ood":"IN_DOMAIN","context_refs":[{"prior_turn_id":1,"task_id":"fixture-task","slot":null,"prior_state":"AWAITING_AUTHORIZATION","carried":null}]},
  "operation_outcome": null,
  "source_provenance": {"source":"niusha_custom","origin":"documentation_example","family":"demo-8","release":"draft-examples-0.1.1"},
  "annotation_status": "DRAFT"
}
```

### 9. Unsupported request

```json
{
  "schema_version": "0.1.2",
  "sample_id": "demo-9-turn-1",
  "conversation_id": "demo-9",
  "turn_id": 1,
  "original_text": "با آیبان پول بفرست",
  "normalized_text": "با آیبان پول بفرست",
  "alignment": [[0,18,0,18]],
  "intent_labels": ["UNSUPPORTED"],
  "intent_supervision_mask": [1,1,1,1,1,1,1,1,1,1,1],
  "token_labels": [{"span":[0,2],"bio":"O"},{"span":[3,8],"bio":"B-IBAN"},{"span":[9,12],"bio":"O"},{"span":[13,18],"bio":"O"}],
  "entity_spans": [{"id":"e9-1","type":"IBAN","original_span":[3,8],"normalized_span":[3,8]}],
  "raw_entities": {"e9-1":"آیبان"},
  "normalized_entities": {"e9-1":"آیبان"},
  "validation_status": {"e9-1":{"status":"NOT_CHECKED","validated_value":null}},
  "task_associations": [],
  "dialogue_annotations": {"outcome":"UNSUPPORTED_RAIL","ood":"IN_DOMAIN","context_refs":[]},
  "operation_outcome": null,
  "source_provenance": {"source":"niusha_custom","origin":"documentation_example","family":"demo-9","release":"draft-examples-0.1.1"},
  "annotation_status": "DRAFT"
}
```

### 10. Out-of-domain request

```json
{
  "schema_version": "0.1.2",
  "sample_id": "demo-10-turn-1",
  "conversation_id": "demo-10",
  "turn_id": 1,
  "original_text": "فردا هوا چطوره",
  "normalized_text": "فردا هوا چطوره",
  "alignment": [[0,14,0,14]],
  "intent_labels": [],
  "intent_supervision_mask": [0,0,0,0,0,0,0,0,0,0,0],
  "token_labels": [{"span":[0,4],"bio":"O"},{"span":[5,8],"bio":"O"},{"span":[9,14],"bio":"O"}],
  "entity_spans": [],
  "raw_entities": {},
  "normalized_entities": {},
  "validation_status": {},
  "task_associations": [],
  "dialogue_annotations": {"outcome":"OUT_OF_DOMAIN","ood":"OUT_OF_DOMAIN","context_refs":[]},
  "operation_outcome": null,
  "source_provenance": {"source":"niusha_custom","origin":"documentation_example","family":"demo-10","release":"draft-examples-0.1.1"},
  "annotation_status": "DRAFT"
}
```


## Authoritative entity inventory

The dictionary above contains **17 annotation types**. Eleven have a neural projection, including two aliases. Six are auxiliary types whose tokens carry no neural loss unless explicit contextual role evidence supports a role label. The earlier count of 28 has no matching inventory in the existing documents. BIO tag variants, values, and dialogue references are distinct from entity types.

| Role | Inventory |
|---|---|
| Canonical neural types, 11 | AMOUNT, CURRENCY, RECIPIENT_NAME, SOURCE_ACCOUNT, SOURCE_CARD, DESTINATION_ACCOUNT, DESTINATION_CARD, TRANSFER_METHOD, CONTEXT_REFERENCE, TASK_REFERENCE, ORDINAL |
| Annotation aliases for two of the 11 | CURRENCY_UNIT → CURRENCY, RECIPIENT → RECIPIENT_NAME |
| Auxiliary annotation types, 6 | CARD_NUMBER, ACCOUNT_NUMBER, IBAN, DATE, TIME, TRANSACTION_REFERENCE |
| Neural tag vocabulary | O plus B- and I- for each of the 11 canonical neural types (23 tags). The ignore index is outside this vocabulary. |
| Values and context | Exact money, normalized method enums, normalized identifiers, and fixture account IDs are values. Carried values appear in scoped dialogue context and do not create spans on the current turn. |

## Model-specific BIO projection

Keep original and normalized half-open Python Unicode code-point spans and alignment in the release. The annotation token boundaries and B/I sequences are independent of both model tokenizers. Before PyTorch token loss, project alias types to canonical names. Run each selected MiniLM or ParsBERT tokenizer separately on the same normalized text with offset mappings and special-token masks. Match each non-special piece to the unique annotation token that contains its offset. Take the first piece of each eligible annotation token, including O tokens. Copy that token's label ID and use `-100` for later pieces of the same token, special tokens, padding, auxiliary-only evidence, or masked supervision. Set `CrossEntropyLoss(ignore_index=-100)`. Omit the BIO loss for a batch with no eligible positions.

Offsets must refer to the string submitted to the tokenizer, including when it applies internal normalization. Check this using the pinned tokenizer's offset behavior. Quarantine ambiguous offsets or tokenizer pieces crossing annotation boundaries instead of shifting spans. Track truncation, and mask partially truncated entity spans. Decode and evaluate with the same boundary rules, then map predicted normalized spans back to original text. Exact checkpoint compatibility and real offsets remain model-preprocessing checks.

Illustration with original «تا ۲۵۰ ريال» and normalized «تا 250 ریال». Alignment is the per-normalized-code-point map `[[0,1],[1,2],[2,3],[3,4],[4,5],[5,6],[6,7],[7,8],[8,9],[9,10],[10,11]]`. Canonical annotation tokens are `[0,2):O`, `[3,6):B-AMOUNT`, `[7,11):B-CURRENCY`. The arrays below illustrate different possible segmentations. They are synthetic offset examples, with no claim about the pieces returned by either checkpoint.

| Encoder | Piece offsets including specials | Projected labels in order |
|---|---|---|
| Multilingual MiniLM | `(0,0) (0,2) (3,5) (5,6) (7,11) (0,0)` | `-100 O B-AMOUNT -100 B-CURRENCY -100` |
| ParsBERT | `(0,0) (0,2) (3,6) (7,9) (9,11) (0,0)` | `-100 O B-AMOUNT B-CURRENCY -100 -100` |

For a multi-token amount such as «هشت هزار», first pieces of the two annotation tokens carry B-AMOUNT and I-AMOUNT respectively. Each continuation piece carries `-100`.

## Operation outcome fixtures

Use `intent_labels` for utterance meaning, `task_associations` for parser candidates and scoped dependencies, `dialogue_annotations` for dialogue control, and `operation_outcome` for expected authoritative evidence. `CANCEL_TASK` is the canonical user intent. Operation metadata comes from an expected typed MCP/mock result. A request, acknowledgment, or user report cannot establish an effect. See the [banking contract](../architecture/banking_integration_design.md) and [durable states](../architecture/data_storage_design.md).

Each outcome has fixture and logical operation identifiers, detail revision, MCP tool, banking result status, nullable durable operation status, safe error code, and expected financial effect count (null when uncertain). An established successful *status lookup* can report a failed or cancelled operation. That result status describes the lookup. An unknown outcome has no established durable state or effect count. Cancellation needs authoritative committed evidence and zero effects. Capture confirmation, mock OTP verification and dispatch as separate fixture events without any raw OTP. Scoped lookup turns use an empty intent mask while their neural representation remains open.

### Expected result examples

#### Successful transfer

```json
{
  "operation_outcome": {
    "source": "expected_mock_banking_result",
    "fixture_id": "pilot-099-status_success",
    "operation_id": "pilot-099-t1-1-operation",
    "detail_revision": 1,
    "mcp_tool": "get_operation_status",
    "banking_result_status": "ESTABLISHED_SUCCESS",
    "durable_operation_status": "SUCCEEDED",
    "safe_error_code": null,
    "financial_effect_count": 1
  }
}
```

#### Failed transfer

```json
{
  "operation_outcome": {
    "source": "expected_mock_banking_result",
    "fixture_id": "pilot-100-status_failure",
    "operation_id": "pilot-100-t1-1-operation",
    "detail_revision": 1,
    "mcp_tool": "get_operation_status",
    "banking_result_status": "ESTABLISHED_SUCCESS",
    "durable_operation_status": "FAILED",
    "safe_error_code": "RESOURCE_UNAVAILABLE",
    "financial_effect_count": 0
  }
}
```

#### Reconciled cancellation

```json
{
  "operation_outcome": {
    "source": "expected_mock_banking_result",
    "fixture_id": "pilot-102-status_cancelled",
    "operation_id": "pilot-102-t1-1-operation",
    "detail_revision": 1,
    "mcp_tool": "get_operation_status",
    "banking_result_status": "ESTABLISHED_SUCCESS",
    "durable_operation_status": "CANCELLED",
    "safe_error_code": "OPERATION_CANCELLED",
    "financial_effect_count": 0
  }
}
```

#### Unknown transfer outcome

```json
{
  "operation_outcome": {
    "source": "expected_mock_banking_result",
    "fixture_id": "pilot-101-status_unknown",
    "operation_id": "pilot-101-t1-1-operation",
    "detail_revision": 1,
    "mcp_tool": "get_operation_status",
    "banking_result_status": "UNKNOWN_OUTCOME",
    "durable_operation_status": null,
    "safe_error_code": null,
    "financial_effect_count": null
  }
}
```

## Pilot provenance and context

Pilot annotations use release `pilot_v0.1`, annotation revision `0.1.2`, and Draft status. Provenance records Codex-assisted authoring, semantic review, and whether human review occurred. Context references point to earlier turns within the same conversation and distinguish an inherited value from literal evidence. The optional `expected_money_validation` assertion covers money assembled across turns. Parser control candidates carry a scoped prior task ID. Structured post-turn replay events are held in a separate fixture file.

## Continuation task metadata

Reviewed additions record style and groups A?D in provenance. Store gratitude outside intent supervision. Ground each distinct candidate in its clause with associated entities, requested order, required slots, typed expected operation, dependencies, and context refs. Preserve same-capability candidates separately. Leave ambiguous colloquial amounts and duplicate-name recipient evidence unresolved. The expected operation is a target for authorized orchestration. It cannot prove completion. Mock SMS and verifier fixtures contain symbolic structured events and no plaintext OTP.


## v0.4 training-status note

The v0.3 and v0.4 generated training rows currently retain `annotation_status: DRAFT`. The current `tools/niusha_mvp/train.py` loader reads every JSONL row and does not filter by `annotation_status`; the v0.4 PoC package therefore follows that existing behavior. The v0.4 additions are AI-authored and structurally checked, but have not received independent human review or independent second-model adjudication. They must not be described as human-verified or gold-standard data. The release report records this limitation explicitly.
