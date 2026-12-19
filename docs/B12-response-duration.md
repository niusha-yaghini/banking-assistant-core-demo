# B12 partial delivery

Response duration is derived from the persisted user message timestamp and the scoped RUN_COMPLETED event timestamp. It includes queue time, survives refresh and works for historical completed runs. No schema migration. Failed/cancelled runs do not display a successful response duration. No browser-local persistence.

Recipient directory blocker: simulator contracts/operations.json has inquiry_destination_card and get_selected_cheque_recipients, but no transfer beneficiary list operation. bank_api/external_destinations.py migrate_seeded_contacts reads seededBeneficiaries and registers external destinations; bank_api/sim_v21/cheque.py returns a separate selected_recipients dictionary populated by cheque drafts. Neither is a transfer directory API. Do not substitute cheque recipients or copy fixture data. The remote inspector explicitly reports UNAVAILABLE instead of implying an empty directory. Local mock behavior remains unchanged. Request a documented read-only transfer directory endpoint from the simulator provider, with owner scope and destination types.

Validation: 38 passed, 6 skipped (PostgreSQL integration requires configured test DB). No live bank or browser acceptance test. No simulator modifications.
