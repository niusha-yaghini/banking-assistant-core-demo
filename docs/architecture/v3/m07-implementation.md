# M07 — State, Tasks & Memory

## Delivered behavior

ConversationState owns a versioned MemorySnapshot within the existing PostgreSQL JSONB state. Older snapshots default to empty memory. The agent loads the scoped snapshot at the beginning of a run; it does not infer financial facts from history. Historical identities are hints for fresh authorized banking reads, not financial evidence. Redis is not required.

The response renderer records the indices of rows actually displayed after selection, filtering, sorting and limiting. Successful responses can contribute scoped entity facts and ordered collections with source run/message/observation provenance. Semantic projections retain internal row identities for this purpose without exposing them in the displayed response or model preview. Capture need not be enabled.

`recall_conversation` supports FACTS, PRESENTATIONS, TASKS, NOTES and RESOLVE. Results are paginated. Resolution uses a 1-based ordinal or FIRST/LAST/SAME/PREVIOUS/NEXT, with an explicit collection/anchor or unambiguous accepted selection. Ambiguity is not guessed. Only resolved entity identities/aliases can be referenced in authorized read tools. Inline recall drops duplicate provenance fields; complete observations remain durable.

`propose_task_change` supports CREATE, REVISE, SUSPEND, WAIT, RESUME, COMPLETE and CANCEL. Existing task mutations require the expected task version; resume requires the checkpoint. Sparse SET/CLEAR/KEEP deltas preserve unspecified fields. Explicit goals and SET values must be grounded in exact spans of the current user request. Dependencies are scoped and acyclic. `propose_memory_note` stages explicit ADD/REMOVE of preferences, constraints or notes. These are conversation mutations, not bank actions. A single mutation may be staged per run. Terminal acceptance commits memory, task checkpoint, assistant response and run event atomically. Failed/cancelled runs do not commit staged changes.

## Interfaces and operational boundaries

- Health reports M07 and `memory_available` when persistence and agent runtime are ready.
- GET `/api/v3/conversations/{id}/memory` exposes scoped developer inspection, separately from `/state`. Bank-specific facts require banking permission. Conversation State & Memory in the playground is read-only and uses this endpoint without inference.
- Existing state schema and database migrations are unchanged. No new dependency or required environment variable.
- Bounded snapshot: 64 facts, 24 notes, 12 presentations (300 total rows), 24 tasks. Presentation history preserves actual structured display, not inferred order from unstructured prose. No cross-conversation memory or financial execution.
- Full context selection/discovery (M08), semantic response quality (M09), and financial task workflows (later milestones) remain separate. Checkpoints record revisions; they do not replay financial execution.

## Verification

`python -m pytest -q tests/v3 -p no:cacheprovider -rs`: 558 passed, 14 skipped (34 new passing tests, 1 new PostgreSQL integration test skipped). Includes presentation order, scoped resolution, task revision/dependencies, rollback, evidence validation, direct API and multi-turn runtime with a scripted provider. Context pressure in multi-turn tests was addressed by compacting tool descriptions and duplicate recall provenance while preserving authoritative observations. Live Ollama, PostgreSQL integration, and full browser acceptance are still required in the deployment environment.
