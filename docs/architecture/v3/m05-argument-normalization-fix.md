# M05: bounded tool argument normalization

## Evidence and scope

The supplied conversation export `02339e56922249cbaa893f72bbd301a4` records successful `list_accounts` followed by two `query_banking` rejections at `filter` with `model_type`. Raw rejected argument values were not retained, so the exact wire shape is unknown. The user's direct Semantic Query Lab test of the canonical GT filter succeeded (one savings account, 80,000,000 toman). This change repairs the agent/tool boundary rather than changing the semantic query engine. It does not claim to reproduce the unrecorded exact model output or to establish live-model acceptance.

## Design

- Backend-approved capabilities can supply an optional model-facing schema adapter and a lossless argument normalizer. Existing strict argument/result contracts and REST query validation remain the authority.
- The agent validates authorization before decoding or normalizing arguments. A single JSON-encoded argument object is supported for approved read-only capabilities. JSON is parsed without evaluation, with duplicate-key and non-finite-number rejection for decoded strings and bounded text, tree and numeric sizes.
- The semantic tool exposes `filter` as an explicit object with `field`, `op`, `value` and `children` rather than the top-level recursive Predicate/Group union. Nested groups remain supported; strict internal Pydantic validation enforces predicate/group exclusivity and semantics. Sort and period shapes are inline. This schema is guidance for native tool generation, not a replacement for validation.
- Decode JSON containers only at known structural positions. Unwrap a single filter in an array; wrap one sort object in an array. Accept ASCII case-equivalent operator/direction enums. Convert an exact, unsigned canonical ASCII decimal integer string only for a catalog-typed money or integer operand, preserving magnitude and field unit. Do not convert money units, interpret human-language amounts, coerce booleans/floats, guess AND/OR for multiple bare predicates, remove invalid filters, or accept unknown fields or scopes. Explicit canonical nulls retain the existing contract; encoded null cannot stand in for a supplied filter object.
- Strict proposed and resolved argument validation, reference ownership/expiry, result validation, fingerprints, atomic batch validation, read-only permissions and one bounded tool repair remain in effect. Model-driven repair is not proof of semantic equivalence to the user's intent; semantic validation remains a future milestone.
- Accepted calls record bounded `argument_normalization` metadata (paths, operation and types) in tool graph events. Rejected calls record stage, safe paths, error types, received types and normalization metadata where available. Raw rejected keys/values and private reasoning are not persisted. The existing graph node details and LLM Validation view expose the diagnostics without new UI dependencies.
- The prompt version is `m05-v3-argument-normalization`. The repair hint includes canonical filter/group examples. No scenario-based routing, storage changes, migrations, new dependencies or V2 changes.

## Verification

Baseline archive contents match the previously delivered M05 and M05 recovery ZIPs. Baseline: 432 passed, 13 skipped. Added 58 parameterized tests covering canonical, JSON-encoded and equivalent query shapes, nested groups, typed operands, malformed/ambiguous inputs, limits, authorization, foreign references, duplicate calls, atomic rejection, safe diagnostics, strict internal validation, and simulated native HTTP tool calls. Full `python -m pytest -q tests/v3 -p no:cacheprovider -rs`: 490 passed, 13 skipped. All skips require configured real PostgreSQL. `python -m compileall -q app/v3 tests/v3` passed. Native schema checked with JSON Schema Draft 2020-12 (including nested groups); no runtime dependency added. Live company Ollama, PostgreSQL and manual browser acceptance were not run here.

## Acceptance

Apply only on top of the previous M05 tool-call recovery patch. Restart using `python -m scripts.run_v3 --host 0.0.0.0 --port 8000`. Confirm prompt version in a new run export. Start a new conversation and ask for accounts, then accounts above fifty million toman, then another threshold (e.g. above ninety million toman), then recent salary-account transactions. Compare with direct canonical queries in the Semantic Query Lab. Verify that successful normalized proposals retain every filter, that invalid proposals never run, and that rejected proposals have safe received-type diagnostics. Do not mark M05 accepted until live tests pass.

Suggested commit after acceptance: `fix(v3): normalize native tool arguments before strict validation`.
