"""Provider-independent semantic proposal and Ollama generation schema."""

from typing import Literal

from pydantic import ConfigDict, TypeAdapter, with_config
from typing_extensions import NotRequired, TypedDict

from .contracts import MessageText, ToolName, TransferMethod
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
class SimplifiedSemanticSlots(TypedDict, total=False):
    source_type: Literal["account", "card"]
    source_reference: MessageText
    loan_reference: MessageText
    installment_reference: MessageText
    amount: MessageText
    recipient: MessageText
    source: MessageText


@with_config(_CLOSED)
class P23Slots(SimplifiedSemanticSlots, total=False):
    transfer_method: TransferMethod


@with_config(_CLOSED)
class P251Slots(SimplifiedSemanticSlots, total=False):
    transfer_method: MessageText


@with_config(_CLOSED)
class P23Start(TypedDict):
    kind: Literal["START"]
    tool: ToolName
    slots: NotRequired[P23Slots]


@with_config(_CLOSED)
class P23ContinueOrCorrect(TypedDict):
    kind: Literal["CONTINUE", "CORRECT"]
    tool: NotRequired[ToolName]
    task_id: NotRequired[MessageText]
    slots: NotRequired[P23Slots]


@with_config(_CLOSED)
class P251Start(TypedDict):
    kind: Literal["START"]
    tool: ToolName
    slots: NotRequired[P251Slots]


@with_config(_CLOSED)
class P251ContinueOrCorrect(TypedDict):
    kind: Literal["CONTINUE", "CORRECT"]
    tool: NotRequired[ToolName]
    task_id: NotRequired[MessageText]
    slots: NotRequired[P251Slots]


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
P23Proposal = P23Start | P23ContinueOrCorrect | Cancel | Confirm | Interaction
P251Proposal = P251Start | P251ContinueOrCorrect | Cancel | Confirm | Interaction
SemanticProposal = LegacyProposal | Confirm | P23Proposal | P251Proposal

_BRANCHES = {
    "START": TypeAdapter(Start),
    "CONTINUE": TypeAdapter(ContinueOrCorrect),
    "CORRECT": TypeAdapter(ContinueOrCorrect),
    "CANCEL": TypeAdapter(Cancel),
    "CONFIRM": TypeAdapter(Confirm),
    "RESPOND": TypeAdapter(Interaction),
}
_PROPOSAL = TypeAdapter(LegacyProposal | Confirm)
_P23_PROPOSAL = TypeAdapter(P23Proposal)
_P23_BRANCHES = {
    **_BRANCHES, "START": TypeAdapter(P23Start),
    "CONTINUE": TypeAdapter(P23ContinueOrCorrect), "CORRECT": TypeAdapter(P23ContinueOrCorrect),
}
_P251_PROPOSAL = TypeAdapter(P251Proposal)
_P251_BRANCHES = {
    **_BRANCHES, "START": TypeAdapter(P251Start),
    "CONTINUE": TypeAdapter(P251ContinueOrCorrect), "CORRECT": TypeAdapter(P251ContinueOrCorrect),
}
STRUCTURED_FORMAT = inline_schema(TypeAdapter(LegacyProposal).json_schema())
CONFIRMATION_FORMAT = inline_schema(_PROPOSAL.json_schema())


def validate_semantic_proposal(
    data: object, *, simplified_transfer: bool = False, raw_methods: bool = False,
) -> SemanticProposal:
    branches = _P251_BRANCHES if raw_methods else _P23_BRANCHES if simplified_transfer else _BRANCHES
    if isinstance(data, dict) and isinstance(kind := data.get("kind"), str):
        if branch := branches.get(kind):
            return branch.validate_python(data)
    adapter = _P251_PROPOSAL if raw_methods else _P23_PROPOSAL if simplified_transfer else _PROPOSAL
    return adapter.validate_python(data)
