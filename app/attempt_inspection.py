"""Bounded inspection for a staged local synthetic turn."""

import re
from typing import get_args

from .contracts import PlannerInput, SlotName, ToolName
from .contracts import TransferMethod
from .structured_proposal import P23Slots, SemanticSlots


SENSITIVE = re.compile(
    r"\d(?:[ \t-]*\d){9,}|\b(?:IR[ \t]*(?:\d[ \t-]*){8,}|"
    r"(?:password|api[_ -]?key|token|authorization)\s*[:=]|sk-[a-z0-9_-]{8,})",
    re.IGNORECASE,
)
PRIVATE_MENTION = re.compile(r"رمز|گذرواژه|\b(?:pin|cvv2?|passcode|password|credential)\b", re.IGNORECASE)


def new_attempt(context: PlannerInput) -> dict:
    return {
        "request_id": context.user_request.request_id if context.user_request else None,
        "status": "attempted", "proposal_validated": False, "stage": None, "category": None, "field_path": [],
        "kind": None, "action": None, "tool": None, "task_reference": None, "open_task_match": None,
        "slot_names": [], "slot_values": {}, "missing_slots": None, "ambiguous_slots": None,
        "target": None, "expected_targets": None,
    }


def capture_attempt(attempt: dict, data: object, context: PlannerInput, protected) -> None:
    if not isinstance(data, dict):
        return
    message = context.user_request.message if context.user_request else ""
    allow_text = not (PRIVATE_MENTION.search(message) or SENSITIVE.search(message) or protected(message))
    for key, choices in (
        ("kind", ("START", "CONTINUE", "CORRECT", "CANCEL", "CONFIRM", "RESPOND")),
        ("action", ("CALL_TOOL", "ASK_USER", "RESPOND", "CANCEL_TASK")),
        ("tool", get_args(ToolName)),
        ("target", (*get_args(SlotName), "amount.scale", "amount.unit", "amount.number")),
    ):
        value = data.get(key)
        attempt[key] = value if isinstance(value, str) and value in choices else None
    reference = data.get("task_id")
    if isinstance(reference, str):
        task = next((task for task in context.state.tasks if task.task_id == reference), None)
        attempt["open_task_match"] = bool(task and task.status in ("COLLECTING_SLOTS", "READY", "AWAITING_CONFIRMATION"))
        if (task or re.fullmatch(r"TASK_[0-9a-f]{32}", reference)) and not protected(reference):
            attempt["task_reference"] = reference
        else:
            attempt["task_reference"] = "[redacted]"
    slots = data.get("slots")
    if not isinstance(slots, dict):
        return
    for key in dict.fromkeys((*SemanticSlots.__annotations__, *P23Slots.__annotations__)):
        if key not in slots:
            continue
        attempt["slot_names"].append(key)
        value = slots[key]
        if value is None:
            attempt["slot_values"][key] = None
        elif isinstance(value, str) and 0 < len(value) <= 160 and not protected(value) and not SENSITIVE.search(value):
            choices = {"source_type": ("account", "card"),
                       "transfer_method": ("account", "card", "recipient", *get_args(TransferMethod))}
            allowed = value in choices[key] if key in choices else allow_text and value in message
            if allowed:
                attempt["slot_values"][key] = value


def reject_attempt(diagnostics: dict, failure: dict) -> None:
    if (validation := diagnostics.get("semantic_validation")) is not None:
        validation.update(
            outcome="rejection", category=failure.get("category"), accepted_slots=[],
            state_changed=False, confirmation_or_execution_prevented=True,
        )
        path = failure.get("field_path", [])
        if len(path) == 2 and path[0] == "slots" and path[1] in P23Slots.__annotations__:
            validation["rejected_slots"][path[1]] = failure.get("category")
    if (attempt := diagnostics.get("attempted_decision")) is not None:
        paths = failure.get("pydantic_locations", [])
        known = SemanticSlots.__annotations__.keys() | {"state_update", "CREATE_TASK", "slots"}
        native_path = [part if part in known else "[redacted]" for part in paths[0]] if paths else []
        attempt.update(status="rejected", stage=failure.get("stage"), category=failure.get("category"),
                       field_path=failure.get("field_path", native_path))
