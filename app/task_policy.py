"""Backend-owned semantic requirements and task transitions."""

import re
from uuid import uuid4

from pydantic import TypeAdapter

from .contracts import (
    AskClarification, CancelDecision, CancelTask, MoneyTransferSlots,
    NoChange, PlannerOutput, SelectTool, SlotName, SocialResponse, State, Task, TaskSlots,
    ToolName, UnsupportedRequest, UpdateTask,
)


REQUIRED_SLOTS: dict[ToolName, tuple[SlotName, ...]] = {
    "balance": ("source_type", "source_reference"),
    "installment_payment": ("loan_reference",),
    "money_transfer": ("amount", "transfer_method"),
}
TRANSFER_DESTINATION: dict[str, SlotName] = {
    "card": "destination_reference", "account": "destination_reference", "recipient": "recipient_name",
}
AMOUNT_PATTERN = re.compile(r"(?P<digit>\d{1,12})(?:\s+(?P<unit>ریال|تومان))?")
TASK_ADAPTER = TypeAdapter(Task)

CLARIFICATIONS: dict[SlotName, str] = {
    "source_type": "منظورتان حساب است یا کارت؟",
    "source_reference": "کدام حساب یا کارت را در نظر دارید؟",
    "loan_reference": "قسط مربوط به کدام وام است؟",
    "installment_reference": "کدام قسط را در نظر دارید؟",
    "amount": "مبلغ را با عدد و واحد ریال یا تومان بگویید.",
    "transfer_method": "انتقال را به کارت، حساب یا گیرندهٔ نام‌برده می‌خواهید؟",
    "recipient_name": "نام گیرنده چیست؟",
    "destination_reference": "کدام مقصد ساختگی را در نظر دارید؟",
}
SOCIAL_REPLIES = {
    "greeting": "سلام! چطور می‌توانم کمک کنم؟",
    "thanks": "خواهش می‌کنم.",
    "goodbye": "خدانگهدار.",
}


class TaskProposalError(ValueError):
    """Rejected suggestion with a safe, backend-authored explanation."""


def slot_requirements(tool: ToolName, slots: TaskSlots) -> tuple[list[SlotName], list[SlotName]]:
    required = list(REQUIRED_SLOTS[tool])
    if isinstance(slots, MoneyTransferSlots) and slots.transfer_method is not None:
        required.append(TRANSFER_DESTINATION[slots.transfer_method])
    missing = [name for name in required if getattr(slots, name) is None]
    if isinstance(slots, MoneyTransferSlots) and slots.amount is not None and slots.amount.rial is None:
        missing.insert(0, "amount")
    return required, missing


def _validate_slot_evidence(slots: TaskSlots, message: str, previous: TaskSlots | None) -> None:
    values = slots.model_dump()
    old = previous.model_dump() if previous else {}
    for name, value in values.items():
        if name not in {"source_type", "transfer_method", "amount"}:
            if value is not None and (value.strip().casefold() in {"null", "none", "undefined"}
                                      or (value != old.get(name) and value not in message)):
                raise TaskProposalError("A reference must preserve user-provided wording.")

    if not isinstance(slots, MoneyTransferSlots) or slots.amount is None:
        return
    amount = slots.amount
    old_amount = previous.amount if isinstance(previous, MoneyTransferSlots) else None
    raw = amount.raw_text
    if raw is not None and (raw.strip().casefold() in {"null", "none", "undefined"}
                            or (raw not in message and (old_amount is None or raw != old_amount.raw_text))):
        raise TaskProposalError("The raw amount must preserve user-provided wording.")
    if all(value is None for value in (amount.digit, amount.unit, amount.rial)):
        return
    match = AMOUNT_PATTERN.fullmatch(raw.strip()) if raw is not None else None
    if match is None:
        raise TaskProposalError("Numeric amount fields require a supported literal amount.")
    if (old_amount is None or raw != old_amount.raw_text) and not re.search(
        r"(?<![\d+\-−])(?<!\d[.,٬٫])" + re.escape(raw.strip()) + r"(?!\d|[.,٬٫]\d)", message
    ):
        raise TaskProposalError("A numeric amount must match a whole literal in the user request.")
    digit = int(match["digit"])
    unit = {"ریال": "rial", "تومان": "toman", None: None}[match["unit"]]
    rial = digit * (10 if unit == "toman" else 1) if unit is not None else None
    for actual, expected in ((amount.digit, digit), (amount.unit, unit), (amount.rial, rial)):
        if actual is not None and actual != expected:
            raise TaskProposalError("Numeric amount fields must agree with the literal amount and unit.")
    if amount.rial is not None and (amount.digit is None or amount.unit is None):
        raise TaskProposalError("A rial amount requires both the supported digits and the explicit unit.")


def apply_proposal(
    state: State, output: PlannerOutput, request_id: str, message: str, catalog: set[ToolName],
) -> tuple[State, str, Task | None]:
    """Stage a validated semantic transition without mutating the current state."""
    update, decision = output.state_update, output.decision
    if update.expected_version != state.version:
        raise TaskProposalError("The proposed state version is stale.")
    if isinstance(update, NoChange):
        if isinstance(decision, SocialResponse):
            return state, SOCIAL_REPLIES[decision.response_id], None
        if isinstance(decision, UnsupportedRequest):
            return state, "این درخواست در این نسخه پشتیبانی نمی‌شود.", None
        raise TaskProposalError("This decision requires a task update.")

    version = state.version + 1
    tasks = state.tasks.copy()
    previous = None
    index = len(tasks)
    if isinstance(update, (UpdateTask, CancelTask)):
        for index, task in enumerate(tasks):
            if task.task_id == update.task_id:
                previous = task
                break
        if previous is None or previous.status not in ("COLLECTING_SLOTS", "READY"):
            raise TaskProposalError("The target task is unavailable or closed.")

    selected = None
    if isinstance(update, CancelTask):
        if previous is None or not isinstance(decision, CancelDecision):
            raise TaskProposalError("Cancellation requires a matching decision and an open task.")
        task = previous.model_copy(update={
            "status": "CANCELLED", "awaiting_clarification_slot": None, "state_version": version,
        })
        reply = "درخواست لغو شد."
    else:
        if update.tool not in catalog or (previous is not None and previous.tool != update.tool):
            raise TaskProposalError("The capability is unavailable or differs from the existing task.")
        _validate_slot_evidence(update.slots, message, previous.slots if previous else None)
        required, missing = slot_requirements(update.tool, update.slots)
        status = "COLLECTING_SLOTS" if missing else "READY"
        awaiting = None
        if isinstance(decision, AskClarification) and decision.slot in missing:
            awaiting = decision.slot
            reply = CLARIFICATIONS[awaiting]
        elif isinstance(decision, SelectTool) and decision.tool == update.tool and status == "READY":
            status = "SELECTED"
            reply = update.tool
        else:
            raise TaskProposalError("The next decision conflicts with the proposed task or its missing slots.")
        task = TASK_ADAPTER.validate_python({
            "task_id": previous.task_id if previous else f"TASK_{uuid4().hex}",
            "request_id": previous.request_id if previous else request_id,
            "tool": update.tool, "status": status, "slots": update.slots.model_dump(),
            "required_slots": required, "missing_slots": missing,
            "awaiting_clarification_slot": awaiting, "state_version": version,
        })
        if status == "SELECTED":
            selected = task
    tasks[index:index + 1] = [task]
    return State(version=version, tasks=tasks), reply, selected
