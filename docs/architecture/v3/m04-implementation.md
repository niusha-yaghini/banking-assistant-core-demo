# M04 — Tool Registry, Execution Graph and read-only synthetic banking

Base: accepted M03 plus all M01/M02 fixes. V2 and shared dependencies are unchanged.

## Install and activate

Stop the backend, extract the change-only archive into the repository root, and preserve the existing PostgreSQL, LAN and Ollama settings. Set `NIUSHA_V3_MOCK_BANKING_ENABLED=true` alongside `NIUSHA_V3_AGENT_ENABLED=true`. Optional `NIUSHA_V3_READ_TOOL_TIMEOUT_SECONDS=10`. Redis remains optional. Use only synthetic text and data.

```powershell
.\.venv\Scripts\python.exe -m app.v3.storage.migrate
.\.venv\Scripts\python.exe -m scripts.run_v3 --host 0.0.0.0 --port 8000
```

Migration 2 creates a V3-only synthetic bank snapshot table; it is additive and uses the existing database. Migration 1 remains intact. Expected migration output: `V3 schema version 2 ready.` The public API contract schema_version remains 1. Health should report M04, ready storage, agent and banking available. No extra services or Python dependencies.

## Architecture

- Typed, approved read-only registry and generic executor validate the complete native batch, trusted permissions, argument schemas and resolved references before dispatch. Independent reads are bounded by the configured parallel limit. Tool results are typed before exposure to the model. The same banking reader serves the agent and scoped REST API, without a loopback HTTP request.
- Available tools: available_capabilities, get_customer_profile, list_accounts, list_cards, list_transactions, list_loans, list_installments. Transaction and installment tools support optional scoped entity IDs or explicit observation references. References and fresh reuse are run-local; no cross-chat or cross-run observation retrieval. Failed calls fail safely rather than automatically retrying.
- Nodes, edges, tool records and immutable observations are durable append-only execution events. The graph projection and SSE use actual recorded events, with distinct control/data edges; no model-generated graph. Failed/incomplete runs can be inspected. Existing M03 runs do not acquire fictitious graph nodes. The graph is projected from the existing event store, not separate graph tables.
- Scoped REST: GET /api/v3/conversations/{conversation_id}/mock-banking and /mock-banking/{entity} under the same prefix; graph endpoint GET /api/v3/conversations/{conversation_id}/runs/{run_id}/graph. All require authorized demo identity and conversation. The synthetic grant is not real bank authentication.
- Synthetic snapshot is independent of V2 and persists by demo identity. Initial balances are 25m, 12m and 80m toman (integer rial is authoritative); 3 accounts, 3 masked cards, 12 sample transactions, 2 loans, 5 installments. Transaction coverage is explicitly partial. Cards link to accounts, not additional balances. No real financial writes, complete generic query DSL, or real banking integration. Free-text model claims still require evaluation; observed-number checks are not complete claim verification.
- Playground: viewport-bound workspace and independently scrolling messages/sidebar panels, mobile panel switching, composer anchored at bottom. Graph tabs, node details, expansion, zoom/pan, historical run inspection. Mock Banking Data panel reads the API. No new JS library or CDN.

## Validation performed

Python 3.13: 191 passed, 9 skipped for tests/v3 (172 existing passing tests, 19 new passing tests; one new real PostgreSQL integration test). Skips require real DB/Redis. Python compile and JS syntax checks passed. Browser checks using Chromium with local HTML and mocked HTTP/SSE supplied with actual test backend payloads passed: fixed height after 40+ messages, desktop/mobile layout, 11-node graph, expand/select/zoom and tool/observation views. Actual localhost browser navigation was blocked by the environment. No live PostgreSQL, Ollama or Redis service was available here. V2 contracts/playground subset gave 25 passed/195 failed both on the unchanged M03 baseline and M04; missing Persian text dependency causes readiness failures. This is not a full V2 acceptance result. Confirm V2 on the target system.

## Target acceptance

Run `python -m pytest -q tests/v3 -p no:cacheprovider -rs` with the existing isolated test database URL (not the main DB). Redis test may remain skipped. Check health, bank panel, balances (117m toman total), cards and linked accounts, partial transaction coverage, loans and installments. Ask a combined accounts/loans question; verify actual branches when the model chooses parallel tools. Ask for housing installments; verify resolved loan dependency. Switch to explicit mock provider temporarily to exercise the deterministic three-inference, three-tool sequence and inspect 11 nodes. Restore Ollama afterward. Test graph selection, expand, zoom/pan, historical runs, refresh/restart, chat isolation, many-message scrolling, unsupported transfer and V2 smoke test. Confirm real model output against bank panel; model tool selection is not guaranteed. Run with only mock data, no actual credentials or sensitive information.

Suggested commit: `feat(v3): add tool registry execution graph and read-only mock banking`
