"""Workflow interfaces. Runtime owns validation of transitions and commits."""

from dataclasses import dataclass
from typing import Protocol

from pydantic import AwareDatetime, ConfigDict, Field

from .banking import AuthorizedExecution, PreparedOperation
from .conditions import PendingBalanceCondition
from .contracts import Contract, Identifier, RequestContext, Text
from .reference_resolution import ReferenceResolution
# from .state import ConfirmationState, ParameterHistoryEntry, TaskRevision, TaskState
from .state import ConfirmationState, TaskRevision, TaskState
from .tools import (
    BalanceInput, ConversationInput, ConversationResultData, ConversationType, InstallmentPaymentInput, LoanInquiryInput,
    MoneyTransferInput, ToolRegistry, ToolResult, ToolResultData, ToolResultStatus, TransactionInquiryInput, BankingDetailsInput,
)


BankingInput = BalanceInput | InstallmentPaymentInput | LoanInquiryInput | MoneyTransferInput | TransactionInquiryInput | BankingDetailsInput


class WorkflowContext(Contract):
    model_config = ConfigDict(frozen=True)

    request: RequestContext
    call_id: Identifier
    new_task_id: Identifier | None = None
    pending_condition: PendingBalanceCondition | None = None
    reference_resolutions: list[ReferenceResolution] = Field(default_factory=list, exclude=True)


class VerifiedApproval(Contract):
    """Runtime-issued evidence after independent approval checks."""

    model_config = ConfigDict(frozen=True)

    binding: ConfirmationState
    approval_request_id: Identifier
    approved_at: AwareDatetime


class PreparedSummary(Contract):
    operation: PreparedOperation
    source_label: Text
    destination_label: Text


class WorkflowResult(Contract):
    result: ToolResult[ToolResultData]
    proposed_task: TaskState | None = None
    expected_task_revision: TaskRevision | None = None
    prepared_summary: PreparedSummary | None = None
    reference_resolutions: list[ReferenceResolution] = Field(default_factory=list)


CONVERSATION_OPENINGS = {
    ConversationType.UNSUPPORTED_LANGUAGE: "سلام! لطفاً به فارسی تایپ کنید.",
    ConversationType.GREETING: "سلام! 😊",
    ConversationType.WELLBEING_INQUIRY: "سلام! ممنون، خوبم. 😊",
    ConversationType.FAREWELL: "خداحافظ! روز خوبی داشته باشید.",
    ConversationType.GRATITUDE: "خواهش می‌کنم!",
    ConversationType.INTRODUCTION: "من نیوشا، دستیار بانکی شما هستم.",
}


@dataclass(frozen=True)
class ConversationWorkflow:
    registry: ToolRegistry

    def respond(self, arguments: ConversationInput, *, call_id: Identifier) -> WorkflowResult:
        opening = CONVERSATION_OPENINGS.get(arguments.type, "")
        if arguments.type in {ConversationType.CAPABILITIES, ConversationType.GREETING,
                              ConversationType.WELLBEING_INQUIRY, ConversationType.UNSUPPORTED_LANGUAGE}:
            labels = [tool.metadata.capability_label for tool in self.registry.tools() if tool.metadata.capability_label]
            text = (
                f"می‌تونم در این موارد کمک کنم: {'، '.join(labels)}."
                if labels else "در حال حاضر هیچ خدمت بانکی در دسترس نیست."
            )
            text = f"{opening} {text} چطور می‌تونم کمکتون کنم؟".lstrip()
        else:
            text = opening
        return WorkflowResult(result=ToolResult[ToolResultData](
            call_id=call_id, tool="conversation", status=ToolResultStatus.COMPLETED,
            data=ConversationResultData(type=arguments.type, text=text),
        ))


class BaseWorkflow(Protocol):
    def start(self, context: WorkflowContext, arguments: BankingInput) -> WorkflowResult: ...

    def resume(self, context: WorkflowContext, task: TaskState, arguments: BankingInput) -> WorkflowResult: ...


class ConfirmableWorkflow(Protocol):
    def confirm(
        self, context: WorkflowContext, task: TaskState,
        approval: VerifiedApproval | None, authorization: AuthorizedExecution | None = None,
    ) -> WorkflowResult: ...


class CancellableWorkflow(Protocol):
    def cancel(self, context: WorkflowContext, task: TaskState) -> WorkflowResult: ...
