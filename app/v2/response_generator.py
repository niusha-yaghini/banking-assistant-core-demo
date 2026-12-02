"""Conservative deterministic response rendering."""

from .banking import ExecutionStatus
from .contracts import AgentResponse
from .tools import BalanceResultData, ToolResultStatus


QUESTIONS = {
    "amount": "مبلغ دقیق چقدر است؟", "recipient": "برای چه کسی؟",
    "transfer_method": "با چه روشی؟", "source": "از کدام حساب یا کارت؟",
    "source_reference": "از کدام حساب یا کارت؟", "loan_reference": "کدام وام؟",
    "installment_reference": "کدام قسط؟",
}
METHOD_LABELS = {
    "CARD_TO_CARD": "کارت‌به‌کارت", "PAYA": "پایا", "SATNA": "ساتنا",
    "INTERNAL_TRANSFER": "انتقال داخلی",
}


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
            method = METHOD_LABELS.get(getattr(args, "method", None), "پرداخت قسط")
            lines.append(f"{prefix}از {summary.source_label} به {summary.destination_label}، مبلغ "
                         f"{args.amount_rial:,} ریال، روش {method}، کارمزد {fee:,} ریال، "
                         f"برداشت کل {args.amount_rial + fee:,} ریال. تأیید می‌کنید؟")
        elif result.required_inputs:
            for pending in result.required_inputs:
                lines.append(prefix + QUESTIONS.get(pending.field, "اطلاعات این کار را مشخص کنید."))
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
