"""Request-scoped references derived from committed successful banking results."""

import re
from contextvars import ContextVar
from dataclasses import dataclass

from .amount_normalization import normalize_amount
from .banking import TransferExecutionArguments, transfer_source_type
from .persian_text import EvidenceSpan, reference_key
from .reference_resolution import (
    loan_references, matching_references, recipient_candidates, scoped_installment_candidates, source_candidates,
)
from .state import FieldEvidence
from .tools import LoanInquiryInput
from .transfer_method_evidence import METHOD_LABELS, METHOD_REAFFIRMATION_REQUIRED, transfer_method_span


HISTORY_LIMIT = 32
REFERENCE_LIMIT = 12
active_references = ContextVar("active_recent_references", default=None)


@dataclass(frozen=True)
class RecentReference:
    kind: str
    value: str
    label: str
    role: str
    tool: str
    turn: str
    parent: str | None = None

    def model_view(self, index):
        item = {"type": self.kind, "value": self.model_value(index), "label": self.label,
                "role": self.role, "tool": self.tool}
        if self.parent:
            item["loan"] = self.parent
        return item

    def model_value(self, index):
        return f"ref_{index + 1}" if self.kind in {"beneficiary", "destination"} else self.value


def _task_references(task, record):
    data = task.data
    def item(kind, value, role, label=None, parent=None):
        if value:
            safe_label = label if label and len(label) <= 80 and not re.search(r"\d", label) else None
            if kind in {"beneficiary", "destination"}:
                safe_label = safe_label if safe_label and not safe_label.startswith("SYN-") else "گیرندهٔ ثبت‌شده"
            yield RecentReference(kind, value, safe_label or (value if kind not in {"beneficiary", "destination"}
                                                               else "گیرندهٔ ثبت‌شده"),
                                  role, task.tool, record.request_id, parent)

    if task.tool == "balance":
        value = getattr(record.result.data, "balance", None) or record.result.data
        card = data.source_type == "card"
        yield from item("card" if card else "account", data.resolved_card_id if card else data.resolved_account_id,
                        "source", getattr(value, "source_label", None))
    if task.tool in {"installment_payment", "loan_inquiry"}:
        yield from item("loan", data.resolved_loan_id, "loan", data.loan_reference)
        yield from item("installment", data.resolved_installment_id, "installment", data.installment_reference,
                        data.resolved_loan_id)
    operation = task.prepared_operation
    if not operation:
        return
    args = operation.arguments
    card = args.source_card_id
    yield from item("card" if card else "account", card or args.source_account_id, "source",
                    getattr(data, "source", None) or getattr(data, "source_reference", None))
    if isinstance(args, TransferExecutionArguments):
        yield from item("beneficiary", args.destination_id, "recipient", data.recipient)
        yield from item("destination", args.destination_reference_id, "recipient", data.recipient)
        yield from item("amount", data.amount, "amount")
        yield from item("method", args.method, "transfer_method")


def recent_references(state, history):
    tasks = {item.task_id: item for item in state.tasks if item.status == "COMPLETED"}
    found = {}
    for record in reversed(history[-HISTORY_LIMIT:]):
        task = tasks.get(record.task_id)
        if (task is None or record.session_id != state.session_id or record.result is None
                or record.result.status != "COMPLETED" or record.call_status != "PROCESSED"):
            continue
        for item in _task_references(task, record):
            found.setdefault((item.kind, item.role, item.value, item.parent), item)
            if len(found) == REFERENCE_LIMIT:
                return tuple(found.values())
    return tuple(found.values())


_NOUNS = {"حساب": "account", "کارت": "card", "گیرنده": "beneficiary", "مقصد": "destination",
          "وام": "loan", "قسط": "installment", "مبلغ": "amount", "روش": "method"}
_FIELDS = {"source": {"account", "card"}, "source_reference": {"account", "card"},
           "recipient": {"beneficiary", "destination"}, "loan_reference": {"loan"},
           "installment_reference": {"installment"}, "amount": {"amount"}, "transfer_method": {"method"}}
_NOUN_PATTERN = "|".join(_NOUNS)
_POINTER = re.compile(
    rf"(?<![\w\u200c])(?:(?P<role>از|به|با)[\s\u200c]+)?"
    rf"(?:(?:همین|همون|همان)[\s\u200c]+(?P<current>{_NOUN_PATTERN})|"
    rf"(?P<previous>{_NOUN_PATTERN})[\s\u200c]+قبلی)(?![\w\u200c])"
)
_LETTERS = str.maketrans("يك", "یک")
_CONFLICT = re.compile(
    r"(?<!\w)(?:نه|ولی|اما|اگر|اگه|نکن|نزن|نفرست|نده|نمی\s?خوا\w*|به جای|به جاش)(?!\w)"
)


def contextual_pointer(message, field):
    kinds = _FIELDS.get(field, ())
    return [(match, kind) for match in _POINTER.finditer(message.translate(_LETTERS))
            if (kind := _NOUNS[match["current"] or match["previous"]]) in kinds]


def ground_contextual_argument(request, args, task, field, proposed):
    pointers = contextual_pointer(request.message, field)
    if not pointers:
        return None, None, None
    current = active_references.get()
    if current is None or current[0] != request.context:
        return None, None, "context_reference_unavailable"
    _, references, bank = current
    if len(pointers) != 1 or _CONFLICT.search(reference_key(request.message)) or any(
        mark in request.message for mark in '«»"'
    ):
        return None, None, "context_reference_conflict"
    match, kind = pointers[0]
    role = match["role"]
    if ((field == "source" and role != "از") or (field == "source_reference" and role in {"به", "با"})
            or (field == "recipient" and role in {"از", "با"})):
        return None, None, "context_reference_role_conflict"
    if field == "transfer_method":
        if task and any(item.reason == METHOD_REAFFIRMATION_REQUIRED for item in task.pending_inputs):
            return None, None, "context_method_reaffirmation_required"
        if any(transfer_method_span(request.message, method, awaiting=False, amendment=False)[0]
               for method in METHOD_LABELS):
            return None, None, "context_reference_conflict"
    parent = getattr(args, "loan_reference", None) or (getattr(task.data, "loan_reference", None) if task else None)
    if kind in {"account", "card"}:
        source_type = getattr(args, "source_type", None)
        method = getattr(args, "transfer_method", None) or (getattr(task.data, "transfer_method", None) if task else None)
        if source_type not in (None, kind) or (field == "source" and method and transfer_source_type(method) != kind):
            return None, None, "context_reference_type_conflict"
        opposite = "کارت" if kind == "account" else "حساب"
        if field == "source" and re.search(r"(?<!\w)از " + opposite + r"(?!\w)", reference_key(request.message)):
            return None, None, "context_reference_type_conflict"
        candidates = source_candidates(bank, request.context, kind, linked_cards=True)
    elif kind in {"beneficiary", "destination"}:
        candidates = recipient_candidates(bank, request.context)
    elif kind == "loan":
        candidates = loan_references(bank.get_customer_loans(request.context), read_only=isinstance(args, LoanInquiryInput))
    elif kind == "installment":
        candidates = scoped_installment_candidates(bank, request.context, parent,
                                                   read_only=isinstance(args, LoanInquiryInput))
        if parent is None or candidates is None:
            return None, None, "context_loan_scope_required"
    else:
        candidates = None
    compatible = [(index, item) for index, item in enumerate(references) if item.kind == kind]
    if kind == "installment":
        ids = {item.identifier for item in candidates}
        compatible = [(index, item) for index, item in compatible if item.value in ids]
    if len(compatible) != 1:
        reason = "context_reference_ambiguous" if compatible else "context_reference_unavailable"
        return None, None, reason
    index, item = compatible[0]
    if candidates is not None:
        target = next((candidate for candidate in candidates if candidate.identifier == item.value and candidate.selectable), None)
        if target is None:
            return None, None, "context_reference_ineligible"
        current_text = reference_key(request.message)
        if any(re.search(r"(?<!\w)" + re.escape(reference_key(candidate.label)) + r"(?!\w)", current_text)
               for candidate in candidates if candidate.identifier != target.identifier):
            return None, None, "context_reference_conflict"
        matches = matching_references(proposed, candidates, source_type=kind if kind in {"account", "card"} else None,
                                      qualified_recipient=field == "recipient")
        equivalent = proposed == item.model_value(index) or set(matches) == {item.value}
    elif kind == "amount":
        if re.search(r"\d|ریال|تومان|تومن", reference_key(request.message)):
            return None, None, "context_reference_conflict"
        old, new = normalize_amount(item.value), normalize_amount(proposed)
        equivalent = old.status == new.status == "RESOLVED" and old.amount_rial == new.amount_rial
    else:
        equivalent = proposed == item.value
    if not equivalent:
        return None, None, "context_reference_proposal_mismatch"
    original = request.message[match.start():match.end()]
    span = EvidenceSpan(match.start(), match.end(), original, "historical_context")
    return FieldEvidence(value=item.value, original=original, request_id=request.context.request_id,
                         source="context", origin_turn=item.turn), span, "matched"
