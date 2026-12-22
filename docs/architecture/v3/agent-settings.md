# V3 agent settings

Open **استودیوی Agent** below **تنظیمات حساب** in the conversation sidebar. Choose the catalog strategy, change individual switches or whole groups, then press **ذخیره تغییرات**. Search matches Persian titles and registry names. The reset button stages server defaults until the user saves.

Settings apply to the next admitted message across the authenticated demo account. Two browsers using the same account share preferences. A running request keeps its original snapshot. The Playground summary shows the catalog strategy used by the selected run. The health panel shows the deployment default.

## Workspace navigation

The sidebar opens settings and read-only pages in the center pane. Returning to the current chat preserves the unsent message. The bank dashboard shows accounts, loans and installment rows from the existing scoped snapshot. Hiding amounts also conceals these rows. The contacts page uses only the masked saved destinations returned by that provider. Vehicle services remain disabled without an integrated provider. Operation history reads up to 100 records for the chosen conversation. It does not perform a confirmation or reconciliation.

The first accepted user message supplies up to 60 characters of single-line title text. Existing unrenamed chats with the default title use a scoped projection of the first user message. This leaves their timestamps, ordering, state versions and events unchanged. Explicit renames take precedence, including an explicit rename back to the default title. Empty conversations and messages that fail the synthetic text policy retain the default.

## Model input

| Mode | Initial native schemas |
| --- | --- |
| Default | Preserves the server's existing profile. Workflow-first hybrid starts with eager workflows and discovery. |
| Full Catalog | All enabled and currently authorized capabilities, with compact model-facing definitions. |
| On-demand Retrieval | The discovery tool when more capabilities exist, plus available starred tools and an eligible active draft continuation. |
| Pre-retrieval | The on-demand set plus up to 1–16 relevant additional schemas, 5 by default. |

Pre-retrieval uses token overlap with registered Persian titles, names and descriptions, weighted by inverse document frequency. There is no semantic router. A zero-match turn can still discover tools. Only the model selects calls and arguments. The star controls initial visibility in the two retrieval modes. A history recall tool needs a current-chat memory record. Draft continuation requires an eligible current draft. A tool's availability can therefore differ from its enabled state.

The context profile controls how prior turns are selected. Sending history, making a supplemental narration call, and recognizing simple text selections are independent opt-outs within deployment limits. Turning off history preserves the transcript and leaves the memory tools separately selectable. Restricting financial preparations also blocks free-form legacy preparation and automatic text selection to avoid bypassing the selected tools.

The configured context byte proxy and output reserve still apply. Full mode retains the entire authorized initial tool set. A request that cannot fit fails with `CONTEXT_BUDGET`. Reduce enabled tools, remove pins or choose a retrieval strategy for large turns. Later response repair can narrow the schemas. The inference event includes the revision, catalog mode, pin and retrieval names, actual exposed tools and budget diagnostics.

## Boundaries and storage

- `GET /api/v3/agent-settings` returns registered options, dependencies, defaults, the current preferences, a session-bound scope and a revision. `PUT` takes the scope, revision and preferences. A stale revision or changed session returns HTTP 409. Refresh the editor before saving again.
- The backend obtains account identity from the same trusted session as conversation routes. Invalid capability names, disabled pins, duplicate names, unsupported options and extra fields are rejected. Users cannot select providers, endpoints, credentials, model permissions or deployment flags.
- `application/agent/catalog.py` builds the inventory and the authorized per-turn registry. Disabled dependencies are removed before plan compilation and discovery. The executor keeps its original strict schemas. A saved account selection is checked again before resuming its read workflow.
- Tool preferences control the assistant's entry points. Other enabled tools may read the same authorized information. Dashboard actions and trusted forms remain independent. Approval, OTP, idempotency and reconciliation continue to use the banking service.
- `application/ports/storage.py` defines the preferences port. PostgreSQL stores one current revision per customer in `niusha_v3.agent_preferences`. Updates use a conditional insert or versioned update. No settings data is stored in Redis or browser storage.

## Deployment and checks

Back up the application database before upgrading. For an existing healthy schema 13 Desktop deployment, `docker compose up -d --build` adds migration 14 under the migration lock. The database role needs permission to create this table. The launcher skips automatic upgrades of older databases. For a native launch or a clean database use the existing explicit command `python -m app.v3.storage.migrate` before startup. Migration 14 adds the preferences table and migration record only. A pre-14 application binary checks the maximum schema version, so restore a compatible database backup before rolling back to that binary.

Run `python -m pytest tests/v3/test_agent_settings.py tests/v3/test_architecture.py tests/v3/test_public_api_contract.py`. The PostgreSQL tests require a dedicated synthetic `niusha_v3_test` database. Browser coverage uses Chromium and a scripted provider. Manual acceptance should include concurrent tabs, a disabled dependent workflow, all four modes, and representative multi-step requests on the configured local model.
