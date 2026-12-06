"""Conservative deterministic response rendering."""

import re

from .banking import ExecutionStatus, transfer_source_type
from .contracts import AgentResponse
from .intelligence import UNSUPPORTED_REQUEST_ANSWER
from .persian_text import eligible_reference_text, reference_key
from .reference_resolution import generic_source_type, recipient_name_and_qualifier
from .state import BalanceTaskData, TaskStatus, TransferTaskData
from .tools import BalanceResultData, LoanInquiryResultData, ToolResultStatus
from .transfer_method_evidence import METHOD_LABELS, METHOD_REAFFIRMATION_REQUIRED


QUESTIONS = {
    "amount": "مبلغ دقیق چقدر است؟", "recipient": "برای چه کسی انتقال دهم؟",
    "transfer_method": "با چه روشی؟", "source": "از کدام حساب یا کارت؟",
    "source_reference": "از کدام حساب یا کارت؟", "loan_reference": "کدام وام؟",
    "installment_reference": "کدام قسط؟",
    "query_type": "می‌خواهید تعداد وام‌ها، بدهی باقی‌مانده یا وضعیت اقساط را بدانید؟",
}
_CONVERSATION_BREAK = re.compile(r"[.!؟?!،,؛:\n😊🙂👋🙏🌷]+")
_SOCIAL_CLAUSE = re.compile(
    r"(?:سلام|درود)(?: بر شما| دوست عزیز| چطوری| چطورید| خوبی| خوبید| وقت بخیر)?|"
    r"(?:صبح|ظهر|عصر|شب|وقت)(?: شما|تون)? بخیر|"
    r"خدا ?حافظ|خدا ?نگهدار|به امید دیدار|تا بعد|"
    r"(?:خیلی )?(?:ممنون|مرسی|سپاس|متشکرم|ممنونم|سپاسگزارم)(?: از (?:شما|کمکتون|کمک شما))?|"
    r"(?:خیلی )?لطف (?:کردید|کردی|دارید)|"
    r"چطور(?:ی|ید| هستی| هستید)|حالت(?:ون)? چطوره|خوب(?:ی|ید|م| هستم)|شما چطور|"
    r"خواهش می ?کنم|خوش اومدید|خوش آمدید|(?:روز|شب|وقت)(?:تون| شما)? (?:خوش|به خیر)|"
    r"روز خوبی داشته باش(?:ی|ید)"
)
_HELP_OFFER = re.compile(
    r"(?:چطور|چگونه) می ?(?:تونم|توانم)(?: به شما)? کمک(?:تون)? کنم|"
    r"(?:در چه زمینه ای|چه کمکی) می ?(?:تونم|توانم) (?:به شما )?(?:کمک کنم|انجام بدم)|"
    r"(?:من )?نیوشا هستم|(?:من )?دستیار (?:هوشمند )?بانکی (?:هستم|شما هستم)"
)
_CAPABILITY_QUESTION = re.compile(
    r"(?:چه کار(?:هایی| هایی| های)?|چه خدماتی) (?:می ?(?:تونی|تونید|توانی|توانید) "
    r"(?:انجام بدی|انجام بدید|انجام بدهی|انجام دهید|ارائه بدی|ارائه دهید)|انجام می ?(?:دی|دید|دهید)|"
    r"(?:داری|دارید))|(?:تو |شما )?(?:کیستی|کی هستی|کی هستید|چه کمکی می ?تونی بکنی)"
)
_CAPABILITY_ITEM = (
    r"(?:استعلام|بررسی|اعلام) موجودی(?: حساب(?: یا کارت)?| کارت)?|"
    r"(?:استعلام|بررسی|نمایش) (?:وام(?: ها)?|اقساط|بدهی وام(?: ها)?|وضعیت اقساط)|"
    r"انتقال (?:وجه|پول)|پرداخت قسط|پرداخت اقساط"
)
_CAPABILITY_OFFER = re.compile(
    rf"(?:من )?می ?(?:تونم|توانم) (?:در |برای )?(?:{_CAPABILITY_ITEM})"
    rf"(?: و (?:{_CAPABILITY_ITEM}))* (?:کمک(?:تون)? کنم|به شما کمک کنم)|"
    r"(?:من )?می ?(?:تونم|توانم) (?:موجودی (?:حساب|کارت) را (?:استعلام|بررسی|اعلام) کنم|"
    r"(?:وضعیت اقساط|بدهی وام) را (?:بررسی|نمایش) (?:کنم|دهم))"
)
# This heuristic explains rejected claims. Acceptance always requires the positive clause policy.
_BANKING_ASSERTION = re.compile(
    r"(?:انجام|پرداخت|واریز|منتقل|لغو|تایید|تأیید|ثبت) (?:شد|شده|کردم)|"
    r"شماره پیگیری|رسید|(?:ریال|تومان|تومن)|"
    r"(?:موجودی|مانده|وام|قسط|حساب|کارت|گیرنده|بدهی|تراکنش|انتقال|مجوز|تایید|تأیید)"
    r".*(?:است|هست|دارد|دارید|ندارید|ندارد|موفق|ناموفق|متعلق|مال|شماست)"
)
_PROCESSING_FAILURE = "متأسفانه نتوانستم درخواست شما را پردازش کنم."
_BANKING_ERRORS = {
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
}


def _banking_error(error):
    if error.code == "TRANSFER_LIMIT":
        limit = error.transfer_limit_rial
        message = f"سقف این روش انتقال {limit:,} ریال است." if limit is not None else "مبلغ از سقف این روش بیشتر است."
        return message + " لطفاً مبلغ یا روش انتقال را اصلاح کنید."
    return _BANKING_ERRORS.get(error.code)


def _transfer_source_prompt(task, pending):
    method = task.data.transfer_method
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
    data = task.data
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
    if reason == "DESTINATION_VALIDATION_UNAVAILABLE":
        return "شناسهٔ آزمایشی فقط در همین درخواست نگه داشته شد. اعتبارسنجی یا انتقال به مقصد ثبت‌نشده در این مرحله در دسترس نیست."
    collection = task.data.destination_collection
    if collection is None:
        if reason == "INVALID_DESTINATION_DETAILS":
            return "مرجع مقصد قابل استفاده نیست. لطفاً نام گیرنده یا مرجع ثبت‌شدهٔ او را مشخص کنید."
        return QUESTIONS["recipient"]
    prompt = {
        "card": "لطفاً برای شماره کارت مقصد فقط شناسهٔ آزمایشی مانند SYN-DEST-CARD-0001 وارد کنید.",
        "account": "لطفاً برای شماره حساب مقصد فقط شناسهٔ آزمایشی مانند SYN-DEST-ACCOUNT-0001 وارد کنید.",
    }.get(collection.qualifier, "لطفاً نوع مقصد و شناسهٔ آزمایشی کارت یا حساب مقصد را وارد کنید.")
    if reason == "INVALID_DESTINATION_DETAILS":
        return "شناسهٔ مقصد معتبر یا با نوع مقصد سازگار نیست. " + prompt
    evidence = task.evidence.get("recipient")
    if evidence and evidence.value == task.data.recipient:
        name, _ = recipient_name_and_qualifier(evidence.value)
        if eligible_reference_text(name):
            return f"{name} در فهرست گیرندگان ثبت‌شده شما پیدا نشد. {prompt}"
    return "گیرنده در فهرست گیرندگان ثبت‌شده شما پیدا نشد. " + prompt


def _conversation_clauses(text, *, limit):
    if not text or len(text) > limit:
        return ()
    clauses = tuple(key for part in _CONVERSATION_BREAK.split(text) if (key := reference_key(part)))
    return clauses if len(clauses) <= 6 else ()


def _natural_conversation(user_request, answer):
    request = _conversation_clauses(user_request, limit=160)
    reply = _conversation_clauses(answer, limit=320)
    if not request or not reply:
        return False
    capability_question = any(_CAPABILITY_QUESTION.fullmatch(part) for part in request)
    if not all(_SOCIAL_CLAUSE.fullmatch(part) or _CAPABILITY_QUESTION.fullmatch(part) for part in request):
        return False
    return all(
        _SOCIAL_CLAUSE.fullmatch(part) or _HELP_OFFER.fullmatch(part)
        or (capability_question and _CAPABILITY_OFFER.fullmatch(part))
        for part in reply
    )


def _answer_only(answer, state, selection, user_request):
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
    if _natural_conversation(user_request, answer):
        return answer, "natural_conversation", None
    unverified = bool(_BANKING_ASSERTION.search(reference_key(text[:320])))
    reason = "unverified_banking_answer" if unverified else "unrecognized_answer_only" if text else "empty_answer_only"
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
    return _PROCESSING_FAILURE, "unverified_banking_answer" if unverified else "unusable_answer_only", reason


_FA_DIGITS = str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬")


def _balance_response(data):
    if data.query_type not in {"TOTAL", "LIST"}:
        return f"موجودی {data.source_label}: {data.balance_rial:,} ریال."
    rial = lambda amount: f"{amount:,}".translate(_FA_DIGITS) + " ریال"
    total = f"مجموع موجودی: {rial(data.balance_rial)}."
    if data.query_type == "TOTAL":
        count = str(data.resource_count).translate(_FA_DIGITS)
        label = data.source_label
        total = f"مجموع موجودی {count} {label} قابل‌استعلام شما: {rial(data.balance_rial)}."
    lines = [f"{item.label}: {rial(item.balance_rial)}" for item in data.items]
    lines.append(total)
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
        return f"عملیات در شبیه‌ساز انجام شد. شماره پیگیری: {execution.transaction_id}"
    args = operation.arguments
    fee = operation.fee_rial
    if args.tool == "money_transfer":
        heading = "انتقال وجه در شبیه‌ساز با موفقیت انجام شد."
        method = METHOD_LABELS.get(args.method, "انتقال وجه")
    else:
        heading = "پرداخت قسط در شبیه‌ساز با موفقیت انجام شد."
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
                    native_call_count=0, diagnostics=None, user_request=None):
    lines = []
    options = []
    rendered_outcomes = []
    distinguish_tasks = sum(bool(item.prepared_summary or item.result.required_inputs) for item in outcomes) > 1
    for workflow in outcomes:
        result = workflow.result
        prefix = f"کار {result.task_id} · " if distinguish_tasks and result.task_id else ""
        data = result.data
        balance = data if isinstance(data, BalanceResultData) else getattr(data, "balance", None)
        inquiry = data if isinstance(data, LoanInquiryResultData) else getattr(data, "loan_inquiry", None)
        execution = getattr(data, "execution", None)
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
        elif result.required_inputs:
            rendered_outcomes.extend(pending.reason for pending in result.required_inputs)
            for pending in result.required_inputs:
                task = workflow.proposed_task
                if pending.field == "source_reference" and task and isinstance(task.data, BalanceTaskData):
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
        elif inquiry is not None:
            rendered_outcomes.append("verified_loan_inquiry")
            lines.append(_loan_inquiry_response(inquiry))
        elif result.status == ToolResultStatus.CANCELLED:
            rendered_outcomes.append("cancelled_task")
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
        message = "\n".join(lines) or _PROCESSING_FAILURE
        policy = "backend_tool_response" if outcomes else "backend_validation_response" if errors else "no_tool_result"
        suppression = "native_calls_take_precedence" if native_call_count else "backend_result_takes_precedence"
    else:
        message, policy, suppression = _answer_only(answer, state, selection, user_request)
    if diagnostics is not None:
        diagnostics.update(
            applied_policy=policy, native_tool_call_count=native_call_count, rendered_outcomes=rendered_outcomes,
            model_text_disposition=("absent" if answer is None else "suppressed" if suppression else "accepted"),
            suppression_reason=suppression if answer is not None else None,
        )
    return AgentResponse(
        request_id=request_id, assistant_message_id=message_id,
        message=message,
        input_type="choice_or_text" if options else "text", options=options,
        error=errors[0] if errors else None,
    )
