# M03 — Intelligence Provider & Agent Loop

Based on `banking-assistant-core(4).zip`, M01 foundation/LAN/UI patches, M02 storage and ordering/delete patch. Apply this ZIP over the accepted M02 working tree. No V2 files, shared `app/main.py`, database migration, Docker configuration or dependency files changed. No files are deleted. Existing V3 data and LAN settings remain intact.

## Enable

Keep existing `.env` storage and LAN settings. Add or update (do not duplicate):

```dotenv
NIUSHA_V3_AGENT_ENABLED=true
NIUSHA_V3_INTELLIGENCE_PROVIDER=ollama
NIUSHA_V3_OLLAMA_URL=http://127.0.0.1:11434
NIUSHA_V3_MODEL=qwen3.8:27b
```

The URL above is an example for local Ollama. Use the already-authorized Ollama origin configured in V2 if it is remote. Use a literal loopback or RFC1918 IPv4 origin and an installed explicit model tag. Do not copy V2 settings into V3 implicitly; do not download another model just to test. No cloud delegation. The first inference checks `/api/show` for native tools and rejects remote metadata. `mock` is an explicit test provider, not an automatic fallback. `AGENT_ENABLED=false` preserves M02 mode.

Start the existing PostgreSQL container if needed; no Redis is required. Stop the old backend and run `python -m scripts.run_v3 --host 0.0.0.0 --port 8000`. Health must show milestone M03, persistence_available=true, agent_available=true, provider=ollama (or mock), banking_available=false. Agent availability is runtime readiness, not proof of Ollama connectivity. The first actual message tests model availability.

## Execution

POST `/api/v3/conversations/{conversation_id}/messages` accepts `client_message_id`, `content`, `expected_version`, returns HTTP 202 and the durable Run. Existing database admission transaction reserves one run per conversation; duplicates with the same ID/content do not insert a second message. Runtime queues up to 32 local jobs, starts one by default, obtains recent scoped history, constructs the initial chronological context, then calls the provider. Limits: 8 iterations, 20 tool calls, 120s queue timeout, 180s per inference, 300s processing timeout by default. These are configurable starting settings. The scheduler slot is held for an entire run in M03; parallel graph execution is M04. Context uses a conservative UTF-8 byte budget and preserves the current request; token-estimation/profile comparison is M08.

The provider uses native `/api/chat` messages and tool schemas with server-default thinking, non-streaming generation, temperature .7, top_p .8, top_k 20, seed 42, keep_alive 30m. Reasoning is discarded. The only temporary capability is `available_capabilities`: typed empty arguments, read-only fixed metadata, authorized against the bound scope. Tool calls are validated as a complete batch; unknown/malformed/repeated calls fail safely. Native assistant tool-call and tool result roles are maintained within a run. Full registry, observations and graph are M04; no bank data or financial effects exist in M03. The final plain text response and terminal state/event are stored atomically; failed runs retain the user message without a fabricated answer.

GET `/api/v3/conversations/{conversation_id}/runs/{run_id}` gives status. GET the same path plus `/events` for SSE, supporting `Last-Event-ID` or `after`. SSE uses persisted sequence numbers and periodically reconnects; it streams execution metadata, not partial model tokens. Inspector displays inference duration, token counts as reported by provider, context bytes/messages, tool completion and terminal status. Model content is rendered as text, not executable markup. Opening/switching history does not call the model.

The single-worker launcher is required. A separate PostgreSQL session advisory lock blocks overlapping startup recovery. At restart, orphaned queued/running runs are marked FAILED/SERVER_RESTART, without replay. On graceful shutdown scheduled jobs are cancelled; any unfinished durable state is repaired at next startup. If storage fails during finalization, runtime disables further admission and requires restart after storage recovery. Distributed leases/fencing and advanced cancellation UI are not implemented. Demo browser cookie and LAN boundary are inherited from M02, not real bank authentication.

## Security and known limitations

MOCK synthetic data only. Conservative text admission/output guard rejects recognizable credential patterns and sequences of four or more digits (including Persian numerals); this may reject legitimate numeric text and is not comprehensive DLP. Never enter real customer data, identifiers, credentials, OTP, PIN or secrets. UI does not claim that free-form model responses are verified banking facts. No real banking actions, no cross-chat retrieval, no raw thinking/prompt capture in traces. The prompt cannot guarantee model behavior; actual social/domain behavior must be evaluated on the installed model. Existing history is scoped and only safe text is included. Browser demo identity is unchanged. No new database migration.

## Verification

- `python -m pytest -q tests/v3 -p no:cacheprovider`: 172 passed, 8 skipped in local build environment. Includes previous 141 tests (one M02 static HTML assertion updated for opt-in composer), plus 31 new deterministic tests. Skips: five M02 PostgreSQL cases, one Redis case, two M03 PostgreSQL cases. No local PostgreSQL, Redis, psycopg or live Ollama available. Windows/browser acceptance remains owner-side.
- `python -m pytest -q tests/test_v2_contracts.py tests/test_v2_ollama_provider.py -p no:cacheprovider`: 39 passed, 3 failed, both on the reconstructed pre-M03 baseline and the M03 tree. Same three pre-existing failing V2 Ollama tests: registry tool count, string arguments rejection, runtime financial-gate trace. No V2 changes.
- Python compilation, JS syntax check, archive integrity and changed-file-only check performed before packaging.

## Owner acceptance

1. With explicit `mock` provider, send synthetic greetings; verify two inference events and one capability tool event, followed by RUN_COMPLETED and persisted assistant response.
2. Switch to `ollama`, restart, send `سلام نیوشا، خودت رو معرفی کن` and `چه قابلیت‌هایی داری؟`. Model must respond naturally without claiming access to banking data. Tool calls are selected by model; not required on every greeting.
3. In chat A send a synthetic fact (`اسم آزمایشی من سپهر است`), then ask for it in A. In new chat B ask the same question; it must not have A's history. Reopen A; messages persist, no inference on navigation. Repeat after server restart.
4. Check two chats, rename/delete, reload and existing V2 functionality. Verify input rejects `OTP: ۱۲۳۴` with no persisted message. During a run switch chats; returned message belongs only to its original conversation. Inspector should show actual sequence and terminal status. If the provider is deliberately stopped, failed run retains user input and allows another message once state is released; restore provider afterward.
5. Run deterministic tests: `python -m pytest -q tests/v3 -p no:cacheprovider -rs`. Use the existing dedicated `niusha_v3_test` database and set `NIUSHA_V3_TEST_DATABASE_URL` in the same terminal for real integration. Never point tests at the application database. With Redis unconfigured, expected total 179 passed, 1 skipped if all DB tests pass. No Redis installation required. Real-model and browser results are not pre-certified.

Suggested commit after acceptance: `feat(v3): implement provider abstraction and adaptive agent execution loop`.
