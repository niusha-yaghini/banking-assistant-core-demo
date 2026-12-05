"""Evidence for explicit synthetic Playground interactions."""

import re
from contextvars import ContextVar
from dataclasses import dataclass
from hashlib import sha256
from secrets import compare_digest

from .amount_normalization import normalize_amount
from .banking import InstallmentExecutionArguments, TransferExecutionArguments
from .context import SelectedInteraction
from .contracts import ErrorCategory, StructuredError
from .reference_resolution import normalized_reference
from .runtime import StagedArguments
from .semantic_validation import _equivalent, _RAW_FIELDS
from .state import FieldEvidence, TaskStatus
from .tools import BalanceInput, InstallmentPaymentInput, MoneyTransferInput, TransferChanges, UpdateTaskInput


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


@dataclass(frozen=True)
class BoundInteraction:
    session_id: str
    request_id: str
    presentation: Interaction


current_interaction: ContextVar[BoundInteraction | None] = ContextVar("v2_interaction", default=None)
METHOD_LABELS = {"CARD_TO_CARD": "کارت به کارت", "PAYA": "پایا",
                 "SATNA": "ساتنا", "INTERNAL_TRANSFER": "انتقال داخلی"}
TRANSFER_FIELDS = ("amount", "recipient", "transfer_method", "source")
INSTALLMENT_FIELDS = ("loan_reference", "installment_reference", "source_reference")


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
    if item is None:
        return None
    selection = item.presentation
    return SelectedInteraction(task_id=selection.task_id, field=selection.field,
                               selected_value=selection.value if selection.field != "confirm" else None)


def _source_span(message, value, *, reference=False, possessive=False):
    # Character offsets are from the original text. Normalize only digits and runs of whitespace.
    words = _equivalent(value).split()
    if not words:
        return None
    suffix = r"(?:\u200c?م)?" if possessive and len(words) > 1 and all(
        character.isalpha() and "آ" <= character <= "ی" for word in words for character in word
    ) else ""
    pattern = r"(?<![\w\u200c])" + r"\s+".join(re.escape(word) for word in words) + suffix + r"(?![\w\u200c])"
    canonical = message.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    for match in re.finditer(pattern, canonical):
        span = match.group()
        if reference and (
            (span[0].isdigit() and re.search(r"\d[\s./،٬-]+$", canonical[:match.start()]))
            or (span[-1].isdigit() and re.match(r"[\s./،٬-]+\d", canonical[match.end():]))
        ):
            continue
        return message[match.start():match.end()]
    return None


def _argument_evidence(request, args, task, field):
    value = getattr(args, field, None)
    if value is None:
        return None
    chosen = bound(request)
    if chosen and chosen.field == field and task and chosen.task_id == task.task_id and chosen.value == value:
        return FieldEvidence(value=value, original=request.message, request_id=request.context.request_id, source="choice")
    if field == "transfer_method":
        label = METHOD_LABELS.get(value)
        if label is None:
            return None
        message = normalized_reference(request.message).rstrip("!.").rstrip()
        if isinstance(args, TransferChanges):
            accepted = {f"روش انتقال را به {label} تغییر بده"}
        else:
            # Match only explicit positive method clauses for the proposed enum.
            accepted = {f"با روش {label} انتقال بده", f"انتقال بده با روش {label}"}
            if value == "CARD_TO_CARD":
                accepted.update({f"{label} کن", f"{label} کنید", f"{label} بکن"})
            if task is not None and any(p.field == field for p in task.pending_inputs):
                accepted.add(label)
        if message not in accepted:
            return None
        span = request.message
    else:
        span = _source_span(request.message, value, reference=field != "amount",
                            possessive=field in {"source", "source_reference"})
    if span is None:
        return None
    return FieldEvidence(value=value, original=span, request_id=request.context.request_id, source="span")


def _prepared_is_grounded(task, *, require_confirmation=True):
    if task is None or task.prepared_operation is None or (require_confirmation and task.confirmation is None):
        return False
    data = task.data
    args = task.prepared_operation.arguments
    fields = TRANSFER_FIELDS if isinstance(args, TransferExecutionArguments) else INSTALLMENT_FIELDS
    if any(field not in task.evidence or task.evidence[field].value != getattr(data, field) for field in fields):
        return False
    if isinstance(args, TransferExecutionArguments):
        return (args.amount_rial == normalize_amount(data.amount).amount_rial == data.amount_rial
                and args.destination_id == data.resolved_destination_id
                and args.source_account_id == data.resolved_source_account_id and args.method == data.transfer_method)
    return (isinstance(args, InstallmentExecutionArguments) and args.loan_id == data.resolved_loan_id
            and args.installment_id == data.resolved_installment_id and args.source_account_id == data.resolved_source_account_id)


def validate_playground_preparation(task):
    if not _prepared_is_grounded(task, require_confirmation=False):
        return StructuredError(category=ErrorCategory.CONFIRMATION_FAILURE, code="PREPARATION_EVIDENCE_REQUIRED",
                               message="پیش از تأیید، شواهد جزئیات عملیات باید کامل باشد.")
    return None


def stage_playground_arguments(request, arguments, task):
    """Omit unresolved candidates for ordinary collection; strict checks still run before dispatch."""
    if bound(request) or not isinstance(arguments, (BalanceInput, InstallmentPaymentInput, MoneyTransferInput)):
        return None
    grounded, missing, unresolved = [], [], []
    for field in (*_RAW_FIELDS, "transfer_method"):
        if field not in type(arguments).model_fields:
            continue
        value = getattr(arguments, field)
        old = task.evidence.get(field) if task else None
        if value is None:
            if task is None or getattr(task.data, field) is None:
                missing.append(field)
        elif (old and old.value == value) or _argument_evidence(request, arguments, task, field):
            grounded.append(field)
        else:
            unresolved.append(field)
    effective = arguments.model_copy(update=dict.fromkeys(unresolved)) if unresolved else arguments
    return StagedArguments(effective, tuple(grounded), tuple(missing), tuple(unresolved))


def validate_playground_evidence(request, tool, arguments, task):
    chosen = bound(request)
    if chosen:
        eligible = task and task.task_id == chosen.task_id and task.revision == chosen.revision
        if chosen.field == "confirm":
            eligible = eligible and tool == "confirm_task"
        else:
            eligible = eligible and tool == task.tool and getattr(arguments, chosen.field, None) == chosen.value
        if not eligible:
            return StructuredError(category=ErrorCategory.INVALID_ARGUMENTS, code="INTERACTION_PROPOSAL_MISMATCH",
                                   message="پیشنهاد مدل با گزینهٔ انتخاب‌شده مطابقت ندارد.")
    if tool == "confirm_task":
        if not _prepared_is_grounded(task):
            return StructuredError(category=ErrorCategory.CONFIRMATION_FAILURE, code="UNRESOLVED_SEMANTIC_EVIDENCE",
                                   message="شواهد مستقل برای همهٔ جزئیات عملیات کامل نیست.")
        return None
    if tool == "cancel_task":
        return None
    args = arguments.changes if isinstance(arguments, UpdateTaskInput) else arguments
    for field in (*_RAW_FIELDS, "transfer_method"):
        value = getattr(args, field, None)
        old = task.evidence.get(field) if task else None
        if value is None or (old and old.value == value):
            continue
        evidence = None if chosen and chosen.field != field else _argument_evidence(request, args, task, field)
        if evidence is None:
            return StructuredError(category=ErrorCategory.INVALID_ARGUMENTS, code="UNRESOLVED_SEMANTIC_EVIDENCE",
                                   message="اطلاعات پیشنهادی را صریح وارد کنید یا گزینهٔ مربوط را انتخاب کنید.")
    return None


def record_playground_evidence(request, arguments, old, proposed):
    data = proposed.data
    previous = old.evidence if old is not None else {}
    evidence = {field: item for field, item in previous.items() if getattr(data, field, None) == item.value}
    if proposed.status == TaskStatus.CANCELLED:
        return evidence
    args = arguments.changes if isinstance(arguments, UpdateTaskInput) else arguments
    for field in (*_RAW_FIELDS, "transfer_method"):
        if field in evidence:
            continue
        item = _argument_evidence(request, args, old, field)
        if item and getattr(data, field, None) == item.value:
            evidence[field] = item
    return evidence
