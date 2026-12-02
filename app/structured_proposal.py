"""Provider-independent semantic proposal and Ollama generation schema."""

from typing import Literal

from pydantic import ConfigDict, TypeAdapter, with_config
from typing_extensions import NotRequired, TypedDict

from .contracts import MessageText, ToolName
from .planner_schema import inline_schema


_CLOSED = ConfigDict(extra="forbid", strict=True)


@with_config(_CLOSED)
class SemanticSlots(TypedDict, total=False):
    source_type: Literal["account", "card"]
    source_reference: MessageText
    loan_reference: MessageText
    installment_reference: MessageText
    amount: MessageText
    transfer_method: Literal["card", "account", "recipient"]
    transfer_method_evidence: MessageText
    recipient_name: MessageText
    destination_reference: MessageText


@with_config(_CLOSED)
class Start(TypedDict):
    kind: Literal["START"]
    tool: ToolName
    slots: NotRequired[SemanticSlots]


@with_config(_CLOSED)
class ContinueOrCorrect(TypedDict):
    kind: Literal["CONTINUE", "CORRECT"]
    tool: NotRequired[ToolName]
    task_id: NotRequired[MessageText]
    slots: NotRequired[SemanticSlots]


@with_config(_CLOSED)
class Cancel(TypedDict):
    kind: Literal["CANCEL"]
    tool: NotRequired[ToolName]
    task_id: NotRequired[MessageText]


@with_config(_CLOSED)
class Confirm(TypedDict):
    kind: Literal["CONFIRM"]
    tool: NotRequired[Literal["money_transfer", "installment_payment"]]
    task_id: NotRequired[MessageText]


@with_config(_CLOSED)
class Interaction(TypedDict):
    kind: Literal["RESPOND"]
    response: Literal["greeting", "thanks", "goodbye", "unsupported"]


LegacyProposal = Start | ContinueOrCorrect | Cancel | Interaction
SemanticProposal = LegacyProposal | Confirm

_BRANCHES = {
    "START": TypeAdapter(Start),
    "CONTINUE": TypeAdapter(ContinueOrCorrect),
    "CORRECT": TypeAdapter(ContinueOrCorrect),
    "CANCEL": TypeAdapter(Cancel),
    "CONFIRM": TypeAdapter(Confirm),
    "RESPOND": TypeAdapter(Interaction),
}
_PROPOSAL = TypeAdapter(SemanticProposal)
STRUCTURED_FORMAT = inline_schema(TypeAdapter(LegacyProposal).json_schema())
CONFIRMATION_FORMAT = inline_schema(_PROPOSAL.json_schema())


def validate_semantic_proposal(data: object) -> SemanticProposal:
    if isinstance(data, dict) and isinstance(kind := data.get("kind"), str):
        if branch := _BRANCHES.get(kind):
            return branch.validate_python(data)
    return _PROPOSAL.validate_python(data)
