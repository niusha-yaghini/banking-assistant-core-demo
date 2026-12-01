"""Backend-owned semantic requirements and task transitions."""

from uuid import uuid4

from pydantic import TypeAdapter

from .contracts import (
    AskClarification, CancelDecision, CancelTask, ClarificationTarget, EntityEvidence, MoneyTransferSlots,
    NoChange, PlannerOutput, SelectTool, SlotName, SocialResponse, State, Task, TaskSlots,
    ToolName, UnsupportedRequest, UpdateTask,
)
from .amount_policy import UNITS, interpret_amount, scale_choice, whole_amount_mention


REQUIRED_SLOTS: dict[ToolName, tuple[SlotName, ...]] = {
    "balance": ("source_type", "source_reference"),
    "installment_payment": ("loan_reference",),
    "money_transfer": ("amount", "transfer_method"),
}
TRANSFER_DESTINATION: dict[str, SlotName] = {
    "card": "destination_reference", "account": "destination_reference", "recipient": "recipient_name",
}
TASK_ADAPTER = TypeAdapter(Task)

CLARIFICATIONS: dict[ClarificationTarget, str] = {
    "source_type": "منظورتان حساب است یا کارت؟",
    "source_reference": "کدام حساب یا کارت را در نظر دارید؟",
    "loan_reference": "قسط مربوط به کدام وام است؟",
    "installment_reference": "کدام قسط را در نظر دارید؟",
    "amount": "مبلغ را با عدد و واحد ریال یا تومان بگویید.",
    "amount.number": "لطفاً عدد مبلغ را با رقم بنویسید.",
    "amount.unit": "واحد مبلغ ریال است یا تومان؟",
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


def slot_requirements(
    tool: ToolName, slots: TaskSlots,
) -> tuple[list[SlotName], list[ClarificationTarget], list[ClarificationTarget]]:
    required = list(REQUIRED_SLOTS[tool])
    if isinstance(slots, MoneyTransferSlots) and slots.transfer_method is not None:
        required.append(TRANSFER_DESTINATION[slots.transfer_method])
    elif isinstance(slots, MoneyTransferSlots) and slots.destination_reference is None and slots.recipient_name is None:
        required.insert(1, "destination_reference")
    missing: list[ClarificationTarget] = [name for name in required if getattr(slots, name) is None]
    ambiguous: list[ClarificationTarget] = []
    if isinstance(slots, MoneyTransferSlots):
        if slots.amount is not None:
            if slots.amount.status == "AMBIGUOUS_SCALE":
                ambiguous.append("amount.scale")
            elif slots.amount.status != "RESOLVED":
                missing.insert(0, "amount.unit" if slots.amount.status == "MISSING_UNIT" else "amount.number")
    return required, missing, ambiguous


def clarification_reply(target: ClarificationTarget, slots: TaskSlots) -> str:
    if isinstance(slots, MoneyTransferSlots) and slots.amount is not None:
        if target == "amount.scale":
            number = slots.amount.number_text
            return (
                f"منظورتان {number} هزار تومان است یا {number} میلیون تومان؟ "
                "اگر مبلغ دیگری مدنظر دارید، آن را کامل بگویید."
            )
        if target == "amount.number" and slots.amount.status == "INVALID":
            return "مبلغ باید بزرگ‌تر از صفر باشد. عدد درست را بگویید."
    return CLARIFICATIONS[target]


def _validate_entities(entities: list[EntityEvidence], slots: TaskSlots | None,
                       previous: TaskSlots | None, message: str) -> None:
    for entity in entities:
        name = entity.slot.split(".")[0]
        value = getattr(slots, name, None)
        old = getattr(previous, name, None)
        if value is None:
            raise TaskProposalError("Entity evidence must bind to a populated slot.")
        if entity.source == "CURRENT_MESSAGE":
            if (entity.text is None or entity.start is None or entity.end is None
                    or not entity.start < entity.end <= len(message)
                    or message[entity.start:entity.end] != entity.text):
                raise TaskProposalError("Entity span does not match the current message.")
            if name not in {"source_type", "transfer_method", "amount"} and entity.text != value:
                raise TaskProposalError("Entity text does not match its reference slot.")
            if name == "amount":
                matches = {
                    "amount": entity.text == value.raw_text,
                    "amount.number": entity.text == value.number_text,
                    "amount.unit": value.unit is not None and UNITS.get(entity.text.strip()) == value.unit,
                    "amount.scale": value.scale is not None and scale_choice(entity.text.strip(), value.digit) == value.scale,
                }
                if not matches[entity.slot]:
                    raise TaskProposalError("Amount evidence must match its bound component.")
        elif entity.start is not None or entity.end is not None:
            raise TaskProposalError("Only current-message evidence can have offsets.")
        elif entity.source == "PRIOR_STATE":
            if old is None or (name != "amount" and value != old):
                raise TaskProposalError("Prior-state evidence must refer to the same open task.")
            old_text = old.raw_text if name == "amount" else old
            if entity.text != old_text:
                raise TaskProposalError("Prior-state evidence does not match the original slot.")
        elif entity.text is not None or name not in {"source_type", "transfer_method"}:
            raise TaskProposalError("Inferred evidence is limited to categorical slots without a text span.")


def _validate_slot_evidence(
    slots: TaskSlots, message: str, previous: TaskSlots | None, entities: list[EntityEvidence],
) -> None:
    values = slots.model_dump()
    old = previous.model_dump() if previous else {}
    for name, value in values.items():
        if value is None and old.get(name) is not None:
            raise TaskProposalError("An update must preserve known slot values unless replacing them.")
        if name not in {"source_type", "transfer_method", "amount"}:
            if value is not None and (value.strip().casefold() in {"null", "none", "undefined"}
                                      or (value != old.get(name) and value not in message)):
                raise TaskProposalError("A reference must preserve user-provided wording.")

    if not isinstance(slots, MoneyTransferSlots) or slots.amount is None:
        return
    amount = slots.amount
    old_amount = previous.amount if isinstance(previous, MoneyTransferSlots) else None
    raw = amount.raw_text
    retained = old_amount is not None and raw == old_amount.raw_text
    if raw.strip().casefold() in {"null", "none", "undefined"} or (
        not retained and (raw not in message or not whole_amount_mention(raw, message))
    ):
        raise TaskProposalError("The raw amount must preserve user-provided wording.")
    current = [entity for entity in entities if entity.source == "CURRENT_MESSAGE"]
    if not retained and not any(entity.slot == "amount" and entity.text == raw for entity in current):
        raise TaskProposalError("A new amount needs verbatim current-message evidence.")
    qualifiers = [entity.text for entity in current if old_amount is not None
                  and entity.slot == AMOUNT_TARGETS.get(old_amount.status)
                  and entity.text == message.strip().strip("؟?!،.").strip()]
    if len(set(qualifiers)) > 1:
        raise TaskProposalError("Conflicting amount clarification evidence.")
    expected = interpret_amount(raw, previous=old_amount, qualifier=qualifiers[0] if qualifiers else None)
    if old_amount is not None and not retained and expected.status in {"MISSING_NUMBER", "MISSING_UNIT"}:
        raise TaskProposalError("Use partial evidence to update the existing amount instead of replacing it.")
    if amount != expected:
        raise TaskProposalError("Amount fields must agree with the literal evidence and normalization policy.")


AMOUNT_TARGETS: dict[str, ClarificationTarget] = {
    "AMBIGUOUS_SCALE": "amount.scale", "MISSING_UNIT": "amount.unit", "MISSING_NUMBER": "amount.number",
}


def apply_proposal(
    state: State, output: PlannerOutput, request_id: str, message: str, catalog: set[ToolName],
) -> tuple[State, str, Task | None]:
    """Stage a validated semantic transition without mutating the current state."""
    update, decision = output.state_update, output.decision
    if update.expected_version != state.version:
        raise TaskProposalError("The proposed state version is stale.")
    if isinstance(update, NoChange):
        if output.entities or output.understanding.banking_intent is not None:
            raise TaskProposalError("A no-change reply cannot bind task evidence or a banking intent.")
        if isinstance(decision, SocialResponse) and output.understanding.classification == "SOCIAL":
            return state, SOCIAL_REPLIES[decision.response_id], None
        if isinstance(decision, UnsupportedRequest) and output.understanding.classification == "UNSUPPORTED":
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
        if (output.understanding.classification != "CANCELLATION"
                or output.understanding.banking_intent not in (None, previous.tool) or output.entities):
            raise TaskProposalError("Cancellation understanding must match the open task.")
        task = previous.model_copy(update={
            "status": "CANCELLED", "awaiting_clarification_slot": None, "state_version": version,
        })
        reply = "درخواست لغو شد."
    else:
        if output.understanding.classification != "BANKING" or output.understanding.banking_intent != update.tool:
            raise TaskProposalError("The banking understanding must match the proposed capability.")
        if update.tool not in catalog or (previous is not None and previous.tool != update.tool):
            raise TaskProposalError("The capability is unavailable or differs from the existing task.")
        old_slots = previous.slots if previous else None
        _validate_entities(output.entities, update.slots, old_slots, message)
        _validate_slot_evidence(update.slots, message, old_slots, output.entities)
        required, missing, ambiguous = slot_requirements(update.tool, update.slots)
        pending = [*ambiguous, *missing]
        status = "COLLECTING_SLOTS" if pending else "READY"
        awaiting = None
        if (isinstance(decision, AskClarification) and decision.slot in pending
                and (update.tool != "money_transfer" or decision.slot == pending[0])):
            awaiting = decision.slot
            reply = clarification_reply(awaiting, update.slots)
        elif isinstance(decision, SelectTool) and decision.tool == update.tool and status == "READY":
            status = "SELECTED"
            reply = update.tool
        else:
            raise TaskProposalError("The next decision conflicts with the proposed task or its missing slots.")
        task = TASK_ADAPTER.validate_python({
            "task_id": previous.task_id if previous else f"TASK_{uuid4().hex}",
            "request_id": previous.request_id if previous else request_id,
            "tool": update.tool, "status": status, "slots": update.slots.model_dump(),
            "required_slots": required, "missing_slots": missing, "ambiguous_slots": ambiguous,
            "awaiting_clarification_slot": awaiting, "state_version": version,
        })
        if status == "SELECTED":
            selected = task
    tasks[index:index + 1] = [task]
    return State(version=version, tasks=tasks), reply, selected
