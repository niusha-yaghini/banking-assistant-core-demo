"""Workflow interfaces. Runtime owns validation of transitions and commits."""

from typing import Protocol

from pydantic import AwareDatetime, ConfigDict

from .contracts import Contract, Identifier, RequestContext
from .state import ConfirmationState, TaskRevision, TaskState
from .tools import (
    BalanceInput, InstallmentPaymentInput, MoneyTransferInput, TaskChanges, ToolResult, ToolResultData,
)


BankingInput = BalanceInput | InstallmentPaymentInput | MoneyTransferInput


class WorkflowContext(Contract):
    model_config = ConfigDict(frozen=True)

    request: RequestContext
    call_id: Identifier


class VerifiedApproval(Contract):
    """Runtime-issued evidence after independent approval checks."""

    model_config = ConfigDict(frozen=True)

    binding: ConfirmationState
    approval_request_id: Identifier
    approved_at: AwareDatetime


class WorkflowResult(Contract):
    result: ToolResult[ToolResultData]
    proposed_task: TaskState | None = None
    expected_task_revision: TaskRevision | None = None


class BaseWorkflow(Protocol):
    def start(self, context: WorkflowContext, arguments: BankingInput) -> WorkflowResult: ...

    def resume(self, context: WorkflowContext, task: TaskState, arguments: BankingInput) -> WorkflowResult: ...


class AmendableWorkflow(Protocol):
    def amend(self, context: WorkflowContext, task: TaskState, changes: TaskChanges) -> WorkflowResult: ...


class ConfirmableWorkflow(Protocol):
    def confirm(self, context: WorkflowContext, task: TaskState, approval: VerifiedApproval) -> WorkflowResult: ...


class CancellableWorkflow(Protocol):
    def cancel(self, context: WorkflowContext, task: TaskState) -> WorkflowResult: ...
