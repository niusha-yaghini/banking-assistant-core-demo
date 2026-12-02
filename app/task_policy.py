"""Backend-owned semantic requirements and task transitions."""

import re
from uuid import uuid4

from pydantic import TypeAdapter

from .contracts import (
    AskClarification, AskConfirmation, AskCorrection, CancelDecision, CancelTask, ChoiceReply, ClarificationTarget, ConfirmTask,
    EntityEvidence, ExecuteSimulation, ExplicitConfirmationClarification, InstallmentPaymentSlots,
    MoneyTransferSlots, NoChange, PlannerOutput,
    ReplyOption, SelectTool, SimplifiedTransferSlots, SlotName, SocialResponse, State, Task, TaskReferenceClarification,
    TaskSlots, ToolName, TransferMethod,
    UnsupportedRequest, UpdateTask,
)
from .amount_policy import LITERAL, SCALES, UNITS, interpret_amount, scale_choice, whole_amount_mention


REQUIRED_SLOTS: dict[ToolName, tuple[SlotName, ...]] = {
    "balance": ("source_type", "source_reference"),
    "installment_payment": ("loan_reference",),
    "money_transfer": ("amount", "transfer_method"),
}
TRANSFER_DESTINATION: dict[str, SlotName] = {
    "card": "destination_reference", "account": "destination_reference", "recipient": "recipient_name",
}
TRANSFER_METHOD_LABELS: dict[TransferMethod, str] = {
    "CARD_TO_CARD": "کارت به کارت", "PAYA": "پایا", "SATNA": "ساتنا", "INTERNAL_TRANSFER": "انتقال داخلی",
}
TRANSFER_METHOD_QUESTION = "از چه روشی می‌خواهید انتقال وجه انجام شود؟"
_METHOD_PATTERNS: dict[TransferMethod, str] = {
    "CARD_TO_CARD": r"کارت[\s\u200c-]*به[\s\u200c-]*کارت",
    "PAYA": r"پایا",
    "SATNA": r"ساتنا",
    "INTERNAL_TRANSFER": r"انتقال[\s\u200c-]+داخل[یي]",
}
_METHOD_NON_SELECTION = re.compile(
    r"""[؟?"'«»“”‘’؛;]|(?:^|\s)(?:نه|اگر|اگه|شاید|مثلاً|مثلا|فرض|بدون|درباره|درمورد|در\s+مورد|در\s+صورت|"""
    r"""یعنی|چیه|چیست|چطور|چرا|مگه|یا|ولی|اما|اسم|گفت|گفتی|گفتم|عکس|پیام|ایمیل|مدرک|"""
    r"""به[ \u200c]+جای|نمی[\w\u200c]*|نکن\w*|نده\w*|نفرست\w*|"""
    r"""نزن\w*|نباش\w*|نش[وود]\w*)(?=\s|[،,.!]|$)"""
)
_TRANSFER_COMMAND_WORDS = r"(?:بفرست|بزن|منتقل کن|انتقال بده|واریز کن|انجام بده)"
_TRANSFER_COMMAND = _TRANSFER_COMMAND_WORDS + r"\s*$"
_RECOVERY_COMMAND = r"(?<![\w\u200c])" + _TRANSFER_COMMAND_WORDS
_DESTINATION_INTRO = r"[ \t]+(?:به|برای|واسه)[ \t]+(?:(?:کارت|حساب)[ \t]+)?"
_DESTINATION_REFERENCE = re.compile(r"[\w\u200c-]+(?:[ \t]+[\w\u200c-]+)*")


def _method_mentions(message: str) -> dict[TransferMethod, str]:
    return {key: match.group() for key, pattern in _METHOD_PATTERNS.items()
            if (match := re.search(r"(?<!\w)(?:" + pattern + r")(?!\w)", message))}


def transfer_method_evidence(method: TransferMethod, message: str) -> str:
    matches = _method_mentions(message)
    if len(matches) > 1:
        raise TaskProposalError("The message names conflicting transfer methods.", "conflicting_transfer_method",
                                ("slots", "transfer_method"))
    if method not in matches:
        raise TaskProposalError("The transfer method must be named in the current message.",
                                "ungrounded_transfer_method", ("slots", "transfer_method"))
    return matches[method]


def normalize_selected_method(raw: str, message: str, *, correction: bool) -> tuple[TransferMethod, str]:
    path = ("slots", "transfer_method")
    mentioned = _method_mentions(message)
    if len(mentioned) > 1:
        raise TaskProposalError("The message names conflicting transfer methods.", "conflicting_transfer_method", path)
    raw_method = next((key for key, pattern in _METHOD_PATTERNS.items() if re.fullmatch(pattern, raw)), None)
    if not mentioned:
        category = "ungrounded_transfer_method" if raw_method else "unsupported_transfer_method"
        raise TaskProposalError("Choose a supported method explicitly.", category, path)
    method, evidence = next(iter(mentioned.items()))
    text = message.strip().rstrip("!.۔").strip()
    if correction:
        text = re.sub(r"^نه(?:\s|[،,])+", "", text)
    if _METHOD_NON_SELECTION.search(text):
        raise TaskProposalError("The method mention is not an explicit selection.", "non_selected_transfer_method", path)
    if raw_method != method:
        raise TaskProposalError("The proposal conflicts with the method in the message.", "conflicting_transfer_method", path)
    phrase = re.escape(evidence)
    direct = re.fullmatch(r"(?:(?:با|از طریق)\s+)?" + phrase, text)
    instrumental = re.search(r"(?:^|\s)(?:با|از طریق)\s+" + phrase + r"(?!\w)", text)
    prefix = r"(?:^|\s)" if method in ("CARD_TO_CARD", "INTERNAL_TRANSFER") else "^"
    imperative = re.search(prefix + phrase + r"\s+(?:کن|بده|بزن|بفرست|انجام بده)$", text)
    if not (direct or instrumental and re.search(_TRANSFER_COMMAND, text) or imperative):
        raise TaskProposalError("The method mention is not an explicit selection.", "non_selected_transfer_method", path)
    return method, evidence


def method_recovery_message_is_safe(message: str, *, new_task: bool, recipient: str | None = None) -> bool:
    text = message.strip().rstrip("!.").strip()
    if (_METHOD_NON_SELECTION.search(text)
            or re.search(r"(?:^|\s)(?:تغییر|عوض|قبلی|جایگزین|لغو|بیخیال)(?!\w)", text)):
        return False
    if not new_task or re.search(_RECOVERY_COMMAND + r"\s*$", text):
        return True
    if recipient is None or not _DESTINATION_REFERENCE.fullmatch(recipient):
        return False
    return bool(re.search(_RECOVERY_COMMAND + _DESTINATION_INTRO + re.escape(recipient) + r"$", text))


TASK_ADAPTER = TypeAdapter(Task)
OPEN_STATUSES = ("COLLECTING_SLOTS", "READY", "AWAITING_CONFIRMATION")
TRANSACTIONAL_TOOLS = {"money_transfer", "installment_payment"}
_PERSIAN_DIGITS = str.maketrans("0123456789,", "۰۱۲۳۴۵۶۷۸۹٬")
_APPROVAL = re.compile(r"(?:(?:بله|آره|آری)[ ،,]+)?(?:انجامش? بده|ت[اأ]یید می ?کنم|ت[اأ]یید کن)")
_APPROVAL_SCOPE = {
    "money_transfer": r"(?:انتقال(?: وجه)?)(?: را| رو)? ",
    "installment_payment": r"(?:پرداخت قسط|قسط)(?: را| رو)? ",
}
_COLLOQUIAL_APPROVALS = {"بله", "آره", "اره", "آره اوکیه", "اره اوکیه", "باشه انجام بده"}


def explicit_confirmation(message: str, tool: ToolName, *, scoped: bool = False, colloquial: bool = False) -> bool:
    if colloquial and ("؟" in message or "?" in message):
        return False
    text = " ".join(message.replace("\u200c", " ").strip().strip("!.؟،").split())
    prefix = _APPROVAL_SCOPE.get(tool)
    if prefix is None:
        return False
    return bool(re.fullmatch(prefix + _APPROVAL.pattern, text)
                or not scoped and (_APPROVAL.fullmatch(text) or colloquial and text in _COLLOQUIAL_APPROVALS))


def confirmation_summary(slots: TaskSlots) -> str:
    if isinstance(slots, (MoneyTransferSlots, SimplifiedTransferSlots)):
        amount = slots.amount
        currency = "تومان" if amount.unit == "toman" else "ریال"
        value = f"{amount.normalized_amount:,}".translate(_PERSIAN_DIGITS)
        if isinstance(slots, SimplifiedTransferSlots):
            destination, source = slots.recipient, slots.source
            method = TRANSFER_METHOD_LABELS[slots.transfer_method]
        else:
            destination = slots.recipient_name if slots.transfer_method == "recipient" else slots.destination_reference
            source = slots.source_reference
            method = {"card": "کارت", "account": "حساب", "recipient": "گیرندهٔ نام‌برده"}[slots.transfer_method]
        lines = [f"مبلغ: {value} {currency}", f"روش: {method}", f"گیرنده: {destination}"]
        if source:
            lines.append(f"مبدأ: {source}")
        question = "آیا انتقال را تأیید می‌کنید؟"
    elif isinstance(slots, InstallmentPaymentSlots):
        lines = [f"وام: {slots.loan_reference}"]
        if slots.installment_reference:
            lines.append(f"قسط: {slots.installment_reference}")
        if slots.source_reference:
            lines.append(f"مبدأ: {slots.source_reference}")
        question = "آیا پرداخت قسط را تأیید می‌کنید؟"
    else:
        raise ValueError("Only transactional slots have a confirmation summary.")
    return "\n".join(["عملیات آزمایشی", *lines, "", question])


def matches_confirmation(task: Task, message: str, latest_reply: str | None, *,
                         multiple: bool, colloquial: bool = False) -> bool:
    if task.tool not in TRANSACTIONAL_TOOLS:
        return False
    _, missing, ambiguous = slot_requirements(task.tool, task.slots)
    if missing or ambiguous:
        return False
    return explicit_confirmation(
        message, task.tool, scoped=multiple or latest_reply != confirmation_summary(task.slots),
        colloquial=colloquial,
    )

CLARIFICATIONS: dict[ClarificationTarget, str] = {
    "source_type": "منظورتان حساب است یا کارت؟",
    "source_reference": "از کدوم حساب‌تون؟",
    "loan_reference": "قسط مربوط به کدام وام است؟",
    "installment_reference": "کدام قسط را در نظر دارید؟",
    "amount": "چه مبلغی؟",
    "amount.number": "لطفاً عدد مبلغ را با رقم بنویسید.",
    "amount.unit": "ریال یا تومان؟",
    "transfer_method": "با چه روشی؟",
    "recipient_name": "به چه کسی؟",
    "recipient": "به چه کسی؟",
    "destination_reference": "به چه کسی؟",
}
SOCIAL_REPLIES = {
    "greeting": "سلام! چطور می‌توانم کمک کنم؟",
    "thanks": "خواهش می‌کنم.",
    "goodbye": "خدانگهدار.",
}


class TaskProposalError(ValueError):
    """Rejected suggestion with a safe, backend-authored explanation."""

    def __init__(self, message: str, category: str = "invalid_task_proposal", path: tuple[str, ...] = ()):
        super().__init__(message)
        self.category = category
        self.path = path
        self.diagnostics = {}


def validate_new_task(state: State, tool: ToolName, message: str, amount_text: str | None) -> None:
    if any(task.tool == tool and task.status in OPEN_STATUSES for task in state.tasks):
        raise TaskProposalError("Use the open task for this capability.", "open_task_reference_required", ("task_id",))
    isolated = message.strip().strip("؟?!،.").strip()
    if tool == "money_transfer" and (isolated == amount_text or isolated in UNITS or LITERAL.fullmatch(isolated)):
        raise TaskProposalError("An isolated amount needs an existing transfer task.",
                                "isolated_amount_without_task", ("task_id",))


def slot_requirements(
    tool: ToolName, slots: TaskSlots,
) -> tuple[list[SlotName], list[ClarificationTarget], list[ClarificationTarget]]:
    required = list(REQUIRED_SLOTS[tool])
    if isinstance(slots, SimplifiedTransferSlots):
        required = ["amount", "recipient", "transfer_method"]
    elif isinstance(slots, MoneyTransferSlots) and slots.transfer_method is not None:
        required.append(TRANSFER_DESTINATION[slots.transfer_method])
    elif isinstance(slots, MoneyTransferSlots) and slots.destination_reference is None and slots.recipient_name is None:
        required.insert(1, "destination_reference")
    missing: list[ClarificationTarget] = [name for name in required if getattr(slots, name) is None]
    ambiguous: list[ClarificationTarget] = []
    if isinstance(slots, (MoneyTransferSlots, SimplifiedTransferSlots)):
        if slots.amount is not None:
            if slots.amount.status == "AMBIGUOUS_SCALE":
                ambiguous.append("amount.scale")
            elif slots.amount.status != "RESOLVED":
                missing.insert(0, "amount.unit" if slots.amount.status == "MISSING_UNIT" else "amount.number")
    return required, missing, ambiguous


def next_task_decision(
    tool: ToolName, slots: TaskSlots, attempt: dict | None = None, *, confirmation_enabled: bool = False,
) -> dict:
    _, missing, ambiguous = slot_requirements(tool, slots)
    pending = [*ambiguous, *missing]
    if attempt is not None:
        attempt.update(missing_slots=missing, ambiguous_slots=ambiguous, expected_targets=pending[:1])
    if pending:
        return {"type": "ASK_CLARIFICATION", "slot": pending[0]}
    if confirmation_enabled and tool in TRANSACTIONAL_TOOLS:
        return {"type": "ASK_CONFIRMATION"}
    return {"type": "TOOL_REQUEST", "tool": tool}


def validate_transfer_method(slots: TaskSlots, previous: TaskSlots | None, evidence: list[str], message: str) -> None:
    if isinstance(slots, SimplifiedTransferSlots):
        method = slots.transfer_method
        if method is not None and (evidence or not isinstance(previous, SimplifiedTransferSlots)
                                   or previous.transfer_method != method):
            if transfer_method_evidence(method, message) not in evidence:
                raise TaskProposalError("Method evidence must match the current message.", "ungrounded_transfer_method",
                                        ("slots", "transfer_method"))
        return
    if not isinstance(slots, MoneyTransferSlots) or slots.transfer_method is None:
        return
    method = slots.transfer_method
    if isinstance(previous, MoneyTransferSlots) and previous.transfer_method == method and not evidence:
        return
    for text in evidence:
        if text not in message:
            continue
        if method == "recipient" and text == slots.recipient_name:
            if message.strip().strip("؟?!،.").strip() == text or re.search(
                r"(?:^|\s)(?:به|برای|واسه|منتقل)\s+" + re.escape(text) + r"(?!\w)", message
            ):
                return
        if method == "card" and re.fullmatch(r"کارت\s+به\s+کارت|به\s+(?:شماره\s+)?کارت(?:\s+.+)?", text):
            return
        if method == "account" and re.fullmatch(r"به\s+(?:شماره\s+)?حساب(?:\s+.+)?", text):
            return
    raise TaskProposalError("The transfer method requires explicit destination evidence.",
                            "ungrounded_transfer_method", ("slots", "transfer_method"))


def amount_scale_choices(digit: int) -> dict[str, str]:
    number = str(digit).translate(_PERSIAN_DIGITS)
    return {key: f"{number} {scale} تومان" for key, scale in zip(("THOUSAND", "MILLION"), SCALES)}


def clarification_reply(target: ClarificationTarget, slots: TaskSlots) -> str:
    reply = CLARIFICATIONS.get(target)
    if target == "transfer_method" and isinstance(slots, SimplifiedTransferSlots):
        return TRANSFER_METHOD_QUESTION
    if isinstance(slots, (MoneyTransferSlots, SimplifiedTransferSlots)) and slots.amount is not None:
        if target == "amount.scale":
            reply = " یا ".join(amount_scale_choices(slots.amount.digit).values()) + "؟"
        if target == "amount.number" and slots.amount.status == "INVALID":
            reply = "مبلغ باید بزرگ‌تر از صفر باشد. عدد درست را بگویید."
    if target == "destination_reference" and isinstance(slots, MoneyTransferSlots):
        reply = {"account": "به حساب چه کسی؟", "card": "به کارت چه کسی؟"}.get(slots.transfer_method, reply)
    return reply


def selectable_reply(output: PlannerOutput, task: Task | None, text: str) -> ChoiceReply | None:
    decision = output.decision
    slots = task.slots if task is not None else None
    if isinstance(decision, AskClarification) and decision.slot == "transfer_method" and (
        slots is None or isinstance(slots, SimplifiedTransferSlots)
    ):
        choices = TRANSFER_METHOD_LABELS
    elif isinstance(decision, AskConfirmation) and task is not None:
        operation = "انتقال" if task.tool == "money_transfer" else "قسط"
        choices = {"CONFIRM": f"{operation} را تایید میکنم", "CANCEL": f"نه، {operation} را لغو کن"}
    elif isinstance(decision, AskClarification) and isinstance(slots, SimplifiedTransferSlots):
        if decision.slot == "amount.scale" and slots.amount is not None:
            choices = amount_scale_choices(slots.amount.digit)
        else:
            return None
    else:
        return None
    return ChoiceReply(text=text, options=[ReplyOption(label=label, value=value) for value, label in choices.items()])


def _validate_entities(entities: list[EntityEvidence], slots: TaskSlots | None,
                       previous: TaskSlots | None, message: str) -> None:
    for entity in entities:
        name = entity.slot.split(".")[0]
        value = getattr(slots, name, None)
        old = getattr(previous, name, None)
        if value is None:
            raise TaskProposalError("Entity evidence must bind to a populated slot.", "unbound_evidence", ("entities", name))
        if entity.source == "CURRENT_MESSAGE":
            repeated = (entity.text is not None and entity.start is None and entity.end is None
                        and message.count(entity.text) > 1)
            if not repeated and (entity.text is None or entity.start is None or entity.end is None
                                 or not entity.start < entity.end <= len(message)
                                 or message[entity.start:entity.end] != entity.text):
                raise TaskProposalError("Entity span does not match the current message.", "invalid_evidence_span", ("entities", name))
            if name not in {"source_type", "transfer_method", "amount"} and entity.text != value:
                raise TaskProposalError("Entity text does not match its reference slot.", "evidence_slot_mismatch", ("entities", name))
            if name == "amount":
                matches = {
                    "amount": entity.text == value.raw_text,
                    "amount.number": entity.text == value.number_text,
                    "amount.unit": value.unit is not None and UNITS.get(entity.text.strip()) == value.unit,
                    "amount.scale": value.scale is not None and scale_choice(entity.text.strip(), value.digit) == value.scale,
                }
                if not matches[entity.slot]:
                    raise TaskProposalError("Amount evidence must match its bound component.",
                                            "amount_component_evidence_mismatch", ("entities", entity.slot))
        elif entity.start is not None or entity.end is not None:
            raise TaskProposalError("Only current-message evidence can have offsets.", "invalid_evidence_span", ("entities", name))
        elif entity.source == "PRIOR_STATE":
            if old is None or (name != "amount" and value != old):
                raise TaskProposalError("Prior-state evidence must refer to the same open task.",
                                        "invalid_prior_evidence", ("entities", name))
            old_text = old.raw_text if name == "amount" else old
            if entity.text != old_text:
                raise TaskProposalError("Prior-state evidence does not match the original slot.",
                                        "invalid_prior_evidence", ("entities", name))
        elif entity.text is not None or name not in {"source_type", "transfer_method"}:
            raise TaskProposalError("Inferred evidence is limited to categorical slots without a text span.",
                                    "invalid_inferred_evidence", ("entities", name))


def _validate_slot_evidence(
    slots: TaskSlots, message: str, previous: TaskSlots | None, entities: list[EntityEvidence],
) -> None:
    values = slots.model_dump()
    old = previous.model_dump() if previous else {}
    for name, value in values.items():
        if value is None and old.get(name) is not None:
            raise TaskProposalError("An update must preserve known slot values unless replacing them.",
                                    "known_slot_removed", ("slots", name))
        if name not in {"source_type", "transfer_method", "amount"}:
            grounded = value is None or (
                bool(re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", message))
                if isinstance(slots, SimplifiedTransferSlots) and name == "recipient"
                else value in message
            )
            if value is not None and (value.strip().casefold() in {"null", "none", "undefined"}
                                      or (value != old.get(name) and not grounded)):
                raise TaskProposalError("A reference must preserve user-provided wording.",
                                        "ungrounded_slot", ("slots", name))

    if not isinstance(slots, (MoneyTransferSlots, SimplifiedTransferSlots)) or slots.amount is None:
        return
    amount = slots.amount
    old_amount = previous.amount if isinstance(previous, (MoneyTransferSlots, SimplifiedTransferSlots)) else None
    raw = amount.raw_text
    retained = old_amount is not None and raw == old_amount.raw_text
    if raw.strip().casefold() in {"null", "none", "undefined"} or (
        not retained and (raw not in message or not whole_amount_mention(raw, message))
    ):
        raise TaskProposalError("The raw amount must preserve user-provided wording.", "ungrounded_slot", ("slots", "amount"))
    current = [entity for entity in entities if entity.source == "CURRENT_MESSAGE"]
    if not retained and not any(entity.slot == "amount" and entity.text == raw for entity in current):
        raise TaskProposalError("A new amount needs verbatim current-message evidence.",
                                "missing_amount_evidence", ("slots", "amount"))
    qualifiers = [entity.text for entity in current if old_amount is not None
                  and entity.slot == AMOUNT_TARGETS.get(old_amount.status)
                  and entity.text == message.strip().strip("؟?!،.").strip()]
    if len(set(qualifiers)) > 1:
        raise TaskProposalError("Conflicting amount clarification evidence.", "conflicting_amount_evidence", ("slots", "amount"))
    expected = interpret_amount(raw, previous=old_amount, qualifier=qualifiers[0] if qualifiers else None)
    if old_amount is not None and not retained and expected.status in {"MISSING_NUMBER", "MISSING_UNIT"}:
        raise TaskProposalError("Use partial evidence to update the existing amount instead of replacing it.",
                                "invalid_amount_clarification", ("slots", "amount"))
    if amount != expected:
        raise TaskProposalError("Amount fields must agree with the literal evidence and normalization policy.",
                                "amount_evidence_mismatch", ("slots", "amount"))


AMOUNT_TARGETS: dict[str, ClarificationTarget] = {
    "AMBIGUOUS_SCALE": "amount.scale", "MISSING_UNIT": "amount.unit", "MISSING_NUMBER": "amount.number",
}


def apply_proposal(
    state: State, output: PlannerOutput, request_id: str, message: str, catalog: set[ToolName],
    *, diagnostics: dict | None = None, confirmation_enabled: bool = False, latest_reply: str | None = None,
    robust_interaction: bool = False, method_recovery: bool = False,
) -> tuple[State, str, Task | None]:
    """Stage a validated semantic transition without mutating the current state."""
    update, decision = output.state_update, output.decision
    if update.expected_version != state.version:
        raise TaskProposalError("The proposed state version is stale.", "stale_state_version", ("state_update", "expected_version"))
    if isinstance(update, NoChange):
        if output.entities or output.understanding.banking_intent is not None:
            raise TaskProposalError("A no-change reply cannot bind task evidence or a banking intent.",
                                    "invalid_no_change", ("state_update", "operation"))
        if isinstance(decision, SocialResponse) and output.understanding.classification == "SOCIAL":
            return state, SOCIAL_REPLIES[decision.response_id], None
        if isinstance(decision, UnsupportedRequest) and output.understanding.classification == "UNSUPPORTED":
            return state, "این درخواست در این نسخه پشتیبانی نمی‌شود.", None
        if isinstance(decision, TaskReferenceClarification) and output.understanding.classification in ("BANKING", "CANCELLATION"):
            return state, "منظورتون کدوم درخواسته؟", None
        if (robust_interaction and isinstance(decision, ExplicitConfirmationClarification)
                and output.understanding.classification == "BANKING"):
            return state, "برای تأیید صریح، نام عملیات را بگویید: «انتقال را تایید میکنم» یا «قسط را تایید میکنم».", None
        if (method_recovery and isinstance(decision, AskClarification) and decision.slot == "transfer_method"
                and output.understanding.classification == "BANKING"):
            open_transfers = [task for task in state.tasks if task.tool == "money_transfer" and task.status in OPEN_STATUSES]
            if (len(open_transfers) == 1 and open_transfers[0].status == "COLLECTING_SLOTS"
                    and open_transfers[0].awaiting_clarification_slot == "transfer_method"
                    and isinstance(open_transfers[0].slots, SimplifiedTransferSlots)):
                return state, TRANSFER_METHOD_QUESTION, None
        raise TaskProposalError("This decision requires a task update.", "invalid_no_change", ("decision", "type"))

    version = state.version + 1
    tasks = state.tasks.copy()
    previous = None
    index = len(tasks)
    if isinstance(update, (UpdateTask, CancelTask, ConfirmTask)):
        for index, task in enumerate(tasks):
            if task.task_id == update.task_id:
                previous = task
                break
        if previous is None or previous.status not in OPEN_STATUSES:
            raise TaskProposalError("The target task is unavailable or closed.", "invalid_task_reference", ("task_id",))

    selected = None
    if isinstance(update, ConfirmTask):
        _, missing, ambiguous = slot_requirements(previous.tool, previous.slots)
        awaiting = [task for task in state.tasks if task.status == "AWAITING_CONFIRMATION"]
        bound = (
            confirmation_enabled and isinstance(decision, ExecuteSimulation)
            and previous.status == "AWAITING_CONFIRMATION"
            and previous.state_version == update.task_revision and previous.tool in catalog
            and output.understanding.classification == "BANKING"
            and output.understanding.banking_intent == previous.tool and not output.entities
            and not missing and not ambiguous
            and matches_confirmation(previous, message, latest_reply, multiple=len(awaiting) > 1,
                                     colloquial=robust_interaction)
        )
        if diagnostics is not None:
            diagnostics["confirmation_binding"] = "matched" if bound else "rejected"
        if not bound:
            raise TaskProposalError("Confirmation does not match an eligible operation.",
                                    "invalid_confirmation", ("decision", "type"))
        # The store runs the local executor only after verifying the session is still current.
        task = previous.model_copy(update={"state_version": version})
        reply = ""
    elif isinstance(update, CancelTask):
        if previous is None or not isinstance(decision, CancelDecision):
            raise TaskProposalError("Cancellation requires a matching decision and an open task.",
                                    "invalid_cancellation", ("decision", "type"))
        if (output.understanding.classification != "CANCELLATION"
                or output.understanding.banking_intent not in (None, previous.tool) or output.entities):
            raise TaskProposalError("Cancellation understanding must match the open task.",
                                    "invalid_cancellation", ("understanding",))
        task = previous.model_copy(update={
            "status": "CANCELLED", "awaiting_clarification_slot": None, "state_version": version,
        })
        reply = "درخواست لغو شد."
    else:
        if output.understanding.classification != "BANKING" or output.understanding.banking_intent != update.tool:
            raise TaskProposalError("The banking understanding must match the proposed capability.",
                                    "invalid_capability", ("understanding", "banking_intent"))
        if update.tool not in catalog or (previous is not None and previous.tool != update.tool):
            raise TaskProposalError("The capability is unavailable or differs from the existing task.",
                                    "invalid_capability", ("tool",))
        if previous is None:
            raw = (update.slots.amount.raw_text
                   if isinstance(update.slots, (MoneyTransferSlots, SimplifiedTransferSlots)) and update.slots.amount
                   else None)
            validate_new_task(state, update.tool, message, raw)
        old_slots = previous.slots if previous else None
        if old_slots is not None and type(old_slots) is not type(update.slots):
            raise TaskProposalError("The update must keep the task's slot contract.", "incompatible_task_slots", ("slots",))
        _validate_entities(output.entities, update.slots, old_slots, message)
        method_evidence = [
            entity.text for entity in output.entities
            if entity.source == "CURRENT_MESSAGE" and entity.slot == "transfer_method" and entity.text is not None
        ]
        if method_recovery and method_evidence and isinstance(update.slots, SimplifiedTransferSlots):
            method, _ = normalize_selected_method(
                method_evidence[0], message,
                correction=isinstance(old_slots, SimplifiedTransferSlots) and old_slots.transfer_method is not None,
            )
            if method != update.slots.transfer_method:
                raise TaskProposalError("Method evidence does not match the selected method.", "conflicting_transfer_method",
                                        ("slots", "transfer_method"))
        validate_transfer_method(update.slots, old_slots, method_evidence, message)
        _validate_slot_evidence(update.slots, message, old_slots, output.entities)
        required, missing, ambiguous = slot_requirements(update.tool, update.slots)
        pending = [*ambiguous, *missing]
        status = "COLLECTING_SLOTS" if pending else "READY"
        awaiting = None
        if (isinstance(decision, AskClarification) and decision.slot in pending
                and (update.tool != "money_transfer" or decision.slot == pending[0])):
            awaiting = decision.slot
            reply = clarification_reply(awaiting, update.slots)
        elif isinstance(decision, SelectTool) and decision.tool == update.tool and status == "READY":
            if update.tool in TRANSACTIONAL_TOOLS and (
                confirmation_enabled or previous is not None and previous.status == "AWAITING_CONFIRMATION"
            ):
                raise TaskProposalError("The task requires a fresh confirmation summary.", "confirmation_required")
            status = "SELECTED"
            reply = update.tool
        elif (confirmation_enabled and isinstance(decision, AskConfirmation) and not pending
              and update.tool in TRANSACTIONAL_TOOLS):
            status = "AWAITING_CONFIRMATION"
            reply = confirmation_summary(update.slots)
        elif (confirmation_enabled and isinstance(decision, AskCorrection) and not pending and previous is not None
              and previous.status in ("AWAITING_CONFIRMATION", "READY") and previous.slots == update.slots
              and update.tool in TRANSACTIONAL_TOOLS):
            reply = "کدام اطلاعات را می‌خواهید تغییر دهید؟ مقدار جدید را بگویید."
        else:
            raise TaskProposalError("The next decision conflicts with the prospective task.",
                                    "invalid_clarification_target" if isinstance(decision, AskClarification)
                                    else "incomplete_or_conflicting_action",
                                    ("target",) if isinstance(decision, AskClarification) else ("action",))
        task = TASK_ADAPTER.validate_python({
            "task_id": previous.task_id if previous else f"TASK_{uuid4().hex}",
            "request_id": previous.request_id if previous else request_id,
            "tool": update.tool, "status": status, "slots": update.slots.model_dump(),
            "required_slots": required, "missing_slots": missing, "ambiguous_slots": ambiguous,
            "awaiting_clarification_slot": awaiting, "state_version": version,
            "amount_evidence": [
                *(previous.amount_evidence if previous else []),
                *({"request_id": request_id, "text": entity.text,
                   **({"start": entity.start, "end": entity.end} if robust_interaction
                      and entity.start is not None and entity.end is not None else {})} for entity in output.entities
                  if entity.source == "CURRENT_MESSAGE" and entity.slot.startswith("amount")
                  and entity.text is not None),
            ],
        })
        if status == "SELECTED":
            selected = task
    tasks[index:index + 1] = [task]
    return State(version=version, tasks=tasks), reply, selected
