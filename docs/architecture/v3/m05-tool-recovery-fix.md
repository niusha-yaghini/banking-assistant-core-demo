# M05: bounded native tool-call recovery

- Known, authorized read capabilities with invalid argument contracts can request one native tool repair inference per run, if the provider implements `repair_tools` and the existing iteration/tool budgets permit it.
- The entire rejected batch is discarded; no valid sibling is dispatched early. The next proposal is validated and authorized from scratch. Rejected proposals consume tool-call budget. Repair consumes an ordinary inference iteration and is subject to existing timeout/context limits.
- No retry on unknown/unavailable capabilities, access denials, invalid references, or tool execution failures. Existing repeated-call and response-repair rules remain unchanged.
- The corrective system instruction contains the approved tool name, validation stage, bounded schema-owned paths, Pydantic error types, and allowlisted semantic reason codes. Raw rejected keys/values, exception text and private reasoning are not persisted or sent back to the model. The instruction is removed after the retry.
- `TOOL_REJECTED` records `tool_diagnostics` and `repair_scheduled`; the next inference carries `phase=TOOL_CALL_REPAIR`, `repair_attempt=1`, and `repair_of`. The graph continues from the successful inference, not the failed node, in accordance with DAG integrity. The Inspector Validation tab exposes these diagnostics.
- The prompt favors the existing simple account read tool for basic account lists and the semantic query tool for filters, sorts and relationships. Query tool description explains the minimal valid request. No query schema constraints, authorization checks, storage, migrations, V2 files or environment defaults were changed.

## Verification

`python -m pytest -q tests/v3 -p no:cacheprovider -rs`: 432 passed, 13 skipped (real PostgreSQL requires configuration). Includes 12 added regression tests with scripted replies and Ollama HTTP MockTransport, not a live LLM. JavaScript syntax checked with `node --check`; Python compilation checked. The original rejected arguments were redacted in the supplied export, so tests simulate representative malformed calls rather than claiming exact reproduction.

## Manual acceptance

1. Restart backend and hard refresh browser. Confirm `prompt_version=m05-v2-tool-recovery` in an inference export.
2. Ask for the account list, then a filtered account list and transactions tied to the salary account. Check results against Semantic Query Lab.
3. If tool repair occurs, check the graph, Validation diagnostics, at most one `TOOL_CALL_REPAIR`, no execution of rejected batch, and authorization on the repaired proposal. A valid initial call should not incur a repair inference.
4. Check an unauthorized request never executes a financial or foreign-customer tool.
5. Run configured integration tests before acceptance. A retry is bounded, not a guarantee of success with the live model.
