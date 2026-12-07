# State Architecture Redesign — Phase 1

Status: implemented first migration slice. Full snapshot/event-store migration is not complete.

## Architecture decisions

- Intelligence owns semantic interpretation, task selection and proposed parameter deltas. Backend owns state updates, identity resolution, dependency invalidation, banking rules, and authorization.
- Omitted or model-null parameters are not deletion requests. Explicit backend invalidation is different from omission. Every revision must preserve independent, unchanged parameters and their evidence.
- User intent, backend-derived execution data, current validation, and historical events must ultimately be represented separately. An operation is never authorized by a model proposal or a historical value alone.
- The current committed task revision history is append-only. Current state and the history projection are different views; the eventual storage layer should persist the snapshot and scoped events atomically without embedding an unbounded history in the snapshot.
- Conversation facts should be typed, traceable and owner-scoped. Current account identities may be reused through explicit contextual references; a historical balance is not proof of present funds. No automatic funding choice for an unrelated new operation.
- Do not enumerate alternative values for every parameter at each inference. Only generate choices for a question the workflow actually asks. Keep the existing revision-bound interaction contract for UI selections.
- Preserve one inference per accepted message. No text-specific rules in Backend.

## Phase 1 implementation

- `state_revision.merge_parameter_delta` is the shared deterministic merge primitive for all six business workflows. It validates that the delta addresses editable fields and that derived dependency declarations cannot invalidate editable fields. It preserves all omitted fields at this merge boundary.
- `BusinessTaskInput.parameter_values()` already excludes model nulls. This is retained; no public user-clearing operation is introduced yet.
- Remove the `alternatives` element from the logical/model-facing task context and from Inspector. Runtime no longer enumerates all choices for every editable field of every open task.
- Model context includes only the focused question's choice prefix (maximum 12; private numbers terminate the prefix) and total choice count. Full UI options remain in their current revision-bound `PendingInput`. Explicit structured interactions still use the existing binding and current bank eligibility checks. The request-local index is not durable memory.
- Existing `state_changes`, `TaskState` and `SessionState` serialization remain unchanged for compatibility. Storage already validates contiguous task revisions and append-only change prefixes. Existing `recent_references` is retained; no parallel memory store.

## Deferred migration (explicitly not implemented here)

1. Make accepted user parameters distinct from method-specific derived fields in the authoritative snapshot. Keep the original funding identity separate from the executable account/card representation. Do not lose intent when its current validation fails.
2. Replace individual workflow-level clears and transformations with a dependency/invalidation policy. Distinguish inactive/not-applicable, unresolved and invalid values, from an explicit user removal. Make resolution independent of unrelated business failures, including early amount-limit errors.
3. Extract the existing task revision log into a session-scoped append-only event interface and storage implementation. Preserve atomic publication, optimistic version checks, financial execution checkpoints and reconciliation. Provide a migration adapter before changing the serialized state format.
4. Extend grounded reference history into a typed, bounded conversation-facts projection with provenance and group ordering. Reuse the existing reference infrastructure. Implement history retrieval rather than unbounded model input, including explicit older references. No second inference by default.
5. Update all tool-specific evaluators, diagnostic projections, and compatibility tests before retiring the legacy `data` representation. Revalidate confirmation after material changes.

## Verification

Focused tests cover the shared merge for all six workflows, model nulls, invalid dependency declarations, focused-choice limits and privacy, append-only task revision history, retained evidence, and reissued confirmations. Previous balance, mixed-intent, cross-task reference and transfer revision regressions are run alongside these tests. The browser balance tests use Chromium and a scripted provider; live Ollama behavior still requires local testing. Old V2 tests from the earlier project archive are not a clean baseline because they refer to older contracts and optional dependencies; compare failures to the reconstructed baseline, not to an assumed all-green suite.
