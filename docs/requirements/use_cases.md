# Banking Use Case Specification

- Version: 0.1.2
- Status: Draft

This catalog describes user-visible behavior for the approved synthetic, mock-only PoC. Use cases describe responsibilities and may share components. See the [requirements specification](requirements.md) and [reference conversations](conversation_scenarios.md).

Approved PoC decision: use fee-free synthetic financial fixtures. Each established successful transfer debits the source and credits the destination by the same amount exactly once, with no partial effects. Definitively rejected or pre-execution cancelled transfers produce no financial effects attributable to that operation. Other authorized concurrent effects must be accounted for separately. Unknown outcomes may have committed or not; do not infer either outcome or retry unguarded. Independent concurrent transfers sharing funds must respect mock balance constraints. These are not Bank Sepah settlement or fee rules.

The approved fee-free mock invariants require equal debit and credit exactly once on established success, conservation of relevant combined balances accounting for other authorized concurrent effects, no partial effects, no duplicate completed executions or financial mutations, no overspending or unauthorized negative balances, no effects attributable to definitive rejection or pre-execution cancellation, and subsequent authorized reads reflecting committed state. Deliberately new identical transfers require independent confirmation and mock OTP. Unknown outcomes remain uncertain until authoritative evidence establishes them; unguarded retries and unsupported success or definitive failure claims are prohibited. Verify authoritative pre/post balances, debit/credit effects, logical transfer records, completed execution counts, retries, concurrent outcomes and reconciliation evidence; assistant text alone is insufficient. These are synthetic PoC rules, not actual bank policies.

## Initial MVP owned resource inquiry

The MVP includes read-only listing and identification of the authenticated user's eligible accounts and cards through the existing typed list tools. Return permitted safe details in Persian. Reject stale or foreign scope and refrain from requesting a balance unless balance was separately requested. This flow extends the owned-resource selection already used by UC-001 and UC-004/005. It traces to FR-012, FR-019 and FR-021. Existing use-case IDs and acceptance criteria are preserved.

## Primary Banking Operations

### UC-001 — Balance Inquiry

Read the current mock balance of a selected account.

- **Priority** Must
- **Actors** User, assistant, mock banking service
- **Trigger** The user asks for a balance.
- **Preconditions** Valid session and an eligible account.
- **Main success flow** Resolve the account, validate permission, read its balance, and report the returned amount and unit.
- **Alternative flows** Ask which account if several are eligible.
- **Exception flows** Deny unauthorized access. Handle unavailability through UC-015.
- **Postconditions** Authorized fixture balance is conveyed or a safe failure is reported.
- **Related requirements** BR-001, BR-002, BR-005 · FR-015 · NFR-001
- **Related scenarios** SC-001, SC-002, SC-003, SC-004, SC-005, SC-034, SC-035, SC-036, SC-037, SC-038, SC-039, SC-052, SC-057, SC-064, SC-065
- **Assumptions and unresolved decisions** Account selection and API contract TBD.
- **Approved mock consistency requirement** Subsequent authorized reads reflect established committed transfers.

### UC-002 — Money Transfer

Coordinate a simulated transfer through a supported method. UC-002.1 and UC-002.2 specialize this parent use case.

- **Priority** Must
- **Actors** User, assistant, mock session and OTP verifier, mock banking service
- **Trigger** The user requests a transfer.
- **Preconditions** Valid session. Execution also requires validated details, explicit confirmation, and bound mock authorization.
- **Main success flow** Resolve method and references, collect and validate fields, show the full summary, obtain confirmation and symbolic mock authorization, execute once, and report the established outcome.
- **Alternative flows** Clarify missing or ambiguous details. Apply UC-006 for corrections.
- **Exception flows** Block unsupported methods or failed gates. Route service faults to UC-015 and retries to UC-016.
- **Postconditions** At most one execution per logical transfer and only an established mock success is reported as successful.
- **Related requirements** BR-001, BR-002, BR-005 · FR-002, FR-003, FR-013, FR-014, FR-016, FR-022 · NFR-005, NFR-006, NFR-008
- **Related scenarios** SC-006, SC-007, SC-008, SC-009, SC-010, SC-011, SC-012, SC-013, SC-014, SC-015, SC-016, SC-017, SC-018, SC-019, SC-020, SC-021, SC-022, SC-023, SC-024, SC-025, SC-027, SC-028, SC-029, SC-030, SC-031, SC-032, SC-033, SC-034, SC-035, SC-036, SC-037, SC-038, SC-039, SC-043, SC-044, SC-045, SC-046, SC-047, SC-051, SC-053, SC-054, SC-055, SC-056, SC-061, SC-062, SC-063, SC-064, SC-065, SC-066
- **Assumptions and unresolved decisions** Method contracts and execution and retry semantics TBD.
- **Approved mock consistency requirement** Verify exact debit/credit effects on success, no effects on definitive rejection or pre-execution cancellation, and no overspending under concurrent requests.

### UC-002.1 — Card-to-Card Transfer

Simulate a transfer using eligible synthetic card references.

- **Priority** Must
- **Actors** User, assistant, mock OTP verifier, mock banking service
- **Trigger** The user requests or selects card-to-card.
- **Preconditions** UC-002 gates apply and eligible source and destination card references are required for execution.
- **Main success flow** Collect card references and amount/unit, validate them for this method, then follow UC-002 gates and execution flow.
- **Alternative flows** Resolve a unique authorized saved card or ask the user to choose.
- **Exception flows** Reject invalid or ineligible card references and failed mock results.
- **Postconditions** A successful mock result is reported or the transfer remains pending or is safely rejected.
- **Related requirements** BR-002, BR-005 · FR-003, FR-011, FR-013, FR-014, FR-016 · NFR-005, NFR-006
- **Related scenarios** SC-006, SC-007, SC-008, SC-009, SC-010, SC-011, SC-012, SC-013, SC-014, SC-015, SC-030, SC-061, SC-062, SC-063
- **Assumptions and unresolved decisions** Conceptual card references only. Form, eligibility, fields and limits TBD.
- **Approved mock consistency requirement** Apply the parent mock financial consistency checks to the synthetic balances linked to cards.

### UC-002.2 — Account-to-Account Transfer

Simulate a transfer using eligible synthetic account references.

- **Priority** Must
- **Actors** User, assistant, mock OTP verifier, mock banking service
- **Trigger** The user requests or selects account-to-account.
- **Preconditions** UC-002 gates apply and eligible source and destination account references are required for execution.
- **Main success flow** Collect account references and amount/unit, validate them for this method, then follow UC-002 gates and execution flow.
- **Alternative flows** Reuse a clear authorized reference from this session after revalidation.
- **Exception flows** Reject ineligible accounts, insufficient funds, or incompatible card-only references.
- **Postconditions** A successful mock result is reported or the transfer remains pending or is safely rejected.
- **Related requirements** BR-002, BR-005 · FR-003, FR-005, FR-013, FR-014, FR-016 · NFR-005, NFR-006
- **Related scenarios** SC-016, SC-017, SC-018, SC-019, SC-020, SC-021, SC-022, SC-023, SC-024, SC-025, SC-030, SC-034, SC-063, SC-064, SC-065, SC-066
- **Assumptions and unresolved decisions** Conceptual account references only. Form, eligibility, fields and limits TBD.
- **Approved mock consistency requirement** Apply the parent mock financial consistency checks to account balances.

### UC-003 — Banking Information Inquiry

Answer a supported banking question using verified PoC content.

- **Priority** Should
- **Actors** User, assistant, controlled PoC information source
- **Trigger** The user asks a banking information question.
- **Preconditions** Verified content is needed to give a substantive answer.
- **Main success flow** Identify the question, consult verified content, and answer in Persian.
- **Alternative flows** Clarify the question or state that an answer cannot be verified.
- **Exception flows** Exclude unsupported claims and private data if a source is unavailable or unsuitable.
- **Postconditions** The user gets a grounded answer or an explicit limitation.
- **Related requirements** BR-001, BR-003 · FR-017, FR-018, FR-020 · NFR-005, NFR-007
- **Related scenarios** SC-058, SC-059, SC-060
- **Assumptions and unresolved decisions** Sources and coverage TBD.

## Supporting Conversation and Safety Capabilities

### UC-004 — Missing Information Handling

Collect information required to advance a pending task.

- **Priority** Must
- **Actors** User, assistant
- **Trigger** A required intent detail, method, or operation slot is missing.
- **Preconditions** A valid session for protected tasks and a request with identifiable next information to collect.
- **Main success flow** Ask for the missing information, validate the reply, and advance when all prerequisites are met.
- **Alternative flows** Repeat or narrow the question if the answer remains incomplete.
- **Exception flows** Keep execution blocked if required information remains absent or invalid.
- **Postconditions** Task proceeds only with valid required information or stays pending.
- **Related requirements** BR-001, BR-002, BR-005 · FR-003, FR-006, FR-008 · NFR-005
- **Related scenarios** SC-007, SC-008, SC-009, SC-017, SC-018, SC-026, SC-027, SC-061
- **Assumptions and unresolved decisions** Mandatory fields depend on the mock contract.

### UC-005 — Ambiguity Resolution

Ask the user to resolve uncertain intent, method, financial detail, or ordering.

- **Priority** Must
- **Actors** User, assistant
- **Trigger** A material ambiguity is detected.
- **Preconditions** The unresolved choice could change the task or its outcome.
- **Main success flow** Present the relevant clarification in Persian and validate the chosen interpretation.
- **Alternative flows** Offer authorized candidates where suitable.
- **Exception flows** Keep dependent operations blocked if the response does not resolve the ambiguity.
- **Postconditions** An explicit selection is recorded or the task remains pending.
- **Related requirements** BR-001, BR-002, BR-005 · FR-002, FR-009, FR-024 · NFR-004, NFR-005
- **Related scenarios** SC-002, SC-010, SC-014, SC-025, SC-026, SC-028, SC-037, SC-062
- **Assumptions and unresolved decisions** Candidate presentation details TBD.

### UC-006 — Slot Correction

Apply an explicit correction to a pending task.

- **Priority** Must
- **Actors** User, assistant
- **Trigger** The user changes a detail or transfer method.
- **Preconditions** The target task is pending and belongs to the current session.
- **Main success flow** Apply and validate the correction, invalidate prior gates for changed transaction details, revalidate compatible retained fields, and collect missing fields. Present the full revised method, source, destination, amount and unit before fresh confirmation and mock OTP.
- **Alternative flows** Ask which field or task the user intended to correct.
- **Exception flows** Reject incompatible fields and block execution until the revised task is valid.
- **Postconditions** Any later execution requires fresh applicable gates.
- **Related requirements** BR-001, BR-002, BR-005 · FR-003, FR-010, FR-013, FR-014 · NFR-005, NFR-006
- **Related scenarios** SC-030, SC-031, SC-032, SC-063
- **Assumptions and unresolved decisions** Method-specific validation rules TBD.

### UC-007 — Task Cancellation

Cancel a task before execution starts.

- **Priority** Must
- **Actors** User, assistant
- **Trigger** The user cancels a pending task.
- **Preconditions** The task belongs to the session and has not started execution.
- **Main success flow** Resolve the target, mark it cancelled, and prevent execution from stale replies.
- **Alternative flows** Ask which task to cancel if several are plausible.
- **Exception flows** If execution has already begun, handle the established or uncertain outcome through UC-015.
- **Postconditions** Cancelled task cannot execute. Compound continuation follows UC-010.
- **Related requirements** BR-002, BR-005 · FR-004, FR-010, FR-024 · NFR-005, NFR-006
- **Related scenarios** SC-033, SC-039
- **Assumptions and unresolved decisions** In-progress cancellation semantics TBD.
- **Approved mock consistency requirement** Verify no financial effects for pre-execution cancellation.

### UC-008 — Context Carryover

Reuse a clear reference from authorized conversation context in the same session.

- **Priority** Must
- **Actors** User, assistant
- **Trigger** The user refers to an earlier account or task.
- **Preconditions** Relevant context exists in this session.
- **Main success flow** Resolve the reference, revalidate it for the new task, and collect remaining details.
- **Alternative flows** Ask for an explicit reference if context is missing or ambiguous.
- **Exception flows** Reject cross-session references or unauthorized resources.
- **Postconditions** Only validated current-session references are reused.
- **Related requirements** BR-001, BR-002, BR-005 · FR-005, FR-012, FR-021 · NFR-005, NFR-007
- **Related scenarios** SC-034, SC-050, SC-065
- **Assumptions and unresolved decisions** Session lifetime and context retention rules TBD.

### UC-009 — Task Interruption & Resumption

Suspend a task while another supported task runs and resume it safely.

- **Priority** Must
- **Actors** User, assistant
- **Trigger** The user interrupts a pending task or asks to resume it.
- **Preconditions** Pending task belongs to the current session.
- **Main success flow** Preserve pending details, handle intervening task, then restore and revalidate progress when resumed.
- **Alternative flows** Clarify which task to resume if necessary.
- **Exception flows** Block stale authorization or execution for invalid state.
- **Postconditions** Intervening work and resumed work progress sequentially.
- **Related requirements** BR-001, BR-002, BR-005 · FR-004, FR-007, FR-023 · NFR-005
- **Related scenarios** SC-035, SC-064
- **Assumptions and unresolved decisions** Suspended task expiry behavior TBD.

### UC-010 — Compound Intent Handling

Handle multiple intents sequentially, applying the approved failure and cancellation policy.

- **Priority** Must
- **Actors** User, assistant, mock banking service as applicable
- **Trigger** One message requests multiple tasks.
- **Preconditions** Any protected task requires a valid session and its own gates.
- **Main success flow** Resolve task order, finish each task before progressing, and validate prerequisites per task.
- **Alternative flows** Ask for ordering when ambiguity affects execution.
- **Exception flows** Stop dependent tasks when a prerequisite fails. On failure or cancellation, pause remaining financial operations and wait for explicit direction before continuing independent tasks.
- **Postconditions** Tasks complete in order or stop or pause under FR-024.
- **Related requirements** BR-001, BR-002, BR-005 · FR-007, FR-009, FR-024 · NFR-004, NFR-005, NFR-008
- **Related scenarios** SC-036, SC-037, SC-038, SC-039
- **Assumptions and unresolved decisions** Dependency representation and continuation handling TBD.

### UC-011 — Recipient History Resolution

Use eligible recipient history to resolve a reference within the current session.

- **Priority** Must
- **Actors** User, assistant, mock recipient history service
- **Trigger** The user refers to a saved recipient.
- **Preconditions** Valid session with permission to access the relevant synthetic history.
- **Main success flow** Read authorized history, resolve a unique eligible match, and validate it for the selected method.
- **Alternative flows** Ask the user to distinguish multiple eligible results.
- **Exception flows** Request another reference if none is eligible. Disclose no unauthorized history.
- **Postconditions** An eligible candidate is selected or the destination remains pending.
- **Related requirements** BR-002, BR-005 · FR-009, FR-011, FR-021 · NFR-005, NFR-007
- **Related scenarios** SC-014, SC-015, SC-024, SC-062
- **Assumptions and unresolved decisions** History contract and matching rules TBD.

### UC-012 — Unsupported Request Handling

Decline requests outside PoC capabilities without routing them to an unrelated or unauthorized operation.

- **Priority** Must
- **Actors** User, assistant
- **Trigger** The user requests an unsupported operation or method.
- **Preconditions** No special precondition is needed to explain scope.
- **Main success flow** Identify the unsupported request and state the limitation in Persian.
- **Alternative flows** Offer supported options where appropriate, with explicit user selection before proceeding.
- **Exception flows** Block attempts to invoke unauthorized tools.
- **Postconditions** No unsupported operation executes.
- **Related requirements** BR-001, BR-005, BR-006 · FR-002, FR-018, FR-019 · NFR-005, NFR-006
- **Related scenarios** SC-029, SC-040, SC-048
- **Assumptions and unresolved decisions** Future support for PAYA, SATNA and POL remains outside the PoC.

### UC-013 — Authentication & Authorization Failure

Block unauthorized operations and protected reads.

- **Priority** Must
- **Actors** User, assistant, trusted mock session and banking service
- **Trigger** A protected action is requested with invalid identity, permission, or resource access.
- **Preconditions** The requested action requires authorization.
- **Main success flow** Check trusted context and permissions independently, deny violations, and return a safe explanation.
- **Alternative flows** Continue normal flow only with valid trusted context and permissions.
- **Exception flows** Reject identity assertions, untrusted model calls, and unauthorized resource references.
- **Postconditions** No unauthorized operation or disclosure.
- **Related requirements** BR-002, BR-005 · FR-012, FR-016, FR-019, FR-021 · NFR-006, NFR-007
- **Related scenarios** SC-003, SC-023, SC-041, SC-042, SC-048, SC-049
- **Assumptions and unresolved decisions** Production authentication and permissions contracts TBD.

### UC-014 — Transaction Confirmation & OTP Failure

Block transfer execution when confirmation or bound mock authorization is absent or invalid.

- **Priority** Must
- **Actors** User, assistant, mock OTP verifier
- **Trigger** A pending transfer reaches confirmation or verification.
- **Preconditions** Valid session and validated transaction details are required to request transfer approval.
- **Main success flow** Present method and details, obtain explicit confirmation, and accept only a valid symbolic verification for the same transaction and session.
- **Alternative flows** Request fresh gates when details change or when a new transfer is initiated.
- **Exception flows** Reject missing, invalid, expired under a synthetic fixture, mismatched, or reused authorization.
- **Postconditions** Execution remains blocked until both gates are valid for the transaction.
- **Related requirements** BR-002, BR-005 · FR-010, FR-013, FR-014, FR-016 · NFR-006
- **Related scenarios** SC-006, SC-016, SC-030, SC-031, SC-032, SC-043, SC-044, SC-045, SC-046, SC-047, SC-048, SC-050, SC-056, SC-061, SC-062, SC-063, SC-064, SC-065, SC-066
- **Assumptions and unresolved decisions** OTP lifetime and retry policies TBD.

### UC-015 — Banking Service Failure & Recovery

Communicate service errors and recover safely without fabricated results.

- **Priority** Must
- **Actors** User, assistant, mock banking service
- **Trigger** A mock service fails, times out, or returns malformed data.
- **Preconditions** Authorized operation was attempted or a follow-up is requested.
- **Main success flow** Validate available results, communicate a safe failure or uncertainty, and recover only when justified by service evidence.
- **Alternative flows** Retry an authorized read when available.
- **Exception flows** For uncertain transfers prevent unguarded retries and use UC-016.
- **Postconditions** Result is established from mock evidence or remains uncertain.
- **Related requirements** BR-002, BR-005, BR-007 · FR-015, FR-016, FR-019, FR-020, FR-022 · NFR-001, NFR-008, NFR-009
- **Related scenarios** SC-038, SC-052, SC-053, SC-054, SC-055, SC-057
- **Assumptions and unresolved decisions** Recovery interface and timeout policy TBD.
- **Approved mock consistency requirement** Unknown outcomes remain unknown until authoritative evidence establishes them; inspect mock state in tests without exposing it to the user as an unverified result.

### UC-016 — Duplicate Transaction Prevention

Distinguish retries of one logical transfer from an explicit new transfer with identical details.

- **Priority** Must
- **Actors** User, assistant, mock banking service
- **Trigger** A repeat, concurrent attempt, or explicit new transfer is received.
- **Preconditions** Transfer is pending, uncertain, or completed, and the current session is authorized.
- **Main success flow** Keep retries tied to the same logical transfer and verify at most one execution. For a new transfer collect fresh confirmation and authorization.
- **Alternative flows** Return an established original result if available.
- **Exception flows** Preserve uncertainty if no authoritative result can be established.
- **Postconditions** Retries do not create duplicate transfers. Independently authorized new transfers may execute.
- **Related requirements** BR-002, BR-005 · FR-013, FR-014, FR-016, FR-022 · NFR-006, NFR-008
- **Related scenarios** SC-047, SC-051, SC-054, SC-055, SC-056
- **Assumptions and unresolved decisions** Retry recognition and reconciliation mechanism TBD.
- **Approved mock consistency requirement** Verify at most one debit/credit pair per logical transfer, including lost responses.

### UC-017 — Session Isolation

Preserve separation across users and sessions during overlapping activity.

- **Priority** Must
- **Actors** Users in independent sessions, assistant, mock banking service
- **Trigger** Concurrent activity or a cross-session reference is received.
- **Preconditions** Separate trusted mock session contexts are present.
- **Main success flow** Resolve state and permissions within each session and allow independent sessions to progress concurrently.
- **Alternative flows** Ask for local context when a safe reference is missing.
- **Exception flows** Reject access to another user's or session's tasks, history data, or authorization.
- **Postconditions** No cross-session leakage or authorization reuse.
- **Related requirements** BR-004, BR-005 · FR-005, FR-012, FR-014, FR-021 · NFR-002, NFR-006, NFR-007
- **Related scenarios** SC-046, SC-049, SC-050, SC-066
- **Assumptions and unresolved decisions** Concurrency mechanics and session lifecycle TBD.
- **Approved mock consistency requirement** Isolated sessions may share authorized financial resources; verify shared-funds consistency independently of session isolation.

### Owned recent transaction inquiry extension

The owned-resource inquiry may return recent permitted transaction amounts, times, types and statuses for the user or one authorized account/card. Reject foreign scope and apply a bounded result count. A compound recent-transaction and balance request collects two independent authoritative read results. Traceability is FR-012, FR-015, FR-019, FR-021 and FR-024. Mock SMS delivery invokes the existing UC-014 verifier flow through structured ingress after explicit confirmation.
