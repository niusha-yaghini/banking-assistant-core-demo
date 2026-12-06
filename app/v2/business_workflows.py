"""Banking workflows propose task changes and delegate financial effects to BankingService."""

from .amount_normalization import normalize_amount, scale_options
from .banking import (
    AuthorizedExecution, BankingError, BankingService, ExecutionStatus, InstallmentExecutionArguments,
    PreparedOperation, TransferExecutionArguments, transfer_destination_compatible, transfer_source_type,
)
from .banking_models import Account, Card, InternalDestination
from .contracts import ErrorCategory, ResponseOption, StructuredError
from .destination_collection import synthetic_destination_type
from .financial_diagnostics import active_confirmation
from .persian_text import eligible_reference_text
from .reference_resolution import (
    NeedInput, ReferenceResolution, explicit_source_type, generic_source_type, installment_candidates, installment_label,
    inquiry_installment_references, loan_candidates, loan_references, matching_references, recipient_candidates,
    recipient_name_and_qualifier, require_reference,
    source_candidates, transfer_source_candidates,
)
from .state import (
    BalanceTaskData, DestinationCollection, InstallmentTaskData, LoanInquiryTaskData, PendingInput, TaskState,
    TaskStatus, TransferTaskData,
)
from .task_alternatives import field_alternatives
from .tools import (
    BalanceInput, BalanceItem, BalanceResultData, ConfirmationRequirement, InstallmentPaymentInput, InstallmentResultData,
    LoanInquiryInput, LoanInquiryInstallment, LoanInquiryLoan, LoanInquiryResultData, LoanInstallmentRow,
    MoneyTransferInput, TaskChanges, ToolResult, ToolResultData, ToolResultStatus,
)
from .transfer_method_evidence import METHOD_LABELS
from .workflows import BankingInput, PreparedSummary, VerifiedApproval, WorkflowContext, WorkflowResult


_COLLECTING = (TaskStatus.CREATED, TaskStatus.COLLECTING_INFORMATION, TaskStatus.VALIDATING)
_EDITABLE = (*_COLLECTING, TaskStatus.AWAITING_CONFIRMATION)
_RESTORED_PENDING = "RESTORED_VALUE_REQUIRES_CLARIFICATION"


def _error(category: ErrorCategory, code: str, message: str) -> BankingError:
    return BankingError(StructuredError(category=category, code=code, message=message))


def _result(
    context: WorkflowContext, tool: str, status: ToolResultStatus, *,
    task: TaskState | None = None, original: TaskState | None = None, data: ToolResultData | None = None,
    error: StructuredError | None = None, summary: PreparedSummary | None = None,
) -> WorkflowResult:
    referenced = task if task is not None else original
    return WorkflowResult(
        result=ToolResult[ToolResultData](
            call_id=context.call_id, tool=tool, task_id=referenced.task_id if referenced is not None else None,
            status=status, data=data, error=error, required_inputs=task.pending_inputs if task is not None else [],
            confirmation=ConfirmationRequirement(prepared_operation_id=summary.operation.operation_id) if summary else None,
        ),
        proposed_task=task, expected_task_revision=original.revision if original is not None and task is not None else None,
        prepared_summary=summary,
        reference_resolutions=list(context.reference_resolutions),
    )


def rejected(context: WorkflowContext, tool: str, error: StructuredError) -> WorkflowResult:
    status = (ToolResultStatus.FAILED if error.category == ErrorCategory.FINANCIAL_EXECUTION_ERROR
              else ToolResultStatus.REJECTED)
    return _result(context, tool, status, error=error)


class _BankingWorkflow:
    tool: str
    input_model: type[BankingInput]
    data_model: type[BalanceTaskData | TransferTaskData | InstallmentTaskData | LoanInquiryTaskData]
    derived_by_field: dict[str, tuple[str, ...]]

    def __init__(self, banking: BankingService) -> None:
        self._bank = banking

    def _check_task(self, context: WorkflowContext, task: TaskState) -> None:
        if (task.tool, task.customer_id, task.session_id) != (
            self.tool, context.request.customer_id, context.request.session_id,
        ):
            raise _error(ErrorCategory.INVALID_TASK_REFERENCE, "TASK_UNAVAILABLE", "The task is unavailable.")

    def _require_editable(self, task: TaskState, *, resume: bool = False) -> None:
        if task.status not in (_COLLECTING if resume else _EDITABLE) or task.execution is not None:
            raise _error(ErrorCategory.STATE_CONFLICT, "INVALID_TASK_STATUS", "This task cannot be changed now.")

    def _changes(self, arguments: BankingInput) -> dict:
        if not isinstance(arguments, self.input_model):
            raise _error(ErrorCategory.INVALID_ARGUMENTS, "INVALID_TOOL_INPUT", "The arguments do not match this workflow.")
        return arguments.model_dump(exclude={"task_id"}, exclude_none=True)

    def start(self, context: WorkflowContext, arguments: BankingInput) -> WorkflowResult:
        try:
            changes = self._changes(arguments)
            if arguments.task_id is not None or context.new_task_id is None:
                raise _error(ErrorCategory.INVALID_TASK_REFERENCE, "NEW_TASK_BINDING_REQUIRED",
                             "Starting a workflow requires a new backend task reference.")
            draft = TaskState(
                task_id=context.new_task_id, origin_request_id=context.request.request_id,
                session_id=context.request.session_id, customer_id=context.request.customer_id,
                tool=self.tool, revision=1, status=TaskStatus.CREATED, data=self.data_model(**changes),
            )
            return self._advance(context, draft, None)
        except BankingError as error:
            return rejected(context, self.tool, error.error)

    def resume(self, context: WorkflowContext, task: TaskState, arguments: BankingInput) -> WorkflowResult:
        try:
            self._check_task(context, task)
            self._require_editable(task, resume=True)
            changes = self._changes(arguments)
            if arguments.task_id is not None and arguments.task_id != task.task_id:
                raise _error(ErrorCategory.INVALID_TASK_REFERENCE, "TASK_UNAVAILABLE", "The task is unavailable.")
            for field, value in changes.items():
                previous = getattr(task.data, field)
                if (previous is not None and previous != value
                        and not any(item.field == field for item in task.pending_inputs)):
                    raise _error(ErrorCategory.STATE_CONFLICT, "AMENDMENT_REQUIRED",
                                 "Use an explicit amendment to replace existing information.")
            return self._advance(context, self._merge_resume(task, changes), task)
        except BankingError as error:
            return rejected(context, self.tool, error.error)

    def _merge(self, task: TaskState, changes: dict) -> TaskState:
        changed = {field: value for field, value in changes.items() if getattr(task.data, field) != value}
        derived = {item: None for field in changed for item in self.derived_by_field.get(field, ())}
        data = task.data.model_copy(update={**changed, **derived})
        return task.model_copy(update={
            "data": data, "status": TaskStatus.COLLECTING_INFORMATION,
            "pending_inputs": [item for item in task.pending_inputs
                               if item.requires_explicit_replacement and item.field not in changes],
            "prepared_operation": None, "confirmation": None,
        })

    def _merge_resume(self, task: TaskState, changes: dict) -> TaskState:
        return self._merge(task, changes)

    def amend(self, context: WorkflowContext, task: TaskState, changes: TaskChanges, *, restored=None) -> WorkflowResult:
        try:
            self._check_task(context, task)
            self._require_editable(task)
            if changes.tool != task.tool:
                raise _error(ErrorCategory.INVALID_ARGUMENTS, "INVALID_AMENDMENT", "The amendment does not match this task.")
            values = changes.model_dump(exclude={"tool"}, exclude_none=True)
            if not restored and not any(getattr(task.data, field) != value for field, value in values.items()):
                raise _error(ErrorCategory.INVALID_ARGUMENTS, "NO_MATERIAL_CHANGE", "Supply an editable value to change.")
            draft = self._merge(task, values)
            pending = [PendingInput(field=field, reason=_RESTORED_PENDING, requires_explicit_replacement=True)
                       for field, entry in (restored or {}).items() if entry.status == "UNRESOLVED"]
            draft = draft.model_copy(update={"pending_inputs": [*draft.pending_inputs, *pending]})
            return self._advance(context, draft, task)
        except BankingError as error:
            return rejected(context, self.tool, error.error)

    def cancel(self, context: WorkflowContext, task: TaskState) -> WorkflowResult:
        try:
            self._check_task(context, task)
            self._require_editable(task)
            draft = task.model_copy(update={
                "status": TaskStatus.CANCELLED, "pending_inputs": [], "prepared_operation": None,
                "confirmation": None,
            })
            return _result(context, self.tool, ToolResultStatus.CANCELLED, task=draft, original=task)
        except BankingError as error:
            return rejected(context, self.tool, error.error)

    def clarify_alternative(self, context, task, field):
        try:
            self._check_task(context, task)
            self._require_editable(task, resume=True)
            options = field_alternatives(self._bank, context.request, task, field).options
        except BankingError as failure:
            return rejected(context, self.tool, failure.error)
        reason = "ALTERNATIVE_SELECTION" if options else "NO_ELIGIBLE_ALTERNATIVE"
        pending = [PendingInput(field=field, reason=reason, options=options)]
        pending.extend(item for item in task.pending_inputs if item.field != field)
        draft = task.model_copy(update={"pending_inputs": pending, "status": TaskStatus.COLLECTING_INFORMATION})
        return _result(context, self.tool, ToolResultStatus.NEEDS_CLARIFICATION, task=draft, original=task)

    def _advance(self, context: WorkflowContext, draft: TaskState, original: TaskState | None) -> WorkflowResult:
        try:
            result = self._evaluate(context, draft, original)
        except NeedInput as need:
            draft = draft.model_copy(update={
                "status": TaskStatus.COLLECTING_INFORMATION, "pending_inputs": [need.pending],
            })
            result = _result(context, self.tool, need.status, task=draft, original=original)
        except BankingError as error:
            status = (ToolResultStatus.FAILED if error.error.category == ErrorCategory.FINANCIAL_EXECUTION_ERROR
                      else ToolResultStatus.REJECTED)
            if status == ToolResultStatus.REJECTED and error.error.category == ErrorCategory.BUSINESS_ERROR:
                draft = draft.model_copy(update={"status": TaskStatus.COLLECTING_INFORMATION,
                                                 "business_error": error.error.code})
                result = _result(context, self.tool, status, task=draft, original=original, error=error.error)
            else:
                return rejected(context, self.tool, error.error)
        hold = [item for item in draft.pending_inputs if item.requires_explicit_replacement]
        if result.proposed_task is not None and result.result.error is None:
            result = result.model_copy(update={
                "proposed_task": result.proposed_task.model_copy(update={"business_error": None}),
            })
        if not hold or result.proposed_task is None:
            return result
        held_fields = {item.field for item in hold}
        pending = [item.model_copy(update={"requires_explicit_replacement": True}) if item.field in held_fields else item
                   for item in result.result.required_inputs if item.reason != _RESTORED_PENDING]
        # Keep fresh workflow options where available. Keep a separate hold for other restored candidates.
        resolved_hold = [PendingInput(field=item.field, reason=_RESTORED_PENDING, requires_explicit_replacement=True)
                         for item in hold if not any(current.field == item.field for current in pending)]
        proposed = result.proposed_task
        derived = {key: None for field in held_fields for key in self.derived_by_field.get(field, ())}
        collecting = proposed.model_copy(update={
            "data": proposed.data.model_copy(update=derived), "status": TaskStatus.COLLECTING_INFORMATION,
            "pending_inputs": [*pending, *resolved_hold], "prepared_operation": None, "confirmation": None,
        })
        return _result(context, self.tool, ToolResultStatus.NEEDS_CLARIFICATION, task=collecting, original=original,
                       error=result.result.error)

    def _evaluate(self, context: WorkflowContext, draft: TaskState, original: TaskState | None) -> WorkflowResult:
        raise NotImplementedError

    def _source(
        self, context: WorkflowContext, field: str, reference: str | None, source_type: str | None = None,
    ) -> Account | Card:
        for_balance = self.tool == "balance"
        generic_type = generic_source_type(reference) if for_balance else None
        source_type = source_type or generic_type
        funding = self.tool == "installment_payment"
        candidates = source_candidates(self._bank, context.request, source_type, balance_lookup=for_balance,
                                       linked_cards=funding)
        return require_reference(field, reference, candidates, source_type=source_type,
                                 generic_source=generic_type is not None,
                                 compose_balance=for_balance,
                                 group_funding=funding, selectable_only=funding,
                                 diagnostics=context.reference_resolutions)


class BalanceWorkflow(_BankingWorkflow):
    tool = "balance"
    input_model = BalanceInput
    data_model = BalanceTaskData
    derived_by_field = {
        field: ("resolved_account_id", "resolved_card_id") for field in ("query_type", "source_reference", "source_type")
    }

    def resume(self, context, task, arguments):
        if (isinstance(arguments, BalanceInput) and arguments.query_type in {"TOTAL", "LIST"}
                and any(item.field == "source_reference" for item in task.pending_inputs)):
            try:
                self._check_task(context, task)
                self._require_editable(task, resume=True)
                if arguments.task_id != task.task_id:
                    raise _error(ErrorCategory.INVALID_TASK_REFERENCE, "TASK_UNAVAILABLE", "The task is unavailable.")
                return self._advance(context, self._merge(task, self._changes(arguments)), task)
            except BankingError as failure:
                return rejected(context, self.tool, failure.error)
        return super().resume(context, task, arguments)

    def _merge(self, task, changes):
        if changes.get("query_type") in {"TOTAL", "LIST"}:
            changes = {"source_reference": None, **changes}
        return super()._merge(task, changes)

    def _aggregate(self, context, draft, original):
        data = draft.data
        scope = data.source_type or "combined"
        accounts, cards, excluded = self._bank.get_balance_resources(context.request, scope)
        linked = {}
        for card in cards:
            linked.setdefault(card.account_id, []).append(card.alias)
        rows = []
        if data.query_type == "LIST":
            for account in accounts:
                labels = linked.get(account.account_id, [])
                if scope != "card":
                    labels = [account.alias, *labels]
                rows.append(BalanceItem(label=" / ".join(labels), balance_rial=account.balance_rial))
        resource_count = (len(accounts) if scope != "card" else 0) + len(cards)
        label = {"account": "حساب", "card": "کارت", "combined": "حساب و کارت"}[scope]
        completed = draft.model_copy(update={"status": TaskStatus.COMPLETED})
        return _result(context, self.tool, ToolResultStatus.COMPLETED, task=completed, original=original,
                       data=BalanceResultData(source_label=label, balance_rial=sum(item.balance_rial for item in accounts),
                                              query_type=data.query_type, scope=scope, resource_count=resource_count,
                                              unique_account_count=len(accounts), excluded_resource_count=excluded,
                                              items=rows))

    def _evaluate(self, context: WorkflowContext, draft: TaskState, original: TaskState | None) -> WorkflowResult:
        data = draft.data
        assert isinstance(data, BalanceTaskData)
        aggregate = data.query_type in {"TOTAL", "LIST"}
        if (aggregate and data.source_reference is not None) or (not aggregate and data.source_type == "combined"):
            raise _error(ErrorCategory.INVALID_ARGUMENTS, "INVALID_BALANCE_QUERY",
                         "The requested balance query and resource fields are incompatible.")
        if aggregate:
            return self._aggregate(context, draft, original)
        source = self._source(context, "source_reference", data.source_reference, data.source_type)
        try:
            if isinstance(source, Card):
                balance = self._bank.get_card_balance(context.request, source.card_id)
            else:
                balance = self._bank.get_account_balance(context.request, source.account_id)
        except BankingError as failure:
            if failure.error.code in {"ACCOUNT_RESTRICTED", "CARD_BLOCKED", "RESOURCE_UNAVAILABLE"}:
                context.reference_resolutions[-1] = context.reference_resolutions[-1].model_copy(
                    update={"status": "INELIGIBLE_REFERENCE"},
                )
            raise
        data = data.model_copy(update={
            "resolved_account_id": source.account_id, "source_type": "card" if isinstance(source, Card) else "account",
            "resolved_card_id": source.card_id if isinstance(source, Card) else None,
        })
        completed = draft.model_copy(update={"data": data, "status": TaskStatus.COMPLETED})
        return _result(context, self.tool, ToolResultStatus.COMPLETED, task=completed, original=original,
                       data=BalanceResultData(source_label=source.alias, balance_rial=balance, query_type=data.query_type))


class LoanInquiryWorkflow(_BankingWorkflow):
    tool = "loan_inquiry"
    input_model = LoanInquiryInput
    data_model = LoanInquiryTaskData
    derived_by_field = {
        "query_type": ("resolved_loan_id", "resolved_installment_id"),
        "loan_reference": ("resolved_loan_id", "resolved_installment_id"),
        "installment_reference": ("resolved_installment_id",),
    }

    def _merge(self, task, changes):
        query = changes.get("query_type")
        if query is not None and query != task.data.query_type:
            retained = {}
            if query not in ("LIST_INSTALLMENTS", "COUNT_INSTALLMENTS"):
                retained["installment_status"] = None
            if query != "INSTALLMENT_DETAILS":
                retained["installment_reference"] = None
            if query == "TOTAL_DEBT":
                retained["loan_reference"] = None
            changes = retained | changes
        if (task.data.loan_reference is not None and "loan_reference" in changes
                and changes["loan_reference"] != task.data.loan_reference):
            changes = {"installment_reference": None, **changes}
        return super()._merge(task, changes)

    def _evaluate(self, context, draft, original):
        data = draft.data
        query = data.query_type
        if query is None:
            raise NeedInput(PendingInput(field="query_type", reason="MISSING_INQUIRY_TYPE"), ToolResultStatus.NEEDS_INPUT)
        if ((data.installment_status is not None and query not in ("LIST_INSTALLMENTS", "COUNT_INSTALLMENTS"))
                or (data.installment_reference is not None and query != "INSTALLMENT_DETAILS")
                or (data.loan_reference is not None and query == "TOTAL_DEBT")):
            raise _error(ErrorCategory.INVALID_ARGUMENTS, "INVALID_LOAN_INQUIRY_FILTER",
                         "The supplied filter does not apply to this inquiry.")
        loans, installments = self._bank.get_customer_loan_records(context.request)
        loan_label = None
        resolved_loan_id = None
        resolved_installment_id = None
        if data.loan_reference is not None or query == "LOAN_DEBT":
            loan = require_reference("loan_reference", data.loan_reference, loan_references(loans, read_only=True),
                                     diagnostics=context.reference_resolutions)
            loans = (loan,)
            loan_label = loan.alias
            resolved_loan_id = loan.loan_id
        labels = {item.loan_id: item.alias for item in loans}
        if query in ("LIST_LOANS", "COUNT_LOANS", "LIST_OUTSTANDING_LOANS", "COUNT_OUTSTANDING_LOANS"):
            outstanding = query in ("LIST_OUTSTANDING_LOANS", "COUNT_OUTSTANDING_LOANS")
            listed = [item for item in loans if not outstanding or item.remaining_debt_rial > 0]
            grouped = {item.loan_id: [] for item in listed} if query.startswith("LIST_") else {}
            for installment in installments:
                if installment.loan_id in grouped:
                    grouped[installment.loan_id].append(LoanInstallmentRow(
                        amount_rial=installment.amount_rial, due_date=installment.due_date, status=installment.status,
                    ))
            rows = [LoanInquiryLoan(
                label=item.alias, remaining_debt_rial=item.remaining_debt_rial,
                loan_id=item.loan_id if item.loan_id in grouped else None, installments=grouped.get(item.loan_id),
            ) for item in listed]
            payload = {"loans": rows, "count": len(rows)}
        elif query in ("LOAN_DEBT", "TOTAL_DEBT"):
            payload = {"debt_rial": sum(item.remaining_debt_rial for item in loans)}
        else:
            scoped = [item for item in installments if item.loan_id in labels]
            if query == "INSTALLMENT_DETAILS":
                scoped = [require_reference(
                    "installment_reference", data.installment_reference, inquiry_installment_references(loans, scoped),
                    diagnostics=context.reference_resolutions,
                )]
            elif query == "NEXT_UNPAID_INSTALLMENT":
                scoped = [item for item in scoped if item.status == "UNPAID"][:1]
            elif data.installment_status is not None:
                scoped = [item for item in scoped if item.status == data.installment_status]
            rows = [] if query == "COUNT_INSTALLMENTS" else [
                LoanInquiryInstallment(loan_label=labels[item.loan_id], amount_rial=item.amount_rial,
                                       due_date=item.due_date, status=item.status) for item in scoped
            ]
            if query in {"INSTALLMENT_DETAILS", "NEXT_UNPAID_INSTALLMENT"} and scoped:
                resolved_installment_id = scoped[0].installment_id
                resolved_loan_id = scoped[0].loan_id
            payload = {"installments": rows, "count": len(scoped)}
        data = data.model_copy(update={"resolved_loan_id": resolved_loan_id,
                                       "resolved_installment_id": resolved_installment_id})
        completed = draft.model_copy(update={"data": data, "status": TaskStatus.COMPLETED})
        return _result(context, self.tool, ToolResultStatus.COMPLETED, task=completed, original=original,
                       data=LoanInquiryResultData(query_type=query, loan_label=loan_label,
                                                  installment_status=data.installment_status, **payload))


class _FinancialWorkflow(_BankingWorkflow):
    def _prepared(
        self, context: WorkflowContext, draft: TaskState, original: TaskState | None,
        args: TransferExecutionArguments | InstallmentExecutionArguments, fee: int, source_label: str, destination_label: str,
    ) -> WorkflowResult:
        operation = PreparedOperation(
            operation_id=f"OP:{draft.task_id}:{context.request.request_id}:{context.call_id}", arguments=args, fee_rial=fee,
        )
        waiting = draft.model_copy(update={"status": TaskStatus.AWAITING_CONFIRMATION, "prepared_operation": operation})
        return _result(context, self.tool, ToolResultStatus.NEEDS_CONFIRMATION, task=waiting, original=original,
                       summary=PreparedSummary(operation=operation, source_label=source_label, destination_label=destination_label))

    def confirm(
        self, context: WorkflowContext, task: TaskState,
        approval: VerifiedApproval | None, authorization: AuthorizedExecution | None = None,
    ) -> WorkflowResult:
        diagnostic = active_confirmation.get()
        try:
            self._check_task(context, task)
            binding = task.confirmation
            if (task.status != TaskStatus.AWAITING_CONFIRMATION or task.execution is not None
                    or binding is None or task.prepared_operation is None
                    or not isinstance(approval, VerifiedApproval) or not isinstance(authorization, AuthorizedExecution)
                    or binding.task_revision != task.revision or binding.task_id != task.task_id
                    or (binding.customer_id, binding.session_id) != (task.customer_id, task.session_id)
                    or binding.consumed_at is not None or binding != approval.binding
                    or approval.approval_request_id != context.request.request_id
                    or not binding.presented_at <= approval.approved_at < binding.expires_at
                    or context.request.reply_to_message_id not in (None, binding.assistant_message_id)
                    or (authorization.customer_id, authorization.session_id) != (task.customer_id, task.session_id)
                    or authorization.approval_reference != binding.confirmation_id
                    or authorization.operation != task.prepared_operation
                    or authorization.operation != binding.prepared_operation):
                raise _error(ErrorCategory.CONFIRMATION_FAILURE, "CONFIRMATION_REQUIRED",
                             "A matching backend-verified approval and execution grant are required.")
            # The service looks up a replay before atomically revalidating new debits.
            if diagnostic is not None:
                diagnostic.begin("banking_service_invocation")
            if self.tool == "money_transfer":
                outcome = self._bank.execute_transfer(context.request, authorization)
                data_type = TransferResultData
            else:
                outcome = self._bank.pay_installment(context.request, authorization)
                data_type = InstallmentResultData
            if diagnostic is not None:
                diagnostic.complete()
                diagnostic.begin("banking_service_response_received")
                diagnostic.complete()
                diagnostic.begin("financial_outcome_validation")
            data = data_type(execution=outcome)
            if diagnostic is not None:
                diagnostic.complete()
                diagnostic.data["banking_outcome_status"] = str(outcome.status)
                diagnostic.begin("workflow_result_construction")
            statuses = {
                ExecutionStatus.SUCCEEDED: (TaskStatus.COMPLETED, ToolResultStatus.COMPLETED),
                ExecutionStatus.FAILED: (TaskStatus.FAILED, ToolResultStatus.FAILED),
                ExecutionStatus.PENDING: (TaskStatus.RECONCILIATION_REQUIRED, ToolResultStatus.RECONCILIATION_REQUIRED),
                ExecutionStatus.UNKNOWN: (TaskStatus.RECONCILIATION_REQUIRED, ToolResultStatus.RECONCILIATION_REQUIRED),
            }
            task_status, result_status = statuses[outcome.status]
            next_task = task.model_copy(update={
                "status": task_status, "execution": outcome, "pending_inputs": [],
                "confirmation": None,
            })
            return _result(context, self.tool, result_status, task=next_task, original=task, data=data, error=outcome.error)
        except BankingError as error:
            if diagnostic is not None:
                diagnostic.fail("bank_rejected")
            return rejected(context, self.tool, error.error)


class MoneyTransferWorkflow(_FinancialWorkflow):
    tool = "money_transfer"
    input_model = MoneyTransferInput
    data_model = TransferTaskData
    derived_by_field = {
        "amount": ("amount_rial",), "recipient": ("resolved_destination_id", "resolved_destination_reference_id"),
        "source": ("resolved_source_account_id",),
        "transfer_method": ("resolved_source_account_id", "resolved_destination_reference_id"),
    }

    def _merge(self, task, changes):
        previous_method, next_method = task.data.transfer_method, changes.get("transfer_method")
        if (previous_method and next_method
                and transfer_source_type(previous_method) != transfer_source_type(next_method)
                and changes.get("source", task.data.source) == task.data.source):
            changes = {**changes, "source": None}
        draft = super()._merge(task, changes)
        if "recipient" in changes and changes["recipient"] != task.data.recipient:
            return draft.model_copy(update={"data": draft.data.model_copy(update={"destination_collection": None})})
        return draft

    def _merge_resume(self, task, changes):
        collection = task.data.destination_collection
        reference = changes.get("recipient")
        if (collection is None or reference is None or reference == task.data.recipient
                or any(item.field == "recipient" and item.reason == "ALTERNATIVE_SELECTION"
                       for item in task.pending_inputs)):
            return super()._merge_resume(task, changes)
        # Resolve the pending field without replacing the name or creating a banking identity.
        kind = synthetic_destination_type(reference)
        if kind is None and eligible_reference_text(reference):
            return super()._merge_resume(task, changes)
        valid = kind is not None and (collection.qualifier is None or kind == collection.qualifier)
        collection = DestinationCollection(
            qualifier=(collection.qualifier or kind) if valid else collection.qualifier,
            status="VALIDATION_UNAVAILABLE" if valid else "INVALID_DETAILS",
            synthetic_reference=reference if valid else None,
        )
        draft = self._merge(task, {key: value for key, value in changes.items() if key != "recipient"})
        return draft.model_copy(update={"data": draft.data.model_copy(update={"destination_collection": collection})})

    def _transfer_source(self, context, method, reference, *, diagnostics=True):
        scope = transfer_source_type(method)
        candidates = transfer_source_candidates(self._bank, context.request, method)
        incompatible = False
        if reference is not None:
            qualifier = explicit_source_type(reference)
            opposite = "account" if scope == "card" else "card"
            incompatible = qualifier == opposite
            if qualifier is None:
                other = source_candidates(self._bank, context.request, opposite)
                # An unqualified name shared across types can still use the method's scope.
                other_matches = matching_references(reference, other, source_type=opposite)
                scoped_matches = matching_references(reference, candidates, source_type=scope)
                incompatible = bool(
                    any(match == "identifier" for _, match in other_matches.values())
                    or (other_matches and not scoped_matches)
                )
        if incompatible:
            try:
                require_reference("source", None, candidates)
            except NeedInput as need:
                pending = need.pending.model_copy(update={"reason": "INCOMPATIBLE_FUNDING_SOURCE"})
                raise NeedInput(pending, ToolResultStatus.NEEDS_CLARIFICATION) from None
        return require_reference("source", reference, candidates, source_type=scope, selectable_only=True,
                                 diagnostics=context.reference_resolutions if diagnostics else None)

    def _destination_pending(self, context, draft, original, amount_rial, collection):
        if collection.status == "DETAILS_REQUIRED":
            reason = {
                "card": "DESTINATION_CARD_REQUIRED", "account": "DESTINATION_ACCOUNT_REQUIRED",
            }.get(collection.qualifier, "DESTINATION_DETAILS_REQUIRED")
        else:
            reason = "INVALID_DESTINATION_DETAILS" if collection.status == "INVALID_DETAILS" else "DESTINATION_VALIDATION_UNAVAILABLE"
        context.reference_resolutions.append(ReferenceResolution(
            field="destination_details", effective_reference=collection.synthetic_reference, normalized_reference=None,
            status="DESTINATION_DETAILS_REQUIRED" if collection.status == "DETAILS_REQUIRED" else reason,
        ))
        pending = PendingInput(field="recipient", reason=reason)
        data = draft.data.model_copy(update={"destination_collection": collection, "amount_rial": amount_rial})
        collecting = draft.model_copy(update={
            "data": data, "status": TaskStatus.COLLECTING_INFORMATION, "pending_inputs": [pending],
        })
        return _result(context, self.tool, ToolResultStatus.NEEDS_CLARIFICATION, task=collecting, original=original)

    def _recipient_pending(self, context, draft, original, reason, choices=()):
        options = [ResponseOption(label=item.label + (f" ({item.identifier})" if sum(
            candidate.label == item.label for candidate in choices
        ) > 1 else ""), value=item.identifier) for item in choices if item.selectable]
        data = draft.data.model_copy(update={"resolved_destination_id": None, "resolved_destination_reference_id": None})
        collecting = draft.model_copy(update={
            "data": data, "status": TaskStatus.COLLECTING_INFORMATION,
            "pending_inputs": [PendingInput(field="recipient", reason=reason, options=options)],
        })
        if context.reference_resolutions and context.reference_resolutions[-1].field == "recipient":
            context.reference_resolutions[-1] = context.reference_resolutions[-1].model_copy(update={"status": reason})
        return _result(context, self.tool, ToolResultStatus.NEEDS_CLARIFICATION, task=collecting, original=original)

    def _evaluate(self, context: WorkflowContext, draft: TaskState, original: TaskState | None) -> WorkflowResult:
        data = draft.data
        assert isinstance(data, TransferTaskData)
        if data.amount is None:
            raise NeedInput(PendingInput(field="amount", reason="MISSING_AMOUNT"), ToolResultStatus.NEEDS_INPUT)
        amount = normalize_amount(data.amount)
        if amount.status == "AMBIGUOUS_SCALE":
            raise NeedInput(PendingInput(field="amount", reason="AMBIGUOUS_SCALE", options=scale_options(amount)),
                            ToolResultStatus.NEEDS_CLARIFICATION)
        if amount.status in ("MISSING_UNIT", "MISSING_NUMBER"):
            raise NeedInput(PendingInput(field="amount", reason=amount.status), ToolResultStatus.NEEDS_CLARIFICATION)
        if amount.amount_rial is None:
            raise _error(ErrorCategory.INVALID_ARGUMENTS, "INVALID_AMOUNT", "Supply a supported positive numeric amount.")
        if data.transfer_method is not None:
            try:
                self._bank.validate_transfer_amount(context.request, data.transfer_method, amount.amount_rial)
            except BankingError as error:
                if error.error.code != "TRANSFER_LIMIT":
                    raise
                if data.source is not None and (original is None or
                                                data.transfer_method != original.data.transfer_method or
                                                data.source != original.data.source):
                    try:
                        self._transfer_source(context, data.transfer_method, data.source, diagnostics=False)
                    except NeedInput as need:
                        if need.pending.reason != "AMBIGUOUS_REFERENCE":
                            data = data.model_copy(update={"source": None, "resolved_source_account_id": None})
                data = data.model_copy(update={"amount_rial": amount.amount_rial})
                collecting = draft.model_copy(update={
                    "data": data, "status": TaskStatus.COLLECTING_INFORMATION,
                    "pending_inputs": [PendingInput(field="amount", reason="TRANSFER_LIMIT")],
                })
                return _result(context, self.tool, ToolResultStatus.NEEDS_CLARIFICATION, task=collecting,
                               original=original, error=error.error)
        if data.destination_collection is not None:
            return self._destination_pending(context, draft, original, amount.amount_rial, data.destination_collection)
        candidates = recipient_candidates(self._bank, context.request)
        beneficiaries = [item for item in candidates if item.registered_destination is None]
        matches = matching_references(data.recipient, candidates, qualified_recipient=True) if data.recipient else {}
        destination_matches = any(item.registered_destination for item, _ in matches.values())
        scope = candidates if destination_matches else beneficiaries

        def compatible(item):
            return data.transfer_method is None or transfer_destination_compatible(
                data.transfer_method, item.destination_type, internal=isinstance(item.settlement, InternalDestination),
            )
        try:
            recipient = require_reference("recipient", data.recipient, scope,
                                          diagnostics=context.reference_resolutions, qualified_recipient=True)
        except NeedInput as need:
            if destination_matches and need.pending.reason == "AMBIGUOUS_REFERENCE":
                choices = [item for item, _ in matches.values()]
                eligible = [item for item in choices if compatible(item.registered_destination)]
                if not eligible:
                    owners = {item.record.recipient_id for item in choices}
                    alternatives = [item for item in candidates if item.record.recipient_id in owners
                                    and item.registered_destination is not None
                                    and compatible(item.registered_destination)]
                    return self._recipient_pending(context, draft, original, "DESTINATION_METHOD_CONFLICT", alternatives)
                if len({item.record.recipient_id for item in choices}) == 1:
                    return self._recipient_pending(context, draft, original, "AMBIGUOUS_DESTINATION", eligible)
                return self._recipient_pending(context, draft, original, "AMBIGUOUS_REFERENCE", eligible)
            if need.pending.reason != "NO_MATCH" or data.recipient is None:
                raise
            name, qualifier = recipient_name_and_qualifier(data.recipient)
            recognized = matching_references(name, beneficiaries)
            if qualifier and recognized:
                options = [item for item in candidates if item.registered_destination is not None
                           and item.record.recipient_id in recognized
                           and compatible(item.registered_destination)]
                return self._recipient_pending(context, draft, original, "INCOMPATIBLE_DESTINATION", options)
            elif not eligible_reference_text(name) or name in {"حساب", "کارت"}:
                reason = "INVALID_DESTINATION_DETAILS"
            else:
                context.reference_resolutions[-1] = context.reference_resolutions[-1].model_copy(
                    update={"status": "UNREGISTERED_RECIPIENT"},
                )
                return self._destination_pending(
                    context, draft, original, amount.amount_rial, DestinationCollection(qualifier=qualifier),
                )
            context.reference_resolutions[-1] = context.reference_resolutions[-1].model_copy(update={"status": reason})
            raise NeedInput(PendingInput(field="recipient", reason=reason), ToolResultStatus.NEEDS_CLARIFICATION) from None
        if not recipient.active:
            context.reference_resolutions[-1] = context.reference_resolutions[-1].model_copy(
                update={"status": "INELIGIBLE_REFERENCE"},
            )
            raise _error(ErrorCategory.BUSINESS_ERROR, "INVALID_DESTINATION", "The transfer destination is unavailable.")
        selected = next(iter(matches.values()))[0].registered_destination
        alternatives = [item for item in candidates if item.record.recipient_id == recipient.recipient_id
                        and item.registered_destination is not None
                        and compatible(item.registered_destination)]
        if selected is not None and not selected.active:
            return self._recipient_pending(context, draft, original, "DESTINATION_UNAVAILABLE", alternatives)
        if data.transfer_method is not None:
            if selected is not None and not compatible(selected):
                return self._recipient_pending(context, draft, original, "DESTINATION_METHOD_CONFLICT", alternatives)
            if selected is None:
                destinations = [item for item in recipient.destinations() if compatible(item)]
                if len(destinations) != 1:
                    reason = "AMBIGUOUS_DESTINATION" if destinations else "DESTINATION_METHOD_CONFLICT"
                    return self._recipient_pending(context, draft, original, reason, alternatives)
                selected = destinations[0]
                if not selected.active:
                    return self._recipient_pending(context, draft, original, "DESTINATION_UNAVAILABLE", alternatives)
        data = data.model_copy(update={
            "amount_rial": amount.amount_rial, "resolved_destination_id": recipient.recipient_id,
            "resolved_destination_reference_id": selected.reference_id if selected else None,
        })
        draft = draft.model_copy(update={"data": data})
        if data.transfer_method is None:
            options = [ResponseOption(label=label, value=method) for method, label in METHOD_LABELS.items()]
            collecting = draft.model_copy(update={"status": TaskStatus.COLLECTING_INFORMATION,
                "pending_inputs": [PendingInput(field="transfer_method", reason="MISSING_METHOD", options=options)]})
            return _result(context, self.tool, ToolResultStatus.NEEDS_INPUT, task=collecting, original=original)
        try:
            source = self._transfer_source(context, data.transfer_method, data.source)
        except NeedInput as need:
            if need.pending.reason in {"INCOMPATIBLE_FUNDING_SOURCE", "INELIGIBLE_REFERENCE", "NO_MATCH"}:
                data = data.model_copy(update={"source": None, "resolved_source_account_id": None})
            collecting = draft.model_copy(update={
                "data": data, "status": TaskStatus.COLLECTING_INFORMATION, "pending_inputs": [need.pending],
            })
            return _result(context, self.tool, need.status, task=collecting, original=original)
        args = TransferExecutionArguments(
            source_account_id=source.account_id, source_card_id=source.card_id if isinstance(source, Card) else None,
            destination_id=recipient.recipient_id, destination_reference_id=selected.reference_id,
            destination_binding=selected.binding(), amount_rial=amount.amount_rial, method=data.transfer_method,
        )
        quote = self._bank.validate_transfer(context.request, args)
        draft = draft.model_copy(update={"data": data.model_copy(update={
            "amount_rial": amount.amount_rial, "resolved_destination_id": recipient.recipient_id,
            "resolved_source_account_id": source.account_id,
        })})
        label = {"card": "کارت ", "account": "حساب ", None: ""}[selected.destination_type] + recipient.name
        same_kind = [item for item in recipient.destinations() if item.destination_type == selected.destination_type]
        if len(same_kind) > 1:
            label += f" · گزینهٔ {same_kind.index(selected) + 1}"
        return self._prepared(context, draft, original, args, quote.fee_rial, source.alias, label)


class InstallmentPaymentWorkflow(_FinancialWorkflow):
    tool = "installment_payment"
    input_model = InstallmentPaymentInput
    data_model = InstallmentTaskData
    derived_by_field = {
        "loan_reference": ("resolved_loan_id", "resolved_installment_id"),
        "installment_reference": ("resolved_installment_id",), "source_reference": ("resolved_source_account_id",),
    }

    def _merge(self, task: TaskState, changes: dict) -> TaskState:
        if (task.data.loan_reference is not None and "loan_reference" in changes
                and changes["loan_reference"] != task.data.loan_reference):
            changes = {"installment_reference": None, **changes}
        return super()._merge(task, changes)

    def _evaluate(self, context: WorkflowContext, draft: TaskState, original: TaskState | None) -> WorkflowResult:
        data = draft.data
        assert isinstance(data, InstallmentTaskData)
        loan = require_reference("loan_reference", data.loan_reference, loan_candidates(self._bank, context.request),
                                 diagnostics=context.reference_resolutions)
        installment = require_reference(
            "installment_reference", data.installment_reference,
            installment_candidates(self._bank, context.request, loan.loan_id), diagnostics=context.reference_resolutions,
        )
        if installment.status == "PAID":
            raise _error(ErrorCategory.BUSINESS_ERROR, "INSTALLMENT_ALREADY_PAID", "This installment has already been paid.")
        source = self._source(context, "source_reference", data.source_reference)
        args = InstallmentExecutionArguments(
            source_account_id=source.account_id, source_card_id=source.card_id if isinstance(source, Card) else None,
            loan_id=loan.loan_id, installment_id=installment.installment_id, amount_rial=installment.amount_rial,
        )
        quote = self._bank.validate_installment_payment(context.request, args)
        draft = draft.model_copy(update={"data": data.model_copy(update={
            "resolved_loan_id": loan.loan_id, "resolved_installment_id": installment.installment_id,
            "resolved_source_account_id": source.account_id,
        })})
        return self._prepared(context, draft, original, args, quote.fee_rial, source.alias,
                              f"{loan.alias} · {installment_label(installment)}")
