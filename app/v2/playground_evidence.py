"""Evidence for explicit synthetic Playground interactions."""

import re
from contextvars import ContextVar
from dataclasses import dataclass, replace
from hashlib import sha256
from secrets import compare_digest

from .amount_policy import UNITS, whole_amount_mention

from .amount_normalization import normalize_amount
from .banking import BankingError, InstallmentExecutionArguments, TransferExecutionArguments, transfer_source_type
from .banking_models import Card
from .context import SelectedInteraction
from .contracts import ErrorCategory, StructuredError
from .destination_collection import (
    DESTINATION_LABELS, offers_registration_consent, synthetic_destination_span, synthetic_destination_type,
)
from .persian_text import EvidenceSpan, conflicting_source_type, eligible_reference_text, fold_digits, literal_key, reference_key
from .reference_resolution import (
    loan_references, matching_references, recipient_candidates, recipient_name_and_qualifier,
    scoped_installment_candidates, source_candidates,
)
from .runtime import StagedArguments
from .response_generator import QUESTIONS
from .semantic_validation import _RAW_FIELDS
from .state import FieldEvidence, TaskStatus
from .state_revision import changed_reference_dependencies
from .recent_references import ground_contextual_argument
from .tools import (
    EDIT_FIELD_MENU, BalanceInput, BusinessTaskInput, InstallmentPaymentInput, LoanInquiryInput, MoneyTransferInput,
    TransactionInquiryInput, BankingDetailsInput,
)
from .transfer_method_evidence import METHOD_EVIDENCE_LABELS, METHOD_REAFFIRMATION_REQUIRED
from .task_choices import advertised_option, field_choices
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
    TransactionInquiryInput: "transaction_inquiry", BankingDetailsInput: "banking_details",
}
_ARGUMENT_FIELDS = (*_RAW_FIELDS, "transfer_method", "source_type")
_EVIDENCE_CONFLICTS = {
    "recipient_qualifier_required", "recipient_reference_conflict", "source_qualifier_required", "incompatible_source_qualifier",
    "conflicting_scoped_alias", "no_exact_destination_span", "protected_or_unsupported_reference",
}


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
    if selection.field == "edit":
        return SelectedInteraction(task_id=selection.task_id, interaction_type="edit_field", field=EDIT_FIELD_MENU)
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
    candidates = source_candidates(bank, request.context, source_type, balance_lookup=balance_lookup)
    if not eligible_reference_text(value) and not any(value == item.identifier for item in candidates):
        return None, "protected_or_unsupported_reference"
    return _scoped_reference_span(request, value, candidates, persian, source_type=source_type,
                                  source_lookup=True, allow_unavailable=balance_lookup)


def _scoped_reference_span(request, value, candidates, persian, *, source_type=None,
                           source_lookup=False, allow_unavailable=False):
    matches = matching_references(value, candidates, source_type=source_type)
    if not matches:
        return None, "unknown_scoped_reference"
    if len(matches) != 1 and source_lookup:
        return None, "ambiguous_scoped_reference"
    if any(method not in {"identifier", "label_or_alias", "scoped_short"} or (not item.selectable and not allow_unavailable)
           for item, method in matches.values()):
        return None, "ineligible_scoped_reference"
    actual_type = None
    if source_lookup:
        item = next(iter(matches.values()))[0]
        actual_type = "card" if isinstance(item.record, Card) else "account"
        if value == item.identifier:
            spans = {}
            for label in (item.label, *item.aliases):
                candidate, _ = persian.find_reference_span(request.message, label, actual_type)
                if candidate is not None and matching_references(
                    candidate.original, candidates, source_type=source_type, compose_balance=True,
                ).keys() == matches.keys():
                    spans[(candidate.start, candidate.end)] = candidate
            return (next(iter(spans.values())), "matched") if len(spans) == 1 else (None, "no_unique_scoped_span")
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
    if field == "recipient":
        return _scoped_recipient_span(request, value, recipient_candidates(bank, request.context))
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


def _scoped_recipient_span(request, value, candidates):
    proposed = matching_references(value, candidates, qualified_recipient=True)
    if len(proposed) != 1:
        return None, "no_literal_span"
    target = next(iter(proposed.values()))[0]
    names = {label for item in candidates if item.registered_destination is None for label in (item.label, *item.aliases)}
    labels = names | {f"{kind} {name}" for kind in DESTINATION_LABELS.values() for name in names}
    spans = [span for label in labels if (span := _source_span(request.message, label, reference=True)) is not None]
    exact = []
    ambiguous = []
    other_owner = False
    for span in spans:
        if any(other.start <= span.start and other.end >= span.end
               and (other.start, other.end) != (span.start, span.end) for other in spans):
            continue
        matches = matching_references(span.original, candidates, qualified_recipient=True)
        owners = {item.record.recipient_id for item, _ in matches.values()}
        if target.record.recipient_id not in owners:
            other_owner |= bool(owners)
            continue
        if len(owners) > 1:
            ambiguous.append(span)
        elif target.registered_destination is None or target.identifier in matches:
            exact.append(span)
    if len(exact) == 1:
        span = exact[0]
        _, qualifier = recipient_name_and_qualifier(span.original)
        return span, "qualified_recipient_span" if qualifier is not None and target.registered_destination is None else "matched"
    if not exact and len(ambiguous) == 1:
        return ambiguous[0], "ambiguous_recipient_span"
    if not exact and not ambiguous and other_owner:
        return None, "recipient_reference_conflict"
    return None, "recipient_reference_unverified"


def _argument_evidence(request, args, task, field, *, source_span=None):
    literal = _literal_argument_evidence(request, args, task, field, source_span=source_span)
    value = getattr(args, field, None)
    if value is None or bound(request) is not None or literal[0] is not None:
        return literal
    # A historical value cannot override an explicit incompatibility detected
    # by the existing literal/identity validation. No new phrase rules are used.
    if literal[2] in _EVIDENCE_CONFLICTS:
        return literal
    # The model selects a concrete prior value. The backend checks that this exact
    # accepted value is in the task's model-visible log and retains its provenance.
    # No interpretation of the current sentence or a guessed revision is needed.
    if task is not None and _CONTINUATION_TOOLS.get(type(args)) == task.tool and (
        task.session_id, task.customer_id
    ) == (request.context.session_id, request.context.customer_id):
        entry = (None if field in changed_reference_dependencies(task, args.parameter_values())
                 or task.inactive_parameters.get(field) == "DEPENDENCY_CHANGED"
                 else task.historical_value(field, value))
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
    if field == "amount":
        stem, unit = value.strip().rsplit(maxsplit=1) if len(value.split()) > 1 else ("", "")
        spellings = [value]
        if unit in UNITS:
            spellings.extend(f"{stem} {alias}" for alias, currency in UNITS.items()
                             if alias != unit and currency == UNITS[unit])
            if UNITS[unit] == "toman":
                spellings.append(stem)
        else:
            spellings.extend(f"{value} {alias}" for alias in UNITS)
        spans = {match.start: match for spelling in spellings if
                 (match := _source_span(request.message, spelling)) is not None
                 and whole_amount_mention(fold_digits(match.original), fold_digits(request.message))}
        if len(spans) == 1:
            span = next(iter(spans.values()))
            return FieldEvidence(value=span.original, original=span.original,
                                 request_id=request.context.request_id, source="span"), span, "matched"
        return None, None, "ambiguous_amount_evidence" if spans else "no_literal_span"
    if field == "transfer_method":
        # A registered rail label supplies provenance only. The model selects the enum.
        span = next((match for label in METHOD_EVIDENCE_LABELS[value]
                     if (match := _source_span(request.message, label)) is not None), None)
        if span is None:
            return None, None, "no_literal_span"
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
        if field == "recipient" and span is None and source_span is not None and chosen is None:
            span, reason = source_span(request, value, None, field=field)
            if span is not None and reason in {"ambiguous_recipient_span", "qualified_recipient_span"}:
                return FieldEvidence(value=span.original, original=span.original, request_id=request.context.request_id,
                                     source="span"), span, "matched"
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
        if field == "source" and isinstance(args, MoneyTransferInput):
            method = args.transfer_method or (task.data.transfer_method if task else None)
            source_type = transfer_source_type(method) if method else None
            if span and any(conflicting_source_type(request.message, span.start, value, scope) for scope in (
                (source_type,) if source_type else ("card", "account")
            )):
                return None, None, "incompatible_source_qualifier" if source_type else "source_qualifier_required"
        if (source_span is not None and chosen is None and
                ((isinstance(args, MoneyTransferInput) and field == "source")
                 or (isinstance(args, (BalanceInput, InstallmentPaymentInput, TransactionInquiryInput, BankingDetailsInput)) and field == "source_reference"))):
            if isinstance(args, (BalanceInput, TransactionInquiryInput, BankingDetailsInput)):
                source_type = args.source_type or (task.data.source_type if task else None)
                if source_type == "all":
                    source_type = None
            if span and source_type and eligible_reference_text(value) and conflicting_source_type(
                request.message, span.start, value, source_type,
            ):
                return None, None, "incompatible_source_qualifier"
            if span is None or span.category == "legacy_possessive":
                scoped, reason = source_span(
                    request, value, source_type, balance_lookup=isinstance(args, (BalanceInput, TransactionInquiryInput, BankingDetailsInput)),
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
    if (task is None or task.prepared_operation is None or task.inactive_parameters
            or (require_confirmation and task.confirmation is None)):
        return False
    data = task.data
    args = task.prepared_operation.arguments
    fields = TRANSFER_FIELDS if isinstance(args, TransferExecutionArguments) else INSTALLMENT_FIELDS
    if any(field not in task.evidence or task.evidence[field].value != getattr(data, field) for field in fields):
        return False
    if isinstance(args, TransferExecutionArguments):
        method_evidence = task.evidence["transfer_method"]
        return (data.destination_collection is None
                and args.amount_rial == normalize_amount(data.amount).amount_rial == data.amount_rial
                and args.destination_id == data.resolved_destination_id
                and args.destination_reference_id is not None
                and args.destination_reference_id == data.resolved_destination_reference_id
                and (method_evidence.source != "destination_policy"
                     or method_evidence.origin_reference == args.destination_reference_id)
                and data.funding_identity is not None
                and data.funding_identity.reference == data.source
                and args.source_account_id == data.funding_identity.account_id == data.resolved_source_account_id
                and args.source_card_id == data.resolved_source_card_id
                and (args.source_card_id is None if args.method != "CARD_TO_CARD" else args.source_card_id is not None)
                and (data.funding_identity.resource_type != "card" or args.method != "CARD_TO_CARD"
                     or args.source_card_id == data.funding_identity.resource_id)
                and args.method == data.transfer_method)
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
                fresh = field_choices(bank, request.context, task, field).options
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
    if (task is None or field in task.inactive_parameters
            or any(item.field == field for item in task.pending_inputs)):
        return None
    evidence = task.evidence.get(field)
    return evidence if evidence is not None and getattr(task.data, field, None) == evidence.value else None


def _stage_established(request, arguments, task, bank, *, selected):
    if task is not None and (
        (task.customer_id, task.session_id) != (request.context.customer_id, request.context.session_id)
        or arguments.task_id != task.task_id or _CONTINUATION_TOOLS.get(type(arguments)) != task.tool
    ):
        return arguments, {}, _evidence_error()
    policy = {}
    updates = {}
    issue = None
    dependent = changed_reference_dependencies(task, arguments.parameter_values()) if task else set()
    fields = (*_ARGUMENT_FIELDS, "query_type", "period", "direction", "date_calendar", "days", "start_date", "end_date", "min_amount", "max_amount") if isinstance(arguments, TransactionInquiryInput) else (*_ARGUMENT_FIELDS, "query_type") if isinstance(arguments, BankingDetailsInput) else _ARGUMENT_FIELDS
    for field in fields:
        if field == selected or field not in type(arguments).model_fields:
            continue
        proposed = getattr(arguments, field)
        if proposed is None:
            policy[field] = {"classification": "missing"}
            continue
        previous = getattr(task.data, field, None) if task else None
        if field in dependent:
            # A bound selection authorizes its own field, not a stale child
            # reference repeated by the model from the old scope.
            updates[field] = None
            policy[field] = {"classification": "dependency_reselection", "effective_value": None}
            continue
        if isinstance(arguments, (TransactionInquiryInput, BankingDetailsInput)) and field != selected:
            if proposed != previous:
                policy[field] = {"classification": "conflicting", "proposed_value": proposed, "reason": "unexpected_selection_parameter"}
                issue = _evidence_error()
            else:
                updates[field] = None
                policy[field] = {"classification": "reused_established_exact", "effective_value": previous}
            continue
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
        if (field == "transfer_method" and prior is not None
                and prior.source == "destination_policy" and proposed == prior.value):
            updates[field] = None
            continue
        if prior is None:
            if selected or previous is not None:
                reason = ("pending_field" if any(p.field == field for p in task.pending_inputs)
                          else "no_matching_prior_evidence")
                policy[field] = {"classification": "unresolved", "proposed_value": proposed, "reason": reason}
            continue
        if field == "source" and task.active_data().transfer_method is not None:
            span = _source_span(request.message, proposed, reference=True, possessive=True)
            identity = task.data.funding_identity
            scope = identity.resource_type if identity is not None and identity.reference == prior.value else transfer_source_type(task.active_data().transfer_method)
            if span and conflicting_source_type(request.message, span.start, proposed, scope):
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
        if chosen.field in {"confirm", "cancel", "edit"}:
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
    if not isinstance(arguments, BusinessTaskInput):
        return None
    values = arguments.parameter_values()
    if isinstance(arguments, MoneyTransferInput) and offers_registration_consent(task, arguments.recipient):
        return StagedArguments(arguments, (), (), ())
    grounded, unresolved, observations, policy, canonical = [], [], {}, {}, {}
    canonical_evidence = {}
    dependent = changed_reference_dependencies(task, values) if task else set()
    for field, value in values.items():
        if field not in (*_RAW_FIELDS, "transfer_method"):
            continue
        evidence, span, reason = _argument_evidence(request, arguments, task, field, source_span=source_span)
        prior = _prior_evidence(task, field)
        advertised = field != "amount" and advertised_option(request.context, task, field, value)
        observations[field] = _observation(evidence, span, reason)
        # Never treat a prior value echoed by Intelligence as a fresh selection
        # after a dependency changed. Fresh literal, scoped context or bound
        # evidence is required; ordinary workflow collection handles omission.
        if (task is not None and (field in dependent or field in task.inactive_parameters)
                and evidence is None and (field in dependent or not advertised)
                and reason not in _EVIDENCE_CONFLICTS and not (reason or "").startswith("context_")):
            canonical[field] = None
            policy[field] = {"classification": "dependency_reselection", "proposed_value": value,
                             "effective_value": None}
            continue
        needs_reaffirmation = field == "transfer_method" and task is not None and any(
            item.reason == METHOD_REAFFIRMATION_REQUIRED for item in task.pending_inputs
        )
        if (reason in _EVIDENCE_CONFLICTS or (reason or "").startswith("context_")
                or (needs_reaffirmation and evidence is None)
                or (advertised and not advertised_option(request.context, task, field, value, refresh=True))):
            return StagedArguments(arguments, tuple(grounded), (), (field,), observations,
                                   error=_parameter_question(field), argument_policy=policy)
        if (field == "transfer_method" and evidence is None and prior is not None
                and prior.source == "destination_policy" and value == prior.value):
            canonical[field] = None
            policy[field] = {"classification": "backend_derived", "proposed_value": value, "effective_value": None}
            continue
        if evidence is not None:
            grounded.append(field)
            canonical[field] = evidence.value
            if evidence.source == "context" and evidence.value != value:
                canonical_evidence[field] = evidence
            classification = "historical_context" if evidence.source == "context" else "newly_grounded"
        elif advertised or (prior is not None and prior.value == value):
            grounded.append(field)
            classification = "advertised_alternative" if advertised else "reused_established_exact"
        else:
            if (field == "amount" and normalize_amount(value).status == "RESOLVED"
                    or field == "recipient" and reason == "recipient_reference_unverified"):
                return StagedArguments(arguments, tuple(grounded), (), (field,), observations,
                                       error=_parameter_question(field), argument_policy=policy)
            unresolved.append(field)
            classification = "model_candidate"
            if field == "transfer_method" and (
                task is None or task.active_data().transfer_method is None
                or (prior is None and "transfer_method" not in task.evidence)
            ):
                # Keep the proposal in diagnostics, not the initial operation.
                # An ungrounded rail must not drive destination or amount checks.
                canonical[field] = None
        policy[field] = {"classification": classification, "proposed_value": value,
                         "effective_value": canonical.get(field, value), "reason": reason}
    if canonical:
        arguments = arguments.model_copy(update=canonical)
    return StagedArguments(arguments, tuple(grounded), (), tuple(unresolved), observations,
                           argument_policy=policy, canonical_evidence=canonical_evidence)


def _parameter_question(field):
    return StructuredError(category=ErrorCategory.INVALID_ARGUMENTS, code="PARAMETER_CLARIFICATION_REQUIRED",
                           message=QUESTIONS.get(field, "لطفاً مقدار موردنظر را مشخص کنید."))


def validate_playground_evidence(request, tool, arguments, task, *, source_span=None):
    chosen = bound(request)
    if chosen:
        eligible = task and task.task_id == chosen.task_id and task.revision == chosen.revision
        if chosen.field in {"confirm", "cancel", "edit"}:
            binding = task.confirmation if eligible else None
            matches = (
                isinstance(arguments, BusinessTaskInput) and tool == task.tool and arguments.clarify == EDIT_FIELD_MENU
                if chosen.field == "edit" and eligible else tool == f"{chosen.field}_task"
            )
            eligible = (
                binding and matches and request.message == chosen.label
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
    if chosen:
        for field in (*_RAW_FIELDS, "transfer_method"):
            value = getattr(arguments, field, None)
            old = _prior_evidence(task, field)
            if value is not None and field != chosen.field and (old is None or old.value != value):
                return _parameter_question(field)
    return None


def record_playground_evidence(request, arguments, old, proposed, *, source_span=None):
    data = proposed.data
    previous = old.evidence if old is not None else {}
    # Evidence for a reselected child must originate in the new scope, even
    # when its display label happens to equal the previous ordinal or alias.
    supplied = arguments.parameter_values() if isinstance(arguments, BusinessTaskInput) else {}
    reselected = (changed_reference_dependencies(old, supplied) if old else set()) | (
        set(old.inactive_parameters) - set(proposed.inactive_parameters) if old else set())
    evidence = {field: item for field, item in previous.items() if getattr(data, field, None) == item.value
                and not (field in reselected and field in supplied)}
    if proposed.status == TaskStatus.CANCELLED:
        return evidence
    chosen = bound(request)
    derived_method = proposed.evidence.get("transfer_method")
    if derived_method is not None and derived_method.source == "destination_policy":
        evidence["transfer_method"] = derived_method
    elif "transfer_method" in evidence and evidence["transfer_method"].source == "destination_policy":
        evidence.pop("transfer_method")
    registered = proposed.evidence.get("recipient")
    if (registered is not None and registered.source == "registration"
            and registered.request_id == request.context.request_id and registered.value == getattr(data, "recipient", None)):
        evidence["recipient"] = registered
    fields = (*_RAW_FIELDS, "transfer_method", "period", "direction", "date_calendar", "query_type", "source_type") if isinstance(arguments, TransactionInquiryInput) else (*_RAW_FIELDS, "transfer_method")
    for field in fields:
        if isinstance(arguments, TransactionInquiryInput) and field not in (*_RAW_FIELDS, "transfer_method") and not (chosen and chosen.field == field):
            continue
        if field in evidence and not (chosen and chosen.field == field) and not (
            old and field in old.inactive_parameters and field not in proposed.inactive_parameters
        ):
            continue
        value = getattr(arguments, field, None)
        if value is None or value != getattr(data, field, None):
            continue
        item, _, _ = _argument_evidence(request, arguments, old, field, source_span=source_span)
        if item and value == item.value:
            evidence[field] = item
        elif not chosen and field != "amount" and advertised_option(request.context, old, field, value):
            evidence[field] = FieldEvidence(
                value=value, original=request.message, request_id=request.context.request_id, source="alternative",
            )
    return evidence
