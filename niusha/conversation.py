"""Sequential read-only dialogue with an explicit active task and pending queue."""
import re
from dataclasses import dataclass, field
from time import perf_counter
from uuid import uuid4

from tools.niusha_mvp.prepare import normalize

from .banking import BankingContext
from .contracts import BankingResult, NLUResult, TaskCandidate, TaskCandidate
from .inspection import entity_details, masked_text, task_details
from .mcp import BankingExecutor
from .nlu import InferenceUnavailable, InferenceWorker
from .parser import ORDINALS, ORDINAL_WORD, OUT_OF_SCOPE, RoutingError, parse_read_plan
from .transfer_dialogue import (AFFIRM, CANCEL, DENY, INLINE_DESTINATION, NEGATIVE_CORRECTION, NON_COMMAND, RESUME, SOCIAL, TRANSFER,
                                TRANSFER_QUESTION, CompletedRecipient, TransferDialogue, TransferState, clean,
                                TRANSFER_NO, is_transfer_command, is_transfer_correction, transfer_reply_key)

PERSIAN = str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬")


def money(irr: int) -> str:
    value, unit = (irr // 10, "تومان") if irr % 10 == 0 else (irr, "ریال")
    return f"{value:,}".translate(PERSIAN) + f" {unit}"


@dataclass
class TaskState:
    candidate: TaskCandidate
    status: str = "PENDING"
    version: int = 0
    result: BankingResult | None = None
    elapsed_ms: float | None = None
    used_selection: bool = False
    projected_source: str | None = None

    def update(self, status: str, result: BankingResult | None = None) -> None:
        self.status, self.result = status, result
        self.version += 1


@dataclass
class DialogueState:
    version: int = 0
    tasks: list[TaskState] = field(default_factory=list)
    cursor: int = 0
    analysis: NLUResult | None = None
    source_text: str = ""
    read_offer: bool = False
    read_needs_clarification: bool = False
    transfer: TransferState | None = None
    suspended_transfer: TransferState | None = None
    completed_recipient: CompletedRecipient | None = None
    detected_control: str | None = None
    current_flow: str = "READ"
    routing_issue: str | None = None

    @property
    def active(self) -> TaskState | None:
        return self.tasks[self.cursor] if self.cursor < len(self.tasks) else None

    def register(self, candidates: tuple[TaskCandidate, ...], *, needs_clarification: bool = False) -> None:
        self.tasks = [TaskState(c.model_copy(update={"candidate_id": str(uuid4())})) for c in candidates]
        self.cursor = 0
        self.read_needs_clarification = needs_clarification

    def remember_completed_recipient(self, context: BankingContext) -> None:
        if self.transfer:
            completed = CompletedRecipient.from_transfer(context, self.transfer)
            if completed:
                self.completed_recipient = completed


@dataclass
class TurnTrace:
    message: str
    start: float = field(default_factory=perf_counter)
    inference_ms: float | None = None
    parse_ms: float | None = None
    orchestration_start: float | None = None
    mcp_ms: float | None = None


class DialoguePolicy:
    def choice(self, text: str, active: TaskState) -> str | None:
        options = active.result.options if active.result else ()
        normalized = normalize(text)[0].strip(" .؟").removeprefix("همون ").removeprefix("همان ")
        scoped = re.fullmatch(rf"(?:موجودی\s+)?(کارت|حساب)\s+{ORDINAL_WORD}(?:\s+(?:رو|را)\s+بگو)?",
                              normalized)
        if scoped and active.candidate.expected_operation == "get_balance":
            kind = "card" if scoped[1] == "کارت" else "account"
            matching = [option for option in options if option.kind == kind]
            index = ORDINALS[scoped[2]] - 1
            return matching[index].reference if index < len(matching) else None
        ordinals = {"اول": 1, "اولی": 1, "دوم": 2, "دومی": 2, "سوم": 3, "سومی": 3}
        number = ordinals.get(normalized)
        if number is None and re.fullmatch(r"[1-9][0-9]?", normalized):
            number = int(normalized)
        if number is not None and number <= len(options):
            return options[number - 1].reference
        match = [r.reference for r in options if normalized in (r.display, r.display[-4:])]
        return match[0] if len(match) == 1 else None

    def render(self, state: DialogueState, style: str) -> str:
        parts = []
        formal = style == "formal"
        for task in state.tasks:
            result = task.result
            if not result:
                continue
            if task.status == "AWAITING_SELECTION":
                prompt = "لطفاً مورد موردنظر را انتخاب کنید." if formal else "کدوم کارت یا حساب رو می‌گی؟"
                parts.append(prompt + " " + "، ".join(
                    f"{str(i).translate(PERSIAN)}. {option.display}"
                    for i, option in enumerate(result.options, 1)))
            elif task.status == "FAILED":
                subject = "موجودی" if task.candidate.expected_operation == "get_balance" else "آخرین تراکنش"
                parts.append(f"دریافت {subject} در حال حاضر ممکن نیست.")
            elif task.candidate.expected_operation == "get_balance":
                kind = task.candidate.resource_kind
                prefix = ("موجودی شما" if formal else
                          {"card": "موجودی کارتت", "account": "موجودی حسابت"}.get(kind, "موجودی شما"))
                parts.append(f"{prefix} {money(result.balance_irr)} است.")
            elif result.transactions:
                record = result.transactions[0]
                status = {"SUCCEEDED": "انجام‌شده", "FAILED": "ناموفق",
                          "REJECTED": "ردشده", "CANCELLED": "لغوشده"}[record.status]
                prefix = "آخرین تراکنش شما" if formal else "آخرین تراکنشت"
                parts.append(f"{prefix} {money(record.amount_irr)} بوده ({status}).")
            else:
                parts.append("تراکنش اخیری برای این محدوده پیدا نشد.")
        return " ".join(parts)


class ConversationOrchestrator:
    def __init__(self, inference: InferenceWorker, banking: BankingExecutor):
        self.inference = inference
        self.banking = banking
        self.policy = DialoguePolicy()
        self.transfer_dialogue = TransferDialogue(banking, money)

    async def turn(self, text: str, state: DialogueState, context: BankingContext,
                   style: str, diagnostics: bool) -> dict:
        utterance = clean(text)
        trace = TurnTrace(masked_text(text) if diagnostics else "")
        state.detected_control = None
        if utterance in {"چرا", "برای چی", "خب بعدش چی", "بعدش چی"}:
            explained = self.explain(state)
            if explained:
                return self.response(state, "INFORMATION", explained, diagnostics, trace)
            return self.response(state, "INFORMATION", "به کدام درخواست اشاره می‌کنید؟", diagnostics, trace)
        state.routing_issue = None
        if TRANSFER_QUESTION.search(utterance):
            state.current_flow = "READ"
            state.analysis = None
            state.routing_issue = "BANKING_QUESTION"
            return self.response(state, "UNSUPPORTED",
                                 "پاسخ تأییدشده‌ای برای این پرسش در نسخهٔ فعلی در دسترس نیست.",
                                 diagnostics, trace)
        if state.transfer and state.transfer.expected in {"OTP", "DESTINATION"} and re.search(r"\d", trace.message):
            trace.message = re.sub(r"\d", "\u2022", trace.message)
        if state.suspended_transfer and state.active is None and utterance in RESUME:
            state.transfer, state.suspended_transfer = state.suspended_transfer, None
            state.current_flow = "TRANSFER"
            state.detected_control = "RESUME_TASK"
            state.analysis, state.source_text = state.transfer.model_analysis, state.transfer.source_text
            prompt = {"OTP": "رمز را در صندوق پیامک وارد کنید.", "CONFIRM": self.transfer_dialogue.summary(
                state.transfer.operation) if state.transfer.operation else "جزئیات انتقال را مشخص کنید."}
            return self.response(state, "CLARIFICATION_REQUIRED",
                                 prompt.get(state.transfer.expected, "جزئیات درخواستی انتقال را وارد کنید."),
                                 diagnostics, trace)
        active_transfer = state.transfer and (state.transfer.expected != "FINISHED" or utterance == "وضعیت انتقال" or utterance in CANCEL)
        if active_transfer and re.match(r"^(?:فعلا|فعلاً|اول)\s", utterance) and (
                "موجودی" in utterance or "تراکنش" in utterance) and not TRANSFER.search(utterance):
            state.suspended_transfer, state.transfer = state.transfer, None
            active_transfer = False
        if active_transfer:
            state.current_flow = "TRANSFER"
            trace.orchestration_start = perf_counter()
            reply_key = transfer_reply_key(text)
            correction = is_transfer_correction(utterance, state.transfer.expected)
            contextual_reply = (correction and (not TRANSFER.search(utterance) or NEGATIVE_CORRECTION.search(utterance))
                                or reply_key in TRANSFER_NO and state.transfer.expected in {"CONFIRM", "OTP"})
            if not contextual_reply and (TRANSFER.search(utterance) or NON_COMMAND.search(utterance)):
                return self.response(state, "CLARIFICATION_REQUIRED",
                                     "ابتدا انتقال جاری را کامل یا لغو کنید.",
                                     diagnostics, trace)
            message, outcome, sms, state.detected_control = await self.transfer_dialogue.turn(
                utterance, context, state.transfer, reply_key=reply_key)
            state.remember_completed_recipient(context)
            if outcome == "UNSUPPORTED":
                state.routing_issue = "BILL_PAYMENT" if "قبض" in utterance else "OUT_OF_SCOPE"
            response = self.response(state, outcome, message, diagnostics, trace)
            if sms:
                response["sms_event"] = sms
            return response
        if (not state.active and not state.suspended_transfer and is_transfer_command(utterance)
                and not OUT_OF_SCOPE.search(utterance)):
            state.current_flow = "TRANSFER"
            state.analysis = None
            state.source_text = trace.message
            try:
                state.analysis = await self.inference.infer(masked_text(text))
                trace.inference_ms = state.analysis.inference_ms
            except InferenceUnavailable:
                pass
            parsed_at = perf_counter()
            destinations = list(INLINE_DESTINATION.finditer(utterance))
            if len(destinations) > 1:
                state.transfer = None
                state.register(())
                return self.response(state, "CLARIFICATION_REQUIRED",
                                     "لطفاً برای هر انتقال فقط یک شماره کارت مقصد مشخص کنید.",
                                     diagnostics, trace)
            destination = destinations[0] if destinations else None
            state.transfer = self.transfer_dialogue.begin(utterance, destination=destination)
            state.transfer.model_analysis, state.transfer.source_text = state.analysis, trace.message
            trace.parse_ms = round((perf_counter() - parsed_at) * 1000, 3)
            trace.orchestration_start = perf_counter()
            state.register(())
            message, outcome = await self.transfer_dialogue.advance(
                context, state.transfer, state.completed_recipient,
                card_number=destination[1] if destination else None)
            return self.response(state, outcome, message, diagnostics, trace)
        state.current_flow = "READ"
        reference = None
        continuation = False
        if state.read_offer:
            if utterance in DENY | CANCEL:
                state.read_offer = False
                state.register(())
                state.detected_control = "DENY"
                return self.response(state, "CANCELLED", "باشه، بررسی را انجام نمی‌دهم.", diagnostics, trace)
            parts = re.split(r"[,،]\s*|\s+بعدش\s+|\s+بعد\s+", text, maxsplit=1)
            first = clean(parts[0])
            if first in AFFIRM or re.match(r"^(?:آره|بله|اوکی|باشه) همون تراکنش", first):
                state.detected_control = "AFFIRM"
                state.read_offer = False
                continuation = True
                if len(parts) == 2:
                    follow_text = re.sub(r"^(?:بعدش|بعد)\s+", "", parts[1])
                    projected = masked_text(follow_text) if diagnostics else ""
                    try:
                        follow = await self.inference.infer(follow_text)
                        plan = parse_read_plan(follow_text, follow)
                        appended = plan.tasks
                        state.read_needs_clarification |= plan.needs_clarification
                    except (RoutingError, InferenceUnavailable):
                        local = clean(follow_text)
                        if re.fullmatch(r"موجودی (?:کارتم|حسابم) (?:رو|را) (?:هم )?(?:بررسی کن|بگو)", local):
                            appended = (TaskCandidate(
                                candidate_id=str(uuid4()), intent="BALANCE_INQUIRY", task_type="BALANCE_INQUIRY",
                                expected_operation="get_balance", source_span=(0, len(follow_text)),
                                requested_order=1, resource_kind="card" if "کارتم" in local else "account"),)
                        else:
                            appended = ()
                            state.read_needs_clarification = True
                    for candidate in appended:
                        state.tasks.append(TaskState(candidate.model_copy(update={
                            "candidate_id": str(uuid4()), "requested_order": len(state.tasks) + 1,
                            "entity_ids": ()}), projected_source=projected))
            else:
                state.read_offer = False
        if utterance in AFFIRM | DENY | CANCEL and not continuation and not state.active:
            state.detected_control = "AFFIRM" if utterance in AFFIRM else "DENY" if utterance in DENY else "CANCEL_TASK"
            return self.response(state, "CLARIFICATION_REQUIRED", "کدام درخواست بانکی را مدنظر دارید؟", diagnostics, trace)
        if state.active and state.active.status == "AWAITING_SELECTION":
            trace.orchestration_start = perf_counter()
            if normalize(text)[0].strip(" .؟") in {"لغو", "بی‌خیال", "ولش کن"}:
                state.active.update("CANCELLED")
                for task in state.tasks[state.cursor + 1:]:
                    task.update("CANCELLED")
                state.cursor = len(state.tasks)
                return self.response(state, "CANCELLED", "درخواست جاری لغو شد.", diagnostics, trace)
            reference = self.policy.choice(text, state.active)
            if reference:
                state.detected_control = "PROVIDE_INFORMATION"
            if not reference:
                return self.response(state, "CLARIFICATION_REQUIRED", self.policy.render(state, style),
                                     diagnostics, trace)
        elif not continuation:
            state.analysis = None
            state.source_text = trace.message
            state.register(())
            if utterance in SOCIAL or utterance == "سلام":
                greeting = utterance == "سلام"
                state.detected_control = "GREETING" if greeting else "GRATITUDE"
                reply = "سلام، چطور می‌تونم کمکت کنم؟" if greeting else "خواهش می‌کنم."
                return self.response(state, "INFORMATION", reply, diagnostics, trace)
            try:
                state.analysis = await self.inference.infer(text)
                trace.inference_ms = state.analysis.inference_ms
                parse_start = perf_counter()
                try:
                    plan = parse_read_plan(text, state.analysis)
                finally:
                    trace.parse_ms = round((perf_counter() - parse_start) * 1000, 3)
                trace.orchestration_start = perf_counter()
                candidates = plan.tasks
                state.register(candidates, needs_clarification=plan.needs_clarification)
                if len(candidates) == 1 and candidates[0].expected_operation == "get_recent_transactions" and not (
                        plan.needs_clarification or
                        state.suspended_transfer or "مبلغ" in utterance or "حساب" in utterance or "کارت" in utterance):
                    state.read_offer = True
                    return self.response(state, "OFFER", "می‌تونم آخرین تراکنش شما رو بررسی کنم. مایل هستید؟", diagnostics, trace)
            except RoutingError as error:
                if error.outcome == "COLLECTIVE_BALANCE":
                    state.routing_issue = error.outcome
                    return self.response(state, "CLARIFICATION_REQUIRED",
                                         "موجودی همهٔ منابع با هم در دسترس نیست. لطفاً یک حساب یا کارت مشخص کنید.",
                                         diagnostics, trace)
                # A narrow textual match may offer a read, but the read still requires acceptance.
                if error.outcome == "CLARIFICATION_REQUIRED" and re.fullmatch(
                    r"آخرین تراکنشم? (?:رو|را) بگو", utterance
                ):
                    state.register((TaskCandidate(
                        candidate_id="history-offer", intent="ACCOUNT_CARD_INQUIRY",
                        task_type="RECENT_TRANSACTION_INQUIRY", expected_operation="get_recent_transactions",
                        source_span=(0, len(text)), requested_order=1,
                    ),))
                    state.read_offer = True
                    return self.response(state, "OFFER", "می‌تونم آخرین تراکنش شما رو بررسی کنم. مایل هستید؟",
                                         diagnostics, trace)
                messages = {"UNSUPPORTED": "این درخواست در جریان فعلی پشتیبانی نمی‌شود.",
                            "CLARIFICATION_REQUIRED": "متوجه نشدم. لطفاً درخواست موجودی و آخرین تراکنش را روشن‌تر بگویید.",
                            "UNAVAILABLE": "پردازش درخواست در حال حاضر ممکن نیست."}
                state.routing_issue = ("BILL_PAYMENT" if "قبض" in utterance
                                       else "OUT_OF_SCOPE" if OUT_OF_SCOPE.search(utterance)
                                       else "UNSAFE_CONTEXT" if NON_COMMAND.search(utterance)
                                       else error.outcome)
                return self.response(state, error.outcome, messages[error.outcome], diagnostics, trace)
            except InferenceUnavailable:
                state.routing_issue = "UNAVAILABLE"
                return self.response(state, "UNAVAILABLE", "پردازش درخواست در حال حاضر ممکن نیست.",
                                     diagnostics, trace)
        if trace.orchestration_start is None:
            trace.orchestration_start = perf_counter()
        while state.active:
            task = state.active
            task.update("ACTIVE")
            task.used_selection = reference is not None
            banking_start = perf_counter()
            result = await self.banking.execute(context, task.candidate, reference)
            task.elapsed_ms = round((perf_counter() - banking_start) * 1000, 3)
            trace.mcp_ms = (trace.mcp_ms or 0) + task.elapsed_ms
            reference = None
            if result.status == "CLARIFY" and result.options:
                task.update("AWAITING_SELECTION", result)
                return self.response(state, "CLARIFICATION_REQUIRED", self.policy.render(state, style),
                                     diagnostics, trace)
            task.update("COMPLETED" if result.status == "OK" else "FAILED", result)
            state.cursor += 1
        failures = sum(task.status == "FAILED" for task in state.tasks)
        outcome = ("RESULT" if not failures else "UNAVAILABLE" if failures == len(state.tasks)
                   else "PARTIAL_RESULT")
        message = self.policy.render(state, style)
        if state.read_needs_clarification:
            if outcome == "RESULT":
                outcome = "PARTIAL_RESULT"
            message += " لطفاً بخش اجرا‌نشدهٔ درخواست را روشن‌تر بیان کنید."
        return self.response(state, outcome, message, diagnostics, trace)

    @staticmethod
    def explain(state: DialogueState) -> str | None:
        reasons = {
            "BILL_PAYMENT": "پرداخت قبض در نسخهٔ فعلی نیوشا پشتیبانی نمی‌شود. می‌توانم در استعلام موجودی، سوابق تراکنش یا انتقال آزمایشی کمک کنم.",
            "OUT_OF_SCOPE": "در این نسخه فقط عملیات بانکی آزمایشیِ پشتیبانی‌شده در دسترس است؛ این خدمت در محدودهٔ فعلی نیست.",
            "UNSAFE_CONTEXT": "متن را به‌عنوان دستور قطعی بانکی تشخیص ندادم؛ درخواست را مستقیم بیان کنید.",
            "UNSUPPORTED": "در متن، درخواست روشن برای هیچ‌یک از خدمات پشتیبانی‌شده پیدا نشد.",
            "CLARIFICATION_REQUIRED": "نوع یا جزئیات درخواست برای انتخاب یک خدمت بانکی روشن نبود.",
            "UNAVAILABLE": "سرویس تحلیل یا خواندن داده در آن نوبت پاسخ معتبر نداد.",
        }
        if state.routing_issue:
            return reasons.get(state.routing_issue)
        transfer = state.transfer
        if transfer and transfer.expected != "FINISHED":
            issue = {
                "INSUFFICIENT_FUNDS": "موجودی کارت مبدأ کافی نیست؛ مبلغ یا کارت مبدأ را عوض کنید.",
                "SAME_ACCOUNT": "کارت مبدأ و مقصد به یک حساب متصل‌اند؛ مقصد دیگری انتخاب کنید.",
                "INELIGIBLE_RESOURCE": "مبدأ یا مقصد برای این انتقال مجاز نیست؛ اطلاعات کارت را بررسی کنید.",
            }.get(transfer.preparation_issue)
            if issue:
                return issue
            return {
                "AMOUNT": "برای آماده‌سازی انتقال به مبلغ دقیق و واحد ریال یا تومان نیاز دارم.",
                "DESTINATION": "گیرندهٔ قطعی پیدا نشد؛ شمارهٔ کارت مقصد را وارد کنید.",
                "RECIPIENT_SELECTION": "بیش از یک گیرنده با این نام پیدا شد؛ یکی از گزینه‌ها را انتخاب کنید.",
                "SOURCE": "منبع وجه هنوز مشخص نیست؛ مبدأ را از گزینه‌ها انتخاب کنید.",
                "CONFIRM": "انتقال آماده است؛ جزئیات را بررسی کنید و در صورت موافقت بگویید «آره» یا «تأیید می‌کنم».",
                "OTP": "پس از تأیید، باید رمز همین انتقال را در صندوق پیامک وارد کنید.",
                "STATUS": "نتیجه هنوز قطعی نیست؛ برای بررسی بگویید «وضعیت انتقال».",
                "CORRECT": "انتقال آماده نشد؛ جزئیات مبلغ، مبدأ یا مقصد را بررسی کنید.",
            }.get(transfer.expected)
        if state.read_offer:
            return "برای خواندن آخرین تراکنش منتظر پذیرش شما هستم."
        if state.active and state.active.status == "AWAITING_SELECTION":
            return "بیش از یک منبع بانکی ممکن است؛ یکی از گزینه‌ها را انتخاب کنید."
        return None

    def response(self, state: DialogueState, outcome: str, message: str,
                 diagnostics: bool, trace: TurnTrace) -> dict:
        state.version += 1
        payload = {"message": message, "response_type": outcome, "state_version": state.version}
        if diagnostics:
            analysis = state.analysis
            end = perf_counter()
            payload["diagnostics"] = {
                "original_message": trace.message,
                "analysis_message": state.source_text,
                "analysis_reused": analysis is not None and (trace.inference_ms is None or state.source_text != trace.message),
                "intent_labels": analysis.predicted_capabilities if analysis else (),
                "primary_intent": max(analysis.predicted_capabilities,
                                      key=lambda label: analysis.intent_scores.get(label, float("-inf")),
                                      default=None) if analysis else None,
                "intent_scores": analysis.intent_scores if analysis else {},
                "intent_logits": analysis.intent_logits if analysis else None,
                "intent_thresholds": analysis.intent_thresholds if analysis else None,
                "entities": entity_details(analysis, state.source_text) if analysis else [],
                "model_identifier": analysis.model_identifier if analysis else None,
                "model_revision": analysis.model_revision if analysis else None,
                "task_parser_ms": trace.parse_ms,
                "inference_ms": trace.inference_ms,
                "orchestration_ms": round((end - trace.orchestration_start) * 1000, 3)
                if trace.orchestration_start is not None else None,
                "mcp_ms": round(trace.mcp_ms, 3) if trace.mcp_ms is not None else None,
                "turn_ms": round((end - trace.start) * 1000, 3),
                "tasks": ([self.transfer_task_details(state.transfer)] if state.transfer and state.current_flow == "TRANSFER" else
                          [task_details(task, state.source_text if task.projected_source is None
                                        else task.projected_source) for task in state.tasks]),
                "operation": self.operation_details(state),
                "routing_issue": state.routing_issue,
                "dialogue_context": {
                    "control": state.detected_control,
                    "selected_capability": (state.transfer.method + "_TRANSFER"
                                            if state.transfer and state.transfer.expected != "FINISHED"
                                            else state.active.candidate.intent if state.active else None),
                    "active_task": str(state.transfer.task_id) if state.transfer and state.transfer.expected != "FINISHED"
                    else state.active.candidate.candidate_id if state.active else None,
                    "expected": state.transfer.expected if state.transfer and state.transfer.expected != "FINISHED"
                    else "READ_OFFER" if state.read_offer else "RESOURCE_SELECTION" if state.active else None,
                    "pending_tasks": [task.candidate.candidate_id for task in state.tasks if task.status == "PENDING"],
                    "suspended_tasks": [str(state.suspended_transfer.task_id)] if state.suspended_transfer else [],
                },
            }
        return payload


    @staticmethod
    def operation_details(state: DialogueState) -> dict | None:
        if state.current_flow != "TRANSFER" or not state.transfer or not state.transfer.operation:
            return None
        operation = dict(state.transfer.operation)
        status = operation.get("status")
        operation["validation_status"] = "VALIDATED" if status in {"PREPARED", "CONFIRMED", "AUTHORIZED", "SUCCEEDED"} else None
        operation["confirmation_status"] = "CONFIRMED" if status in {"CONFIRMED", "AUTHORIZED", "SUCCEEDED"} else None
        operation["otp_status"] = "VERIFIED" if status in {"AUTHORIZED", "SUCCEEDED"} else None
        operation["execution_status"] = status
        return operation


    @staticmethod
    def transfer_task_details(transfer: TransferState) -> dict:
        operation, recipient = transfer.operation or {}, transfer.recipient or {}
        stage = transfer.expected
        status = {
            "CONFIRM": "AWAITING_CONFIRMATION", "OTP": "AWAITING_OTP",
            "STATUS": "UNCERTAIN", "FINISHED": {"SUCCEEDED": "COMPLETED"}.get(
                operation.get("status"), operation.get("status") or "CANCELLED"),
        }.get(stage, "AWAITING_SELECTION")
        capability = transfer.method + "_TRANSFER"
        source = transfer.source_text
        resolution = None
        if transfer.source_mask or recipient or transfer.options:
            resolution = {
                "status": "RESOLVED" if transfer.source_mask and recipient else "UNRESOLVED",
                "source": "BANKING_MCP",
                "display": transfer.source_mask,
                "destination_display": recipient.get("mask"),
                "recipient_display": recipient.get("name"),
                "ownership_validation": "VALIDATED" if transfer.source_mask else None,
                "options": [item["mask"] for item in transfer.options]
                if stage in {"SOURCE", "RECIPIENT_SELECTION"} else [],
            }
        return {
            "candidate": {
                "candidate_id": str(transfer.task_id), "intent": capability, "task_type": capability,
                "expected_operation": "execute_transfer", "source_span": [0, len(source)] if source else None,
                "requested_order": 1,
                "entity_ids": [entity.entity_id for entity in transfer.model_analysis.entities]
                if transfer.model_analysis else [],
                "depends_on": [],
            },
            "source_text": source or None, "status": status, "version": transfer.revision,
            "mcp_ms": None, "resolution": resolution,
            "result": {"status": operation["status"]} if operation else None,
        }
