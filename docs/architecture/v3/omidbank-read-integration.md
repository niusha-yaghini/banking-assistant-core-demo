# B03–B05 integration (demo only)

> Historical milestone. See the [current integration guide](omidbank-integration.md) for supported operations, settings and migrations.
Apply over V8 + B02. Keep local_mock as default until configured. No remote financial execution. Never expose this demo selector to untrusted users or real customer data. Every authorized visitor can select either configured demo identity; this is not production authentication.

Install `httpx==0.28.1 jsonschema==4.23.0 cryptography==50.0.2` in the Niusha virtual environment. Stop the application and back up PostgreSQL before applying migration 11 (`python -m app.v3.storage.migrate`). Use the same backend/database from all devices. Configure existing private LAN allowlist if necessary. Do not expose HTTP to the internet.

Set these values in the existing `.env` (replace placeholders using the vendor guide; do not commit credentials):

```dotenv
NIUSHA_V3_BANKING_PROVIDER=omidbank
NIUSHA_V3_MOCK_BANKING_ENABLED=true
NIUSHA_V3_FINANCIAL_WORKFLOWS_ENABLED=false
NIUSHA_V3_WORKFLOW_FIRST_ENABLED=false
NIUSHA_V3_READ_TOOL_TIMEOUT_SECONDS=120
NIUSHA_V3_OMIDBANK_BASE_URL=http://192.168.250.199:7060
NIUSHA_V3_OMIDBANK_API_KEY=<vendor API key>
NIUSHA_V3_DEFAULT_DEMO_USER=demo2
NIUSHA_V3_OMIDBANK_DEMO_USERS='[{"username":"demo2","password":"<demo2 password>","national_code":"0000000002","mobile_number":"09000000002","display_name":"سپیده نیک‌پی"},{"username":"demo1","password":"<demo1 password>","national_code":"0000000001","mobile_number":"09000000001","display_name":"آرمان فرهمند"}]'
```

The legacy MOCK flag enables the existing read capability registry; it does not select local data. The bundled public key is from the vendor archive; override with NIUSHA_V3_OMIDBANK_PUBLIC_KEY if rotated. Bank login is fresh per snapshot; no token persisted or shared across devices. User-scoped conversation IDs derive from a stable provider/customer identity, independent of browser session. Old anonymous mock chats remain untouched and are not assigned to a bank user. Profile selection is server allowlisted and replaces the browser cookie. Each device has its own cookie. Old sessions from other devices remain valid. Switching while a run is active is blocked in UI. Existing server owner checks remain in force.

Limitations: snapshot is sequential, bounded and not atomic across API calls. Full statement pagination capped at 20 pages per account and 1000 mapped rows total; excess or incompatible amounts fail closed. Current integer toman contract rejects fractional toman. Loan aggregate fields are shown in inspector with null preserved. Undeclared schedules are not fabricated; global installment queries fail closed if any schedule missing; native per-loan reads can work for declared schedules. Payment history, destinations, transfer methods, bank policy and detailed card data are not implemented for remote provider. Workflow-first routing is disabled in this mode pending B06/B07; basic native reads and semantic queries/computation remain enabled. Production authentication, live PostgreSQL multi-device tests, Qwen regression, and durable financial dispatch remain pending.
