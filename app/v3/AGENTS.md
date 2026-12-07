# Niusha V3 development boundary

Read `docs/architecture/v3/architecture-overview.md`, `architecture-decisions.md`,
`component-contracts.md`, `security-invariants.md`, `implementation-roadmap.md`
and `testing-strategy.md` before implementing a milestone. The V2-specific
single-inference, tool and lifecycle rules in the root guide apply to frozen V2,
not to V3's approved adaptive agent. Preserve the shared development principles.

- V2 remains frozen. Never import V2 runtime, state, workflows, banking or
  provider internals from V3. Shared application wiring changes must be minimal
  and accompanied by relevant V2 regression checks.
- Build only the current milestone. No scenario-based natural-language routing,
  keyword or regex intent classifiers, or per-example prompt fixes.
- The agent interprets goals and composes approved tools; deterministic backend
  code validates permissions, calculations, state, confirmation and execution.
  Valid structured interactions use the fast path when possible.
- Keep authenticated customer and conversation scope independent from model/client
  arguments. Memory and observations are strictly scoped to the current chat.
- Do not expose financial execution or administrative capabilities as agent tools.
  Before enabling any financial effects, implement the complete confirmation,
  revalidation, durable idempotency and reconciliation requirements of M11.
- Use synthetic data only in Stage A. Never store or log credentials, OTP, PIN or
  raw sensitive data. Audit and critical state persistence cannot be optional.
- Add and run current-milestone automated tests and report limitations accurately.
  The owner performs local Playground acceptance. Deliver only changed/new files
  in ZIP, with paths, checks, explicit deletions if any and an English commit
  suggestion. Never commit without owner approval.
- M01 foundation is not an implemented agent, database, banking adapter or
  authentication service. See the M01 implementation notes for current limits.
