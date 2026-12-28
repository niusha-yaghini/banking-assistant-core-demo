# Niusha V3 and the OmidBank simulator

Integration report and acceptance guide, 2026-12-12. Baseline `feature/niusha-v3` at `c7286c8`. All data and financial actions here are synthetic. Read paths and selected Chat UI scenarios have live evidence. Financial dispatch has automated evidence with bank doubles only. The first authorized live debit remains an acceptance step.

For the subsequent per-account settings milestone, see [agent settings](agent-settings.md). Schema 13 remains the financial prerequisite. Schema 14 adds settings persistence and is applied by Desktop on an existing version 13 database.

See the [V3 architecture and module migration map](clean-architecture.md) for adapter wiring, repository scope and compatibility checks.

## Workflow behavior and verification

Use the [Docker Desktop instructions](../../../README.md#docker-desktop-on-the-configured-windows-workstation)
for the one-command workstation launch. Inspect `/api/v3/health` after startup.
`banking_provider` should be `omidbank`. Financial preparation needs both
`financial_workflows_available` and `workflow_first_available`. Rebuilding
ends browser sessions. Every permitted LAN visitor can select a demo profile.

- Dashboard transfer actions open a server-owned draft without model inference.
  Starting from a card carries its linked account. The general shortcut leaves
  the source open. Only the form may collect destination identifiers or OTP.
- For free text the model selects a workflow and supplies known parameters.
  Each missing field is requested through the scoped `next_step` contract.
  Amounts and units are explicit. Verify the full preview, fee and total debit.
  A false balance condition stops preparation. Each sequential step requires
  separate approval after the preceding result is verified.
- Before dispatch, Ollama can use the existing routing retry to return a
  structured proposal when plain text or a lost condition needs review.
  Look for `selection_protocol=STRUCTURED_REVIEW`. Only advertised tools
  are eligible and the normal validation pipeline applies. When the format
  exceeds the input budget, the review uses native tools. Unverified numeric
  answers are never restored.
- For the first ordinary read, Ollama and vLLM run a tool-free
  `selection_protocol=READ_COVERAGE` check before dispatch. This adds one
  inference within the run budget. It sees the current request and up to two
  scoped user messages for context. It receives no proposal or bank rows.
  It describes requested rows or scalars, enum restrictions, ordering and
  limits. Only catalog fields and values may enter correction feedback.
  A mismatch rejects the complete proposal and permits one bounded replan
  with compatible enabled read workflows. Hidden schemas still require
  discovery. A second mismatch stops the read. Review cannot prepare an
  action. The terminal response still uses validated observations directly.
- Coverage is a second model interpretation. Both passes may miss the same
  qualification. Derived calculations, dependent steps and specialized
  workflows retain their existing validators. The check does not independently
  infer arbitrary numeric or temporal predicates. Existing structured scopes
  are protected through retries.
- Independent final reads can share a validated read plan of up to five steps.
  An account choice applies to all transaction steps on a fresh snapshot.
  Paired inflow and outflow totals share a scope and period. Transaction
  coverage is limited. A missing record in the sample cannot prove inactivity.
- Inspect `INFERENCE_STARTED`, `TOOL_REJECTED`, `TOOL_STARTED` and
  `RESPONSE_VALIDATED` in order. A completed text response alone does not
  establish that a workflow ran. Check the selected tool, missing fields and
  final state. Use synthetic requests only.

For an opt-in model check, run
`python -m pytest -q -s tests/v3/live_read_coverage.py` with the configured
Ollama endpoint and `NIUSHA_V3_TEST_DATABASE_URL` pointing to an isolated
`niusha_v3_test` instance. Use a separate test database instance from any
other running agent suite. The test installs bank doubles, makes the highest
balance account inactive and checks rendered results, ranking arguments and
persisted row order across all four catalog settings. It never uses a real
bank session. The file is excluded from default pytest discovery by name.

Run `python -m pytest -q tests/v3` with an isolated `niusha_v3_test` database
and the optional test Redis and Chromium dependencies. Focused regressions
live in `test_workflow_selection.py`, `test_omidbank_dispatch.py` and
`test_m16_playground_activation.py`. Bank doubles verify dispatch behavior.
Live model choices can vary. Verify any missing or ambiguous fields in the UI
before approval. Never retry an operation whose outcome is unknown.

## Launch from PowerShell

Use Python 3.12 and a single application worker. The existing private demo configuration selects `http://192.168.250.199:7060`, Ollama at `http://192.168.250.223:11435`, `qwen4:35b-a3b-q4_K_M`, a 32,768-token context, hybrid discovery, workflow-first mode, and demo2. Financial workflows default to disabled. Docker Desktop and the Python launcher both honor explicit opt-in through `NIUSHA_V3_FINANCIAL_WORKFLOWS_ENABLED=true`. The example matches the active OmidBank_V04 model profile. On existing installations update `NIUSHA_V3_OLLAMA_URL` and `NIUSHA_V3_MODEL` in the private `.env` to match the V3 example. Later profile changes in OmidBank_V04 do not propagate automatically.

1. For a new environment create a virtual environment with `py -3.12 -m venv .venv`. Fill the V3 section from [the example](../../../.env.example) in the ignored `.env`. Enable `NIUSHA_V3_ENABLED=true`. Keep the existing database URL and simulator credentials on a configured installation. Set a local PostgreSQL password and its URL-encoded DSN equivalent only for a new instance. The loader disables interpolation. Set the API key and both demo profiles using vendor-provided test credentials. Do not copy real data into the demo.
2. Keep V3 environment `MOCK`, storage, agent and `NIUSHA_V3_MOCK_BANKING_ENABLED=true` enabled. The last switch controls the synthetic capability registry. Select `NIUSHA_V3_BANKING_PROVIDER=omidbank`. Set `NIUSHA_V3_TOOL_CATALOG_MODE=hybrid` and `NIUSHA_V3_WORKFLOW_FIRST_ENABLED=true`. Keep `NIUSHA_V3_DEFAULT_DEMO_USER=demo2`. Use the packaged simulator **public** key or set `NIUSHA_V3_OMIDBANK_PUBLIC_KEY` to a matching public PEM after rotation. The local mock provider remains available by explicit selection of `local_mock`.
3. Install dependencies if needed. The V3 list now declares the existing encryption and JSON Schema dependencies along with PostgreSQL and Redis. The checked environment already had them. Redis is optional. Leave its URL unset if unavailable. Only run Compose for a new local database. Use the existing PostgreSQL server if already running.
4. Stop the application and back up the Niusha database. Run the forward migration once per application database. The inspected application database was at 12. Only the dedicated test database was migrated here. Version 13 extends operation and dispatch statuses, adds the installment guard digest and unresolved-dispatch index, and permits up to eleven queued successors. No bank schema or banking rows need migration. Read-only OmidBank mode requires at least 11. Financial mode requires 13. Configuration checking does not check network connectivity or apply migrations.

```powershell
Set-Location D:\Workspaces\banking-assistant-core
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-v3.txt
# New local PostgreSQL only. Skip when using the existing database.
docker compose --env-file .env -f compose.v3.yml up -d --wait postgres-v3
$env:NIUSHA_V3_ALLOW_LAN='false'
$env:NIUSHA_V3_FINANCIAL_WORKFLOWS_ENABLED='true'
.\.venv\Scripts\python.exe -m scripts.run --check-config
.\.venv\Scripts\python.exe -m app.v3.storage.migrate
.\.venv\Scripts\python.exe -m scripts.run --host 127.0.0.1 --port 8000
```

Open [V3 Chat](http://127.0.0.1:8000/). For read-only sessions use `$env:NIUSHA_V3_FINANCIAL_WORKFLOWS_ENABLED='false'` before launch. The shell overrides last for the current process environment. V3 is the sole runtime. The simulator and Ollama must already be reachable on the trusted private network. Do not expose this demo selector, developer endpoints or exports to untrusted clients. Every allowed visitor can deliberately switch to either demo profile.

## Audit and runtime path

The application workspace is `D:\Workspaces\banking-assistant-core`. The external simulator at `D:\Workspaces\bank-simulator` was inspected read-only. The reference set included the standalone 20261206 release, `contracts/operations.json`, OpenAPI, reference client and payloads, local extension and workflow docs, the simulator implementation and tests, and `..\BankSimulator-files\OmidBank_BankSimulator_Guide_FA_20261206.md`. Runtime uses only HTTP and the bundled Niusha contracts. There is no import or path dependency on that checkout.

- **B01–B02.** The simulator already had authentication, hybrid encryption and documented operation contracts. The provider factory separated readers from a local transactional bank. The latter assumes one PostgreSQL transaction can publish both debit and receipt. The remote adapter cannot make that assumption.
- **B03–B05.** The profile selector, stable customers, owner-scoped chats and balance reads were functional. Some projections still required a completely dated schedule, used local category defaults or omitted limits and details. A loan for each profile has only snapshot rows. Missing dates now remain unknown, with original positions and guard revisions retained.
- **B06.** The financial manifest and version 12 journal existed. Preparation, durable agent finalization, scoped OTP and authoritative outcome recovery were disconnected. The service factory now composes the same OmidBank workflow for runtime and persistence. The local transactional port, mock OTP, seed/reset and local effects cannot execute in that path.
- **B07.** V3 Chat submits a scoped run to the adaptive agent. The model selects a workflow or requests discovery and supplies typed arguments. Tool validation, bounded repair, reference resolution and deterministic computation operate on provider observations. Bound rendering, tables, charts, interactive selections, optional narration and history remain in the existing pipeline. Context pressure can defer redundant schemas to discovery. A pending draft alone no longer forces a full bank load on unrelated turns.
- **Storage.** PostgreSQL owns customer bindings, browser sessions, conversations, state, operations, events, dispatch and receipts. Redis is a disposable hint store. A stable hashed owner is derived from the configured bank identity, with separate cookies per browser. Profile changes replace the calling browser's session. Confirmation checks the current database session again. A scoped opaque funding ID can be resolved only through that customer's bank snapshot. Sensitive destination and OTP references are held temporarily in the worker and scoped to customer, chat and browser session.

## Integration matrix

For every supported row the typed mapping and client live in Niusha. The configured reader or workflow supplies the agent, Chat UI and relevant inspection endpoints. **No row uses local mock banking data in OmidBank mode.** Existing route names containing `mock-banking` remain compatible. Read operations use per-snapshot bank login, without OTP or financial confirmation. Live means observed through the named interface with the configured simulator. Automated means verified using controlled synthetic inputs. Further live checks are in the last column.

| Capability and entry point | Simulator operations and mapping | Final status and evidence | Remaining check or limit |
|---|---|---|---|
| Profile, switch, customer information, `get_customer_profile` | `get_token`, `login_um`, `get_customer_info`. Match national code before accepting identity. | Integrated, live login for both users and UI switch. Owner and session tests. | Verify cross-device history with two simultaneous browsers. Selector is a shared demo facility. |
| Accounts, card links, overview, individual and total balances | `get_customer_deposits`, `get_my_cards`. Ledger balance and available funds stay distinct. Count each account once. | Integrated, live reads and Chat total. Workflow and semantic tests. | Repeat for each profile after an authorized transfer. |
| Account, card and loan details | `bank_details`, `card_details`, scoped card view, deposits, cards, `get_loan_detail`, `get_installments`. Mask card numbers, link by deposit, show expiry. | Integrated, live detail reads for both users. Browser rendering tests. | No CVV, PIN or full number from a card read. |
| Statements, categories, direction, time filters, comparison | `list_transactions`, query, aggregate and `compare_spending` over paged `get_categorized_transaction_report`. `bed` is debit, `bes` credit. Event type supplies transfer, installment or unknown category. | Integrated for available events. Live statement reads, synthetic filter, period and computation tests. | Reporting window at most three months for semantic queries. Page limits and partial coverage remain visible. No invented retail categories. |
| Transaction detail | `bank_details` uses an owner-scoped transaction reference from a statement, maps the document number to `get_transaction_detail`, distinguishes principal and posted amount. | Integrated, live one transaction per customer. | Check a new debit with a fee and its matching credit. |
| Transfer catalog and limits | `get_transfer_limits` per open source, six transfer types, min/max and remaining day/month via `bank_details`. | Integrated, live UI and both profiles. | A listed method can still fail destination, quota or calendar checks. |
| Loans and debt | `list_loans`, `compare_financial_totals`, query and SUM use paged `get_loan_list` including settled loans and recorded remainder. | Integrated, live API and synthetic computation tests. | A multi-request observation is non-atomic. |
| Paid, unpaid, overdue, next and ranked installments | `get_installments` summary plus complete `installments/schedule` or `installments/rows` extension. Verify row count and remaining principal. Convert known dates for display. | Integrated within available fields. Live overdue UI, tied next selection and loan reads. | Three undated rows per profile. No age or date rank for these. An unpaid row dated before the observation day is overdue. |
| Affordability, allocation and arithmetic | `installment_affordability`, `compare_financial_totals`, query and computation services. COUNT, SUM, MIN, MAX, AVG, RANGE, grouping, sorts, ranking, cumulative values, ratios and allocations use authorized rows. | Integrated, live affordability and total, automated calculation and chart tests. | Maximum affordable count uses full rows, cheapest first, per available account and loan debt. Analytical allocations convey no authorization. |
| Own-account transfer | `prepare_transfer`, limits, `validate_smart_transfer`, then `transfer_to_own`. Match ownership and destination. Explicit approval, no OTP. | Implemented, automated dispatch and receipt checks. Live UI through method selection with a stub inquiry. | Live inquiry, fee and debit pending. |
| Other beneficiary at the same bank | Structured account entry, smart inquiry, `transfer_to_other_step1`, `transfer_to_other_step2`, `transfer_to_other_step3`. Bind recipient, transfer reference, tracker and OTP. | Implemented, schema and session tests with bank doubles. | Live beneficiary, OTP, rejection and receipt pending. |
| Card-to-card | Structured card entry, smart inquiry, `inquiry_destination_card`, `get_withdraw_payment_token`, `send_harim_otp`, `card_transfer`. Confirm with OTP, test CVV2 and expiry. | Implemented, automated contract and session tests. | Live card credentials, OTP and settlement pending. |
| PAYA, SATNA, POL | Explicit interbank selection and IBAN, smart inquiry, `paya` / `satna` / `pol`, matching `approve_paya` / `approve_satna` / `approve_pol` using tracker and OTP. | Implemented, automated tests for all three including vendor spellings. | Live calendars, limits, OTP and final settlement pending. Accepted or pending alone is insufficient. |
| Full installment, one or several | `prepare_installment_payment`, `prepare_ranked_installments`, linked account funding, `pay_installment` with exact target or snapshot-row guard. Confirm each debit separately, no bank OTP. | Implemented. Live funding selection, preview and local cancellation. Automated guard and lost-response checks. | Live debit, allocation proof, paid-state refresh and duplicate rejection pending. |
| Conditional and dependent operations | `prepare_conditional_transfer`, sufficient-funds flag, `prepare_batch`, `prepare_sequence`, `prepare_installment_funding`. Fresh reads, compare, quote, recheck, dispatch previous rail, resolve successor after verified receipt. | Implemented for typed conditions and bounded sequences. Automated false condition, separate approvals and dependency tests. | Partial for arbitrary free-form dependencies. No distributed atomicity or automatic compensation. False condition stops the remote sequence. |
| Dispatch, receipt and recovery | Trusted financial endpoints, durable `remote_dispatch`, `operations/status` and `get_transaction_detail`. Verify operation, amount, reference and installment evidence. | Implemented, automated duplicate, concurrent, rejection, restart and response-loss checks. | No live write or settlement verification. Missing or inconsistent proof remains unknown. |
| Saved recipient book, independent destination registration and mock policy data | The inspected simulator has no equivalent generic Niusha directory or registration contract. Structured transfer inquiry can resolve a supplied simulator destination. | Unsupported for this domain. Registration fails explicitly. No synthetic directory substituted. | A separate supported owner-scoped directory API would be required. |
| Completed installment history | Query `payment_records`. Join paged `get_installments` rows by verified position and amounts. Use recorded `payDate` for fully paid rows. | Integrated for completed rows with timestamps. | The amount is the full amount paid toward that row. Separate partial-payment events are unavailable through the schedule. Missing timestamps block the history query. |
| Local reset and anonymous mock sessions | Only available by deliberate local provider selection. | Excluded from OmidBank. Route and local effect guards. | Historical local mock chats remain separate. |

## Financial safety and diagnostics

- Only explicit structured actions authorize execution. A proposal, remembered text, narration or a typed chat message cannot confirm. Verify owner, chat, revision, state version, digest, one-time challenge, expiry and fresh terms. A changed quote invalidates the challenge. Review source, destination, simulator beneficiary, masked target, method, amount, fee, total debit and description. The demo uses the documented reason code `1` on applicable rails. The UI can revise the description.
- Login tokens, raw identifiers, bank references, codes and card credentials never belong in prompts. Submit destination details and credentials only in the dedicated controls. Never paste secrets into chat or descriptions. Temporary destination references last up to ten minutes. OTP references use the exact issuing login and expire after at most 115 seconds or the preview expiry, whichever is sooner. A restart, profile change or expired OTP can require re-entry and a new preview. The simulator validates the supplied OTP. A bank rejection is terminal for that confirmation.
- The HTTP client disables redirects and proxy inheritance, validates the simulator header and contract, and follows each operation's encryption flag. In particular the withdrawal-token step uses the plain JSON contract. Use an isolated trusted network. Application encryption does not protect all headers over HTTP.
- The operation ID and final phase `FINAL:0` are sent using the simulator's `X-Sophia-Operation-Ref`, `X-Sophia-Phase-Ref` and `X-Sophia-Payload-Digest` headers. The digest binds approved terms and guard, excluding credentials. Installments also send `X-Sophia-Installment-Guard`. Dated rows use the schedule identity and revision. Undated rows use position and snapshot revision. Only a full outstanding amount is supported.
- Before a final send, PostgreSQL commits the consumed challenge and reservation. A repeat event returns the existing operation. An unresolved operation blocks new dispatches for that owner. `DISPATCHING` and `ACKNOWLEDGED` require proof. A failed transport, crash, missing bank record or ambiguous evidence can leave `UNKNOWN`. Open the operation to perform authenticated read-only reconciliation. No financial request is replayed. A verified rejection with no committed effect yields `FAILED`. Success requires fresh committed status and matching transaction details, plus matching allocation proof for an installment. If proof stays unavailable, preserve the journal for investigation. There is no exactly-once guarantee across both systems.
- A queue advances only after success, with a new observation, preview and challenge. Previous receipts remain valid on cancellation, rejection or partial failure. Each member can be inspected independently. Ranked selection allows up to five installments, ordered requests up to five steps and delegated batches up to twelve members. Supported conditions are bounded typed comparisons, predicates and sufficient funds. No scheduler or unrestricted plan interpreter is included.
- Inspect run events, argument validation, provider failure category, financial versions and durable dispatch status separately. The client logs the operation, stage, status and error class without raw exception bodies. The adapter reports mapping, schedule, receipt and availability failures separately. Diagnostic capture is optional. Keep exports private and use synthetic text only. `--check-config` validates configuration, and actual API calls establish reachability.
- Snapshot reads have bounded pagination, at most 20 pages of 50 per statement source and loan list, and a 1,000-row cap per native entity. Oversized, inconsistent or imprecise projections fail closed. Rial values requiring fractional toman are outside the current whole-toman contract. The model tool result budget is 24,000 bytes. Use narrower projection or paging for large views. Query dates use the existing UTC observation day and Jalali display.

## Practical acceptance checklist

1. Confirm the header shows OmidBank, select demo2 (سپیده نیک‌پی), start a new chat, request balances and compare the sum with the account inspector. Repeat for demo1 (آرمان فرهمند). Check history on another device using the same backend. Switch while a draft exists and verify the other identity cannot open it.
2. Ask for last month's largest withdrawal, the three largest postings and this month's category groups. Test an Aban range, incomplete coverage, paging, a transaction detail, chart and table, and an empty result. Check direction, principal, fees, dates and units.
3. Review loan debt, paid and overdue rows, earliest unpaid ties, undated rows and the number affordable per account. Request the three smallest unpaid installments, select a funding account or linked card, change a selection and cancel. Check that the bank remains unchanged.
4. In an explicitly authorized mutable demo only, prepare a small own-account transfer, review the quote and approve once. Compare transaction ID, amount, fee and both refreshed balances. Test stale preview, duplicate clicks and a profile switch. Repeat with synthetic beneficiary, card and interbank destinations using only test credentials in the secure fields.
5. Exercise invalid and expired OTP, interrupted session, rejected beneficiary, insufficient funds and a false threshold. Verify no success is reported without bank proof. Start a fresh preview where requested.
6. Approve a specific installment and verify the exact row and new loan remainder. Try a ranked group and a transfer followed by an installment funded from the previous destination. Confirm each step independently. Stop a later step and verify the first receipt remains accessible.
7. Exercise lost responses and process interruption with an isolated bank double. Reopen the operation. Check that an unknown result cannot be resent and that late proof results in only one receipt and one successor. Inspect diagnostics and exports for accidental credential exposure.

## Follow-up review checkpoint (R02–R05)

- Late final HTTP acknowledgements now preserve the transaction reference even if a concurrent read has marked the dispatch UNKNOWN. Terminal evidence and conflicting references are not overwritten. A contradictory rejection after an acknowledged reference remains UNKNOWN. No mutation is retried.
- Read-only OmidBank mode cannot delete a conversation containing an unresolved financial operation. The local PostgreSQL reader also rejects an OmidBank configuration before accessing the database.
- Financial HTTP conflicts expose only allowlisted recovery codes; the UI explains OTP expiry and owner-wide reconciliation blocks without retrying a POST. Existing destination re-entry and status lookup remain unchanged.
- No new migration, configuration option, model prompt or tool schema was introduced by this follow-up. Schema 13 remains required for financial mode.
- Follow-up verification: focused dispatch/read tests and syntax checks; PostgreSQL-dependent cases require the dedicated local test database. Live writes, full browser regression and the full V3 suite remain acceptance work. Do not treat these changes as proof of live settlement.
- Next: run the focused PostgreSQL tests, migrate the backed-up application database, then use the practical acceptance checklist above on an explicitly authorized mutable demo. If proof remains unknown, retain the original conversation and journal. Re-enable financial mode to reconcile; do not resend the operation.

### B08 installment status semantics and waiting indicator

Model-facing installment status filters use `OUTSTANDING` for both `UNPAID`
and `OVERDUE`, `OVERDUE` for overdue only, and `NOT_OVERDUE` for unpaid
non-overdue only. Legacy model `UNPAID` operands normalize to `OUTSTANDING`;
explicit raw typed query `UNPAID` remains exact. These are query operands, not
new bank statuses. The shared query/analysis executor preserves original row
statuses, applies the requested date period, and supports nested AND/OR filters.
Existing ranked payment and funding workflows already select both unpaid states;
financial authorization and execution are unchanged. Undated rows cannot be
assigned to a requested period.

The Playground shows a small elapsed waiting indicator below the submitted user
message, starting before HTTP admission, retaining the start on admission, and
recovering from the persisted message timestamp for an active run after reload.
It is removed on terminal events, submission failure, conversation changes, or
unavailable event streams (use the existing recovery control). No server-side
state or schema changes are required.

Focused local verification: 243 Python tests passed, one PostgreSQL-dependent
funding test skipped (no test database URL); Chromium Playground test passed;
JavaScript syntax and 10 chart/table regression assertions passed. Live OmidBank
and company LLM acceptance remain owner-side checks.
