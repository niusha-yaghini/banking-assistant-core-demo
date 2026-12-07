# Phase 3 — Dependency-aware State Management

## Contract
- Sparse updates preserve omitted and null user parameters; derived fields are invalidated through the shared dependency registry in `state_revision.py`.
- `inactive_parameters` stores field names and reasons, not duplicate values. Canonical values and their evidence remain in task data. `active_data()`/execution projection excludes inactive fields; workflow results restore retained canonical values for persistence. Inactive fields cannot authorize prepared operations.
- Applicability rules cover balance scope, loan inquiry filters and transaction period/scope. A scoped child (e.g. installment) must be selected afresh when its parent changes. Returning to a compatible period can reactivate retained date filters. Explicit replacements require normal evidence validation; stale echoes are not fresh choices.
- Funding identity remains independent of execution rail. Incompatible destination/method combinations suspend the previous method instead of erasing the choice; linked-card ambiguity preserves the account and requires eligible selection. Domain-specific eligibility rules remain deterministic in banking workflows.
- Model context separates inactive fields from collected values and pending candidates. Historical query/reference projections use active values. Inspector shows retained values, reasons and append-only task changes. No eager Alternatives or additional inference introduced.

## Migration and limitations
This is an incremental migration, retaining the existing flat task-data persistence contract and adding backward-compatible inactive metadata. The separate event store, conversation facts, physical schema separation and full lifecycle review remain future phases. No historical data migration or real banking execution was performed. Tests use synthetic banking fixtures and scripted Intelligence; real Ollama behavior remains a manual UI checkpoint. Chromium tests include the inspector DOM using real runtime state and existing balance browser tests. The legacy suite retains 41 previously failing tests; the failure IDs were compared against phase 2 and are unchanged.

## Verification
- Focused cumulative suite: 96 passed (including 16 dependency tests and browser inspector coverage).
- Legacy comparison suite: 90 passed, 41 failed, same failures as phase 2.
- UI checkpoint: revise amount and transfer rail, change loan and reselect installment, change transaction period, change destination type, review inactive values and state changes; verify earlier multi-intent, balance disclosures and structured actions.
