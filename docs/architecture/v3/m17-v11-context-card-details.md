# M17-v11 — Context recovery and MOCK card details

## Observed failure
The recorded GLM/vLLM trace calculated debt / balances correctly (5600000000 / 1070000000, ratio 5.233645). The fourth inference was rejected locally because its UTF-8 byte proxy was 14340 against 14336. No fourth provider request was made. Provider tokens and byte proxy are distinct metrics.

## Changes
- Retain the original context policy and mandatory native assistant/tool role groups. If an adaptive hybrid continuation cannot fit after evicting unused read wrappers, evict unused, non-discovered eager schemas as well, preserving used schemas and pending financial continuation routes. The removed tools remain discoverable and subject to normal authorization. Genuine budget exhaustion still fails closed.
- `compare_financial_totals` compares outstanding loan debt and account balances (divide, difference, or comparison), reading one authorized snapshot and rendering deterministic output. No card double counting, no write, no arithmetic in the model. Zero denominator is explicit.
- `card_details` selects an owner-scoped card alias or returns a selection block. The persisted response block contains aliases only. The Playground requests details from the conversation-scoped, no-store `GET /mock-banking/card-details?alias=...` route only after a click. The Mock Banking Data cards section uses the same component. The route has no model or arbitrary customer selector; unknown/nonunique aliases are denied. Values are generated deterministically from the persisted synthetic card/account identity; the last two card digits agree with the existing mask. No real PAN, real IBAN, real CVV2, PIN, or payment authorization is introduced. Test CVV2 is a `TEST-` label. The full mock values are display-only and are not added to model tools, bank observations, chat history or the semantic catalog. This is not a real-bank authentication or card vault design.
- New terminal tools are discoverable at small budgets and initially advertised when `num_ctx >= 32768`. The model still selects tools; there is no new keyword router. At the old budget the recorded multi-step path is still supported. Do not infer completion of arbitrary intermediate computations.

## Deployment
Incremental patch over M17-v10 + vLLM provider. No migrations, dependencies, resets, or provider changes. Recommended `.env`: `NIUSHA_V3_NUM_CTX=32768`, `NIUSHA_V3_MAX_OUTPUT_TOKENS=2048`. This yields a 30720-byte input proxy budget, not 30720 actual input tokens. It is not a change to the server's maximum context. Restart and hard-refresh. Larger configured context must fit the actual served model limit. Retain the existing GLM provider and database configuration.

## Acceptance
Scripted regression covers the failed four-inference shape at the old 16k budget and verifies unused schema eviction; also covers one-call total comparison at 32k, card alias selection, stable mock details, permission checks, no-store HTTP route, and Chromium select/hide. Real GLM model selection and actual PostgreSQL-backed UI acceptance remain with the owner. Never use real banking data in MOCK.
