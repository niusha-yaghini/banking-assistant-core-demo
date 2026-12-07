# M01 — V3 Foundation & Core Contracts

Status: implementation delivered; owner acceptance and commit pending. M00 was
accepted by the owner (local `v2-frozen` tag, `feature/niusha-v3`, documentation
commit/push reported). M01 was built against `banking-assistant-core(4).zip`,
not an older V2 snapshot. The approved M00 design documents remain unchanged.

## Scope and implementation

- `app/main.py`: additive V3 bootstrap, router registration, and lifecycle call.
  Existing V2 logic, root redirect, configuration and static mount preserved.
- `app/v3/contracts.py`: provider-independent typed, versioned record shapes for
  conversation, message, run, task, operation, tool call, observation, interaction,
  response, execution event, compact conversation state, value references and
  structured errors. Reject unknown fields and incompatible schema versions;
  strict nonnegative revisions and timezone-aware timestamps; preserve original
  user text. Top-level frozen records are not a substitute for immutable durable
  storage. JSON payloads are intentionally generic until the owning milestones
  define and validate domain-specific schemas. The response block union is
  text-only for M01. Contract validation does not grant authorization or validate
  real reference ownership. No lifecycle transitions or dispatch implemented yet.
- `app/v3/security/context.py`: separate session and bound security context,
  owner/chat/permission/expiry guard, no model-controlled rebinding. Actual
  authentication and authorized repository lookups are not implemented yet;
  never deserialize this context from untrusted client or model payloads.
- `app/v3/security/local_access.py`: direct loopback by default; explicit private IPv4 LAN opt-in in the M01 LAN fix;
  rejects unauthorized peer/server/Host, forwarded headers, inconsistent origins
  and cross-site/same-site requests. This is not bank/customer authentication.
- `app/v3/config/settings.py`: independent `NIUSHA_V3_*` opt-in and validated
  settings. M01 only accepts MOCK environment. Initial full catalog baseline
  follows M03/M08 plan. Model and budget values are configuration only, not
  evidence of an active provider. Unknown future env keys are not used in M01.
- `app/v3/bootstrap.py`, `runtime/foundation.py`, `api/`: app-scoped lifecycle,
  safe configuration rejection, `/v3` HTML and `/api/v3/health` JSON.
- `app/v3/observability/foundation.py`: structured safe startup/shutdown and
  configuration rejection logging via `niusha.v3.foundation`. No raw config or
  secrets. Initial process logs only; persistence and traces come with M02+.
- `static/v3/`: independent responsive stylesheet and health-only JavaScript.
  Uses the existing shared font asset, not V2 UI code. The HTML resides under
  `app/v3/api/` so the development page is served by its guarded route.
  History, Mock Banking Data and Inspector are collapsible; the composer and
  New Chat are disabled, with truthful milestone descriptions.
- `tests/v3/`: schema, permission, scope, config, lifecycle, local API, version
  isolation, architecture and relevant regression checks.

No new dependencies, no changed V2 source files or V2 frontend files, no
migration, no deleted files. The only modified existing file is `app/main.py`.
No external provider, database, cache, real authentication, agent loop, banking
adapter, task execution or persistence is enabled by this milestone.

## Local setup

Extract the M01 ZIP at repository root (on the V3 feature branch). Do not replace
existing `.env`; append or update these V3-only settings:

```dotenv
NIUSHA_V3_ENABLED=true
NIUSHA_V3_ENVIRONMENT=MOCK
```

Other validated settings are documented in `v3.env.example`. Keep all existing
V2 configuration intact. V3 defaults to disabled if not explicitly enabled.
Launch the same application as before:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Use a direct local browser by default. For authorized private LAN development,
see the LAN amendment below. V2 LAN opt-in does not apply to V3. `/` still redirects to `/v2`. `/v3` displays the development shell
and `/api/v3/health` gives `foundation_ready` with HTTP 200 after lifespan starts.
The response contains `agent_available=false`, `persistence_available=false`,
`banking_available=false`. When disabled, invalidly configured or not started,
health returns HTTP 503 with the corresponding safe status; the local shell
remains accessible to explain readiness. Unauthorized and non-development ingress returns 404. `/docs` includes the V3 health contract. Static CSS/JS are harmless
assets under the existing static mount, not protected user data.

## Verification performed in the development container

Environment: Python 3.13.5, FastAPI 0.128.2, Pydantic 2.13.5, HTTPX 0.28.1,
Node 22.16.0. Intended repository runtime remains Python 3.12; it was not
available in the container. No dependency changes.

| Check | Result |
|---|---|
| `python -m compileall -q app/v3 app/main.py` | Passed |
| `python -m pytest -q tests/v3` | 63 passed |
| Selected existing V2 configuration / readiness tests | 20 passed, 196 deselected |
| `python -m pytest -q tests/test_v2_contracts.py` | 4 passed |
| `node --check static/v3/playground.js` | Passed |
| Node mock-DOM health state/refresh smoke (five statuses) | Passed; not a browser test |
| Real Uvicorn HTTP smoke | Passed: /, /v2, V2 disabled readiness, /v3, health, static assets, /docs; denied foreign origin |
| Default Uvicorn lifecycle logging | Passed: startup/shutdown events visible |
| Chromium visual/navigation smoke | Blocked by environment `ERR_BLOCKED_BY_ADMINISTRATOR`; not passed |

Selected V2 regression command:

```powershell
python -m pytest -q tests/test_v2_playground.py -k "test_invalid_v2_output_budget_blocks_readiness or test_invalid_v2_context_window_blocks_readiness or test_invalid_v2_model_blocks_readiness or test_hazm_initialization_failure_blocks_readiness or test_disabled_v2_does_not_initialize_hazm or test_unapproved_v2_origin_fails_closed"
```

The full V2 banking and browser suites were not run. Hazm 0.12.1 was not installed
in this container; the actual configured model and the owner's Python 3.12 / Windows
environment were not available. No live model or bank test was attempted. The
LAN isolation test initially expected V2 LAN mode without its required enable
flag; the test setup was corrected and the final full M01 suite passed.

## Owner acceptance gate

1. Start the existing application. Open `/v2` and verify normal existing V2
   readiness and a known synthetic balance inquiry; do not change V2 settings.
2. Open `/v3` directly on loopback. Expect foundation-ready status, collapsible
   panels and disabled message composer/New Chat. Refresh health should work.
3. Open `/api/v3/health`: expect 200, V3/M01, MOCK and all unavailable flags false.
4. Check `/docs` for the V3 health API; root still redirects to `/v2`.
5. Optionally temporarily set `NIUSHA_V3_ENABLED=false` and restart: V3 health
   returns 503 `disabled`; V2 still works. Re-enable V3 and restart afterward.
6. Run `python -m pytest -q tests/v3` from the project root.
7. Review changes, then commit once approved:

```powershell
git add app/main.py app/v3 static/v3 tests/v3 docs/architecture/v3/m01-implementation.md docs/architecture/v3/v3.env.example
git diff --cached --stat
git commit -m "feat(v3): establish application foundation and core contracts"
```

M02 (persistent storage and conversation foundation) starts only after M01
acceptance. PostgreSQL/Redis configuration and migrations are deliberately not
included here. No Git operation has been performed on the owner's repository.


## M01 amendment — direct private LAN access

Owner requested access from the company LAN after observing HTTP 404 on
`http://192.168.250.56:8000/v3` while running Uvicorn with `--host 0.0.0.0`.
The original loopback policy intentionally denied this request. This amendment
adds explicit, independent V3 opt-in; it does not change V2, app/main.py,
financial authority, or the M01 feature scope.

Example (verify the actual subnet using ipconfig or the authorized V2 network
configuration; /24 is an example, not a verified company network mask):

```dotenv
NIUSHA_V3_ENABLED=true
NIUSHA_V3_ENVIRONMENT=MOCK
NIUSHA_V3_ALLOW_LAN=true
NIUSHA_V3_ALLOWED_NETWORKS=192.168.250.0/24
NIUSHA_V3_ALLOWED_HOSTS=192.168.250.56,localhost,127.0.0.1
```

Restart with:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers
```

Both `/v3` and `/api/v3/health` use the same validated policy. LAN mode requires
V3 enabled, MOCK, local development, explicit RFC1918 IPv4 client CIDRs and
explicit private server IP allowlist (loopback aliases optional). Multiple CIDRs
and hosts may be comma-separated. Public networks, wildcards, missing lists,
invalid CIDRs and forwarded/cross-origin requests fail closed. Native IPv6 LAN
and DNS hostnames other than localhost are deliberately out of scope; mapped
IPv4 peers are normalized. Loopback remains available under the original policy;
LAN opt-in also supports loopback access on a wildcard bind when the requested
loopback host is allowlisted. Invalid configuration can still be diagnosed via
loopback-only binding. Do not trust proxy headers or expose this development
server to the internet. This is a network restriction, not user authentication;
any permitted peer can see the synthetic M01 shell. Before exposing persistent
customer-specific data or banking operations, implement authenticated,
conversation-scoped access and appropriate transport security. Do not use real
bank or customer data. Restrict Windows/network firewall to authorized subnets
under company IT policy; do not disable the firewall.

Verification of this amendment: 114 V3 tests passed (63 existing + 51 new LAN
cases); 20 selected V2 playground regressions and 4 V2 contract tests passed.
Real Uvicorn on 0.0.0.0: private interface and loopback returned 200 for page,
health and assets; disallowed Origin, forwarded header and spoofed localhost
Host returned 404 on the private interface. The actual Windows/company LAN and
browser visual behavior were not tested in this container. Full V2 banking
suite was not run (Hazm unavailable). No dependency or V2 source changes.

Owner acceptance: apply amendment ZIP after M01, set V3 LAN configuration,
restart, open the V3 page and health from an authorized workstation, verify V2
still works and run tests/v3. Commit after acceptance. M02 remains out of scope.
