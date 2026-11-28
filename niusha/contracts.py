"""Model-independent contracts for the read-only flow."""
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, StrictInt

Capability = Literal["BALANCE_INQUIRY", "CARD_TO_CARD_TRANSFER",
                     "ACCOUNT_TO_ACCOUNT_TRANSFER", "BANKING_QUESTION", "ACCOUNT_CARD_INQUIRY"]
Tool = Literal["get_balance", "get_recent_transactions"]
Span = tuple[int, int]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EntityCandidate(Contract):
    entity_id: str
    entity_type: str
    original_span: Span
    normalized_span: Span


class NLUResult(Contract):
    normalized_text: str
    intent_scores: dict[Capability, float]
    predicted_capabilities: tuple[Capability, ...]
    entities: tuple[EntityCandidate, ...] = ()
    model_identifier: str
    model_revision: str
    inference_ms: float
    intent_logits: dict[Capability, float] | None = None
    intent_thresholds: dict[Capability, float] | None = None


class InferenceModel(Protocol):
    def infer(self, text: str) -> NLUResult: ...


class TaskCandidate(Contract):
    candidate_id: str
    intent: Capability
    task_type: Literal["BALANCE_INQUIRY", "RECENT_TRANSACTION_INQUIRY"]
    expected_operation: Tool
    source_span: Span
    requested_order: int
    entity_ids: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    resource_kind: Literal["account", "card"] | None = None
    resource_hint: str | None = None
    resource_ordinal: int | None = Field(default=None, ge=1, le=3)


class Resource(Contract):
    reference: str
    kind: Literal["account", "card"]
    display: str


class CardSummary(Contract):
    resource: Resource
    linked_account: str | None = None
    balance_irr: StrictInt = Field(ge=0)
    status: Literal["ACTIVE"] = "ACTIVE"


class Transaction(Contract):
    amount_irr: StrictInt = Field(ge=0)
    transaction_type: Literal["CARD_TO_CARD", "ACCOUNT_TO_ACCOUNT"]
    timestamp: str
    status: Literal["SUCCEEDED", "FAILED", "REJECTED", "CANCELLED"]
    masked_resource: str
    reference: str | None = None


class BankingResult(Contract):
    status: Literal["OK", "CLARIFY", "UNAUTHORIZED_RESOURCE", "INVALID_SESSION", "UNAVAILABLE"]
    balance_irr: StrictInt | None = Field(default=None, ge=0)
    transactions: tuple[Transaction, ...] = ()
    options: tuple[Resource, ...] = ()
    cards: tuple[CardSummary, ...] = ()
    resolved_resource: Resource | None = None
