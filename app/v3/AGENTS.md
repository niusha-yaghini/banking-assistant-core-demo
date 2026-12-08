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

## M02 storage boundary
- PostgreSQL `niusha_v3` schema is the only durable application source. Redis
  is optional and its short-lived version hints are never read as authoritative.
- `ConversationRepository` navigation accepts a trusted MOCK Session; a bound
  SecurityContext is required for chat content, State, runs and events. Do not
  rebind this context in agent tools. The browser demo credential is not bank
  authentication and never grants any banking permission.
- Explicit migration precedes enabling storage. The new dependency list is
  `requirements-v3.txt`; do not change frozen V2 dependencies. On Windows use
  `python -m scripts.run_v3` for the compatible selector loop.
- M02 has no public message write endpoint or provider. The atomic admission and
  transition primitives are internal groundwork for M03. Do not fake assistant
  responses or activate the composer until M03 is accepted.
- Use only synthetic text. Before exposing natural-language writes in M03,
  implement sensitive-input policy and do not persist credentials/OTP/PIN or
  raw sensitive data in logs, events or diagnostics.
