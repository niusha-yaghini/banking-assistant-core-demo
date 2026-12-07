"""Banking workflows propose task changes and delegate financial effects to BankingService."""

from datetime import UTC, datetime, timedelta

from .amount_normalization import normalize_amount, scale_options
from .banking import (
    AuthorizedExecution, BankingError, BankingService, ExecutionStatus, InstallmentExecutionArguments,
    PreparedOperation, TransferExecutionArguments, transfer_destination_compatible, transfer_source_type,
)
from .banking_models import Account, Card, InternalDestination
from .banking_details import BankingDetailsResultData, CARD_QUERIES, DETAIL_FIELDS, default_details_scope
from .contracts import ErrorCategory, ResponseOption, StructuredError
from .destination_collection import (
    CHANGE_DESTINATION_TYPE, DECLINE_DESTINATION, DESTINATION_CHOICES, DESTINATION_INPUT, DESTINATION_LABELS, DESTINATION_NUMBER_LABELS,
    REGISTER_DESTINATION, REGISTRATION_CHOICES, destination_submission, offers_registration_consent,
)
from .financial_diagnostics import active_confirmation
from .persian_text import eligible_reference_text
from .reference_resolution import (
    NeedInput, ReferenceResolution, explicit_source_type, generic_source_type, installment_candidates, installment_label,
    inquiry_installment_references, loan_candidates, loan_references, matching_references, recipient_candidates,
    recipient_name_and_qualifier, reference_options, require_reference,
    source_candidates, transfer_source_candidates,
)
from .state import (
    EDITABLE_PARAMETERS, BalanceTaskData, DestinationCollection, FieldEvidence, InstallmentTaskData, LoanInquiryTaskData,
    PendingInput, TaskState, TaskStatus, TransactionInquiryTaskData, TransferTaskData, BankingDetailsTaskData,
)
from .task_alternatives import (
    RECOVERABLE_FIELDS, correction_input, field_alternatives, field_choice_options, transaction_scope_options,
)
from .tools import (
    EDIT_FIELD_MENU, BalanceInput, BalanceItem, BalanceResultData, ConfirmationRequirement, InstallmentPaymentInput, InstallmentResultData,
    LoanInquiryInput, LoanInquiryInstallment, LoanInquiryLoan, LoanInquiryResultData, LoanInstallmentRow,
    MoneyTransferInput, ToolResult, ToolResultData, ToolResultStatus, TransactionInquiryInput, BankingDetailsInput,
)
from .transaction_dates import format_calendar_date, parse_date, tehran_today, transaction_bounds
from .transaction_history import (
    ALL_TRANSACTIONS, PERIOD_LABELS, TRANSACTION_ROW_LIMIT, TransactionInquiryResultData, is_directional_report, transaction_row,
)
from .transfer_method_evidence import METHOD_LABELS, METHOD_REAFFIRMATION_REQUIRED
from .workflows import BankingInput, PreparedSummary, VerifiedApproval, WorkflowContext, WorkflowResult


_COLLECTING = (TaskStatus.CREATED, TaskStatus.COLLECTING_INFORMATION, TaskStatus.VALIDATING)
_EDITABLE = (*_COLLECTING, TaskStatus.AWAITING_CONFIRMATION)
_HISTORICAL_PENDING = "HISTORICAL_VALUE_REQUIRES_CLARIFICATION"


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
    data_model: type[BalanceTaskData | TransferTaskData | InstallmentTaskData | LoanInquiryTaskData | TransactionInquiryTaskData | BankingDetailsTaskData]
    derived_by_field: dict[str, tuple[str, ...]]

    def __init__(self, banking: BankingService) -> None:
        self._bank = banking

    def _check_task(self, context: WorkflowContext, task: TaskState) -> None:
        if (task.tool, task.customer_id, task.session_id) != (
            self.tool, context.request.customer_id, context.request.session_id,
        ):
            raise _error(ErrorCategory.INVALID_TASK_REFERENCE, "TASK_UNAVAILABLE", "The task is unavailable.")

    def _require_editable(self, task: TaskState) -> None:
        if task.status not in _EDITABLE or task.execution is not None:
            raise _error(ErrorCategory.STATE_CONFLICT, "INVALID_TASK_STATUS", "This task cannot be changed now.")

    def _changes(self, arguments: BankingInput) -> dict:
        if not isinstance(arguments, self.input_model):
            raise _error(ErrorCategory.INVALID_ARGUMENTS, "INVALID_TOOL_INPUT", "The arguments do not match this workflow.")
        if isinstance(arguments, MoneyTransferInput) and arguments.condition is not None:
            raise _error(ErrorCategory.INVALID_ARGUMENTS, "UNVERIFIED_CONDITION", "The runtime must bind the condition.")
        return arguments.parameter_values()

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
            if context.pending_condition is not None:
                draft = draft.model_copy(update={
                    "status": TaskStatus.COLLECTING_INFORMATION, "pending_condition": context.pending_condition,
                })
                return _result(context, self.tool, ToolResultStatus.NEEDS_CLARIFICATION, task=draft)
            return self._advance(context, draft, None)
        except BankingError as error:
            return rejected(context, self.tool, error.error)

    def resume(self, context: WorkflowContext, task: TaskState, arguments: BankingInput) -> WorkflowResult:
        try:
            self._check_task(context, task)
            self._require_editable(task)
            changes = self._changes(arguments)
            if arguments.task_id != task.task_id:
                raise _error(ErrorCategory.INVALID_TASK_REFERENCE, "TASK_UNAVAILABLE", "The task is unavailable.")
            if arguments.clarify is not None:
                return self._clarify_alternative(context, task, arguments.clarify)
            if task.pending_condition is not None:
                return _result(context, self.tool, ToolResultStatus.NEEDS_CLARIFICATION,
                               task=self._merge(task, changes), original=task)
            if task.status == TaskStatus.AWAITING_CONFIRMATION and not any(
                getattr(task.data, field) != value for field, value in changes.items()
            ):
                raise _error(ErrorCategory.INVALID_ARGUMENTS, "NO_MATERIAL_CHANGE", "Supply a changed parameter.")
            return self._advance(context, self._merge_for_resume(context, task, changes), task)
        except BankingError as error:
            return rejected(context, self.tool, error.error)

    def _merge_for_resume(self, context, task, changes):
        return self._merge(task, changes)

    def _merge(self, task: TaskState, changes: dict) -> TaskState:
        changed = {field: value for field, value in changes.items() if getattr(task.data, field) != value}
        derived = {item: None for field in changed for item in self.derived_by_field.get(field, ())}
        data = task.data.model_copy(update={**changed, **derived})
        return task.model_copy(update={
            "data": data, "status": TaskStatus.COLLECTING_INFORMATION,
            "pending_inputs": [item.model_copy(update={"requires_explicit_replacement": True})
                               for item in task.pending_inputs if item.field not in changes
                               and (item.requires_explicit_replacement or item.reason == METHOD_REAFFIRMATION_REQUIRED)],
            "prepared_operation": None, "confirmation": None,
        })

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

    def _clarify_alternative(self, context, task, field):
        if field == EDIT_FIELD_MENU:
            if task.status != TaskStatus.AWAITING_CONFIRMATION:
                raise _error(ErrorCategory.STATE_CONFLICT, "INVALID_TASK_STATUS", "No summary is available to edit.")
            options = field_choice_options(task, EDITABLE_PARAMETERS[task.tool])
            field, reason = "clarify", "EDIT_FIELD_SELECTION"
        elif field == "amount" and field in RECOVERABLE_FIELDS.get(task.business_error, ()):
            options, reason = [], "REPLACEMENT_VALUE"
        else:
            options = field_alternatives(self._bank, context.request, task, field).options
            reason = "ALTERNATIVE_SELECTION" if options else "NO_ELIGIBLE_ALTERNATIVE"
        pending = [PendingInput(field=field, reason=reason, options=options)]
        pending.extend(item for item in task.pending_inputs if item.field not in {field, "clarify"})
        draft = task.model_copy(update={
            "pending_inputs": pending, "status": TaskStatus.COLLECTING_INFORMATION,
            "prepared_operation": None, "confirmation": None,
        })
        return _result(context, self.tool, ToolResultStatus.NEEDS_CLARIFICATION, task=draft, original=task)

    def _business_rejection(self, context, draft, original, error):
        pending = correction_input(draft, error.code)
        draft = draft.model_copy(update={
            "status": TaskStatus.COLLECTING_INFORMATION, "business_error": error.code,
            "pending_inputs": [pending] if pending else [],
        })
        status = ToolResultStatus.NEEDS_CLARIFICATION if pending else ToolResultStatus.REJECTED
        return _result(context, self.tool, status, task=draft, original=original, error=error)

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
                result = self._business_rejection(context, draft, original, error.error)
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
                   for item in result.result.required_inputs if item.reason != _HISTORICAL_PENDING]
        # Keep fresh workflow options where available. Keep a separate hold for other historical candidates.
        resolved_hold = [PendingInput(field=item.field, reason=_HISTORICAL_PENDING, requires_explicit_replacement=True)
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


class BankingDetailsWorkflow(_BankingWorkflow):
    tool = "banking_details"
    input_model = BankingDetailsInput
    data_model = BankingDetailsTaskData
    derived_by_field = {
        field: ("resolved_account_id", "resolved_card_id") for field in ("query_type", "source_type", "source_reference")
    }

    def _evaluate(self, context, draft, original):
        data = draft.data
        query = data.query_type or "DETAILS"
        generic = generic_source_type(data.source_reference)
        scope = data.source_type or generic
        if scope is None and data.source_reference is None:
            scope = default_details_scope(query)
        source = require_reference(
            "source_reference", data.source_reference,
            source_candidates(self._bank, context.request, scope, balance_lookup=True),
            source_type=scope, generic_source=generic is not None, compose_balance=True,
            selectable_only=True, diagnostics=context.reference_resolutions,
        )
        account_id = source.account_id
        kind = "card" if isinstance(source, Card) else "account"
        card = source if isinstance(source, Card) else None
        if card is None and query in CARD_QUERIES:
            # The user selected an account but asked for a card field. Resolve only authoritative links.
            linked = [item for item in source_candidates(self._bank, context.request, "card", balance_lookup=True)
                      if item.selectable and item.record.account_id == account_id]
            if not linked:
                raise _error(ErrorCategory.BUSINESS_ERROR, "CARD_DETAILS_UNAVAILABLE", "No eligible linked card.")
            if len(linked) > 1:
                pending = PendingInput(field="source_reference", reason="DETAILS_LINKED_CARD_REQUIRED",
                                       options=reference_options(linked))
                collecting = draft.model_copy(update={
                    "data": data.model_copy(update={"query_type": query, "source_type": "card",
                                                     "source_reference": None, "resolved_account_id": account_id,
                                                     "resolved_card_id": None}),
                    "status": TaskStatus.COLLECTING_INFORMATION, "pending_inputs": [pending],
                })
                return _result(context, self.tool, ToolResultStatus.NEEDS_CLARIFICATION, task=collecting, original=original)
            card = linked[0].record
        # All values are read from the owner-scoped bank; only the requested field(s) leave this workflow.
        details = self._bank.get_resource_details(context.request, card.card_id if card else account_id,
                                                 "card" if card else "account")
        if query == "DETAILS":
            payload = details.model_dump(exclude_none=True)
        else:
            field = DETAIL_FIELDS[query]
            value = getattr(details, field)
            if value is None:
                raise _error(ErrorCategory.BUSINESS_ERROR, "BANKING_DETAILS_UNAVAILABLE", "Requested detail unavailable.")
            payload = {"source_label": details.source_label, "source_type": details.source_type, field: value}
        resolved = data.model_copy(update={"query_type": query, "source_type": kind,
                                           "resolved_account_id": account_id,
                                           "resolved_card_id": card.card_id if card else None})
        completed = draft.model_copy(update={"data": resolved, "status": TaskStatus.COMPLETED})
        return _result(context, self.tool, ToolResultStatus.COMPLETED, task=completed, original=original,
                       data=BankingDetailsResultData(query_type=query, **payload))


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


class TransactionInquiryWorkflow(_BankingWorkflow):
    tool = "transaction_inquiry"
    input_model = TransactionInquiryInput
    data_model = TransactionInquiryTaskData
    derived_by_field = {
        "source_type": ("resolved_account_id", "resolved_card_id"),
        "source_reference": ("resolved_account_id", "resolved_card_id"),
    }

    def resume(self, context, task, arguments):
        # A refusal is an input action, not a persisted transaction query shape.
        if arguments.query_type == "DECLINE_INQUIRY":
            offered = (
                task.data.query_type is None and arguments.task_id == task.task_id
                and any(pending.field == "query_type" and any(
                    option.value == "DECLINE_INQUIRY" for option in pending.options
                ) for pending in task.pending_inputs)
            )
            if not offered:
                return rejected(context, self.tool, StructuredError(
                    category=ErrorCategory.INVALID_ARGUMENTS, code="TRANSACTION_INTENT_CHOICE_REQUIRED",
                    message="لطفاً گزینهٔ مربوط به درخواست فعلی را انتخاب کنید.",
                ))
            return self.cancel(context, task)
        return super().resume(context, task, arguments)

    def _merge(self, task, changes):
        scope = changes.get("source_type")
        if changes.get("source_reference") == ALL_TRANSACTIONS:
            changes = {**changes, "source_type": "all"}
        elif changes.get("source_reference") is not None and task.data.source_type == "all" and scope is None:
            changes = {**changes, "source_type": None}
        elif scope is not None and (scope == "all" or scope != task.data.source_type) and "source_reference" not in changes:
            changes = {**changes, "source_reference": None}
        period = changes.get("period")
        if period is not None and period != task.data.period:
            changes = {**changes, **{field: None for field in ("days", "start_date", "end_date", "date_calendar")
                                     if field not in changes and (period != "CUSTOM" or field == "days")
                                     and (period != "ROLLING_DAYS" or field != "days")}}
        return super()._merge(task, changes)

    @staticmethod
    def _ask(field, reason, options=None):
        raise NeedInput(PendingInput(field=field, reason=reason, options=options or []),
                        ToolResultStatus.NEEDS_CLARIFICATION)

    def _evaluate(self, context, draft, original):
        data = draft.data
        # Missing query intent is not permission to read the ledger.
        if data.query_type is None:
            self._ask("query_type", "TRANSACTION_INTENT_CONFIRMATION", [
                ResponseOption(label="بله", value="LIST"),
                ResponseOption(label="خیر", value="DECLINE_INQUIRY"),
            ])
        directional = is_directional_report(data.query_type, data.direction)
        query = "LIST_WITH_TOTAL" if directional else data.query_type
        source_type, reference = data.source_type, data.source_reference
        account_id = card_id = None
        scope_label = "همه حساب‌ها" if directional else "همه حساب‌ها و کارت‌ها"
        generic_kind = generic_source_type(reference)
        if directional and source_type != "all" and reference != ALL_TRANSACTIONS and (reference is None or generic_kind is not None):
            kind = source_type or generic_kind or "account"
            self._ask("source_reference", "TRANSACTION_REPORT_SCOPE",
                      transaction_scope_options(self._bank, context.request, data, kind=kind))
        if (not directional and query in {"LATEST", "LIST", "LIST_WITH_TOTAL"}
                and source_type != "all" and reference != ALL_TRANSACTIONS
                and (reference is None or generic_kind is not None)):
            kind = source_type or generic_kind or "card"
            reason = "LATEST_TRANSACTION_SCOPE" if query == "LATEST" else "TRANSACTION_SCOPE_REQUIRED"
            self._ask("source_reference", reason,
                      transaction_scope_options(self._bank, context.request, data, kind=kind))
        if reference == ALL_TRANSACTIONS or source_type == "all":
            source_type = "all"
            if reference not in (None, ALL_TRANSACTIONS):
                self._ask("source_reference", "TRANSACTION_SCOPE_CONFLICT")
        elif reference is not None:
            kind = source_type or explicit_source_type(reference)
            resource = require_reference("source_reference", reference, source_candidates(
                self._bank, context.request, kind, balance_lookup=True,
            ), source_type=kind, compose_balance=True, selectable_only=True, diagnostics=context.reference_resolutions)
            account_id = resource.account_id
            scope_label = resource.alias
            if isinstance(resource, Card):
                card_id = resource.card_id
                source_type = "card"
            else:
                source_type = "account"

        if account_id is None and source_type in {"card", "account"}:
            scope_label = "همه کارت‌ها" if source_type == "card" else "همه حساب‌ها"
        if data.period is None and query in {"TOTAL", "LIST_WITH_TOTAL"}:
            self._ask("period", "TRANSACTION_PERIOD_REQUIRED",
                      [ResponseOption(label=label, value=period) for period, label in PERIOD_LABELS.items()])
        if data.period == "ROLLING_DAYS" and data.days is None:
            self._ask("days", "TRANSACTION_DAYS_REQUIRED")
        now = datetime.now(UTC)
        if data.period == "CUSTOM":
            for field in ("start_date", "end_date"):
                value = getattr(data, field)
                if value is None:
                    self._ask(field, "TRANSACTION_DATE_REQUIRED")
                try:
                    parse_date(value, data.date_calendar or "PERSIAN", today=tehran_today(now),
                               end_of_month=field == "end_date")
                except (ValueError, OverflowError):
                    self._ask(field, "INVALID_TRANSACTION_DATE")
        try:
            start, end = transaction_bounds(data, now)
        except (ValueError, OverflowError):
            self._ask("end_date" if data.period == "CUSTOM" else "period", "INVALID_TRANSACTION_RANGE")

        bounds = {}
        for field in ("min_amount", "max_amount"):
            raw = getattr(data, field)
            if raw is not None:
                value = normalize_amount(raw).amount_rial
                if value is None:
                    self._ask(field, "INVALID_TRANSACTION_AMOUNT")
                bounds[field] = value
        if bounds.get("min_amount", 0) > bounds.get("max_amount", float("inf")):
            self._ask("max_amount", "INVALID_TRANSACTION_AMOUNT_RANGE")

        rows = []
        count = credit = debit = 0
        for event in self._bank.get_customer_transactions(context.request):
            day = tehran_today(event.committed_at)
            if event.committed_at > now or (start is not None and day < start) or (end is not None and day >= end):
                continue
            movements = [item for item in event.movements if
                         (account_id is None or item.account_id == account_id)
                         and (source_type != "card" or item.card_id is not None)
                         and (card_id is None or item.card_id == card_id)]
            if not movements:
                continue
            amount = sum(item.amount_rial for item in movements)
            if (data.direction == "CREDIT" and amount <= 0 or data.direction == "DEBIT" and amount >= 0
                    or abs(amount) < bounds.get("min_amount", 0)
                    or ("max_amount" in bounds and abs(amount) > bounds["max_amount"])):
                continue
            count += 1
            # For a particular account/card, report its actual signed movement.
            # Across all owned resources the opposite principal postings cancel,
            # while any net fee remains an outgoing amount.
            credit += max(amount, 0)
            debit += max(-amount, 0)
            if query in {"LATEST", "LIST", "LIST_WITH_TOTAL"} and len(rows) < TRANSACTION_ROW_LIMIT:
                rows.append(transaction_row(event, movements))
            if query == "LATEST":
                break

        totals = query in {"TOTAL", "LIST_WITH_TOTAL"}
        period_label = PERIOD_LABELS.get(data.period, None)
        if data.period == "ROLLING_DAYS":
            period_label = f"{data.days} روز اخیر"
        elif data.period == "CUSTOM":
            calendar = data.date_calendar or "PERSIAN"
            period_label = f"از {format_calendar_date(start, calendar)} تا {format_calendar_date(end - timedelta(days=1), calendar)}"
        draft = draft.model_copy(update={"status": TaskStatus.COMPLETED, "pending_inputs": [], "data": data.model_copy(update={
            "resolved_account_id": account_id, "resolved_card_id": card_id, "query_type": query,
        })})
        return _result(context, self.tool, ToolResultStatus.COMPLETED, task=draft, original=original,
                       data=TransactionInquiryResultData(query_type=query, count=count, rows=rows,
                                                         credit_rial=credit if totals else None,
                                                         debit_rial=debit if totals else None,
                                                         scope_label=scope_label, direction=data.direction or "ALL",
                                                         period_label=period_label))


class _FinancialWorkflow(_BankingWorkflow):
    def _prepared(
        self, context: WorkflowContext, draft: TaskState, original: TaskState | None,
        args: TransferExecutionArguments | InstallmentExecutionArguments, fee: int, source_label: str, destination_label: str,
    ) -> WorkflowResult:
        operation = PreparedOperation(
            operation_id=f"OP:{draft.task_id}:{context.request.request_id}:{context.call_id}", arguments=args, fee_rial=fee,
            condition=draft.condition.predicate if draft.condition is not None else None,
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
        "amount": ("amount_rial",),
        "recipient": ("resolved_destination_id", "resolved_destination_reference_id", "recipient_destination_type"),
        "source": ("resolved_source_account_id",),
        "transfer_method": ("resolved_source_account_id", "resolved_destination_reference_id"),
    }

    def _advance(self, context, draft, original):
        raw = draft.data.amount
        amount_rial = normalize_amount(raw).amount_rial if raw is not None else None
        draft = draft.model_copy(update={"data": draft.data.model_copy(update={"amount_rial": amount_rial})})
        return super()._advance(context, draft, original)

    def _merge_for_resume(self, context, task, changes):
        previous, following = task.data.transfer_method, changes.get("transfer_method")
        old = task.evidence.get("source")
        if (previous and following and transfer_source_type(previous) != transfer_source_type(following)
                and "source" not in changes and task.data.source is not None
                and old is not None and old.value == task.data.source
                and not any(item.field == "source" for item in task.pending_inputs)
                and task.condition is None and task.pending_condition is None):
            # Keep the verified funding identity, not a card/account label guess.
            previous_scope = transfer_source_type(previous)
            matches = matching_references(task.data.source,
                transfer_source_candidates(self._bank, context.request, previous), source_type=previous_scope)
            if len(matches) == 1:
                origin = next(iter(matches.values()))[0]
                account_id = origin.record.account_id
                # Early business errors may precede source resolution. Re-resolve
                # the evidenced source against owned, eligible banking resources.
                if task.data.resolved_source_account_id not in (None, account_id):
                    return self._merge(task, changes)
                targets = [item for item in transfer_source_candidates(self._bank, context.request, following)
                           if item.selectable and item.record.account_id == account_id]
                if origin.selectable and len(targets) == 1:
                    target = targets[0]
                    draft = self._merge(task, {**changes, "source": target.identifier})
                    evidence = FieldEvidence(value=target.identifier, original=old.original,
                        request_id=context.request.request_id, source="relationship",
                        origin_turn=old.request_id, origin_reference=origin.identifier,
                        relationship="linked_account" if previous_scope == "card" else "linked_card")
                    return draft.model_copy(update={"evidence": {**draft.evidence, "source": evidence},
                        "data": draft.data.model_copy(update={"resolved_source_account_id": account_id})})
        return self._merge(task, changes)

    def _merge(self, task, changes):
        collection = task.data.destination_collection
        reference = changes.get("recipient")
        if collection is not None and reference is not None and reference != task.data.recipient:
            collection = None
        method_evidence = task.evidence.get("transfer_method")
        policy_method = method_evidence is not None and method_evidence.source == "destination_policy"
        if policy_method and reference is not None and reference != task.data.recipient and "transfer_method" not in changes:
            changes = {**changes, "transfer_method": None}
        previous_method, next_method = task.data.transfer_method, changes.get("transfer_method")
        if (previous_method and next_method
                and transfer_source_type(previous_method) != transfer_source_type(next_method)
                and "source" not in changes):
            changes = {**changes, "source": None}
        draft = super()._merge(task, changes)
        if policy_method and "transfer_method" in changes:
            draft = draft.model_copy(update={
                "evidence": {field: item for field, item in draft.evidence.items() if field != "transfer_method"},
            })
        if (collection is not None and collection.selected_type is not None
                and collection.selected_type not in self._registration_types(draft.data.transfer_method)):
            collection = collection.model_copy(update={"status": "CONSENT", "selected_type": None})
        return draft.model_copy(update={"data": draft.data.model_copy(update={"destination_collection": collection})})

    @staticmethod
    def _registration_types(method):
        return [kind for kind in DESTINATION_LABELS if method is None or transfer_destination_compatible(
            method, kind, internal=False,
        )]

    def resume(self, context: WorkflowContext, task: TaskState, arguments: BankingInput) -> WorkflowResult:
        if not isinstance(arguments, MoneyTransferInput):
            return super().resume(context, task, arguments)
        if arguments.recipient not in REGISTRATION_CHOICES:
            return super().resume(context, task, arguments)
        try:
            self._check_task(context, task)
            self._require_editable(task)
            self._changes(arguments)
            submitted = destination_submission.get()
            collection = task.data.destination_collection
            value = arguments.recipient
            bound_submission = (submitted is not None and submitted.scope == context.request
                                and submitted.task_id == task.task_id and submitted.revision == task.revision
                                and submitted.value == value)
            consent = submitted is None and offers_registration_consent(task, value)
            if (not (bound_submission or consent) or arguments.task_id != task.task_id
                    or collection is None or task.pending_condition is not None
                    or task.status != TaskStatus.COLLECTING_INFORMATION or arguments.clarify is not None
                    or arguments.parameter_values() != {"recipient": value}):
                raise _error(ErrorCategory.INVALID_ARGUMENTS, "REGISTRATION_SELECTION_REQUIRED",
                             "Use the current destination registration interaction.")
            types = (list(DESTINATION_LABELS) if collection.status == "CHANGE_TYPE"
                     else self._registration_types(task.data.transfer_method))
            draft = self._merge(task, {})
            if collection.status == "CONSENT" and value == DECLINE_DESTINATION:
                collection = collection.model_copy(update={"status": "DECLINED"})
            elif collection.status == "CONSENT" and value == REGISTER_DESTINATION and types:
                # The established rail determines the initial identifier prompt.
                # PAYA/SATNA prefer IBAN; an account remains a compatible alternative.
                preferred = types[0] if len(types) == 1 else None
                if task.data.transfer_method in {"PAYA", "SATNA"} and "iban" in types:
                    _, qualifier = recipient_name_and_qualifier(task.data.recipient or "")
                    preferred = qualifier if qualifier in types else "iban"
                collection = collection.model_copy(update={
                    "status": "IDENTIFIER" if preferred else "TYPE", "selected_type": preferred,
                })
            elif collection.status == "IDENTIFIER" and value == CHANGE_DESTINATION_TYPE:
                collection = collection.model_copy(update={"status": "CHANGE_TYPE", "selected_type": None})
            elif collection.status in {"TYPE", "CHANGE_TYPE"} and value in [DESTINATION_CHOICES[kind] for kind in types]:
                kind = next(kind for kind in types if DESTINATION_CHOICES[kind] == value)
                if kind not in self._registration_types(task.data.transfer_method):
                    # A different destination type explicitly chosen by the user
                    # invalidates incompatible transfer and funding parameters.
                    draft = self._merge(task, {"transfer_method": None, "source": None})
                    draft = draft.model_copy(update={"evidence": {
                        field: item for field, item in draft.evidence.items()
                        if field not in {"transfer_method", "source"}
                    }})
                collection = collection.model_copy(update={"status": "IDENTIFIER", "selected_type": kind})
            elif (collection.status == "IDENTIFIER" and value == DESTINATION_INPUT
                  and collection.selected_type in types and submitted is not None and submitted.identifier is not None):
                if collection.recipient_id is None and (
                    (evidence := task.evidence.get("recipient")) is None or evidence.value != task.data.recipient
                ):
                    return self._recipient_pending(context, draft, task, "REGISTRATION_RECIPIENT_REQUIRED")
                try:
                    destination = self._bank.register_destination(
                        context.request, recipient_id=collection.recipient_id, name=collection.recipient_name,
                        kind=collection.selected_type, identifier=submitted.identifier,
                    )
                except BankingError as failure:
                    if failure.error.code in {"INVALID_DESTINATION_DETAILS", "DUPLICATE_DESTINATION"}:
                        return self._destination_pending(context, draft, task, collection, reason=failure.error.code)
                    if failure.error.code == "RECIPIENT_REGISTRATION_CONFLICT":
                        return self._recipient_pending(context, draft, task, "REGISTRATION_RECIPIENT_REQUIRED")
                    raise
                result = super().resume(context, task, arguments.model_copy(update={"recipient": destination.reference_id}))
                proposed = result.proposed_task
                if proposed is not None and proposed.data.recipient == destination.reference_id:
                    evidence = FieldEvidence(value=destination.reference_id,
                                             original=destination.masked_reference or destination.reference_id,
                                             request_id=context.request.request_id, source="registration")
                    result = result.model_copy(update={"proposed_task": proposed.model_copy(update={
                        "evidence": {**proposed.evidence, "recipient": evidence},
                    })})
                return result
            else:
                raise _error(ErrorCategory.INVALID_ARGUMENTS, "REGISTRATION_SELECTION_REQUIRED",
                             "Use the current destination registration interaction.")
            return self._destination_pending(context, draft, task, collection)
        except BankingError as failure:
            return rejected(context, self.tool, failure.error)

    def _transfer_source(self, context, method, reference):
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
                                 diagnostics=context.reference_resolutions)

    def _destination_pending(self, context, draft, original, collection, *, reason=None):
        types = (list(DESTINATION_LABELS) if collection.status == "CHANGE_TYPE"
                 else self._registration_types(draft.data.transfer_method))
        options = []
        if not types:
            reason = "DESTINATION_REGISTRATION_UNAVAILABLE"
        elif collection.status == "CONSENT":
            reason = "DESTINATION_REGISTRATION_CONSENT"
            options = [ResponseOption(label="بله", value=REGISTER_DESTINATION),
                       ResponseOption(label="خیر", value=DECLINE_DESTINATION)]
        elif collection.status in {"TYPE", "CHANGE_TYPE"}:
            reason = "DESTINATION_REGISTRATION_TYPE"
            options = [ResponseOption(label=DESTINATION_NUMBER_LABELS[kind], value=DESTINATION_CHOICES[kind])
                       for kind in types]
        elif collection.status == "IDENTIFIER":
            reason = reason or "DESTINATION_IDENTIFIER_REQUIRED"
            options = [ResponseOption(label="تغییر نوع شماره مقصد", value=CHANGE_DESTINATION_TYPE)]
        else:
            reason = "DESTINATION_REGISTRATION_DECLINED"
        pending = PendingInput(field="recipient", reason=reason, options=options)
        data = draft.data.model_copy(update={
            "destination_collection": collection, "resolved_destination_id": None,
            "resolved_destination_reference_id": None,
        })
        collecting = draft.model_copy(update={
            "data": data, "status": TaskStatus.COLLECTING_INFORMATION, "pending_inputs": [pending],
        })
        return _result(context, self.tool, ToolResultStatus.NEEDS_CLARIFICATION, task=collecting, original=original)

    def _add_destination(self, context, draft, original, recipient):
        registered = tuple(dict.fromkeys(
            item.destination_type for item in recipient.destinations() if item.destination_type is not None
        ))
        return self._destination_pending(context, draft, original, DestinationCollection(
            recipient_id=recipient.recipient_id, recipient_name=recipient.name, registered_types=registered,
        ))

    def _recipient_pending(self, context, draft, original, reason, choices=()):
        options = [ResponseOption(label=item.label + (f" ({item.identifier})" if sum(
            candidate.label == item.label for candidate in choices
        ) > 1 else ""), value=item.identifier) for item in choices if item.selectable]
        data = draft.data.model_copy(update={"resolved_destination_id": None, "resolved_destination_reference_id": None,
                                            "destination_collection": None})
        collecting = draft.model_copy(update={
            "data": data, "status": TaskStatus.COLLECTING_INFORMATION,
            "pending_inputs": [PendingInput(field="recipient", reason=reason, options=options)],
        })
        if context.reference_resolutions and context.reference_resolutions[-1].field == "recipient":
            context.reference_resolutions[-1] = context.reference_resolutions[-1].model_copy(update={"status": reason})
        return _result(context, self.tool, ToolResultStatus.NEEDS_CLARIFICATION, task=collecting, original=original)

    def _check_method_limit(self, context, draft, original, amount_rial):
        try:
            self._bank.validate_transfer_amount(context.request, draft.data.transfer_method, amount_rial)
        except BankingError as failure:
            if failure.error.code != "TRANSFER_LIMIT":
                raise
            return self._business_rejection(context, draft, original, failure.error)
        return None

    def _evaluate(self, context: WorkflowContext, draft: TaskState, original: TaskState | None) -> WorkflowResult:
        data = draft.data
        assert isinstance(data, TransferTaskData)
        if data.amount is None:
            raise NeedInput(PendingInput(field="amount", reason="MISSING_AMOUNT"), ToolResultStatus.NEEDS_INPUT)
        amount = normalize_amount(data.amount)
        if amount.status in ("AMBIGUOUS_SCALE", "MISSING_UNIT", "MISSING_NUMBER"):
            raise NeedInput(PendingInput(field="amount", reason=amount.status, options=scale_options(amount)),
                            ToolResultStatus.NEEDS_CLARIFICATION)
        if amount.amount_rial is None:
            raise _error(ErrorCategory.INVALID_ARGUMENTS, "INVALID_AMOUNT", "Supply a supported positive numeric amount.")
        method_evidence = draft.evidence.get("transfer_method")
        if method_evidence is not None and method_evidence.source == "destination_policy":
            # Recompute against the current destination inventory before using a derived method.
            data = data.model_copy(update={
                "transfer_method": None, "resolved_destination_reference_id": None, "resolved_source_account_id": None,
            })
            draft = draft.model_copy(update={
                "data": data,
                "evidence": {field: item for field, item in draft.evidence.items() if field != "transfer_method"},
            })
        elif data.transfer_method is not None:
            rejected_amount = self._check_method_limit(context, draft, original, amount.amount_rial)
            if rejected_amount is not None:
                return rejected_amount
        if data.destination_collection is not None:
            return self._destination_pending(context, draft, original, data.destination_collection)
        candidates = recipient_candidates(self._bank, context.request)
        beneficiaries = [item for item in candidates if item.registered_destination is None]
        matches = matching_references(data.recipient, candidates, qualified_recipient=True) if data.recipient else {}
        destination_matches = any(item.registered_destination for item, _ in matches.values())
        scope = candidates if destination_matches else beneficiaries

        def permits(method, item):
            return transfer_destination_compatible(
                method, item.destination_type, internal=isinstance(item.settlement, InternalDestination),
            )

        def compatible(item):
            return data.transfer_method is None or permits(data.transfer_method, item)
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
                    if len(owners) == 1 and not alternatives and choices[0].record.active:
                        return self._add_destination(context, draft, original, choices[0].record)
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
                if len(recognized) == 1 and not options:
                    candidate = next(iter(recognized.values()))[0].record
                    if candidate.active:
                        return self._add_destination(context, draft, original, candidate)
                if len(recognized) > 1:
                    return self._recipient_pending(context, draft, original, "AMBIGUOUS_REFERENCE",
                                                   [item for item, _ in recognized.values()])
                return self._recipient_pending(context, draft, original, "INCOMPATIBLE_DESTINATION", options)
            elif not eligible_reference_text(name) or name in {"حساب", "کارت"}:
                reason = "INVALID_DESTINATION_DETAILS"
            else:
                context.reference_resolutions[-1] = context.reference_resolutions[-1].model_copy(
                    update={"status": "UNREGISTERED_RECIPIENT"},
                )
                return self._destination_pending(
                    context, draft, original, DestinationCollection(recipient_name=name),
                )
            context.reference_resolutions[-1] = context.reference_resolutions[-1].model_copy(update={"status": reason})
            raise NeedInput(PendingInput(field="recipient", reason=reason), ToolResultStatus.NEEDS_CLARIFICATION) from None
        if not recipient.active:
            context.reference_resolutions[-1] = context.reference_resolutions[-1].model_copy(
                update={"status": "INELIGIBLE_REFERENCE"},
            )
            raise _error(ErrorCategory.BUSINESS_ERROR, "INVALID_DESTINATION", "The transfer destination is unavailable.")
        selected = next(iter(matches.values()))[0].registered_destination
        qualifier = data.recipient_destination_type
        if selected is None and original is not None and data.recipient != original.data.recipient and any(
            item.field == "recipient" and item.reason == "AMBIGUOUS_REFERENCE"
            and any(option.value == recipient.recipient_id for option in item.options)
            for item in original.pending_inputs
        ):
            _, qualifier = recipient_name_and_qualifier(original.data.recipient or "")
            data = data.model_copy(update={"recipient_destination_type": qualifier})
            draft = draft.model_copy(update={"data": data})
        destinations = [item for item in recipient.destinations() if qualifier is None or item.destination_type == qualifier]
        alternatives = [item for item in candidates if item.record.recipient_id == recipient.recipient_id
                        and item.registered_destination is not None
                        and compatible(item.registered_destination)]
        if selected is not None and not selected.active:
            return self._recipient_pending(context, draft, original, "DESTINATION_UNAVAILABLE", alternatives)
        if data.transfer_method is not None:
            if selected is not None and not compatible(selected):
                if not alternatives:
                    return self._add_destination(context, draft, original, recipient)
                return self._recipient_pending(context, draft, original, "DESTINATION_METHOD_CONFLICT", alternatives)
            if selected is None:
                compatible_destinations = [item for item in destinations if compatible(item)]
                if not compatible_destinations:
                    if alternatives:
                        return self._recipient_pending(context, draft, original, "DESTINATION_METHOD_CONFLICT", alternatives)
                    return self._add_destination(context, draft, original, recipient)
                if len(compatible_destinations) != 1:
                    choices = [item for item in alternatives if item.registered_destination in compatible_destinations]
                    return self._recipient_pending(context, draft, original, "AMBIGUOUS_DESTINATION", choices)
                selected = compatible_destinations[0]
                if not selected.active:
                    return self._recipient_pending(context, draft, original, "DESTINATION_UNAVAILABLE", alternatives)
        if data.transfer_method is None:
            eligible_destinations = [selected] if selected is not None else [item for item in destinations if item.active]
            if not eligible_destinations:
                if not destinations:
                    return self._add_destination(context, draft, original, recipient)
                return self._recipient_pending(context, draft, original, "DESTINATION_UNAVAILABLE", alternatives)
            if len(eligible_destinations) == 1:
                selected = eligible_destinations[0]
            options = [ResponseOption(label=label, value=method) for method, label in METHOD_LABELS.items()
                       if any(permits(method, item) for item in eligible_destinations)]
            if len(options) == 1 and selected is None:
                choices = [item for item in alternatives if item.registered_destination in eligible_destinations]
                return self._recipient_pending(context, draft, original, "AMBIGUOUS_DESTINATION", choices)
        data = data.model_copy(update={
            "amount_rial": amount.amount_rial, "resolved_destination_id": recipient.recipient_id,
            "resolved_destination_reference_id": selected.reference_id if selected else None,
        })
        draft = draft.model_copy(update={"data": data})
        if data.transfer_method is None:
            if selected is None or len(options) != 1 or any(
                item.field == "transfer_method" and item.requires_explicit_replacement for item in draft.pending_inputs
            ):
                collecting = draft.model_copy(update={"status": TaskStatus.COLLECTING_INFORMATION,
                    "pending_inputs": [PendingInput(field="transfer_method", reason="MISSING_METHOD", options=options)]})
                return _result(context, self.tool, ToolResultStatus.NEEDS_INPUT, task=collecting, original=original)
            method = options[0].value
            if (method_evidence is None or method_evidence.source != "destination_policy"
                    or (method_evidence.value, method_evidence.origin_reference) != (method, selected.reference_id)):
                method_evidence = FieldEvidence(value=method, original=selected.reference_id,
                                                request_id=context.request.request_id, source="destination_policy",
                                                origin_reference=selected.reference_id)
            data = data.model_copy(update={"transfer_method": method})
            draft = draft.model_copy(update={"data": data, "evidence": {**draft.evidence, "transfer_method": method_evidence}})
            rejected_amount = self._check_method_limit(context, draft, original, amount.amount_rial)
            if rejected_amount is not None:
                return rejected_amount
        try:
            source = self._transfer_source(context, data.transfer_method, data.source)
        except NeedInput as need:
            if need.pending.reason in {"INCOMPATIBLE_FUNDING_SOURCE", "INELIGIBLE_REFERENCE", "NO_MATCH"}:
                data = data.model_copy(update={"resolved_source_account_id": None})
            collecting = draft.model_copy(update={
                "data": data, "status": TaskStatus.COLLECTING_INFORMATION, "pending_inputs": [need.pending],
            })
            return _result(context, self.tool, need.status, task=collecting, original=original)
        args = TransferExecutionArguments(
            source_account_id=source.account_id, source_card_id=source.card_id if isinstance(source, Card) else None,
            destination_id=recipient.recipient_id, destination_reference_id=selected.reference_id,
            destination_binding=selected.binding(), amount_rial=amount.amount_rial, method=data.transfer_method,
        )
        try:
            quote = self._bank.validate_transfer(context.request, args)
        except BankingError as failure:
            if failure.error.code != "INSUFFICIENT_FUNDS":
                raise
            return self._business_rejection(context, draft, original, failure.error)
        draft = draft.model_copy(update={"data": data.model_copy(update={
            "amount_rial": amount.amount_rial, "resolved_destination_id": recipient.recipient_id,
            "resolved_source_account_id": source.account_id,
        })})
        label = " ".join(filter(None, (DESTINATION_LABELS.get(selected.destination_type), recipient.name,
                                       selected.masked_reference)))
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
