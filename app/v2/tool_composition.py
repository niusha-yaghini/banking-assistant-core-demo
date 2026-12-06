"""Explicit composition of executable V2 tools for trusted backend callers."""

from dataclasses import dataclass
from typing import ClassVar, Generic, TypeVar

from pydantic import ValidationError

from .banking import AuthorizedExecution, BankingService
from .conditions import PendingBalanceCondition
from .business_workflows import (
    BalanceWorkflow, InstallmentPaymentWorkflow, LoanInquiryWorkflow, MoneyTransferWorkflow, TransactionInquiryWorkflow, BankingDetailsWorkflow, rejected,
)
from .contracts import ErrorCategory, RequestContext, StructuredError
from .state import TaskState
from .tools import (
    BalanceInput, BalanceResultData, BaseTool, ConversationInput, ConversationResultData, InputT,
    InstallmentPaymentInput, InstallmentResultData,
    LoanInquiryInput, LoanInquiryResultData, MoneyTransferInput, OutputT, TaskActionResultData, TaskReferenceInput,
    ToolRegistry, TransactionInquiryInput, TransferResultData, BankingDetailsInput,
    initial_registry,
)
from .workflows import ConversationWorkflow, VerifiedApproval, WorkflowContext, WorkflowResult
from .transaction_history import TransactionInquiryResultData
from .banking_details import BankingDetailsResultData


Workflow = BalanceWorkflow | MoneyTransferWorkflow | InstallmentPaymentWorkflow | LoanInquiryWorkflow | TransactionInquiryWorkflow | BankingDetailsWorkflow
WorkflowT = TypeVar("WorkflowT", bound=Workflow)


def _invalid(context: WorkflowContext, tool: str, category: ErrorCategory, code: str, message: str) -> WorkflowResult:
    return rejected(context, tool, StructuredError(category=category, code=code, message=message))


@dataclass(frozen=True)
class _WorkflowTool(BaseTool[InputT, OutputT], Generic[InputT, OutputT]):
    def invoke(
        self, arguments: InputT, context: RequestContext, *, call_id: str,
        task: TaskState | None = None, new_task_id: str | None = None,
        approval: VerifiedApproval | None = None, authorization: AuthorizedExecution | None = None,
        pending_condition: PendingBalanceCondition | None = None,
    ) -> WorkflowResult:
        invocation = WorkflowContext(request=context, call_id=call_id, new_task_id=new_task_id,
                                     pending_condition=pending_condition)
        try:
            payload = arguments.model_dump(exclude_unset=True) if isinstance(arguments, self.input_model) else arguments
            validated = self.validate_arguments(payload)
        except ValidationError:
            return _invalid(invocation, self.name, ErrorCategory.INVALID_ARGUMENTS,
                            "INVALID_TOOL_ARGUMENTS", "The supplied tool arguments are invalid.")
        return self._delegate(invocation, validated, task, approval, authorization)

    def _delegate(
        self, context: WorkflowContext, arguments: InputT, task: TaskState | None,
        approval: VerifiedApproval | None, authorization: AuthorizedExecution | None,
    ) -> WorkflowResult:
        raise NotImplementedError


@dataclass(frozen=True)
class _BankingTool(_WorkflowTool[InputT, OutputT], Generic[InputT, OutputT, WorkflowT]):
    workflow: WorkflowT

    def _delegate(self, context, arguments, task, approval, authorization):
        if task is None:
            return self.workflow.start(context, arguments)
        return self.workflow.resume(context, task, arguments)


class BalanceTool(_BankingTool[BalanceInput, BalanceResultData, BalanceWorkflow]):
    pass


class MoneyTransferTool(_BankingTool[MoneyTransferInput, TransferResultData, MoneyTransferWorkflow]):
    pass


class InstallmentPaymentTool(_BankingTool[InstallmentPaymentInput, InstallmentResultData, InstallmentPaymentWorkflow]):
    pass


class LoanInquiryTool(_BankingTool[LoanInquiryInput, LoanInquiryResultData, LoanInquiryWorkflow]):
    pass


class TransactionInquiryTool(_BankingTool[TransactionInquiryInput, TransactionInquiryResultData, TransactionInquiryWorkflow]):
    pass


class BankingDetailsTool(_BankingTool[BankingDetailsInput, BankingDetailsResultData, BankingDetailsWorkflow]):
    pass


@dataclass(frozen=True)
class _TaskTool(_WorkflowTool[InputT, TaskActionResultData], Generic[InputT]):
    workflows: tuple[Workflow, ...]
    action: ClassVar[str]

    def _delegate(self, context, arguments, task, approval, authorization):
        if (task is None or arguments.task_id != task.task_id
                or (task.customer_id, task.session_id) != (context.request.customer_id, context.request.session_id)):
            return _invalid(context, self.name, ErrorCategory.INVALID_TASK_REFERENCE,
                            "TASK_UNAVAILABLE", "The task is unavailable.")
        workflow = next(item for item in self.workflows if item.tool == task.tool)
        if self.action == "cancel":
            result = workflow.cancel(context, task)
        else:
            if isinstance(workflow, (BalanceWorkflow, LoanInquiryWorkflow, TransactionInquiryWorkflow, BankingDetailsWorkflow)):
                return _invalid(context, self.name, ErrorCategory.STATE_CONFLICT,
                                "CONFIRMATION_NOT_APPLICABLE", "This read-only task does not require confirmation.")
            result = workflow.confirm(context, task, approval, authorization)
        data = result.result.data
        if isinstance(data, BalanceResultData):
            data = TaskActionResultData(balance=data)
        elif isinstance(data, LoanInquiryResultData):
            data = TaskActionResultData(loan_inquiry=data)
        elif isinstance(data, (TransferResultData, InstallmentResultData)):
            data = TaskActionResultData(execution=data.execution)
        return result.model_copy(update={"result": result.result.model_copy(update={"tool": self.name, "data": data})})


class ConfirmTaskTool(_TaskTool[TaskReferenceInput]):
    action = "confirm"


class CancelTaskTool(_TaskTool[TaskReferenceInput]):
    action = "cancel"


@dataclass(frozen=True)
class ConversationTool(_WorkflowTool[ConversationInput, ConversationResultData]):
    workflow: ConversationWorkflow

    def _delegate(self, context, arguments, task, approval, authorization) -> WorkflowResult:
        if any(value is not None for value in (task, context.new_task_id, approval, authorization)):
            return _invalid(context, self.name, ErrorCategory.INVALID_ARGUMENTS,
                            "STATELESS_TOOL_BINDING", "A stateless tool cannot bind a task or approval.")
        return self.workflow.respond(arguments, call_id=context.call_id)


def build_tool_registry(banking: BankingService) -> ToolRegistry:
    registry = ToolRegistry()
    workflows = (BalanceWorkflow(banking), MoneyTransferWorkflow(banking), InstallmentPaymentWorkflow(banking),
                 LoanInquiryWorkflow(banking), TransactionInquiryWorkflow(banking), BankingDetailsWorkflow(banking))
    bindings = {
        "balance": (BalanceTool, workflows[0]),
        "money_transfer": (MoneyTransferTool, workflows[1]),
        "installment_payment": (InstallmentPaymentTool, workflows[2]),
        "loan_inquiry": (LoanInquiryTool, workflows[3]),
        "transaction_inquiry": (TransactionInquiryTool, workflows[4]),
        "banking_details": (BankingDetailsTool, workflows[5]),
        "confirm_task": (ConfirmTaskTool, workflows),
        "cancel_task": (CancelTaskTool, workflows),
        "conversation": (ConversationTool, ConversationWorkflow(registry)),
    }
    for declaration in initial_registry().tools():
        implementation, dependency = bindings[declaration.name]
        registry.register(implementation(
            declaration.name, declaration.description, declaration.input_model, declaration.output_model,
            declaration.metadata, dependency,
        ))
    return registry
