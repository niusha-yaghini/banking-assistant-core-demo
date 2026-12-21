# M04 collection binding and agent recovery correction

This delta applies on top of the previous M04 response-finalization correction.
No database migration, new dependency, environment change, or V2 change is needed.

## Response contract

- `bound_response` accepts existing scalar references, plus a collection reference whose path is `["items"]` and whose `select.fields` names approved public fields. `display` is `list` or `table`; optional `sort_by`, `descending`, and `limit` select bounded rows. An optional `where` contains `field`, `op` (`gt`, `ge`, `lt`, `le`, `eq`), and `operand`, the exact monetary phrase from the current user request. The backend parses and verifies that phrase, including currency, and compares integer values. For otherwise unambiguous amounts without a currency word, toman is the MOCK default. No arbitrary expressions or model-supplied calculated amounts are accepted. The initial synthetic-input guard remains unchanged.
- The backend verifies the observation's current run, scope, source, permission, and approved typed fields. It renders dates, values, units and rows, and includes the incomplete-coverage notice for transaction samples. Ordered numeric line markers are converted to bullets; unsupported literal numbers and sensitive content remain forbidden.
- `{"kind":"insufficient_data","parts":[]}` permits a backend-owned safe clarification when the available observations cannot answer the request.
- The capability metadata is provided in runtime context. Once a bank observation is available, a standalone redundant capability call is blocked and, when supported and budget permits, moves to bounded finalization. A repeated read blocked by existing reuse policy may similarly recover if the whole proposed batch consists of blocked calls. Invalid mixed batches remain fail-closed. A valid mixed batch may execute a first metadata read alongside legitimate data reads. Recovery never invokes banking tools, never resends rejected visible content, and never exceeds the iteration or timeout budget.
- Structured repair uses the existing Ollama JSON schema facility, narrows evidence IDs and permitted selection fields, and uses temperature zero for finalization only. Valid ordinary tool turns and compatible guarded text replies remain supported. Rejected raw response content is not retained merely for debugging. Diagnostics expose collection count and response mode without weakening the sensitive-text policy.
- The chat renders pipe tables using DOM text nodes, not HTML injection. The Rendered tab and graph expose the actual binding or insufficient-data mode.

## Validation performed

The prior M04 baseline was reconstructed from the supplied source and incremental correction archives. The three reported trace shapes were reproduced using their tool sequences and corresponding MOCK fixtures, with representative replacement proposals for redacted rejected responses. The original rejected text was unavailable, so these are deterministic regression tests, not exact live model replays.

`python -m pytest -q tests/v3 -p no:cacheprovider -rs`: 348 passed, 12 skipped (real PostgreSQL test configuration unavailable). The new test module contains 47 passing cases; one previous expectation forbidding all sensitive-response recovery was replaced by safe-recovery coverage. Python compilation, JavaScript syntax checks, and Chromium DOM tests for table rendering, narrow-width containment and text-only handling of markup passed. No live company Ollama or PostgreSQL acceptance was performed in this environment.

The current change deliberately does not implement full M06 computation or M09 response planning. Selection correctness still depends on model interpretation (for example choosing the intended field/operator), while execution and value rendering are deterministic. Unsupported or ambiguous monetary phrasing is rejected. Test the original three questions and previously successful cases on the actual company model before closing M04.
