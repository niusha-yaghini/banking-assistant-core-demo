# State Architecture Redesign — Phase 2: Canonical and Derived Parameters

Status: implemented logical parameter partition and authoritative transfer funding identity. The physical snapshot/event schema migration and generalized dependency engine remain future work.

## Decisions and invariants

- `TaskState.parameter_views()` partitions each of the six banking tools' existing data model into editable parameters and backend-derived parameters. A transfer method inferred by destination policy is classified as derived. Destination registration control is workflow state, not a user parameter.
- Inspector and diagnostic API projections expose the partition. The legacy `data` representation is retained in API responses and in persisted snapshots for migration compatibility. These diagnostic views are not persisted as a second source of truth or sent to Intelligence.
- A transfer's `source` is the accepted user reference. `funding_identity` binds that reference to the scoped banking resource ID, resource type and funding account ID. The independently resolved `resolved_source_account_id` and `resolved_source_card_id` describe the execution source. A source change invalidates both the identity and execution values; a rail change invalidates only rail-dependent execution and destination values.
- Funding resolution is centralized in `funding_resolution.py`. The same scoped resolver is used for early identity resolution and initial execution resolution. An unrelated amount validation failure cannot remove a resolved identity. Before preparation, recheck ownership, eligibility and account/card links against the current banking inventory. A linked resource may be selected only if there is established source evidence and the compatible counterpart is unique. An original specific card remains the selected card after a rail round trip, even if other cards share the same account.
- Preserve source evidence and accepted parameter history across method revisions. Do not synthesize new user evidence for a backend-derived execution source. For conditional transfers, retain the conservative explicit-source requirement when conversion would change the resource type. A blocked or missing original resource is not silently replaced. Existing confirmation, revision, financial execution, condition and privacy gates remain in force.
- Changing the registered destination identifier type no longer clears independent funding intent. The legacy incompatible-method clearing policy remains in place until the dependency-aware validity migration; this phase does not yet retain inactive user rail values in a separate validity model.
- Diagnostic export applies reference redaction to the new reference/identity fields. The model still receives the allowlisted compact context, not the new diagnostic partition or full funding record. One inference per accepted message remains the contract.

## Validation

- 80 focused tests pass: 10 new canonical parameter tests, 28 destination registration tests, 10 phase-one State tests, 8 method revision tests, 3 cross-task reference tests, 12 mixed-intent tests, 7 balance backend tests, and 2 Chromium tests. Existing method revision and destination registration tests now assert preservation of the original source and evidence rather than rewriting or clearing them. Financial outcomes and confirmation checks remain asserted.
- Browser tests cover aggregate balance rendering and the presence of the two new Inspector sections. The destination registration integration test covers a bound private input, changed identifier type, and subsequent preparation from the original funding account.
- The 131 remaining legacy tests yield 90 passed and the identical 41 pre-existing failing test cases from phase one. No new failure IDs in this subset. The old suite is not clean and must be reconciled before the final release checkpoint.
- Live Ollama behavior has not been tested; runtime tests use a scripted provider. No banking funds are transferred in the new revision tests.

## Next: Phase 3

Generalize dependency declarations and invalidation/validity semantics across all tools. Remove remaining workflow-specific destructive clears for changed scope, loan, recipient, and destination/method incompatibility where they represent retained user intent. Define active, inactive, unresolved, invalid, and explicitly removed states, including how a previously invalid value can become valid after its dependency changes. Keep user intent and derived execution state separate, and verify historical evidence and confirmation invalidation. Do not replace the storage schema or introduce a second memory system prematurely.
