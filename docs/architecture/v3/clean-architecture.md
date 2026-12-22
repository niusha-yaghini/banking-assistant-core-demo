# V3 Clean Architecture migration

The public entry point stays `app.main:app`. Use the [OmidBank integration guide](omidbank-integration.md)
for activation, provider boundaries and synthetic acceptance. The migration changes
Python ownership and wiring only. Browser routes, API shapes, storage schema 13,
financial authority and the one-command launcher are compatibility requirements.

## Baseline and order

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
| 4 | Group code by dependency direction and enforce it in CI | Audit all imports including deferred ones, run PostgreSQL, Redis and browser regressions and verify the container |

Each step can be reverted in reverse order. No data conversion, new provider,
new tool, route change, new worker or database migration is planned.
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
| bootstrap | all layers for construction only |

The composition root supplies adapters to application ports. The API authenticates
and translates requests. Application code coordinates use cases and the model.
Domain code owns validated values and business rules. Network and database
implementations live outside both inner layers. The assistant can propose
preparation only. User identity and financial authority come from trusted runtime
objects. Do not accept either from generated arguments.
