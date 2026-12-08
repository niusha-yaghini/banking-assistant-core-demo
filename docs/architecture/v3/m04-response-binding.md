# M04 follow-up: deterministic response data binding

## Scope and motivation

The account read already provides three typed balances and a validated summary.
The reported failure was `UNVERIFIED_NUMERIC_VALUE` after a successful
`list_accounts` and second inference. Only the input of that failing inference
was provided, so the exact rejected model text is unknown. This change adds a
backend-owned rendering path instead of expanding prose-number heuristics.

This is a small M04 checkpoint improvement, not the full M09 Response Engine.
There are no new database migrations, dependencies, Docker services, V2 changes,
financial operations, or new external API endpoints.

## Final-response protocol

The banking system prompt (`m04-v3-binding`) asks the model to return one JSON
object for responses containing banking facts. Native tool calls remain
unchanged. A representative model proposal (the observation ID is illustrative):

```json
{
  "kind": "bound_response",
  "parts": [
    {"text": "مجموع موجودی حساب‌های شما "},
    {"ref": {"observation_id": "obs-id-from-this-run", "path": ["summary", "total_balance_toman"]}},
    {"text": " است."}
  ]
}
```

The backend resolves the actual observed ID, checks scope, source, permission,
run, and typed result, then renders the observed integer with its own unit.
With the existing seed this yields `مجموع موجودی حساب‌های شما ۱۱۷٬۰۰۰٬۰۰۰ تومان است.`
No numeric amount is supplied by the model in this protocol. The output is stored
using the existing atomic Run finalization. Only rendered text goes to chat/history.

One strict JSON object is accepted; a full Markdown JSON fence is also accepted.
The renderer rejects extra fields, duplicate object keys, unknown references,
wrong owners or conversations, other runs, invalid paths or types, unapproved
sources, invalid summaries, and oversized proposals. Model-written literal
numbers/currency units in bound text are rejected. The final rendered text
receives structural/sensitive-text validation; it does not re-enter the old
ambiguous prose-number parser. This does not constitute full DLP or semantic
financial claim verification. Use synthetic data only.

## Approved fields

| Path | Supported fields |
| --- | --- |
| `count`, `as_of` | All approved MOCK banking results |
| `summary` | `total_balance_rial`, `total_balance_toman` on accounts |
| `items[index]` customer | `name` |
| `items[index]` accounts | `alias`, `balance_rial`, `balance_toman`, `status` |
| `items[index]` cards | `alias`, `masked_reference`, `status` |
| `items[index]` transactions | `date`, `direction`, `amount_rial`, `amount_toman` |
| `items[index]` loans | `alias`, `remaining_debt_rial`, `remaining_debt_toman` |
| `items[index]` installments | `amount_rial`, `amount_toman`, `due_date`, `status` |
| `coverage` transactions | `from`, `to`, `complete`, `note` |

Internal account/card/loan/transaction IDs, raw objects, arbitrary evaluation,
model-provided values, conversion formulas and arbitrary aggregation are not
presentation fields. More data types can be registered deliberately in the
future. Monetary formatting and enumerated status labels are Persian in this
initial implementation; dates remain ISO. Full localization is deferred.

The observation has to be produced during the same bounded run and carry the
same owner/conversation scope. It must come from the approved synthetic bank
source. The renderer is presenting the immutable snapshot read in that run,
not claiming a newly refreshed read. Therefore the 30-second tool-cache reuse
TTL does not itself invalidate presentation after a slow inference. The
existing reference resolver and observation reuse expiry are unchanged. No
financial actions can use this presentation protocol.

Plain social replies and the existing guarded plain-text response path remain
compatible. The prompt prefers binding for data; the model is not schema-forced
and can still emit plain text. The existing validator still rejects unsupported
plain-text numbers. There is no automatic extra inference or canned answer when
Ollama produces invalid output. This change does not guarantee that the model
chooses the correct observed field or makes semantically correct prose claims;
full response composition and semantic checks remain future work.

## Debug and graph

When `NIUSHA_V3_CAPTURE=true`, successful `LLM_OUTPUT_CAPTURED` retains the
validated proposal in `response_binding.proposal` and the deterministic result
in `response_binding.rendered_content`. The new LLM Inspector **Rendered** tab
shows the latter. Output shows the model proposal and Validation shows the mode
and binding count. Invalid structured proposals are redacted; reasoning is not
stored. The graph's response node receives actual data edges from referenced
observation nodes; mode and count are available even when capture is off.
Historical runs do not retroactively receive new capture fields.

## Acceptance

- Use the existing M04 database, configuration, and Windows launcher. Extract
  this delta only after the inspection/validation fix. No migration needed.
- Verify `NIUSHA_V3_CAPTURE=true`, restart using `scripts.run_v3`, hard-refresh.
- Ask `مجموع موجودی حساب‌هام چقدره؟`; check the seed total, `DATA_BINDING` and
  the final inference's Output/Rendered tabs. Check rial, individual accounts,
  loan balances, and installments. If a real model ignores the binding format,
  export the complete Run JSON for debugging; do not disable safety checks.
- Optionally switch the provider explicitly to `mock`, restart, and send a
  synthetic test message: the existing deterministic multi-tool fixture now
  returns a bound total using the actual observation ID. Restore `ollama` after.
- `python -m pytest -q tests/v3 -p no:cacheprovider -rs`.
- Run the opt-in PostgreSQL integration tests with the existing isolated
  `NIUSHA_V3_TEST_DATABASE_URL` (database `niusha_v3_test`). Redis remains deferred.

## Delivery verification

Reconstructed the baseline from the original source and all eight delivered
V3 deltas through `niusha-v3-M04-inspection-validation-fix.zip`, and compared
V3 Python source against the previous working tree. All 235 prior V3 tests
remain successful. Full suite: 290 passed, 11 skipped, zero failures (55 new
successful cases and one new opt-in PostgreSQL case). The skip reasons reflect
missing real test database configuration; the Redis test is among those.

Chromium acceptance used actual backend-generated API/SSE/trace payloads from
an explicitly fake repository/Mock Provider, with browser network simulated.
Checked the separate Output/Rendered/Validation views, graph, copy/export,
desktop and mobile layout and no page errors. Python compile and JavaScript
syntax checks succeeded. Real PostgreSQL, actual company Ollama inference and
Windows acceptance were not run in this environment. No claim is made that the
reported live inference was reproduced; the deterministic scenario and fields
were tested. All V2 files and existing environment configuration are unchanged.
