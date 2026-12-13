# B10 cleanup

Stop server, back up or commit existing work (exclude secrets), extract patch into root. Preview `powershell -NoProfile -File .\remove-retired-v2.ps1`, then run with `-Apply`. Remove only NIUSHA_V2_* lines from local .env manually. Keep V3 settings, database, dependencies and Compose unchanged. Start with `python -m scripts.run --host 0.0.0.0 --port 8000`. Root and /v3 use identical access checks. Keep financial disabled on shared LAN until controlled demo testing.

The source archive omitted requirements, Compose, .env and Git metadata; dependency cleanup cannot be verified. No DB changes. Historical V3 docs retained. Accidental duplicate source trees under static removed; public mounts limited to V3 assets and fonts.

Tests: 123 focused passed. Broader suite timed out; two M07 CONTEXT_BUDGET failures reproduced on original archive (32 passed, 1 skipped in that module). Live bank, PostgreSQL and Windows script execution not verified. Both startup config commands passed with default settings.

## Deletions
- `app/v2`
- `static/v2.js`
- `static/v2.css`
- `static/v2.html`
- `static/v2-inspector.js`
- `static/app`
- `static/docs`
- `static/static`
- `static/tests`
- `tests/test_browser.py`
- `docs/architecture/NIUSHA_ARCHITECTURE_V2.md`
- `tests/test_v2_ollama_provider.py`
- `tests/test_v2_balance_disclosure.py`
- `tests/test_v2_persian_text.py`
- `tests/test_v2_tool_registry.py`
- `tests/test_v2_playground.py`
- `tests/test_v2_state_revision.py`
- `tests/test_v2_contracts.py`
- `tests/test_v2_balance_browser.py`
- `tests/test_v2_dependency_state.py`
- `tests/test_v2_workflows.py`
- `tests/test_v2_mixed_intents.py`
- `tests/test_v2_banking_simulator.py`
- `tests/test_v2_destination_registration.py`
- `tests/test_v2_method_funding_revision.py`
- `tests/test_v2_canonical_parameters.py`
- `tests/test_v2_cross_task_funding.py`
- `tests/test_v2_runtime.py`
- `docs/state-redesign-phase1.md`
- `docs/state-redesign-phase3.md`
- `docs/V2.5_OLLAMA_WIRE_EXAMPLES.md`
- `docs/V2_DEVELOPMENT_HISTORY.md`
- `docs/state-redesign-phase2.md`
