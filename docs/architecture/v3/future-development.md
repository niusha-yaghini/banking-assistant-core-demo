# Future development — explicitly out of current V3 core scope

## Stage B — Bank API integration
B01 review bank contracts and actual capabilities; B02 authentication and secure connectivity; B03 read-only adapter; B04 preparation/validation; B05 authorized execution; B06 sandbox integration tests; B07 security and production-readiness review. No assumption of raw SQL, arbitrary queries, joins, aggregates, batch atomicity, split payment or idempotency support in bank APIs. Adapter exposes only supported capabilities and bounded alternatives. Final authentication, transaction semantics, timeouts, reconciliation, fees, limits and retention need actual bank contract. Mock results do not prove production safety.

## Stage C — Production readiness
Security review, privacy/retention/purge, monitoring, recovery drills, controlled deployment, performance benchmarks and bank-approved acceptance. Separate environment credentials; do not activate production from agent or playground. Determine scale needs from measurements, then optionally separate inference workers, publishers and scheduler.

## Stage D — Adaptive Workflow Learning Engine
Only after V3 implementation, bank API connection/testing and stabilization. Separate administrative service, not conversational agent. Conversation isolation remains permanent. Learn from authorized privacy-preserving execution patterns, not raw private chat memory or reusable customer identifiers/amounts. Preserve versioned registry, graph dependencies, outcome validation and performance metrics now; do not implement learning in Stage A.

Levels: L1 validated plan reuse; L2 declarative workflow synthesis; L3 composite tools using approved primitives; L4 automatic optimization proposals; L5 possible code proposals through controlled development process. No code generation needed for first levels. Workflow definitions parameterize values and reference existing approved capabilities; no arbitrary executable code, credentials or new permissions. Future declarative executor must validate schemas, graph topology, dependencies, effects and bounds. Response definitions may also be composed.

Pipeline: analyze sanitized execution signatures → identify recurring validated patterns and cost → propose draft → validate in isolated mock/sandbox → independently test correctness/security and edge cases → benchmark against agent path → authorized approval/version registration → monitor and rollback. Frequency and completed runs alone do not prove correctness. Never allow the learning service to approve itself or deploy arbitrary code to live banking environment. Keep financial confirmation and authorization boundaries unchanged.
