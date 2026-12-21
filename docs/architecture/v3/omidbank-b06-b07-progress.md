# B06/B07 partial delivery

> Historical milestone. See the [current integration guide](omidbank-integration.md) for supported operations, settings and migrations.

Base: project archive 9 plus demo-session diagnostics patch. Enable `NIUSHA_V3_WORKFLOW_FIRST_ENABLED=true`, `NIUSHA_V3_TOOL_CATALOG_MODE=hybrid`; retain `NIUSHA_V3_FINANCIAL_WORKFLOWS_ENABLED=false`. No migration. Do not use --legacy-agent for normal operation.

B07: terminal account overview accepts the OmidBank observation source; query and aggregate workflows use the configured remote semantic reader. Transaction account selection resumes against a fresh remote snapshot, not local bank rows. The comparison of loan debt and account balances does not require a complete installment schedule. Card details and affordability using local fee policy remain unregistered for OmidBank. No changes to identity or chat ownership.

B06: vendor v2.2.0 financial operation contracts extracted into a separate manifest and a pure payload validator. This is not a dispatcher. Remote writes remain disabled. The existing financial service assumes a local atomic SQL transaction and cannot safely be reused for remote effects. Remaining work: durable operation intent and dispatch journal, confirmation revision, remote account ID resolution, same-session OTP/step references, receipt reconciliation and unknown-outcome handling, per-operation eligibility and API integration, then sequence/batch/conditional integration. No automatic replay of ambiguous writes. No real bank access.

Checks: scripted terminal account overview and SUM with remote-shaped synthetic snapshots; financial payload validation and read-client isolation. These are not live Qwen, PostgreSQL, or OmidBank tests. Account selection against a live server remains unverified. Remote snapshot is non-atomic and may hold a database transaction during structured continuation; optimize in later work.
