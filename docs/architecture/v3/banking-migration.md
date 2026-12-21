# Banking migration — B02 foundation

> Historical milestone. See the [current integration guide](omidbank-integration.md) for supported operations, settings and migrations.

Local mock remains the only executable provider in B02. `NIUSHA_V3_BANKING_PROVIDER=local_mock` is optional and defaults to the existing behavior. Unsupported provider values fail configuration; never fall back to mock. The reader and local transactional port are separate. The latter preserves the existing PostgreSQL atomicity and is not a remote execution interface. Remote dispatch, durable reconciliation and session management remain B03–B06 work.

Approved target: demo2 default in restricted demo mode, explicit authorized account switching, stable internal user identity mapped to bank customer identity, server-side owner-scoped conversation history across devices sharing the same backend. No shared credentials or approval grants across devices. No automatic fallback. Remove local banking fixtures after migration, retaining application persistence. No identity/UI migration in B02.

Repository financial finalization and analytical continuation currently compose the configured local transactional port. Custom transactional provider injection is not supported end-to-end yet.
