# B11 phase 1 — deterministic financial choice resolution

Opt in with `NIUSHA_V3_INTERACTION_FAST_PATH_ENABLED=true` (default false).
The Playground attaches a digest of the displayed ordered choice projection to
ordinary message admission. The digest is not an authorization credential.
The scoped server recomputes the projection for a unique live waiting draft;
recognized choices are rechecked in the terminal transaction and converted to
the existing DraftRevision path. No confirmation, OTP or execution is issued.
Unknown or compound input on a current choice projection uses the existing LLM
path unchanged. Stale or ambiguous recognized choices require user correction.
Narration is skipped for deterministic responses. Graph node name:
`deterministic_selection`. The ordinary message and run lifecycle are retained.

Phase 1 supports single-choice financial steps with explicit option changes.
The pure resolver also supports multi-selection and explicit aliases, but the
ranked installment multi-select, generic agent interactions, free-form amounts,
destination entry, cancellation and confirmation are not wired to this path.
No schema migration: optional selection token is stored in existing run JSON.
No LLM prompt or tool schema changes. The feature does not bypass the existing
scheduler semaphore. Live OmidBank/LLM and browser acceptance remain required.
