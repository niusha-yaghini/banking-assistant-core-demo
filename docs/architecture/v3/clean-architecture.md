# V3 Clean Architecture migration

The public entry point stays `app.main:app`. Use the [OmidBank integration guide](omidbank-integration.md)
for activation, provider boundaries and synthetic acceptance. The migration changes
Python ownership and wiring only. Browser routes, API shapes, storage schema 13,
financial authority and the one-command launcher are compatibility requirements.

## Baseline and migration order

At `968a6dc` V3 had 120 Python files across feature packages. The scheduler created
LLM clients and selected banking providers. A REST handler projected a bank snapshot.
Financial proposals, resolution and PostgreSQL writes shared one module. Imports inside
functions also crossed these boundaries. The reference in OmidBank_V04 uses an
explicit bootstrap and tests the dependency direction of five layers.

| Phase | Change | Verification before proceeding |
| --- | --- | --- |
| 0 | Record the public HTTP contract and run existing regressions | Compare methods, paths, input and output schemas with a synthetic configuration |
| 1 | Separate domain records, bank policy and application ports from adapters | Core imports without HTTP or database drivers, identity and financial contract checks |
| 2 | Extract read and identity use cases, move provider choice out of scheduling | Scoped access, masking, demo login, independent runtime construction and cancellation |
| 3 | Separate preparation rules from durable workflow adapters and wire providers in one place | Preview and commit agree, owner isolation, independent confirmation, OTP and uncertain dispatch tests |
| 4 | Group code by dependency direction and enforce it in regression tests | Audit all imports including deferred ones, run PostgreSQL, Redis and browser regressions and verify the container |
| 5 | Break intra-layer cycles and separate model proposals from financial views | Topological import check, standalone inner-layer import, isolated workflow lifetime and confirmation tests |

Each step can be reverted in reverse order. This migration leaves the data, provider selection, tools, routes, worker count
and database schema unchanged.
Keep the database transaction around admission, version checks, reservation and
commit intact. Never rerun a financial operation as part of an upgrade or rollback.

## Dependency rule

| Owner | May import within V3 |
| --- | --- |
| domain | domain |
| application | application, domain |
| api | api, application, domain |
| infrastructure | infrastructure, application, domain |
| persistence | persistence, application, domain |
| bootstrap.py and composition | all layers for construction only |

The composition root supplies adapters to application ports. The API authenticates
and translates requests. Application code coordinates use cases and the model.
Domain code owns validated values and business rules. Network and database
implementations live outside both inner layers. The assistant can propose
preparation only. User identity and financial authority come from trusted runtime
objects. Do not accept either from generated arguments.

## Working in the migrated tree

The renderer and public assets remain in `app/v3/api/playground.html` and
`static/v3`. Internal Python imports have changed. Follow this map when
rebasing a branch or adapting a private script.

| Former location under app/v3 | Current owner |
| --- | --- |
| config/settings.py | infrastructure/settings.py |
| contracts.py | domain/types.py for shared values, application/contracts.py for conversations and responses |
| security | domain/security for owner and text policy, api/local_access.py for HTTP access |
| banking/ports.py, storage/ports.py | application/ports/banking.py and application/ports/storage.py |
| intelligence | application/ports/llm.py for the protocol, infrastructure/llm for clients |
| banking/omidbank | infrastructure/omidbank, including the schema resources and public key |
| runtime/agent_runtime.py | composition/agent_runtime.py for wiring, application/agent/scheduler.py for scheduling |
| agent, context, interactions, responses, state | corresponding packages inside application |
| data_access, computation | domain/queries for predicates and validation, application/data_access and application/computation for reads |
| workflows/domain.py and batch.py | domain/financial/rules.py, single.py, batch.py and policy.py |
| workflows/service.py and remote.py | application/workflows for use cases, persistence/financial_ledger.py for SQL |
| storage/postgres.py and banking/postgres.py | persistence/conversations.py and persistence/banking.py, instantiated in composition |
| storage/migrations | persistence/migrations. The CLI remains `python -m app.v3.storage.migrate` |

### Construction and transactions

`app.main` calls `bootstrap.py`. The factories in `composition/` construct
the selected LLM and the scoped store. The store owns one lazily initialized
bank reader and financial service. The scheduler receives the selected capabilities
and the same financial service used during the final persisted transition.
The API receives safe profile projections from the directory. Bank credentials
remain in the adapter. An absent OmidBank reader cannot silently produce fixture data.

A financial proposal enters `application/workflows/proposals.py` or the native
tool validator. Domain rules validate the proposal against scoped evidence.
`presentation.py` projects the live form or historical summary. Financial
workflow methods use `application/ports/financial.py` within the caller's
transaction. Keep the conversation lock, event, optimistic versions and draft
creation together. For OmidBank, commit reservation and challenge consumption
before the single external send. Reconciliation reads authoritative evidence.
A confirmation for one step never authorizes a later step.

### Checks and rollback

Run the fast architectural checks from the repository root.

```powershell
python -m pytest -q tests/v3/test_architecture.py tests/v3/test_public_api_contract.py
python -m scripts.run --check-config
docker compose config -q
```

The API fixture captures the pre-migration synthetic configuration with financial
workflows enabled. It covers 37 HTTP operations on 31 paths and 59 schemas.
Review any fixture change against the public API. The guarded HTML routes,
dynamic authorization, streaming behavior and actual transitions also need
the full regression suite described in the integration guide.

Use an isolated database named `niusha_v3_test`, isolated Redis and Chromium
for the full suite. Check packaged SQL migrations, JSON operation schemas and
the simulator public key in the built image. Deploy from a complete Git checkout.
Copying only new files onto an older tree can leave obsolete modules in place.
The prior release is `968a6dc`. To roll back, deploy that complete revision
against the same schema 13 after checking for active runs and unresolved operations.
A rebuild ends browser sessions. Reconcile uncertain operations without resending.

## Migration verification

The baseline passed 1,165 tests. After the migration the suite passed 1,173
tests with no skips, including the original cases plus eight contract,
composition and dependency checks. The run used a dedicated PostgreSQL 16
database, Redis 7 and Chrome for the Chromium tests. The test client emitted
one Starlette deprecation warning. All 33 extracted financial statements
matched the prior SQL. All 13 migration files and the three simulator assets
retained their content.

A separate Docker Compose build ran on an internal network with a synthetic
demo account, the mock LLM and the OmidBank adapter. Health reported storage,
Redis, agent and workflow readiness. Both HTML routes, the demo session, JS
and CSS returned HTTP 200. This verifies startup and packaging only. The test
did not contact the company model or simulator. Production acceptance and
any authorized live simulator effects remain separate.
