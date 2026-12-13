# Niusha repository guide

V3 is the sole application. Follow `app/v3/AGENTS.md` and the current OmidBank integration guide. Preserve `/`, `/v3`, `/api/v3/*`, `app.main:app`, and existing V3 configuration and security boundaries. V1 and V2 are retired; do not reintroduce their runtimes or fallback paths.

- Keep architecture simple and changes scoped to the requested milestone.
- LLM owns semantic interpretation; backend validates and executes deterministically. No phrase lists, regex intent classifiers or scenario-specific routing.
- Preserve authoritative provider isolation, owner scope, confirmation, OTP, idempotency and reconciliation. Use synthetic data only.
- Preserve Persian Unicode and stable response contracts. Render user data safely in the UI.
- Never expose secrets or commit `.env`. Run relevant regression tests and report limitations. Do not commit without owner approval.
