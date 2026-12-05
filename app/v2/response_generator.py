"""Conservative deterministic response rendering."""

from .banking import ExecutionStatus
from .contracts import AgentResponse
from .persian_text import eligible_reference_text, reference_key
from .reference_resolution import generic_source_type
from .state import BalanceTaskData
from .tools import BalanceResultData, ToolResultStatus
from .transfer_method_evidence import METHOD_LABELS, METHOD_REAFFIRMATION_REQUIRED


QUESTIONS = {
    "amount": "مبلغ دقیق چقدر است؟", "recipient": "برای چه کسی؟",
    "transfer_method": "با چه روشی؟", "source": "از کدام حساب یا کارت؟",
    "source_reference": "از کدام حساب یا کارت؟", "loan_reference": "کدام وام؟",
    "installment_reference": "کدام قسط؟",
}


def _balance_source_prompt(task, pending):
    data = task.data
    source_type = data.source_type or generic_source_type(data.source_reference)
    noun = {"account": "حساب", "card": "کارت"}.get(source_type)
    if pending.reason == "AMBIGUOUS_REFERENCE":
        if pending.options:
            return "کدام‌یک از گزینه‌های مطابق را در نظر دارید؟"
        return "چند مرجع مطابق پیدا شد. مرجع موردنظر را دقیق‌تر مشخص کنید."
    if pending.reason == "NO_MATCH":
        evidence = task.evidence.get("source_reference")
        if evidence is not None and evidence.value == data.source_reference:
            qualifier = reference_key(evidence.value).partition(" ")[0]
            if noun is None and qualifier in {"حساب", "کارت"}:
                noun = qualifier
            if noun:
                reference = evidence.value if eligible_reference_text(evidence.value) else f"{noun} واردشده"
                return f"{reference} در {noun}‌های ثبت‌شده شما پیدا نشد."
            return "مرجع واردشده در حساب‌ها یا کارت‌های ثبت‌شده شما پیدا نشد."
    return f"موجودی کدام {noun} را می‌خواهید؟" if noun else QUESTIONS["source_reference"]


def render_response(request_id, message_id, outcomes, errors, answer=None):
    lines = []
    options = []
    distinguish_tasks = sum(bool(item.prepared_summary or item.result.required_inputs) for item in outcomes) > 1
    for workflow in outcomes:
        result = workflow.result
        prefix = f"کار {result.task_id} · " if distinguish_tasks and result.task_id else ""
        data = result.data
        balance = data if isinstance(data, BalanceResultData) else getattr(data, "balance", None)
        execution = getattr(data, "execution", None)
        summary = workflow.prepared_summary
        if summary is not None:
            args = summary.operation.arguments
            fee = summary.operation.fee_rial
            rail = getattr(args, "method", None)
            method = "کارت‌به‌کارت" if rail == "CARD_TO_CARD" else METHOD_LABELS.get(rail, "پرداخت قسط")
            lines.append(f"{prefix}از {summary.source_label} به {summary.destination_label}، مبلغ "
                         f"{args.amount_rial:,} ریال، روش {method}، کارمزد {fee:,} ریال، "
                         f"برداشت کل {args.amount_rial + fee:,} ریال. تأیید می‌کنید؟")
        elif result.required_inputs:
            for pending in result.required_inputs:
                task = workflow.proposed_task
                if pending.field == "source_reference" and task and isinstance(task.data, BalanceTaskData):
                    question = _balance_source_prompt(task, pending)
                elif pending.reason == METHOD_REAFFIRMATION_REQUIRED:
                    question = "روش ثبت‌شدهٔ انتقال را دوباره مشخص کنید، یا صریح بگویید به چه روشی تغییر کند."
                else:
                    question = QUESTIONS.get(pending.field, "اطلاعات این کار را مشخص کنید.")
                lines.append(prefix + question)
                options.extend(option.model_copy(update={"task_id": result.task_id}) for option in pending.options)
        elif execution is not None and execution.status == ExecutionStatus.SUCCEEDED:
            lines.append(f"عملیات در شبیه‌ساز انجام شد. شماره پیگیری: {execution.transaction_id}")
        elif execution is not None and execution.status in (ExecutionStatus.UNKNOWN, ExecutionStatus.PENDING):
            lines.append("نتیجه عملیات هنوز مشخص نیست و باید بررسی شود.")
        elif balance is not None:
            lines.append(f"موجودی {balance.source_label}: {balance.balance_rial:,} ریال.")
        elif result.status == ToolResultStatus.CANCELLED:
            lines.append("کار لغو شد.")
        elif result.error is not None:
            if any(item.status == "INELIGIBLE_REFERENCE" for item in workflow.reference_resolutions):
                lines.append("این حساب یا کارت برای استعلام موجودی در دسترس نیست.")
            else:
                lines.append("انجام این کار با خطا روبه‌رو شد.")
        elif result.status == ToolResultStatus.COMPLETED:
            lines.append("درخواست بررسی شد.")
    lines.extend(issue.message for issue in errors)
    # Default answer-only policy admits bounded conversational replies.
    safe_answer = answer.strip() if answer and answer.strip() in {"سلام", "سلام!", "خوش آمدید.", "خداحافظ."} else None
    return AgentResponse(
        request_id=request_id, assistant_message_id=message_id,
        message="\n".join(lines) or safe_answer or "چطور می‌توانم کمک کنم؟",
        input_type="choice_or_text" if options else "text", options=options,
        error=errors[0] if errors else None,
    )
