# M16 Playground activation hotfix

## Root cause
With `NIUSHA_V3_WORKFLOW_FIRST_ENABLED=true` (and authorized mock banking / hybrid catalog), the health API returns milestone `M16`. The M15 JavaScript health allowlist did not include `M16`, so `refreshHealth()` threw `Invalid health response`, cleared the session and marked the agent and storage unavailable. The composer was consequently disabled even for a healthy backend. With the flag false, health returned M15 and the old agent path remained usable. The reported trace from that path recorded `workflow_first: false` throughout the normal inference steps.

## Changes
- Accept M16 in the existing health milestone allowlist, preserving other validation.
- Display `workflow_first_available` in Foundation Inspector; update the JavaScript cache-busting version.
- Regression tests for health contract compatibility, the environment-enabled HTTP run with a scripted provider, and optional Chromium UI execution (browser fetch and SSE bridged to the app TestClient; no live network). No production dependencies added.

## Verification
The new contract test failed on unmodified M16 and passed after the fix. Full V3 suite: 783 passed, 19 skipped (live PostgreSQL), 0 failures. JavaScript syntax check passed. Browser test executed with the actual page markup and JS, fake repository, synthetic reader and controlled provider; the user request produced a bound backend table with one inference. This does not measure actual Ollama routing accuracy or latency.

## Deployment
Apply after M16; keep `NIUSHA_V3_TOOL_CATALOG_MODE=hybrid` and `NIUSHA_V3_WORKFLOW_FIRST_ENABLED=true` with the other existing MOCK settings. Restart server and hard-refresh browser. Health should report `milestone=M16`, `agent_available=true`, `workflow_first_available=true`. For an independent accounts-list request, expect `query_and_present`, `completion=final`, `WORKFLOW_FINAL_RESPONSE`, `origin=BACKEND` and one inference when the model selects the appropriate workflow. If the model chooses discovery, a primitive or continuation, inspect that active-mode trace before changing the routing design. Do not disable authorization, binding or financial confirmation. No migration or database reset.
