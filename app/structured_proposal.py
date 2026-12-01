"""Ollama's closed generation shapes for the canonical compact proposal."""

from typing import Literal

from pydantic import ConfigDict, TypeAdapter, with_config
from typing_extensions import NotRequired, TypedDict

from .contracts import ClarificationTarget, MessageText, ToolName
from .planner_schema import inline_schema


_CLOSED = ConfigDict(extra="forbid", strict=True)


@with_config(_CLOSED)
class WireSlots(TypedDict, total=False):
    source_type: Literal["account", "card"]
    source_reference: MessageText
    loan_reference: MessageText
    installment_reference: MessageText
    amount: MessageText
    transfer_method: Literal["card", "account", "recipient"]
    recipient_name: MessageText
    destination_reference: MessageText


class NewTaskFields(TypedDict):
    tool: ToolName
    slots: NotRequired[WireSlots]


class ExistingTaskFields(TypedDict):
    task_id: MessageText
    tool: NotRequired[ToolName]
    slots: NotRequired[WireSlots]


@with_config(_CLOSED)
class CallNewTask(NewTaskFields):
    action: Literal["CALL_TOOL"]


@with_config(_CLOSED)
class CallExistingTask(ExistingTaskFields):
    action: Literal["CALL_TOOL"]


@with_config(_CLOSED)
class AskNewTask(NewTaskFields):
    action: Literal["ASK_USER"]
    target: ClarificationTarget


@with_config(_CLOSED)
class AskExistingTask(ExistingTaskFields):
    action: Literal["ASK_USER"]
    target: ClarificationTarget


@with_config(_CLOSED)
class Respond(TypedDict):
    action: Literal["RESPOND"]
    response: Literal["greeting", "thanks", "goodbye", "unsupported"]


@with_config(_CLOSED)
class CancelTaskProposal(TypedDict):
    action: Literal["CANCEL_TASK"]
    task_id: MessageText


_BRANCHES = {
    ("CALL_TOOL", False): TypeAdapter(CallNewTask),
    ("CALL_TOOL", True): TypeAdapter(CallExistingTask),
    ("ASK_USER", False): TypeAdapter(AskNewTask),
    ("ASK_USER", True): TypeAdapter(AskExistingTask),
    ("RESPOND", False): TypeAdapter(Respond),
    ("CANCEL_TASK", True): TypeAdapter(CancelTaskProposal),
}
_PROPOSAL = TypeAdapter(CallNewTask | CallExistingTask | AskNewTask | AskExistingTask | Respond | CancelTaskProposal)
STRUCTURED_FORMAT = inline_schema(_PROPOSAL.json_schema())
for _shape in STRUCTURED_FORMAT["anyOf"]:
    _fields = _shape["properties"]
    _shape["properties"] = {"action": _fields["action"], **_fields}
    _shape["required"] = ["action", *(key for key in _shape["required"] if key != "action")]


def validate_structured_proposal(data: object) -> dict:
    # Dispatch to the intended branch for precise error paths. The combined
    # adapter still validates all shapes when the action cannot be identified.
    if isinstance(data, dict) and isinstance(action := data.get("action"), str):
        existing = "task_id" in data
        if action in ("RESPOND", "CANCEL_TASK"):
            existing = action == "CANCEL_TASK"
        if branch := _BRANCHES.get((action, existing)):
            return branch.validate_python(data)
    return _PROPOSAL.validate_python(data)
