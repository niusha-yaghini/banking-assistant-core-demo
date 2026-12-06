"""Closed balance predicates for conditional transfer preparation."""

from operator import eq, ge, gt, le, lt
from typing import Annotated, Literal

from pydantic import Field

from .contracts import Contract, Identifier, SourceType, Text


BalanceOperator = Literal["gt", "gte", "lt", "lte", "eq"]
_COMPARE = {"gt": gt, "gte": ge, "lt": lt, "lte": le, "eq": eq}
BALANCE_OPERATOR_LABELS = {"gt": "بیشتر از", "gte": "حداقل", "lt": "کمتر از", "lte": "حداکثر", "eq": "برابر با"}


class BalanceConditionInput(Contract):
    call_index: Annotated[int, Field(ge=1, description="One-based position of an earlier balance call in this response.")]
    result_field: Literal["balance_rial"]
    operator: BalanceOperator
    threshold: Text = Field(description="Original monetary threshold phrase, preserving its stated currency, scale, and ambiguity. Do not guess or convert it.")


class BalancePredicate(Contract):
    source_type: SourceType
    source_id: Identifier
    operator: BalanceOperator
    threshold_rial: Annotated[int, Field(gt=0)]

    def matches(self, balance_rial: int) -> bool:
        return _COMPARE[self.operator](balance_rial, self.threshold_rial)


class PendingBalanceCondition(Contract):
    balance_task_id: Identifier
    source_request_id: Identifier
    source_call_id: Identifier
    operator: BalanceOperator
    threshold_rial: Annotated[int, Field(gt=0)]


class BalanceConditionEvaluation(Contract):
    predicate: BalancePredicate
    source_label: Text
    source_request_id: Identifier
    source_call_id: Identifier
    evaluated_request_id: Identifier
    observed_rial: int

    @property
    def met(self) -> bool:
        return self.predicate.matches(self.observed_rial)
