"""Conservative deterministic response rendering."""

from .banking import ExecutionStatus, transfer_source_type
from .banking_details import BankingDetailsResultData, DETAIL_LABELS, default_details_scope
from .contracts import AgentResponse
from .conditions import BALANCE_OPERATOR_LABELS
from .destination_collection import DESTINATION_LABELS, DESTINATION_LENGTH_HINTS, DESTINATION_NUMBER_LABELS
from .intelligence import UNSUPPORTED_REQUEST_ANSWER
from .persian_text import eligible_reference_text, reference_key
from .reference_resolution import generic_source_type, recipient_name_and_qualifier
from .state import BalanceTaskData, TaskStatus, TransferTaskData
from .tools import BalanceResultData, ConversationResultData, ConversationType, LoanInquiryResultData, ToolResultStatus
from .transfer_method_evidence import METHOD_LABELS, METHOD_REAFFIRMATION_REQUIRED
from .transaction_history import PERIOD_LABELS, TransactionInquiryResultData
from .workflows import CONVERSATION_OPENINGS


QUESTIONS = {
    "amount": "مبلغ دقیق چقدر است؟", "recipient": "برای چه کسی انتقال دهم؟",
    "transfer_method": "با چه روشی؟", "source": "از کدام حساب یا کارت؟",
    "source_reference": "از کدام حساب یا کارت؟", "loan_reference": "کدام وام؟",
    "installment_reference": "کدام قسط؟",
    "query_type": "می‌خواهید تعداد وام‌ها، بدهی باقی‌مانده یا وضعیت اقساط را بدانید؟",
}
_PROCESSING_FAILURE = "متأسفانه نتوانستم درخواست شما را پردازش کنم."
_BANKING_ERRORS = {
    "CONDITION_CHANGED": "شرط موجودی هنگام اجرا دیگر برقرار نبود؛ انتقال انجام نشد.",
    "INVALID_BALANCE_QUERY": "نوع استعلام موجودی با حساب یا کارت مشخص‌شده سازگار نیست.",
    "INSUFFICIENT_FUNDS": "موجودی برای پرداخت مبلغ و کارمزد کافی نیست.",
    "INCOMPATIBLE_FUNDING_SOURCE": "نوع مبدأ با روش انتقال سازگار نیست.",
    "RESOURCE_UNAVAILABLE": "حساب، کارت یا مقصد موردنظر در دسترس نیست.",
    "ACCOUNT_RESTRICTED": "حساب موردنظر برای این عملیات در دسترس نیست.",
    "CARD_BLOCKED": "کارت موردنظر برای این عملیات در دسترس نیست.",
    "INVALID_DESTINATION": "مقصد انتقال معتبر نیست یا در دسترس نیست.",
    "UNSUPPORTED_METHOD": "این روش برای مقصد انتخاب‌شده قابل استفاده نیست.",
    "INVALID_AMOUNT": "مبلغ انتقال معتبر نیست. مبلغ مثبت و دقیق را وارد کنید.",
    "INVALID_LOAN_INQUIRY_FILTER": "فیلترهای مشخص‌شده با این نوع استعلام سازگار نیستند.",
    "AMENDMENT_REQUIRED": "لطفاً مشخص کنید کدام‌یک از اطلاعات ثبت‌شده را می‌خواهید تغییر دهید.",
    "INSTALLMENT_ALREADY_PAID": "این قسط قبلاً پرداخت شده است.",
    "SERVICE_UNAVAILABLE": "سرویس بانکی در حال حاضر در دسترس نیست.",
    "REGISTRATION_SELECTION_REQUIRED": "لطفاً به پرسش ثبت شماره پاسخ دهید.",
    "CARD_DETAILS_UNAVAILABLE": "کارت مرتبط با حساب موردنظر در دسترس نیست.",
    "BANKING_DETAILS_UNAVAILABLE": "اطلاعات درخواستی در دسترس نیست.",
}


_TRANSACTION_QUESTIONS = {
    "TRANSACTION_INTENT_CONFIRMATION": "منظورتان مشاهده فهرست تراکنش‌هاست؟",
    "LATEST_TRANSACTION_SCOPE": "آخرین تراکنش کدام کارت یا حساب را می‌خواهید؟",
    "TRANSACTION_SCOPE_REQUIRED": "تراکنش‌های کدام حساب یا کارت را می‌خواهید؟",
    "TRANSACTION_REPORT_SCOPE": "حساب موردنظر را انتخاب کنید یا گزینهٔ در کل را بزنید.",
    "TRANSACTION_SCOPE_CONFLICT": "لطفاً حساب، کارت یا همه تراکنش‌ها را مشخص کنید.",
    "TRANSACTION_PERIOD_REQUIRED": "تراکنش‌های کدام بازه زمانی را می‌خواهید؟",
    "TRANSACTION_DAYS_REQUIRED": "تراکنش‌های چند روز اخیر را می‌خواهید؟",
    "TRANSACTION_DATE_REQUIRED": "لطفاً تاریخ موردنظر را وارد کنید.",
    "INVALID_TRANSACTION_DATE": "تاریخ واردشده معتبر نیست. لطفاً دوباره وارد کنید.",
    "INVALID_TRANSACTION_RANGE": "بازه زمانی معتبر نیست. لطفاً تاریخ شروع و پایان را اصلاح کنید.",
    "INVALID_TRANSACTION_AMOUNT": "لطفاً مبلغ معتبر و دقیق را وارد کنید.",
    "INVALID_TRANSACTION_AMOUNT_RANGE": "حداکثر مبلغ نباید کمتر از حداقل مبلغ باشد.",
}


def _transaction_inquiry_response(data):
    scope = data.scope_label or "همه حساب‌ها و کارت‌ها"
    period = f" · {data.period_label}" if data.period_label else ""
    heading = f"{scope}{period}"
    if not data.count:
        return f"{heading}\nتراکنشی مطابق درخواست شما پیدا نشد."
    if data.query_type == "LATEST":
        row = data.rows[0]
        return (f"آخرین تراکنش · {heading}\n{row.description} · {row.source_label}\n"
                f"{row.local_date} · {row.signed_amount_rial:+,} ریال")
    lines = [heading, f"تعداد تراکنش‌ها: {data.count:,}"]
    if data.query_type in {"TOTAL", "LIST_WITH_TOTAL"}:
        if data.direction != "DEBIT" and data.credit_rial is not None:
            lines.append(f"مجموع واریزی‌ها: {data.credit_rial:,} ریال")
        if data.direction != "CREDIT" and data.debit_rial is not None:
            lines.append(f"مجموع برداشت‌ها: {data.debit_rial:,} ریال")
    if data.rows and len(data.rows) < data.count:
        lines.append(f"{len(data.rows):,} تراکنش اخیر از {data.count:,} نتیجه قابل نمایش است.")
    return "\n".join(lines)


def _banking_error(error):
    if error.code == "TRANSFER_LIMIT":
        limit = error.transfer_limit_rial
        message = f"سقف این روش انتقال {limit:,} ریال است." if limit is not None else "مبلغ از سقف این روش بیشتر است."
        return message + " لطفاً مبلغ یا روش انتقال را اصلاح کنید."
    return _BANKING_ERRORS.get(error.code)


def _transfer_source_prompt(task, pending):
    method = task.active_data().transfer_method
    question = ("از کدام کارت انتقال دهم؟" if transfer_source_type(method) == "card"
                else "از کدام حساب انتقال دهم؟") if method else QUESTIONS["source"]
    notice = {
        "INCOMPATIBLE_FUNDING_SOURCE": _BANKING_ERRORS["INCOMPATIBLE_FUNDING_SOURCE"],
        "INELIGIBLE_REFERENCE": "مبدأ انتخاب‌شده برای انتقال در دسترس نیست.",
        "NO_MATCH": "مبدأ واردشده در فهرست منابع شما پیدا نشد.",
    }.get(pending.reason)
    if not pending.options and pending.reason in {"MISSING_REFERENCE", "INCOMPATIBLE_FUNDING_SOURCE",
                                                   "INELIGIBLE_REFERENCE", "NO_MATCH"}:
        return "حساب یا کارت واجد شرایط برای این روش انتقال در دسترس نیست."
    return f"{notice} {question}" if notice else question


def _balance_source_prompt(task, pending):
    data = task.active_data()
    source_type = data.source_type or generic_source_type(data.source_reference)
    noun = {"account": "حساب", "card": "کارت"}.get(source_type)
    if pending.reason == "AMBIGUOUS_REFERENCE":
        if pending.options:
            return "کدام‌یک از گزینه‌های مطابق را در نظر دارید؟"
        return "چند مرجع مطابق پیدا شد. مرجع موردنظر را دقیق‌تر مشخص کنید."
    if pending.reason == "NO_MATCH":
        choices_noun = f"{noun}‌های" if noun else "حساب‌ها یا کارت‌های"
        evidence = task.evidence.get("source_reference")
        reference = "مرجع پیشنهادی"
        if evidence is not None and evidence.value == data.source_reference:
            qualifier = reference_key(evidence.value).partition(" ")[0]
            if noun is None and qualifier in {"حساب", "کارت"}:
                noun = qualifier
            reference = (
                evidence.value if noun and eligible_reference_text(evidence.value)
                else f"{noun or 'مرجع'} واردشده"
            )
        registered = f"{noun}‌های" if noun else "حساب‌ها یا کارت‌های"
        message = f"{reference} در {registered} ثبت‌شده شما پیدا نشد."
        if pending.options:
            message += f" در صورت تمایل، یکی از {choices_noun} زیر را انتخاب کنید تا موجودی آن را اعلام کنم."
        return message
    return f"موجودی کدام {noun} را می‌خواهید؟" if noun else QUESTIONS["source_reference"]


def _transfer_recipient_prompt(task, pending):
    reason = pending.reason
    if reason == "AMBIGUOUS_REFERENCE":
        return "چند گیرنده با این نام پیدا شد. لطفاً گیرنده موردنظر را مشخص کنید."
    if reason == "AMBIGUOUS_DESTINATION":
        return "برای این گیرنده چند مقصد ثبت‌شده پیدا شد. لطفاً مقصد موردنظر را مشخص کنید."
    if reason == "DESTINATION_METHOD_CONFLICT":
        return "مقصد ثبت‌شده با روش انتقال سازگار نیست. مقصد دیگری انتخاب کنید یا صریحاً روش انتقال را تغییر دهید."
    if reason == "DESTINATION_UNAVAILABLE":
        return "مقصد ثبت‌شدهٔ انتخاب‌شده در دسترس نیست. لطفاً مقصد دیگری مشخص کنید."
    if reason == "INCOMPATIBLE_DESTINATION":
        _, qualifier = recipient_name_and_qualifier(task.data.recipient or "")
        kind = {"card": "کارت", "account": "حساب"}.get(qualifier, "مقصد")
        return f"این گیرنده ثبت شده است، اما {kind} معتبری برای او ثبت نشده است. مقصد دیگری مشخص کنید."
    if reason == "REGISTRATION_RECIPIENT_REQUIRED":
        return "لطفاً نام گیرنده را دوباره مشخص کنید."
    collection = task.data.destination_collection
    if collection is None:
        if reason == "INVALID_DESTINATION_DETAILS":
            return "مرجع مقصد قابل استفاده نیست. لطفاً نام گیرنده یا مرجع ثبت‌شدهٔ او را مشخص کنید."
        return QUESTIONS["recipient"]
    if reason == "DESTINATION_REGISTRATION_CONSENT":
        if collection.recipient_id is None:
            return f"«{collection.recipient_name}» در فهرست گیرندگان شما نیست. شماره مقصد را ثبت کنیم؟"
        types = "، ".join(DESTINATION_LABELS[kind] for kind in collection.registered_types) or "بدون نوع مشخص"
        return f"برای «{collection.recipient_name}» این موارد ثبت شده: {types}. شماره دیگری برای این انتقال ثبت کنیم؟"
    if reason == "DESTINATION_REGISTRATION_TYPE":
        return "چه شماره‌ای می‌خواهید ثبت کنید؟"
    if reason == "DESTINATION_REGISTRATION_UNAVAILABLE":
        return "این روش به مقصد داخلی نیاز دارد. مقصد ثبت‌شده‌ای را انتخاب کنید یا روش انتقال را تغییر دهید."
    if reason == "DESTINATION_REGISTRATION_DECLINED":
        return "مقصدی ثبت نشد. گیرندهٔ دیگری انتخاب کنید یا درخواست را لغو کنید."
    label = DESTINATION_NUMBER_LABELS.get(collection.selected_type, "شماره مقصد")
    hint = DESTINATION_LENGTH_HINTS.get(collection.selected_type)
    prompt = f"لطفاً {label} را وارد کنید" + (f" ({hint})." if hint else ".")
    if reason == "INVALID_DESTINATION_DETAILS":
        return f"{label} معتبر نیست. {prompt}"
    if reason == "DUPLICATE_DESTINATION":
        return f"این شماره قبلاً ثبت شده است. {prompt}"
    return prompt


def _answer_only(answer, state, selection):
    text = answer.strip() if answer else ""
    if state is not None and selection:
        field = selection.get("field")
        task = next((task for task in state.tasks if task.task_id == selection["task_id"]), None)
        if task is not None:
            if selection["interaction_type"] == "confirmation" and task.status == TaskStatus.AWAITING_CONFIRMATION:
                return ("انتخاب شما پردازش نشد. برای ادامه از گزینهٔ همین خلاصه استفاده کنید.",
                        "trusted_selection_unprocessed", "native_call_missing_for_selection")
            if task.status == TaskStatus.COLLECTING_INFORMATION and any(
                item.field == field for item in task.pending_inputs
            ):
                prompt = QUESTIONS.get(field, "اطلاعات این کار را مشخص کنید.")
                if field == "source" and isinstance(task.data, TransferTaskData):
                    pending = next(item for item in task.pending_inputs if item.field == field)
                    prompt = _transfer_source_prompt(task, pending)
                return (f"انتخاب شما پردازش نشد. {prompt}",
                        "trusted_selection_unprocessed", "native_call_missing_for_selection")
    if text == UNSUPPORTED_REQUEST_ANSWER:
        return UNSUPPORTED_REQUEST_ANSWER, "explicit_unsupported", None
    reason = "unrestricted_answer_only" if text else "empty_answer_only"
    if state is not None and state.focus is not None:
        focus = state.focus
        task = next((task for task in state.tasks if (task.task_id, task.revision) ==
                     (focus.task_id, focus.task_revision)), None)
        if task is not None and task.status == TaskStatus.COLLECTING_INFORMATION and any(
            item.field == focus.awaiting_field for item in task.pending_inputs
        ):
            question = QUESTIONS.get(focus.awaiting_field, "اطلاعات این کار را مشخص کنید.")
            if isinstance(task.data, TransferTaskData):
                pending = next(item for item in task.pending_inputs if item.field == focus.awaiting_field)
                if pending.field == "recipient" and task.data.destination_collection is not None:
                    question = _transfer_recipient_prompt(task, pending)
                elif pending.field == "source":
                    question = _transfer_source_prompt(task, pending)
                elif pending.reason == "TRANSFER_LIMIT":
                    question = "لطفاً مبلغ یا روش انتقال را اصلاح کنید."
            return (f"{_PROCESSING_FAILURE} اگر می‌خواهید کار قبلی را ادامه دهید، {question}",
                    "pending_task_clarification", reason)
    return _PROCESSING_FAILURE, "unusable_answer_only", reason


_FA_DIGITS = str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬")


def _balance_response(data):
    if data.query_type not in {"TOTAL", "LIST"}:
        return f"موجودی {data.source_label}: {data.balance_rial:,} ریال."
    rial = lambda amount: f"{amount:,}".translate(_FA_DIGITS) + " ریال"
    count = str(data.resource_count).translate(_FA_DIGITS)
    label = data.source_label
    total = f"مجموع موجودی {count} {label} قابل‌استعلام شما: {rial(data.balance_rial)}."
    lines = [total]
    if data.excluded_resource_count:
        excluded = str(data.excluded_resource_count).translate(_FA_DIGITS)
        lines.append(f"{excluded} منبع در دسترس نیست و در این مجموع لحاظ نشده است.")
    if data.scope != "account" and data.resource_count != data.unique_account_count:
        lines.append("موجودی هر حساب مشترک بین کارت‌ها فقط یک‌بار محاسبه شده است.")
    return "\n".join(lines)


def _loan_inquiry_response(data):
    def number(value):
        return f"{value:,}".translate(_FA_DIGITS)

    def rial(value):
        return f"{number(value)} ریال"

    query = data.query_type
    names = " و ".join(item.label for item in data.loans)
    if query == "COUNT_LOANS":
        return f"شما {number(data.count)} وام ثبت‌شده دارید."
    if query == "COUNT_OUTSTANDING_LOANS":
        message = f"شما {number(data.count)} وام دارای بدهی باقی‌مانده دارید"
        return f"{message}: {names}." if names else message + "."
    if query in ("LIST_LOANS", "LIST_OUTSTANDING_LOANS"):
        outstanding = query == "LIST_OUTSTANDING_LOANS"
        if not data.loans:
            return "وامی با بدهی باقی‌مانده ندارید." if outstanding else "وام ثبت‌شده‌ای ندارید."
        heading = "وام‌های دارای بدهی باقی‌مانده" if outstanding else "وام‌های ثبت‌شده"
        return "\n".join([heading, *(f"{item.label}، بدهی باقی‌مانده {rial(item.remaining_debt_rial)}"
                                         for item in data.loans)])
    if query == "LOAN_DEBT":
        return f"بدهی باقی‌ماندهٔ {data.loan_label} {rial(data.debt_rial)} است."
    if query == "TOTAL_DEBT":
        return f"مجموع بدهی باقی‌ماندهٔ وام‌ها {rial(data.debt_rial)} است."
    scope = f" {data.loan_label}" if data.loan_label else ""
    suffix = {"PAID": " پرداخت‌شده", "UNPAID": " پرداخت‌نشده", None: ""}[data.installment_status]
    if query == "COUNT_INSTALLMENTS":
        return f"تعداد اقساط{suffix}{scope} {number(data.count)} است."
    if not data.installments:
        return f"قسط{' پرداخت‌نشده' if query == 'NEXT_UNPAID_INSTALLMENT' else suffix}{scope} پیدا نشد."
    heading = "قدیمی‌ترین قسط پرداخت‌نشده" if query == "NEXT_UNPAID_INSTALLMENT" else "جزئیات قسط" if (
        query == "INSTALLMENT_DETAILS"
    ) else f"اقساط{suffix}{scope}"
    return "\n".join([heading, *(
        f"{item.loan_label}، مبلغ {rial(item.amount_rial)}، سررسید میلادی "
        f"{item.due_date.isoformat().translate(_FA_DIGITS)}، "
        + ("پرداخت‌شده" if item.status == "PAID" else "پرداخت‌نشده")
        for item in data.installments
    )])


def _verified_receipt(task, execution):
    """Render only correlated, definitively successful prepared terms."""
    if execution.status != ExecutionStatus.SUCCEEDED or not execution.transaction_id:
        raise ValueError("A receipt requires verified success.")
    operation = task.prepared_operation if task is not None else None
    if (task is None or task.status != TaskStatus.COMPLETED or task.execution != execution
            or operation is None or operation.operation_id != execution.operation_id):
        # The successful outcome is still authoritative; omit uncorrelated details.
        return f"رسید عملیات ثبت شد. شماره پیگیری: {execution.transaction_id}"
    args = operation.arguments
    fee = operation.fee_rial
    if args.tool == "money_transfer":
        heading = "رسید انتقال وجه"
        method = METHOD_LABELS.get(args.method, "انتقال وجه")
    else:
        heading = "رسید پرداخت قسط"
        method = "پرداخت قسط"
    return "\n".join((
        heading,
        f"روش: {method}",
        f"مبلغ: {args.amount_rial:,} ریال",
        f"کارمزد: {fee:,} ریال",
        f"مجموع برداشت: {args.amount_rial + fee:,} ریال",
        f"شماره پیگیری: {execution.transaction_id}",
    ))


def render_reconciliation_response(request_id, message_id, task):
    """A verified terminal reconciliation needs no model call or tool proposal."""
    execution = task.execution
    if execution is None:
        raise ValueError("Missing reconciliation outcome.")
    if task.status == TaskStatus.COMPLETED and execution.status == ExecutionStatus.SUCCEEDED:
        message = _verified_receipt(task, execution)
    elif task.status == TaskStatus.FAILED and execution.status == ExecutionStatus.FAILED:
        detail = _banking_error(execution.error) if execution.error is not None else None
        message = "بررسی نتیجه عملیات پایان یافت؛ عملیات موفق نبود."
        if detail:
            message += " " + detail
    else:
        raise ValueError("Reconciliation response requires a terminal outcome.")
    return AgentResponse(request_id=request_id, assistant_message_id=message_id,
                         message=message, input_type="text", options=[])


def render_response(request_id, message_id, outcomes, errors, answer=None, *, state=None, selection=None,
                    native_call_count=0, diagnostics=None, has_task_operation=False):
    conversation = []
    # Coalesce overlapping successful social results at presentation time only.
    # Preserve the original calls, their indices and their recorded outcomes.
    social_types = {
        item.result.data.type for item in outcomes
        if isinstance(item.result.data, ConversationResultData)
        and item.result.status == ToolResultStatus.COMPLETED
    }
    seen_social_types = set()
    lines = []
    options = []
    rendered_outcomes = []
    distinguish_tasks = sum(bool(item.prepared_summary or item.result.required_inputs) for item in outcomes) > 1
    for index, workflow in enumerate(outcomes, 1):
        result = workflow.result
        prefix = f"درخواست {index} · " if distinguish_tasks and result.task_id else ""
        data = result.data
        if isinstance(data, ConversationResultData) and result.status == ToolResultStatus.COMPLETED:
            if data.type in seen_social_types:
                continue
            seen_social_types.add(data.type)
            if (data.type == ConversationType.GREETING
                    and ConversationType.WELLBEING_INQUIRY in social_types):
                continue
            text = CONVERSATION_OPENINGS.get(data.type) if has_task_operation else data.text
            if text:
                conversation.append(text)
            continue
        balance = data if isinstance(data, BalanceResultData) else getattr(data, "balance", None)
        inquiry = data if isinstance(data, LoanInquiryResultData) else getattr(data, "loan_inquiry", None)
        execution = getattr(data, "execution", None)
        task = workflow.proposed_task
        registration = task.evidence.get("recipient") if task else None
        if registration and registration.source == "registration" and registration.request_id == request_id:
            lines.append(f"{prefix}شماره {registration.original} به فهرست مقصدهای شما اضافه شد.")
        summary = workflow.prepared_summary
        if summary is not None:
            rendered_outcomes.append("prepared_summary")
            args = summary.operation.arguments
            fee = summary.operation.fee_rial
            rail = getattr(args, "method", None)
            method = "کارت‌به‌کارت" if rail == "CARD_TO_CARD" else METHOD_LABELS.get(rail, "پرداخت قسط")
            lines.append(f"{prefix}از {summary.source_label} به {summary.destination_label}، مبلغ "
                         f"{args.amount_rial:,} ریال، روش {method}، کارمزد {fee:,} ریال، "
                         f"برداشت کل {args.amount_rial + fee:,} ریال. تأیید می‌کنید؟")
            condition = getattr(workflow.proposed_task, "condition", None)
            if condition:
                predicate = condition.predicate
                lines.append(f"شرط انتقال: موجودی {condition.source_label} "
                             f"{BALANCE_OPERATOR_LABELS[predicate.operator]} {predicate.threshold_rial:,} ریال باشد.")
        elif result.required_inputs:
            rendered_outcomes.extend(pending.reason for pending in result.required_inputs)
            for pending in result.required_inputs:
                task = workflow.proposed_task
                if task and task.tool == "transaction_inquiry" and pending.reason in _TRANSACTION_QUESTIONS:
                    question = _TRANSACTION_QUESTIONS[pending.reason]
                    if pending.reason == "TRANSACTION_INTENT_CONFIRMATION":
                        period = PERIOD_LABELS.get(task.data.period)
                        if task.data.period == "ROLLING_DAYS" and task.data.days is not None:
                            period = f"{task.data.days} روز اخیر"
                        if period:
                            question = f"منظورتان مشاهده فهرست تراکنش‌های {period} است؟"
                    if pending.reason in {"TRANSACTION_SCOPE_REQUIRED", "LATEST_TRANSACTION_SCOPE"}:
                        kind = task.active_data().source_type or generic_source_type(task.active_data().source_reference)
                        resource = "حساب" if kind == "account" else "کارت"
                        question = (f"آخرین تراکنش کدام {resource} را می‌خواهید؟" if pending.reason == "LATEST_TRANSACTION_SCOPE" else
                                    f"تراکنش‌های کدام {resource} را می‌خواهید؟")
                    if pending.reason == "TRANSACTION_REPORT_SCOPE":
                        direction = task.data.direction
                        resource = "کارت" if task.active_data().source_type == "card" else "حساب"
                        question = (f"واریزی‌های کدام {resource} را می‌خواهید؟" if direction == "CREDIT" else
                                    f"برداشت‌های کدام {resource} را می‌خواهید؟")
                    if pending.reason == "TRANSACTION_DATE_REQUIRED":
                        question = "لطفاً تاریخ شروع را وارد کنید." if pending.field == "start_date" else "لطفاً تاریخ پایان را وارد کنید."
                    elif pending.reason == "INVALID_TRANSACTION_DATE":
                        question = "تاریخ شروع معتبر نیست. لطفاً دوباره وارد کنید." if pending.field == "start_date" else "تاریخ پایان معتبر نیست. لطفاً دوباره وارد کنید."
                    elif pending.reason == "INVALID_TRANSACTION_RANGE" and pending.field == "end_date":
                        question = "بازه زمانی معتبر نیست. لطفاً تاریخ پایان را اصلاح کنید."
                elif task and task.tool == "transaction_inquiry" and pending.field == "source_reference" and pending.reason in {"NO_MATCH", "AMBIGUOUS_REFERENCE", "INELIGIBLE_REFERENCE", "MISSING_REFERENCE"}:
                    question = "لطفاً حساب یا کارت موردنظر را انتخاب کنید."
                elif pending.reason == "EDIT_FIELD_SELECTION":
                    question = "کدام گزینه را می‌خواهید تغییر دهید؟"
                elif pending.reason == "BUSINESS_CORRECTION":
                    notice = _banking_error(result.error) if result.error else None
                    question = " ".join(filter(None, (notice, "کدام گزینه را می‌خواهید تغییر دهید؟")))
                elif pending.reason == "REPLACEMENT_VALUE":
                    question = "مبلغ جدید چقدر است؟"
                elif pending.reason == "ALTERNATIVE_SELECTION":
                    question = "کدام گزینه را می‌خواهید؟"
                elif pending.reason == "NO_ELIGIBLE_ALTERNATIVE":
                    question = "گزینهٔ دیگری در فهرست نیست. " + QUESTIONS.get(pending.field, "مقدار موردنظر را مشخص کنید.")
                elif pending.reason == "INSUFFICIENT_FUNDS":
                    question = _BANKING_ERRORS["INSUFFICIENT_FUNDS"] + " لطفاً مبدأ یا مبلغ را تغییر دهید."
                elif pending.reason == "RESTORED_VALUE_REQUIRES_CLARIFICATION":
                    question = QUESTIONS.get(pending.field, "لطفاً مقدار موردنظر را مشخص کنید.")
                    if pending.field == "query_type" and task and isinstance(task.data, BalanceTaskData):
                        question = "موجودی یک منبع، مجموع موجودی یا فهرست موجودی‌ها را می‌خواهید؟"
                elif task and task.tool == "banking_details" and pending.field == "source_reference":
                    kind = task.active_data().source_type or generic_source_type(task.active_data().source_reference)
                    if kind is None and task.active_data().source_reference is None:
                        kind = default_details_scope(task.data.query_type)
                    noun = {"account": "حساب", "card": "کارت"}.get(kind, "حساب یا کارت")
                    question = f"اطلاعات کدام {noun} را می‌خواهید؟"
                    if pending.reason == "DETAILS_LINKED_CARD_REQUIRED":
                        question = "کدام کارت مرتبط با این حساب را می‌خواهید؟"
                    elif pending.reason in {"NO_MATCH", "INELIGIBLE_REFERENCE"}:
                        question = f"{noun} موردنظر در دسترس نیست. لطفاً یکی از گزینه‌ها را انتخاب کنید."
                    elif pending.reason == "AMBIGUOUS_REFERENCE":
                        question = f"چند {noun} مطابق پیدا شد. منظورتان کدام است؟"
                elif task and task.tool == "banking_details" and pending.field == "query_type":
                    question = "کدام اطلاعات بانکی را می‌خواهید؟"
                elif pending.field == "source_reference" and task and isinstance(task.data, BalanceTaskData):
                    question = _balance_source_prompt(task, pending)
                elif pending.field == "recipient" and task and isinstance(task.data, TransferTaskData):
                    question = _transfer_recipient_prompt(task, pending)
                elif pending.field == "source" and task and isinstance(task.data, TransferTaskData):
                    question = _transfer_source_prompt(task, pending)
                elif pending.reason == "TRANSFER_LIMIT" and result.error and result.error.code == "TRANSFER_LIMIT":
                    question = _banking_error(result.error)
                elif pending.reason == METHOD_REAFFIRMATION_REQUIRED:
                    question = "روش ثبت‌شدهٔ انتقال را دوباره مشخص کنید، یا صریح بگویید به چه روشی تغییر کند."
                elif (task and task.tool in {"loan_inquiry", "installment_payment"}
                      and pending.field in {"loan_reference", "installment_reference"}
                      and pending.reason in {"NO_MATCH", "AMBIGUOUS_REFERENCE"}):
                    entity = "وام" if pending.field == "loan_reference" else "قسط"
                    notice = (f"چند {entity} مطابق پیدا شد." if pending.reason == "AMBIGUOUS_REFERENCE"
                              else f"{entity} موردنظر در محدودهٔ این استعلام پیدا نشد.")
                    question = f"{notice} {QUESTIONS[pending.field]}"
                else:
                    question = QUESTIONS.get(pending.field, "اطلاعات این کار را مشخص کنید.")
                lines.append(prefix + question)
                options.extend(option.model_copy(update={"task_id": result.task_id}) for option in pending.options)
        elif execution is not None and execution.status == ExecutionStatus.SUCCEEDED:
            rendered_outcomes.append("verified_execution")
            lines.append(_verified_receipt(workflow.proposed_task, execution))
        elif execution is not None and execution.status in (ExecutionStatus.UNKNOWN, ExecutionStatus.PENDING):
            rendered_outcomes.append("unknown_financial_outcome")
            lines.append("نتیجه عملیات هنوز مشخص نیست و باید بررسی شود.")
        elif balance is not None:
            rendered_outcomes.append("verified_balance")
            lines.append(_balance_response(balance))
        elif isinstance(data, BankingDetailsResultData):
            rendered_outcomes.append("verified_banking_details")
            # Keep full synthetic identifiers out of the conversation transcript and model input.
            title = "اطلاعات" if data.query_type == "DETAILS" else DETAIL_LABELS[data.query_type]
            lines.append(f"{title} {data.source_label}:")
        elif isinstance(data, TransactionInquiryResultData):
            rendered_outcomes.append("verified_transaction_inquiry")
            lines.append(_transaction_inquiry_response(data))
        elif inquiry is not None:
            rendered_outcomes.append("verified_loan_inquiry")
            lines.append(_loan_inquiry_response(inquiry))
        elif result.status == ToolResultStatus.CANCELLED:
            rendered_outcomes.append("cancelled_task")
            if result.tool == "transaction_inquiry" and task and task.data.query_type is None:
                lines.append("باشه، چه اطلاعاتی می‌خواهید؟")
            else:
                lines.append("کار لغو شد.")
        elif result.error is not None:
            rendered_outcomes.append(result.error.code)
            if any(item.field == "recipient" and item.status == "INELIGIBLE_REFERENCE"
                   for item in workflow.reference_resolutions):
                lines.append("گیرندهٔ انتخاب‌شده برای انتقال در دسترس نیست.")
            elif result.tool == "balance" and any(
                item.status == "INELIGIBLE_REFERENCE" for item in workflow.reference_resolutions
            ):
                lines.append("این حساب یا کارت برای استعلام موجودی در دسترس نیست.")
            else:
                lines.append(_banking_error(result.error) or "انجام این کار با خطا روبه‌رو شد.")
        elif result.status == ToolResultStatus.COMPLETED:
            rendered_outcomes.append("processed_tool")
            lines.append("درخواست بررسی شد.")
    lines.extend(_banking_error(issue) or issue.message for issue in errors)
    rendered_outcomes.extend(issue.code for issue in errors)
    if outcomes or errors or native_call_count:
        if conversation and not lines and selection:
            reminder, selection_policy, _ = _answer_only(None, state, selection)
            if selection_policy == "trusted_selection_unprocessed":
                lines.append(reminder)
        message = "\n".join([*conversation, *lines]) or _PROCESSING_FAILURE
        policy = "backend_tool_response" if outcomes else "backend_validation_response" if errors else "no_tool_result"
        suppression = "native_calls_take_precedence" if native_call_count else "backend_result_takes_precedence"
    else:
        message, policy, suppression = _answer_only(answer, state, selection)
    if diagnostics is not None:
        diagnostics.update(
            applied_policy=policy, native_tool_call_count=native_call_count,
            rendered_outcomes=["conversation"] * len(conversation) + rendered_outcomes,
            model_text_disposition=("absent" if answer is None else "suppressed" if suppression else "accepted"),
            suppression_reason=suppression if answer is not None else None,
        )
    return AgentResponse(
        request_id=request_id, assistant_message_id=message_id,
        message=message,
        input_type="choice_or_text" if options else "text", options=options,
        error=errors[0] if errors else None,
    )
