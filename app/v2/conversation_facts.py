"""Typed, historical observations of accepted conversation information.

Facts describe what was grounded at a committed task revision. They are not
current bank data, user authorization, or editable task state. Their owner,
observation turn and publication order are inherited from the enclosing event.
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import Field, model_validator

from .contracts import BankingTool, Contract, Identifier, Text
from .destination_collection import contains_private_destination_number
from .state import ParameterName, TaskRevision, TaskState, TaskStatus


FactKind = Literal["account", "card", "beneficiary", "destination", "loan", "installment", "amount", "method"]


class ConversationFact(Contract):
    task_id: Identifier
    task_revision: TaskRevision
    task_status: TaskStatus
    tool: BankingTool
    field: ParameterName
    kind: FactKind
    value: Text
    parent: Identifier | None = None
    provenance: Literal["resolved_identity", "validated_parameter"]
    origin_turn: Identifier
    origin_revision: TaskRevision
    evidence_request_id: Identifier | None = None

    @model_validator(mode="after")
    def check_origin(self):
        if self.origin_revision > self.task_revision:
            raise ValueError("Fact origin cannot be later than its observation.")
        if (self.kind == "installment") != (self.parent is not None):
            raise ValueError("Only installment facts require a parent loan.")
        return self

    def semantic_key(self):
        """Lifecycle-only changes do not constitute a new conversational mention."""
        return (self.field, self.kind, self.value, self.parent, self.provenance, self.evidence_request_id)


class ConversationFactGroup(Contract):
    session_id: Identifier
    customer_id: Identifier
    request_id: Identifier
    version: int = Field(ge=1)
    facts: list[ConversationFact] = Field(min_length=1)


@dataclass(frozen=True)
class ConversationFactWindow:
    """Detached, bounded recent observations and the earliest observation anchor."""

    recent: tuple[ConversationFactGroup, ...]
    first: ConversationFactGroup | None
    total_groups: int


def task_facts(task: TaskState) -> list[ConversationFact]:
    """Extract facts without bank IO, language heuristics, or model predictions.

    This is called only with committed task revisions. Read results already have
    bank-resolved identifiers; financial input also requires matching evidence.
    Raw unresolved aliases and inactive values are not new verified observations.
    """
    if not task.state_changes:
        return []
    data = task.active_data()
    latest = task.latest_field_changes()
    origins = {field: entry for entry in task.state_changes for field in entry.changes}
    facts = []
    financial = task.tool in {"money_transfer", "installment_payment"}

    def add(kind, value, field, *, parent=None, scalar=False):
        if (value is None or field in task.inactive_parameters
                or contains_private_destination_number(value)):
            return
        raw = getattr(data, field)
        change = latest.get(field)
        evidence = task.evidence.get(field)
        if change is not None and (change.value != raw or change.status not in {"VALIDATED", "UNRESOLVED"}):
            return
        # A financial fact cannot promote a model-only candidate. For scalar
        # values require successful normalization/validation as well.
        if financial and (raw is None or evidence is None or evidence.value != raw or change is None):
            return
        if scalar and (change is None or change.status != "VALIDATED"):
            return
        origin = origins.get(field, task.state_changes[-1])
        facts.append(ConversationFact(
            task_id=task.task_id, task_revision=task.revision, task_status=task.status,
            tool=task.tool, field=field, kind=kind, value=value, parent=parent,
            provenance="validated_parameter" if scalar else "resolved_identity",
            origin_turn=origin.request_id, origin_revision=origin.revision,
            evidence_request_id=evidence.request_id if evidence is not None and evidence.value == raw else None,
        ))

    if task.tool in {"balance", "transaction_inquiry", "banking_details"}:
        if task.status == TaskStatus.COMPLETED:
            if data.resolved_card_id:
                add("card", data.resolved_card_id, "source_reference")
            elif data.resolved_account_id:
                add("account", data.resolved_account_id, "source_reference")
    elif task.tool in {"loan_inquiry", "installment_payment"}:
        if task.tool == "loan_inquiry" and task.status != TaskStatus.COMPLETED:
            return []
        if data.resolved_loan_id:
            add("loan", data.resolved_loan_id, "loan_reference")
            if data.resolved_installment_id:
                add("installment", data.resolved_installment_id, "installment_reference", parent=data.resolved_loan_id)
        if task.tool == "installment_payment" and task.prepared_operation is not None:
            # The prepared arguments preserve the original selected card, unlike
            # resolved_source_account_id, which only names its balance account.
            args = task.prepared_operation.arguments
            if args.tool == "installment_payment" and args.source_account_id == data.resolved_source_account_id:
                add("card" if args.source_card_id else "account",
                    args.source_card_id or args.source_account_id, "source_reference")
    elif task.tool == "money_transfer":
        identity = data.funding_identity
        if identity is not None and identity.reference == data.source:
            add(identity.resource_type, identity.resource_id, "source")
        if data.destination_collection is None:
            # Keep the resolved destination reference, not the underlying raw
            # card/account number or a name re-resolved against future data.
            if data.resolved_destination_reference_id:
                add("destination", data.resolved_destination_reference_id, "recipient")
            elif data.resolved_destination_id:
                add("beneficiary", data.resolved_destination_id, "recipient")
        if data.amount_rial is not None:
            add("amount", data.amount, "amount", scalar=True)
        add("method", data.transfer_method, "transfer_method", scalar=True)
    return facts


def publication_facts(before, after, task_ids) -> list[ConversationFact]:
    """Capture changed observations, preserving the context of each affected task.

    A new semantic observation includes the task's current verified facts as a
    group. Unchanged lifecycle/confirmation updates do not duplicate observations.
    An old value remains a historical observation even if now inactive or replaced.
    """
    previous = {task.task_id: task for task in before.tasks}
    changed = set(task_ids)
    facts = []
    for task in after.tasks:
        if task.task_id not in changed:
            continue
        observed = task_facts(task)
        if not observed:
            continue
        old = previous.get(task.task_id)
        prior = task_facts(old) if old is not None else []
        prior_keys = {item.semantic_key() for item in prior}
        if any(item.semantic_key() not in prior_keys for item in observed):
            facts.extend(observed)
    return facts
