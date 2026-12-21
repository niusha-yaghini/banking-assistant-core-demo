# M17-v6 — Context optimization and robust workflow routing

## Changes from M17-v5

- The model-facing `aggregate_and_present` schema accepts a flat query contract. The wrapper normalizes recognized flat query keys into the existing typed `query` contract. Legacy nested requests remain valid. Mixed or conflicting forms, unknown keys, and invalid values are rejected. Primitive compute and public API contracts are unchanged.
- `account_overview` is an informational workflow supporting table/list/metric, `include_total`, and final/continue completion. It reads the approved account service once and binds the account rows and total from the same fresh snapshot. It neither modifies nor executes any pending financial operation.
- Compact initial workflow descriptions and discovery metadata reduce duplicated schema/prompt material. Optional history reserves repair headroom. Context recovery removes optional material before failing, without removing financial authorization policy. Native tool repair exposes only tools in the original attempted batch; full validation and permission checks remain in force. The normal catalog is restored afterward.
- A pending financial draft remains in the existing persisted ledger while the user asks an independent read question. The chat offers explicit resume or dismiss actions. Dismiss does not cancel the draft. Resume fetches current draft state; expired/stale previews require a fresh quote and confirmation. No model inference is needed for the structured resume action. No new ledger state or schema migration is introduced.
- Inspector diagnostics include context headroom, repair scope, pending draft metadata, and bounded provider timing/termination metrics when available. Raw private model reasoning is not logged by the new metrics.

## Acceptance and measurements

`python -m pytest tests/v3 -q --disable-warnings`: **902 passed, 21 skipped, 0 failed (25.22 s)**. Nine additional passing cases compared with v5 cover normalization, snapshot reads, pending-payment interruption, targeted repair, diagnostics and browser interaction. PostgreSQL integration remains unverified in this environment; the actual company Qwen/Ollama provider was not benchmarked. Controlled providers exercise the runtime and are not proof of the real model's routing accuracy.

Reconstructed balance inquiry after transfer and pending installment: one inference, balances 210,000,000 / 120,000,000 / 810,000,000 IRR, total 1,140,000,000 IRR. The pending draft is not executed by this read. The flat aggregate form likewise succeeds without repair inference.

Recorded earlier production trace: 14,209 of 14,336 internal UTF-8 proxy bytes. Controlled reconstructed v6 initial context: 13,253 bytes (1,083 remaining); targeted repair when needed: 7,790 bytes (6,546 remaining). These are not an identical live A/B benchmark, nor actual token counts. Initial consumption remains about 92.4%; the target below 50% is not achieved. Existing discovery-based adaptive exposure is retained; this release is not a full generic `start_workflow` router or a complete semantic tool-retrieval engine. No change to model, temperature, timeout or context ceiling. True invalid requests may still need an additional inference or a bounded error.

## Installation

This is a cumulative overlay relative to M15 including prior M16/M17 changes. Stop the backend, extract at project root replacing existing files, restart and hard-refresh the browser. Keep existing v5 configuration. No new dependency or migration; schema migration 6 from earlier releases remains required. Expect prompt version `m17-v6-compact-routing` in the workflow-first trace. Use only synthetic banking data and the existing mock financial environment.

Suggested commit: `fix(v3): compact workflow routing and preserve pending financial drafts`
