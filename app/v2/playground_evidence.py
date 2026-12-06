"""Evidence for explicit synthetic Playground interactions."""

import re
from contextvars import ContextVar
from dataclasses import dataclass, replace
from hashlib import sha256
from secrets import compare_digest

from .amount_normalization import normalize_amount
from .banking import BankingError, InstallmentExecutionArguments, TransferExecutionArguments, transfer_source_type
from .banking_models import Card
from .context import SelectedInteraction
from .contracts import ErrorCategory, StructuredError
from .destination_collection import synthetic_destination_span, synthetic_destination_type
from .persian_text import EvidenceSpan, conflicting_source_type, eligible_reference_text, fold_digits, literal_key, reference_key
from .reference_resolution import (
    loan_references, matching_references, recipient_name_and_qualifier, scoped_installment_candidates, source_candidates,
)
from .runtime import StagedArguments
from .semantic_validation import _RAW_FIELDS
from .state import FieldEvidence, TaskStatus
from .recent_references import ground_contextual_argument
from .tools import (
    BalanceInput, InstallmentPaymentInput, LoanInquiryInput, MoneyTransferInput, TransferChanges,
    UpdateTaskInput,
)
from .transfer_method_evidence import METHOD_REAFFIRMATION_REQUIRED, transfer_method_span
from .task_alternatives import advertised_option, field_alternatives
from .trusted_selection import argument_equivalence, choice_is_current, selection_equivalence


@dataclass(frozen=True)
class Interaction:
    token: str
    task_id: str
    revision: int
    message_id: str
    field: str
    label: str
    value: str
    fingerprint: str | None = None
    display_message_id: str | None = None


@dataclass(frozen=True)
class BoundInteraction:
    session_id: str
    request_id: str
    presentation: Interaction
    structured: bool = True


current_interaction: ContextVar[BoundInteraction | None] = ContextVar("v2_interaction", default=None)
TRANSFER_FIELDS = ("amount", "recipient", "transfer_method", "source")
INSTALLMENT_FIELDS = ("loan_reference", "installment_reference", "source_reference")
_CONTINUATION_TOOLS = {
    BalanceInput: "balance", MoneyTransferInput: "money_transfer", InstallmentPaymentInput: "installment_payment",
    LoanInquiryInput: "loan_inquiry",
}
_ARGUMENT_FIELDS = (*_RAW_FIELDS, "transfer_method", "source_type")


def fingerprint(operation):
    return sha256(operation.model_dump_json().encode("utf-8")).hexdigest()


def bound(request):
    item = current_interaction.get()
    if item and (item.session_id, item.request_id) == (request.context.session_id, request.context.request_id):
        return item.presentation
    return None


def verifies_approval(request, binding):
    item = bound(request)
    return bool(
        item and item.field == "confirm" and item.task_id == binding.task_id
        and item.revision == binding.task_revision and item.value == binding.confirmation_id
        and item.message_id == binding.assistant_message_id
        and binding.consumed_at is None and item.fingerprint == fingerprint(binding.prepared_operation)
        and compare_digest(request.message.encode(), item.label.encode())
    )


def projected_interaction() -> SelectedInteraction | None:
    item = current_interaction.get()
    if item is None or not item.structured:
        return None
    selection = item.presentation
    if selection.field == "confirm":
        return SelectedInteraction(task_id=selection.task_id, interaction_type="confirmation")
    if selection.field == "cancel":
        return SelectedInteraction(task_id=selection.task_id, interaction_type="cancellation")
    return SelectedInteraction(task_id=selection.task_id, interaction_type="field_selection",
                               field=selection.field, selected_value=selection.value)


def _source_span(message, value, *, reference=False, possessive=False):
    # Character offsets are from the original text. Normalize only digits and runs of whitespace.
    words = literal_key(value).split()
    if not words:
        return None
    suffix = r"(?:\u200c?م)?" if possessive and len(words) > 1 and all(
        character.isalpha() and "آ" <= character <= "ی" for word in words for character in word
    ) else ""
    pattern = r"(?<![\w\u200c])" + r"\s+".join(re.escape(word) for word in words) + suffix + r"(?![\w\u200c])"
    canonical = fold_digits(message)
    for match in re.finditer(pattern, canonical):
        span = match.group()
        if reference and (
            (span[0].isdigit() and re.search(r"\d[\s./،٬-]+$", canonical[:match.start()]))
            or (span[-1].isdigit() and re.match(r"[\s./،٬-]+\d", canonical[match.end():]))
        ):
            continue
        original = message[match.start():match.end()]
        category = "legacy_possessive" if literal_key(original) != literal_key(value) else (
            "exact" if original == value else "digit_or_whitespace"
        )
        return EvidenceSpan(match.start(), match.end(), original, category)
    return None


def scoped_source_span(request, value, source_type, *, bank, persian, balance_lookup=False):
    if not eligible_reference_text(value):
        return None, "protected_or_unsupported_reference"
    candidates = source_candidates(bank, request.context, source_type, balance_lookup=balance_lookup)
    return _scoped_reference_span(request, value, candidates, persian, source_type=source_type,
                                  source_lookup=True, allow_unavailable=balance_lookup)


def _scoped_reference_span(request, value, candidates, persian, *, source_type=None,
                           source_lookup=False, allow_unavailable=False):
    matches = matching_references(value, candidates, source_type=source_type)
    if not matches:
        return None, "unknown_scoped_reference"
    if len(matches) != 1 and source_lookup:
        return None, "ambiguous_scoped_reference"
    if any(method not in {"label_or_alias", "scoped_short"} or (not item.selectable and not allow_unavailable)
           for item, method in matches.values()):
        return None, "ineligible_scoped_reference"
    actual_type = None
    if source_lookup:
        item = next(iter(matches.values()))[0]
        actual_type = "card" if isinstance(item.record, Card) else "account"
    span, reason = persian.find_reference_span(request.message, value, actual_type)
    if span is not None:
        literal_matches = matching_references(span.original, candidates, source_type=source_type)
        if literal_matches.keys() - matches.keys():
            return None, "conflicting_scoped_alias"
    return span, reason


def scoped_banking_span(request, value, source_type, *, bank, persian, balance_lookup=False,
                        field="source", read_only=False, loan_reference=None):
    if field in {"source", "source_reference"}:
        return scoped_source_span(request, value, source_type, bank=bank, persian=persian, balance_lookup=balance_lookup)
    if not eligible_reference_text(value):
        return None, "protected_or_unsupported_reference"
    if field == "loan_reference":
        candidates = loan_references(bank.get_customer_loans(request.context), read_only=read_only)
    else:
        candidates = scoped_installment_candidates(bank, request.context, loan_reference, read_only=read_only)
        if candidates is None:
            return None, "loan_scope_unresolved"
    # Eligibility to read or pay is determined in the workflow. Grounding alone grants no permission.
    return _scoped_reference_span(request, value, candidates, persian, allow_unavailable=True)


def _argument_evidence(request, args, task, field, *, source_span=None):
    literal = _literal_argument_evidence(request, args, task, field, source_span=source_span)
    value = getattr(args, field, None)
    if value is None or bound(request) is not None or literal[0] is not None:
        return literal
    # A historical value cannot override an explicit incompatibility detected
    # by the existing literal/identity validation. No new phrase rules are used.
    if literal[2] in {"recipient_qualifier_required", "source_qualifier_required",
                      "incompatible_source_qualifier", "conflicting_scoped_alias",
                      "conflicting_method_evidence", "unsafe_method_context",
                      "method_comparison_limit"}:
        return literal
    # The model selects a concrete prior value. The backend checks that this exact
    # accepted value is in the task's model-visible log and retains its provenance.
    # No interpretation of the current sentence or a guessed revision is needed.
    if task is not None and getattr(args, "tool", None) == task.tool and (
        task.session_id, task.customer_id
    ) == (request.context.session_id, request.context.customer_id):
        entry = task.historical_value(field, value)
        if entry is not None and entry.evidence is not None and entry.evidence.value == value:
            if field == "transfer_method" and any(
                item.reason == METHOD_REAFFIRMATION_REQUIRED for item in task.pending_inputs
            ):
                return None, None, "context_method_reaffirmation_required"
            return FieldEvidence(value=value, original=request.message, request_id=request.context.request_id,
                                 source="context", origin_turn=entry.request_id), None, "matched"
    contextual = ground_contextual_argument(request, args, task, field, value)
    return contextual if contextual[2] is not None else literal


def _literal_argument_evidence(request, args, task, field, *, source_span=None):
    value = getattr(args, field, None)
    if value is None:
        return None, None, "missing"
    chosen = bound(request)
    if (chosen and chosen.field == field and task and chosen.task_id == task.task_id
            and chosen.revision == task.revision and chosen.value == value):
        return (FieldEvidence(value=value, original=request.message, request_id=request.context.request_id, source="choice"),
                None, "matched")
    if field == "transfer_method":
        span, reason = transfer_method_span(
            request.message, value, amendment=isinstance(args, TransferChanges),
            awaiting=bool(task and task.tool == "money_transfer"
                          and any(p.field == field for p in task.pending_inputs)),
        )
        if span is None:
            return None, None, reason
    elif field == "recipient" and synthetic_destination_type(value) is not None:
        offsets = synthetic_destination_span(request.message, value)
        if offsets is None:
            return None, None, "no_exact_destination_span"
        span = EvidenceSpan(*offsets, value, "exact_synthetic_destination")
    else:
        span = _source_span(request.message, value, reference=field != "amount",
                            possessive=field in {"source", "source_reference"})
        if field == "recipient" and _drops_recipient_qualifier(request.message, value, span):
            return None, None, "recipient_qualifier_required"
        reason = "no_literal_span"
        if (span is None and source_span is not None and chosen is None
                and field in {"loan_reference", "installment_reference"}):
            loan_reference = None
            if field == "installment_reference":
                if _prior_evidence(task, "loan_reference"):
                    loan_reference = task.data.loan_reference
                if args.loan_reference and _argument_evidence(
                    request, args, task, "loan_reference", source_span=source_span,
                )[0]:
                    loan_reference = args.loan_reference
            span, reason = source_span(request, value, None, field=field,
                                       read_only=isinstance(args, LoanInquiryInput), loan_reference=loan_reference)
        source_type = None
        if field == "source" and isinstance(args, (MoneyTransferInput, TransferChanges)):
            method = task.data.transfer_method if task else None
            if args.transfer_method is not None and _argument_evidence(request, args, task, "transfer_method")[0]:
                method = args.transfer_method
            source_type = transfer_source_type(method) if method else None
            if span and any(conflicting_source_type(request.message, span.start, value, scope) for scope in (
                (source_type,) if source_type else ("card", "account")
            )):
                return None, None, "incompatible_source_qualifier" if source_type else "source_qualifier_required"
        if (source_span is not None and chosen is None and
                ((isinstance(args, MoneyTransferInput) and field == "source")
                 or (isinstance(args, (BalanceInput, InstallmentPaymentInput)) and field == "source_reference"))):
            if isinstance(args, BalanceInput):
                source_type = args.source_type or (task.data.source_type if task else None)
            if span and source_type and eligible_reference_text(value) and conflicting_source_type(
                request.message, span.start, value, source_type,
            ):
                return None, None, "incompatible_source_qualifier"
            if span is None or span.category == "legacy_possessive":
                scoped, reason = source_span(
                    request, value, source_type, balance_lookup=isinstance(args, BalanceInput),
                )
                if scoped is None or span is None or (scoped.start, scoped.end) != (span.start, span.end):
                    span = scoped
                else:
                    span = replace(span, comparison_operations=scoped.comparison_operations)
            if (span and isinstance(args, MoneyTransferInput) and source_type is None
                    and any(conflicting_source_type(request.message, span.start, value, scope)
                            for scope in ("card", "account"))):
                return None, None, "source_qualifier_required"
        if span is None:
            return None, None, reason
    return (FieldEvidence(value=value, original=span.original, request_id=request.context.request_id, source="span"),
            span, "matched")


def _drops_recipient_qualifier(message, value, span):
    return bool(span and recipient_name_and_qualifier(value)[1] is None and any(
        conflicting_source_type(message, span.start, value, scope) for scope in ("card", "account")
    ))


def _prepared_is_grounded(task, *, require_confirmation=True):
    if task is None or task.prepared_operation is None or (require_confirmation and task.confirmation is None):
        return False
    data = task.data
    args = task.prepared_operation.arguments
    fields = TRANSFER_FIELDS if isinstance(args, TransferExecutionArguments) else INSTALLMENT_FIELDS
    if any(field not in task.evidence or task.evidence[field].value != getattr(data, field) for field in fields):
        return False
    if isinstance(args, TransferExecutionArguments):
        return (data.destination_collection is None
                and args.amount_rial == normalize_amount(data.amount).amount_rial == data.amount_rial
                and args.destination_id == data.resolved_destination_id
                and args.destination_reference_id is not None
                and args.destination_reference_id == data.resolved_destination_reference_id
                and args.source_account_id == data.resolved_source_account_id and args.method == data.transfer_method)
    return (isinstance(args, InstallmentExecutionArguments) and args.loan_id == data.resolved_loan_id
            and args.installment_id == data.resolved_installment_id and args.source_account_id == data.resolved_source_account_id)


def validate_playground_preparation(task):
    if not _prepared_is_grounded(task, require_confirmation=False):
        return StructuredError(category=ErrorCategory.CONFIRMATION_FAILURE, code="PREPARATION_EVIDENCE_REQUIRED",
                               message="پیش از تأیید، شواهد جزئیات عملیات باید کامل باشد.")
    return None


def _observation(evidence, span, reason):
    if evidence is None:
        return {"reason": reason}
    result = {"original": evidence.original, "source": evidence.source}
    if span is not None:
        result.update(original=span.original, start=span.start, end=span.end, match_category=span.category)
        if span.comparison_operations:
            result["comparison_operations"] = list(span.comparison_operations)
    else:
        result["match_category"] = "historical_context" if evidence.source == "context" else evidence.source
    if evidence.origin_turn:
        result["origin_turn"] = evidence.origin_turn
    return result


def _accepts_semantic_balance_reference(arguments, field, lexical_reason):
    return (
        isinstance(arguments, BalanceInput) and field == "source_reference"
        and not (lexical_reason or "").startswith("context_")
        and lexical_reason not in {"incompatible_source_qualifier", "conflicting_scoped_alias"}
    )


def _interaction_error():
    return StructuredError(category=ErrorCategory.INVALID_ARGUMENTS, code="INTERACTION_PROPOSAL_MISMATCH",
                           message="پیشنهاد مدل با گزینهٔ انتخاب‌شده مطابقت ندارد.")


def _stage_choice(request, arguments, task, chosen, bank):
    field = chosen.field
    proposed = getattr(arguments, field, None)
    observation = {"trusted_selected_value": chosen.value, "selection_outcome": "rejected"}
    if proposed is not None:
        observation["proposed_value"] = proposed
    if (not choice_is_current(chosen, task)
            or (task.customer_id, task.session_id) != (request.context.customer_id, request.context.session_id)
            or _CONTINUATION_TOOLS.get(type(arguments)) != task.tool
            or arguments.task_id != task.task_id or request.message != chosen.label):
        method, reason = None, "interaction_binding_mismatch"
    else:
        try:
            if any(item.field == field and item.reason == "ALTERNATIVE_SELECTION" for item in task.pending_inputs):
                fresh = field_alternatives(bank, request.context, task, field).options
                match = proposed == chosen.value and any(item.value == chosen.value for item in fresh)
                method, reason = ("exact", "equivalent") if match else (None, "alternative_unavailable")
            else:
                method, reason = selection_equivalence(bank, request.context, task, arguments, field, chosen.value, proposed)
        except BankingError:
            method, reason = None, "resolver_unavailable"
    observation["reason"] = reason
    if method is None:
        return StagedArguments(arguments, (), (), (), {field: observation}, error=_interaction_error())
    observation.update(selection_outcome="accepted", equivalence_method=method, canonical_value=chosen.value,
                       source="choice")
    effective = arguments if proposed == chosen.value else arguments.model_copy(update={field: chosen.value})
    return StagedArguments(effective, (field,), (), (), {field: observation})


def _evidence_error():
    return StructuredError(category=ErrorCategory.INVALID_ARGUMENTS, code="UNRESOLVED_SEMANTIC_EVIDENCE",
                           message="اطلاعات پیشنهادی را صریح وارد کنید یا گزینهٔ مربوط را انتخاب کنید.")


def _prior_evidence(task, field):
    if task is None or any(item.field == field for item in task.pending_inputs):
        return None
    evidence = task.evidence.get(field)
    return evidence if evidence is not None and getattr(task.data, field, None) == evidence.value else None


def _stage_established(request, arguments, task, bank, *, selected=None):
    if task is not None and (
        (task.customer_id, task.session_id) != (request.context.customer_id, request.context.session_id)
        or arguments.task_id != task.task_id or _CONTINUATION_TOOLS.get(type(arguments)) != task.tool
    ):
        return arguments, {}, _evidence_error()
    policy = {}
    updates = {}
    issue = None
    for field in _ARGUMENT_FIELDS:
        if field == selected or field not in type(arguments).model_fields:
            continue
        proposed = getattr(arguments, field)
        if proposed is None:
            policy[field] = {"classification": "missing"}
            continue
        previous = getattr(task.data, field, None) if task else None
        if field == "source_type":
            aggregate_continuation = isinstance(arguments, BalanceInput) and arguments.query_type in {"TOTAL", "LIST"} and (
                task is not None and any(item.field == "source_reference" for item in task.pending_inputs)
            )
            pending_scope = task is not None and any(item.field == field for item in task.pending_inputs)
            if previous is not None and proposed != previous and not (aggregate_continuation or pending_scope):
                policy[field] = {"classification": "conflicting", "proposed_value": proposed,
                                 "reason": "source_type_conflict"}
                issue = _evidence_error()
            else:
                policy[field] = {"classification": "scope_constraint", "proposed_value": proposed,
                                 "effective_value": proposed}
            continue
        prior = _prior_evidence(task, field)
        if prior is None:
            if selected or previous is not None:
                reason = ("pending_field" if any(p.field == field for p in task.pending_inputs)
                          else "no_matching_prior_evidence")
                policy[field] = {"classification": "unresolved", "proposed_value": proposed, "reason": reason}
                if not selected:
                    policy[field]["prior_evidence_reason"] = reason
            continue
        if field == "transfer_method" and selected is None:
            # Ordinary method staging still owns conflicts and reaffirmation.
            if proposed != previous:
                continue
            span, reason = transfer_method_span(request.message, proposed, amendment=False, awaiting=False)
            if span is None and reason != "no_method_mention":
                continue
        if field == "source" and task.data.transfer_method is not None:
            span = _source_span(request.message, proposed, reference=True, possessive=True)
            if span and conflicting_source_type(
                request.message, span.start, proposed, transfer_source_type(task.data.transfer_method),
            ):
                policy[field] = {"classification": "conflicting", "proposed_value": proposed,
                                 "reason": "incompatible_source_qualifier"}
                issue = _evidence_error()
                continue
        if field == "recipient" and _drops_recipient_qualifier(
            request.message, proposed, _source_span(request.message, proposed, reference=True),
        ):
            policy[field] = {"classification": "conflicting", "proposed_value": proposed,
                             "reason": "recipient_qualifier_required"}
            issue = _evidence_error()
            continue
        try:
            method, reason = argument_equivalence(
                bank, request.context, task, arguments, field, prior.value, proposed,
            )
        except BankingError:
            method, reason = None, "resolver_unavailable"
        if method is None:
            policy[field] = {"classification": "conflicting", "proposed_value": proposed, "reason": reason}
            issue = _evidence_error()
        else:
            policy[field] = {
                "classification": "reused_established_exact" if method == "exact" else "reused_established_equivalent",
                "proposed_value": proposed, "effective_value": prior.value, "equivalence_method": method,
            }
            if proposed != prior.value:
                updates[field] = prior.value
    effective = arguments.model_copy(update=updates) if updates and issue is None else arguments
    if issue is not None:
        for field in updates:
            policy[field].pop("effective_value")
    return effective, policy, issue


def stage_playground_arguments(request, arguments, task, *, source_span=None, bank=None):
    """Omit unresolved candidates for ordinary collection; strict checks still run before dispatch."""
    chosen = bound(request)
    if chosen:
        if chosen.field in {"confirm", "cancel"}:
            return None
        staged = _stage_choice(request, arguments, task, chosen, bank)
        if staged.error is not None:
            observation = staged.observations[chosen.field]
            return replace(staged, argument_policy={chosen.field: {
                "classification": "conflicting" if "proposed_value" in observation else "missing",
                **{key: observation[key] for key in ("proposed_value", "reason") if key in observation},
            }})
        effective, policy, issue = _stage_established(request, staged.arguments, task, bank, selected=chosen.field)
        policy[chosen.field] = {
            "classification": "trusted_selection", "proposed_value": getattr(arguments, chosen.field),
            "effective_value": chosen.value,
        }
        return replace(staged, arguments=effective, argument_policy=policy, error=issue)
    if current_interaction.get() is not None:
        return StagedArguments(arguments, (), (), (), error=_interaction_error())
    if isinstance(arguments, UpdateTaskInput):
        changes = arguments.new_changes(task)
        grounded, unresolved, observations, policy, canonical = [], [], {}, {}, {}
        for field, value in arguments.new_values().items():
            if field not in (*_RAW_FIELDS, "transfer_method"):
                continue
            evidence, span, reason = _argument_evidence(request, changes, task, field)
            if evidence is not None:
                grounded.append(field)
                observations[field] = _observation(evidence, span, reason)
                policy[field] = {"classification": "historical_context" if evidence.source == "context" else "newly_grounded",
                                 "proposed_value": value, "effective_value": evidence.value, "reason": reason}
                if evidence.source == "context" and evidence.value != value:
                    canonical[field] = evidence.value
            elif reason and reason.startswith("context_"):
                unresolved.append(field)
                observations[field] = {"reason": reason}
                policy[field] = {"classification": "unresolved", "proposed_value": value, "reason": reason}
            elif (prior := _prior_evidence(task, field)) is not None and prior.value == value:
                grounded.append(field)
                observations[field] = {"source": prior.source, "reason": "established_value"}
                policy[field] = {"classification": "reused_established_exact", "proposed_value": value,
                                 "effective_value": value}
            elif advertised_option(request.context, task, field, value):
                grounded.append(field)
                observations[field] = {"source": "alternative", "reason": "advertised_option"}
                policy[field] = {"classification": "advertised_alternative", "proposed_value": value,
                                 "effective_value": value}
            else:
                unresolved.append(field)
                observations[field] = {"reason": reason}
                policy[field] = {"classification": "unresolved", "proposed_value": value, "reason": reason}
        effective = arguments.model_copy(update={
            "changes": arguments.changes.model_copy(update=canonical),
        }) if canonical else arguments
        # An amendment is atomic: do not silently drop one of several changed fields.
        # The semantic validation below still checks refreshed alternatives and ownership.
        return StagedArguments(effective, tuple(grounded), (), tuple(unresolved), observations,
                               error=_evidence_error() if unresolved else None, argument_policy=policy)
    if type(arguments) not in _CONTINUATION_TOOLS:
        return None
    if (isinstance(arguments, BalanceInput) and arguments.query_type in {"TOTAL", "LIST"}
            and arguments.source_reference is not None):
        return StagedArguments(arguments, (), (), (), error=StructuredError(
            category=ErrorCategory.INVALID_ARGUMENTS, code="INVALID_BALANCE_QUERY",
            message="برای موجودی کل یا فهرست موجودی‌ها، یک حساب یا کارت را به‌تنهایی مشخص نکنید.",
        ))
    effective, policy, issue = _stage_established(request, arguments, task, bank)
    if issue is not None:
        return StagedArguments(arguments, (), (), (), error=issue, argument_policy=policy)
    arguments = effective
    grounded, missing, unresolved = [], [], []
    observations = {}
    contextual_updates = {}
    for field in (*_RAW_FIELDS, "transfer_method"):
        if field not in type(arguments).model_fields:
            continue
        value = getattr(arguments, field)
        if policy.get(field, {}).get("classification", "").startswith("reused_established_"):
            continue
        reaffirm_method = field == "transfer_method" and task and any(
            item.reason == METHOD_REAFFIRMATION_REQUIRED for item in task.pending_inputs
        )
        if value is None:
            if reaffirm_method:
                unresolved.append(field)
                observations[field] = {"reason": "method_reaffirmation_missing"}
                policy[field] = {"classification": "unresolved", "reason": "method_reaffirmation_missing"}
            elif task is None or getattr(task.data, field) is None:
                missing.append(field)
        else:
            evidence, span, reason = _argument_evidence(request, arguments, task, field, source_span=source_span)
            observations[field] = _observation(evidence, span, reason)
            policy.setdefault(field, {}).update(classification="unresolved", proposed_value=value, reason=reason)
            if evidence is None:
                if _accepts_semantic_balance_reference(arguments, field, reason):
                    observations[field].update(
                        acceptance_policy="semantic_balance_reference", lexical_evidence="unavailable",
                    )
                    policy[field].update(classification="semantic_balance_reference", effective_value=value)
                else:
                    unresolved.append(field)
            else:
                grounded.append(field)
                classification = "historical_context" if evidence.source == "context" else "newly_grounded"
                policy[field].update(classification=classification, effective_value=evidence.value)
                if evidence.source == "context":
                    contextual_updates[field] = evidence.value
    contextual_issue = next((observations[field]["reason"] for field in unresolved
                             if str(observations[field]["reason"]).startswith("context_")), None)
    if contextual_issue:
        return StagedArguments(arguments, tuple(grounded), tuple(missing), tuple(unresolved), observations,
                               error=StructuredError(category=ErrorCategory.INVALID_ARGUMENTS,
                                   code="CONTEXT_REFERENCE_UNRESOLVED",
                                   message="مرجع قبلی مشخص یا قابل استفاده نیست. لطفاً مرجع موردنظر را دقیق مشخص کنید."),
                               argument_policy=policy)
    unavailable = next((field for field in unresolved if field in {"loan_reference", "installment_reference"}
                        and observations[field]["reason"] == "unknown_scoped_reference"), None)
    if unavailable:
        noun = "وام" if unavailable == "loan_reference" else "قسط"
        issue = StructuredError(category=ErrorCategory.INVALID_ARGUMENTS, code="REFERENCE_NOT_FOUND",
                                message=f"مرجع پیشنهادی {noun} در محدودهٔ این درخواست پیدا نشد.")
        return StagedArguments(arguments, tuple(grounded), tuple(missing), tuple(unresolved), observations,
                               error=issue, argument_policy=policy)
    if unresolved and isinstance(arguments, LoanInquiryInput):
        # A dropped scope or reference would turn a specific read into a broader one.
        return StagedArguments(arguments, tuple(grounded), tuple(missing), tuple(unresolved), observations,
                               error=_evidence_error(), argument_policy=policy)
    updates = dict.fromkeys(unresolved) | contextual_updates
    effective = arguments.model_copy(update=updates) if updates else arguments
    return StagedArguments(effective, tuple(grounded), tuple(missing), tuple(unresolved), observations,
                           argument_policy=policy)


def validate_playground_evidence(request, tool, arguments, task, *, source_span=None):
    chosen = bound(request)
    if chosen:
        eligible = task and task.task_id == chosen.task_id and task.revision == chosen.revision
        if chosen.field in {"confirm", "cancel"}:
            binding = task.confirmation if eligible else None
            eligible = (
                binding and tool == f"{chosen.field}_task" and request.message == chosen.label
                and binding.assistant_message_id == chosen.message_id and binding.confirmation_id == chosen.value
                and chosen.fingerprint == fingerprint(binding.prepared_operation)
            )
        else:
            eligible = (eligible and choice_is_current(chosen, task) and tool == task.tool
                        and arguments.task_id == task.task_id and request.message == chosen.label
                        and getattr(arguments, chosen.field, None) == chosen.value)
        if not eligible:
            return _interaction_error()
    if tool == "confirm_task":
        if not _prepared_is_grounded(task):
            return StructuredError(category=ErrorCategory.CONFIRMATION_FAILURE, code="UNRESOLVED_SEMANTIC_EVIDENCE",
                                   message="شواهد مستقل برای همهٔ جزئیات عملیات کامل نیست.")
        return None
    if tool == "cancel_task":
        return None
    args = arguments.new_changes(task) if isinstance(arguments, UpdateTaskInput) else arguments
    if isinstance(arguments, UpdateTaskInput):
        for field, value in arguments.new_values().items():
            if (advertised_option(request.context, task, field, value)
                    and not advertised_option(request.context, task, field, value, refresh=True)):
                return _evidence_error()
    for field in (*_RAW_FIELDS, "transfer_method"):
        value = getattr(args, field, None)
        old = _prior_evidence(task, field)
        if value is None or (old and old.value == value):
            continue
        if isinstance(arguments, UpdateTaskInput) and advertised_option(request.context, task, field, value):
            continue
        evidence = None
        reason = None
        if not chosen or chosen.field == field:
            evidence, _, reason = _argument_evidence(request, args, task, field, source_span=(
                None if isinstance(arguments, UpdateTaskInput) else source_span
            ))
        if evidence is None and not (
            not chosen and tool == "balance" and _accepts_semantic_balance_reference(arguments, field, reason)
        ):
            return _evidence_error()
    return None


def record_playground_evidence(request, arguments, old, proposed, *, source_span=None):
    data = proposed.data
    previous = old.evidence if old is not None else {}
    evidence = {field: item for field, item in previous.items() if getattr(data, field, None) == item.value}
    if proposed.status == TaskStatus.CANCELLED:
        return evidence
    args = arguments.new_changes(old) if isinstance(arguments, UpdateTaskInput) else arguments
    if isinstance(arguments, UpdateTaskInput):
        for field, value in arguments.new_values().items():
            if value != getattr(data, field, None):
                continue
            item = None
            if field in (*_RAW_FIELDS, "transfer_method"):
                item, _, _ = _argument_evidence(request, args, old, field)
            if item is not None and item.value == value:
                evidence[field] = item
            elif advertised_option(request.context, old, field, value):
                evidence[field] = FieldEvidence(
                    value=value, original=request.message, request_id=request.context.request_id, source="alternative",
                )
    chosen = bound(request)
    for field in (*_RAW_FIELDS, "transfer_method"):
        if field in evidence and not (chosen and chosen.field == field):
            continue
        item, _, _ = _argument_evidence(request, args, old, field, source_span=(
            None if isinstance(arguments, UpdateTaskInput) else source_span
        ))
        if item and getattr(data, field, None) == item.value:
            evidence[field] = item
    return evidence
