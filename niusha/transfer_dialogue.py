"""Deterministic, context-scoped dialogue for synthetic transfers."""
import re
from dataclasses import dataclass, field
from uuid import UUID, uuid4

from tools.niusha_mvp.prepare import normalize

from .banking import BankingContext, ReadInput
from .contracts import NLUResult
from .parser import ORDINALS, ORDINAL_WORD, OUT_OF_SCOPE
from .transfer_banking import TransferInput, eligible_card

AFFIRM = {"آره", "آره بگو", "اوکی", "اوکی بگو", "باشه", "حتما", "بله", "بله بگو"}
DENY = {"نه", "نخیر"}
CANCEL = {"لغو", "لغو کن", "بیخیال", "بی‌خیال", "ولش کن", "نه ولش کن", "کنسلش کن", "انصراف"}
TRANSFER_YES = re.compile(
    r"(?:[آا]ره|بله|بلی|اوکی|باشه|درسته|موافقم|حله|"
    r"(?:(?:[آا]ره|بله|بلی|اوکی|باشه),?)?"
    r"(?:انجامش?بده|(?:انتقالرا)?ت[اأ]ییدش?میکنم))"
)
TRANSFER_NO = {"نه", "خیر", "نخیر", "نمیخوام", "بیخیالش", "لغوشکن", "منصرفشدم", "انجامنده"}
NEGATIVE_CORRECTION = re.compile(r"^(?:نه|خیر)[ ،]+(?:مبلغ\b|برای کارت\s+(?:دیگه|دیگر))")
RESUME = {"ادامه", "ادامه بده", "همون قبلی", "برگرد به انتقال"}
SOCIAL = {"مرسی", "ممنون", "خواهش می‌کنم", "متشکرم", "سپاسگزارم", "دمت گرم"}
TRANSFER = re.compile(
    r"(?<!\w)(?:بزن|بفرست|بریز)م?(?!\w)|"
    r"(?:واریز|منتقل|جا[‌ ]?به[‌ ]?جا) کن(?:ید|م)?(?!\w)|"
    r"انتقال (?:بده|دهید|ده|کن(?:ید|م)?)(?!\w)|"
    r"(?:کارت|حساب)[‌ -]?به[‌ -]?(?:کارت|حساب) کن(?:ید|م)?(?!\w)"
)
NON_COMMAND = re.compile(r"[«»]|فرض کن|اگر|اگه|مثلاً?|نزن|نفرست|انجام نده|نمی[‌ ]?خوام|^آیا\s")
TRANSFER_QUESTION = re.compile(
    r"(?:کارمزد|هزینه).*(?:کارت|حساب|انتقال|واریز)|"
    r"(?:کارت|حساب|انتقال|واریز).*(?:کارمزد|هزینه)|"
    r"(?:چرا|چطور|چگونه|چجوری).*(?:انتقال|منتقل|واریز|جابه[‌ ]?جا|کارت[‌ ]?به[‌ ]?کارت)"
)
REQUEST_TO_TRANSFER = re.compile(r"می[‌ ]?(?:خوام|خواهم)|می[‌ ]?(?:شه|شود)")
BANKING_REFERENCE = re.compile(r"پول|وجه|مبلغ|حساب|کارت|(?:همون|همان)\s+(?:شخص|فرد|گیرنده)")
AMBIGUOUS_ACTION = re.compile(r"^(?:بزن|بریز|بفرست|منتقل|جا[‌ ]?به[‌ ]?جا)")
OWN_ACCOUNT_PAIR = re.compile(rf"از حساب\s+{ORDINAL_WORD}\s+به حساب\s+{ORDINAL_WORD}")
CONTEXT_RECIPIENT = re.compile(r"(?:همون|همان)\s+(.+)")
GENERIC_RECIPIENT = re.compile(r"(?:(?:شماره\s+)?کارت|حساب|گیرنده|شخص|فرد)(?:\s+قبلی)?")
CARD_SEPARATOR = r"[\s\u200c\u2010-\u2015-]"
INLINE_DESTINATION = re.compile(
    r"(?:به\s+(?:این\s+)?(?:شماره[‌ ]+)?کارت|شماره[‌ ]+کارت\s+مقصد)"
    r"(?:\s+(?:بزن|بریز|بفرست|واریز کن|انتقال بده))?\s*[:：]?\s*"
    rf"([0-9](?:{CARD_SEPARATOR}*[0-9])*)"
)
SCALES = {"هزار": 1000, "میلیون": 1000000, "میلیارد": 1000000000}
WORDS = {
    "یک": 1, "یه": 1, "دو": 2, "سه": 3, "چهار": 4, "پنج": 5, "شش": 6, "هفت": 7, "هشت": 8, "نه": 9,
    "ده": 10, "یازده": 11, "دوازده": 12, "سیزده": 13, "چهارده": 14, "پانزده": 15,
    "شانزده": 16, "هفده": 17, "هجده": 18, "نوزده": 19, "بیست": 20, "سی": 30, "چهل": 40,
    "پنجاه": 50, "شصت": 60, "هفتاد": 70, "هشتاد": 80, "نود": 90,
    "صد": 100, "یکصد": 100, "دویست": 200, "سیصد": 300, "چهارصد": 400, "پانصد": 500,
    "ششصد": 600, "هفتصد": 700, "هشتصد": 800, "نهصد": 900,
}
UNIT = re.compile(r"(?:تومان|تومن|ریال)(?!\w)")


def clean(text: str) -> str:
    return normalize(text)[0].strip(" .؟!")


def transfer_reply_key(text: str) -> str:
    normalized = normalize(text)[0].strip(" .!،")
    return re.sub(r"[\s‌]", "", normalized).replace("،", ",")


def is_transfer_correction(text: str, stage: str) -> bool:
    return stage in {"CONFIRM", "OTP", "CORRECT"} and (
        any(word in text for word in ("عوض", "تغییر", "منظورم")) or bool(NEGATIVE_CORRECTION.search(text))
    )


def is_transfer_command(text: str) -> bool:
    action = TRANSFER.search(text)
    if not action or NON_COMMAND.search(text) or TRANSFER_QUESTION.search(text):
        return False
    if action[0].endswith(("کنم", "بزنم", "بفرستم", "بریزم")) and not REQUEST_TO_TRANSFER.search(text):
        return False
    return not AMBIGUOUS_ACTION.match(action[0]) or bool(BANKING_REFERENCE.search(text) or UNIT.search(text))


def amount(text: str) -> tuple[int | None, int | None]:
    """Return IRR only with an explicit unit, plus the unresolved numeral."""
    units = list(UNIT.finditer(text))
    if len(units) > 1:
        return None, None
    unit = units[0] if units else None
    prefix = text[:unit.start()] if unit else text
    if re.search(r"[-−]\s*\d|\d[.٫/]\d|نیم|ممیز", prefix):
        return None, None
    tokens = re.findall(r"[0-9]+(?:[٬،,][0-9]{3})*|[\w‌]+", prefix)
    allowed = WORDS.keys() | SCALES.keys() | {"و"}
    group = []
    for token in reversed(tokens):
        if token in allowed or token[0].isdigit():
            group.append(token)
        else:
            break
    total = part = 0
    last_scale = 10**12
    last_value = 1000
    for token in reversed(group):
        if token == "و":
            continue
        if token in SCALES:
            scale = SCALES[token]
            if scale >= last_scale or not part:
                return None, None
            total += part * scale
            part, last_scale, last_value = 0, scale, 1000
        else:
            value = WORDS[token] if token in WORDS else int(re.sub(r"[٬،,]", "", token))
            if part and value >= last_value:
                return None, None
            part += value
            last_value = value
    value = total + part
    if not 0 < value <= 922337203685477580:
        return None, None
    return (value * (1 if unit[0] == "ریال" else 10) if unit else None), value


def selection(text: str, options: list[dict]) -> dict | None:
    text = text.removeprefix("همون ").removeprefix("همان ")
    ordinal = {"اولی": 1, "اول": 1, "دومی": 2, "دوم": 2, "سومی": 3, "سوم": 3}.get(text)
    if ordinal is None and re.fullmatch(r"[1-9][0-9]?", text):
        ordinal = int(text)
    if ordinal is not None and ordinal <= len(options):
        return options[ordinal - 1]
    matches = [item for item in options if text in (item["mask"], item["mask"][-4:])]
    return matches[0] if len(matches) == 1 else None


@dataclass
class TransferState:
    id: UUID = field(default_factory=uuid4)
    task_id: UUID = field(default_factory=uuid4)
    expected: str = "AMOUNT"
    revision: int = 1
    amount_irr: int | None = None
    numeral: int | None = None
    source: UUID | None = None
    source_mask: str | None = None
    source_text: str = ""
    model_analysis: NLUResult | None = None
    destination: UUID | None = None
    recipient: dict | None = None
    recipient_name: str | None = None
    operation: dict | None = None
    options: list[dict] = field(default_factory=list)
    method: str = "CARD_TO_CARD"
    preparation_issue: str | None = None
    source_ordinal: int | None = None
    destination_ordinal: int | None = None
    contextual_recipient: str | None = None
    owned_destination_display: str | None = None


@dataclass(frozen=True)
class CompletedRecipient:
    session_id: str
    user_reference: str
    card_reference: str | None
    account_reference: str
    mask: str
    name: str
    alias: str

    @classmethod
    def from_transfer(cls, context: BankingContext, state: TransferState):
        operation = state.operation or {}
        if state.expected != "FINISHED" or operation.get("status") != "SUCCEEDED":
            return None
        if recipient := state.recipient:
            return cls(context.session_id, context.user_reference, recipient["reference"],
                       recipient["account_reference"], recipient["mask"], recipient["name"],
                       recipient.get("alias") or recipient["name"])
        if state.destination and state.owned_destination_display:
            name = operation["recipient_display"]
            return cls(context.session_id, context.user_reference, None, str(state.destination),
                       state.owned_destination_display, name, name)
        return None


class TransferDialogue:
    def __init__(self, banking, money):
        self.banking = banking
        self.money = money

    async def call(self, tool, context, state, **values):
        if not hasattr(self.banking, "transfer"):
            return {"status": "UNAVAILABLE"}
        return await self.banking.transfer(tool, TransferInput(
            context=context, operation_id=state.id, revision=state.revision, task_id=state.task_id,
            method=state.method, **values))

    def summary(self, op):
        return (f"مبلغ: {self.money(op['amount_irr'])}\nمبدأ: {op['source_display']}\n"
                f"مقصد: {op['destination_display']}\nگیرنده: {op['recipient_display']}\n"
                "برای تأیید این انتقال بگویید «آره» یا «تأیید می‌کنم».")

    def settled(self, state, result):
        phase = result["status"]
        if result.get("operation_id"):
            state.operation = {**(state.operation or {}),
                               **{k: v for k, v in result.items() if k != "sms_event"}}
        if phase == "SUCCEEDED":
            state.expected = "FINISHED"
            return f"انتقال {self.money(result['amount_irr'])} انجام شد. شمارهٔ پیگیری: {result['operation_id']}", "RESULT"
        if phase in {"CANCELLED", "FAILED"}:
            state.expected = "FINISHED"
            return ("انتقال لغو شد." if phase == "CANCELLED" else "انتقال انجام نشد."), phase
        state.expected = "STATUS" if phase in {"UNCERTAIN", "AUTHORIZED", "OTP_REQUIRED"} else state.expected
        return "نتیجهٔ قطعی در دسترس نیست. برای بررسی دوباره بگویید «وضعیت انتقال».", "UNKNOWN_OUTCOME"

    async def advance(self, context, state, previous: CompletedRecipient | None = None, *,
                      card_number: str | None = None):
        if card_number is not None:
            issue = await self.resolve_card(context, state, card_number)
            if issue:
                return issue
        if state.contextual_recipient is not None and state.destination is None:
            issue = await self.resolve_previous(context, state, previous)
            if issue:
                return issue
        if state.amount_irr is None:
            state.expected = "AMOUNT"
            return "لطفاً مبلغ را همراه با واحد ریال یا تومان مشخص کنید.", "CLARIFICATION_REQUIRED"
        if state.destination_ordinal or state.source_ordinal:
            owned = await self.banking.read("list_user_accounts", ReadInput(context=context))
            if owned.status != "OK" or not owned.options:
                return "دریافت حساب‌های شما ممکن نشد.", "UNAVAILABLE"
            options = [{"reference": item.reference, "mask": item.display} for item in owned.options]
            if state.destination_ordinal:
                ordinal, state.destination_ordinal = state.destination_ordinal, None
                if ordinal > len(options):
                    state.options, state.expected = options, "DESTINATION_ACCOUNT"
                    return self.options(state, "حساب مقصد را از گزینه‌ها انتخاب کنید."), "CLARIFICATION_REQUIRED"
                self.choose_owned_account(state, options[ordinal - 1])
            if state.source_ordinal:
                ordinal, state.source_ordinal = state.source_ordinal, None
                if ordinal > len(options):
                    state.options, state.expected = options, "SOURCE"
                    return self.options(state, "حساب مبدأ را از گزینه‌ها انتخاب کنید."), "CLARIFICATION_REQUIRED"
                state.source = UUID(options[ordinal - 1]["reference"])
                state.source_mask = options[ordinal - 1]["mask"]
        if state.destination is None:
            if state.recipient_name:
                found = await self.call("resolve_recipient", context, state, recipient=state.recipient_name)
                if found["status"] != "OK":
                    return "بررسی گیرنده در دسترس نیست.", "UNAVAILABLE"
                state.options = found["recipients"]
                if len(state.options) > 1:
                    state.expected = "RECIPIENT_SELECTION"
                    return self.options(state, "کدام گیرنده مدنظر شماست؟"), "CLARIFICATION_REQUIRED"
                if state.options:
                    self.choose_recipient(state, state.options[0])
            if state.destination is None:
                state.expected = "DESTINATION"
                prompt = ("گیرنده در سوابق پیدا نشد. شماره کارت مقصد را وارد کنید."
                          if state.method == "CARD_TO_CARD" else "گیرندهٔ حساب مقصد در سوابق پیدا نشد؛ نام گیرنده را مشخص کنید.")
                return prompt, "CLARIFICATION_REQUIRED"
        if state.source is None:
            is_card = state.method == "CARD_TO_CARD"
            owned = await self.banking.read("list_user_cards" if is_card else "list_user_accounts",
                                            ReadInput(context=context))
            if owned.status != "OK":
                return "دریافت منابع مبدأ ممکن نشد.", "UNAVAILABLE"
            resources = [card.resource for card in owned.cards] if is_card else owned.options
            if not resources:
                return "منبع مبدأ مجازی در حساب شما پیدا نشد.", "UNAVAILABLE"
            if len(resources) > 1:
                state.options = [{"reference": resource.reference, "mask": resource.display} for resource in resources]
                state.expected = "SOURCE"
                return self.options(state, "منبع مبدأ را انتخاب کنید."), "CLARIFICATION_REQUIRED"
            state.source = UUID(resources[0].reference)
            state.source_mask = resources[0].display
        result = await self.call("validate_transfer", context, state, source=state.source,
                                 destination=state.destination, amount_irr=state.amount_irr)
        state.preparation_issue = None if result["status"] == "PREPARED" else result["status"]
        if result["status"] != "PREPARED":
            if result["status"] == "UNCERTAIN":
                return self.settled(state, result)
            state.expected = "CORRECT"
            errors = {"INSUFFICIENT_FUNDS": "موجودی کافی نیست؛ مبلغ یا کارت مبدأ را تغییر دهید.",
                      "SAME_ACCOUNT": "کارت‌ها به یک حساب متصل‌اند؛ مقصد دیگری انتخاب کنید."}
            return errors.get(result["status"], "آماده‌سازی انتقال ممکن نشد."), "CLARIFICATION_REQUIRED"
        state.operation = result
        state.expected = "CONFIRM"
        return self.summary(result), "CONFIRMATION_REQUIRED"

    def choose_recipient(self, state, item):
        state.recipient = item
        state.destination = UUID(item["reference"] if state.method == "CARD_TO_CARD" else item["account_reference"])

    async def resolve_card(self, context, state, text):
        state.expected = "DESTINATION"
        number = re.sub(CARD_SEPARATOR, "", text)
        if not eligible_card(number):
            return "شماره کارت معتبر نیست. شمارهٔ ۱۶ رقمی را دوباره وارد کنید.", "CLARIFICATION_REQUIRED"
        result = await self.call("resolve_recipient", context, state, card_number=number)
        if result["status"] != "OK":
            return "بررسی کارت مقصد ممکن نشد.", "UNAVAILABLE"
        matches = result["recipients"]
        if len(matches) != 1:
            return "کارت مقصد در بانک آزمایشی پیدا نشد. شماره را بررسی کنید.", "CLARIFICATION_REQUIRED"
        self.choose_recipient(state, matches[0])
        return None

    @staticmethod
    def choose_owned_account(state, item):
        state.destination = UUID(item["reference"])
        state.owned_destination_display = item["mask"]

    async def resolve_previous(self, context, state, previous):
        target, state.contextual_recipient = state.contextual_recipient, None
        named = not GENERIC_RECIPIENT.fullmatch(target)
        if previous and (previous.session_id, previous.user_reference) == (context.session_id, context.user_reference):
            if previous.card_reference and (not named or target in (previous.alias, previous.name)):
                found = await self.call("resolve_recipient", context, state,
                                        recipient=target if named else previous.card_reference)
                if found["status"] != "OK":
                    return "بررسی گیرنده در دسترس نیست.", "UNAVAILABLE"
                options = found["recipients"]
                if len(options) > 1:
                    state.options, state.expected = options, "RECIPIENT_SELECTION"
                    return self.options(state, "کدام گیرنده مدنظر شماست؟"), "CLARIFICATION_REQUIRED"
                if options and (options[0]["reference"], options[0]["account_reference"], options[0]["name"]) == (
                    previous.card_reference, previous.account_reference, previous.name
                ):
                    self.choose_recipient(state, options[0])
                    return None
            elif previous.card_reference is None and state.method == "ACCOUNT_TO_ACCOUNT" and not named:
                owned = await self.banking.read("list_user_accounts", ReadInput(context=context))
                if owned.status != "OK":
                    return "بررسی حساب مقصد در دسترس نیست.", "UNAVAILABLE"
                match = next((item for item in owned.options if item.reference == previous.account_reference), None)
                if match:
                    self.choose_owned_account(state, {"reference": match.reference, "mask": match.display})
                    return None
        state.expected = "DESTINATION"
        field = "شماره کارت مقصد" if state.method == "CARD_TO_CARD" else "نام گیرندهٔ حساب مقصد"
        return f"گیرندهٔ قبلی قابل تشخیص نیست. لطفاً {field} را مشخص کنید.", "CLARIFICATION_REQUIRED"

    @staticmethod
    def options(state, prompt):
        labels = [f"{i}. {item.get('name', '')} {item['mask']}" for i, item in enumerate(state.options, 1)]
        return prompt + "\n" + "\n".join(labels)

    def begin(self, text, *, destination=None):
        state = TransferState()
        if destination is None and (("حساب" in text and "کارت" not in text)
                                    or re.search(r"حساب[‌ -]?به[‌ -]?حساب", text)):
            state.method = "ACCOUNT_TO_ACCOUNT"
        pair = OWN_ACCOUNT_PAIR.search(text)
        if pair and state.method == "ACCOUNT_TO_ACCOUNT":
            state.source_ordinal, state.destination_ordinal = (ORDINALS[word] for word in pair.groups())
        # A recipient can precede or follow the amount. End the name at the next
        # amount, currency, or transfer action rather than passing the clause to lookup.
        amount_words = "|".join(map(re.escape, sorted(WORDS, key=len, reverse=True)))
        match = re.search(
            rf"(?:برای|به(?=\s+(?:همون|همان)\b)|به حساب|به کارت)\s+([^،.؟!]+?)"
            rf"(?=\s+(?:[0-9]+|{amount_words}|پول|وجه|بزن\w*|بریز\w*|بفرست\w*|"
            rf"انتقال|واریز|منتقل|جابه[‌ ]?جا|مبلغی?|دوباره|کارت[‌ -]?به[‌ -]?کارت|ریال|تومان|تومن)(?=\s|$)|[،,.؟!]|$)", text)
        if destination is None and not pair and match and not any(char.isdecimal() for char in match[1]):
            name = match[1].strip()
            contextual = CONTEXT_RECIPIENT.fullmatch(name)
            if contextual:
                state.contextual_recipient = contextual[1]
            else:
                state.recipient_name = name
        amount_text = text if destination is None else text[:destination.start(1)] + " " + text[destination.end(1):]
        state.amount_irr, state.numeral = amount(amount_text)
        return state

    async def turn(self, text, context, state, *, reply_key=None):
        stage = state.expected
        reply_key = transfer_reply_key(text) if reply_key is None else reply_key
        if OUT_OF_SCOPE.search(text):
            return "این درخواست در جریان فعلی پشتیبانی نمی‌شود. درخواست انتقال قبلی منتظر پاسخ شماست.", "UNSUPPORTED", None, None
        if text in SOCIAL:
            return "خواهش می‌کنم.", "INFORMATION", None, "GRATITUDE"
        if text in CANCEL or (reply_key in TRANSFER_NO and stage in {"CONFIRM", "OTP"}):
            if state.operation:
                result = await self.call("cancel_transfer", context, state)
                if result["status"] == "SUCCEEDED":
                    return "انتقال قبلاً انجام شده و امکان لغو آن وجود ندارد.", "RESULT", None, "CANCEL_TASK"
                return (*self.settled(state, result), None, "CANCEL_TASK")
            state.expected = "FINISHED"
            return "درخواست انتقال لغو شد.", "CANCELLED", None, "CANCEL_TASK"
        if stage == "STATUS" and text != "وضعیت انتقال":
            return "برای بررسی نتیجهٔ انتقال بگویید «وضعیت انتقال».", "UNKNOWN_OUTCOME", None, None
        if text == "وضعیت انتقال":
            result = await self.call("get_operation_status", context, state)
            if result["status"] == "PREPARED":
                state.operation, state.expected = result, "CONFIRM"
                return self.summary(result), "CONFIRMATION_REQUIRED", None, "RESUME_TASK"
            if result["status"] == "CONFIRMED":
                state.operation, state.expected = result, "OTP"
                return "انتقال در انتظار رمز است. اگر پیامک در دسترس نیست، انتقال را لغو کنید.", "OTP_REQUIRED", None, "RESUME_TASK"
            if result["status"] == "AUTHORIZED":
                result = await self.call("execute_transfer", context, state)
            return (*self.settled(state, result), None, "RESUME_TASK")
        if is_transfer_correction(text, stage):
            correction_stage = ("AMOUNT" if "مبلغ" in text else "SOURCE" if "مبدأ" in text or "مبدا" in text
                                else "DESTINATION" if "کارت" in text or "گیرنده" in text or "مقصد" in text else None)
            if correction_stage is None:
                return "کدام جزئیات را تغییر می‌دهید: مبلغ، مبدأ یا مقصد؟", "CLARIFICATION_REQUIRED", None, "CORRECT_INFORMATION"
            if state.operation and state.operation.get("status") != "CORRECTION_PENDING":
                result = await self.call("validate_transfer", context, state, validation_mode="CORRECTION_BEGIN")
                if result["status"] != "CORRECTION_PENDING":
                    return (*self.settled(state, result), None, "CORRECT_INFORMATION")
                state.operation, state.revision = result, result["detail_revision"]
            state.expected = correction_stage
            if correction_stage == "AMOUNT":
                state.amount_irr, state.numeral = amount(text)
                return (*(await self.advance(context, state)), None, "CORRECT_INFORMATION")
            if correction_stage == "SOURCE":
                state.source = None
                state.source_mask = None
                return (*(await self.advance(context, state)), None, "CORRECT_INFORMATION")
            state.destination = state.recipient = state.recipient_name = None
            state.owned_destination_display = None
            field = ("شماره کارت مقصد جدید" if state.method == "CARD_TO_CARD"
                     else "نام گیرندهٔ حساب مقصد جدید")
            return f"لطفاً {field} را مشخص کنید.", "CLARIFICATION_REQUIRED", None, "CORRECT_INFORMATION"
        if stage == "CONFIRM":
            operation = state.operation or {}
            if (not TRANSFER_YES.fullmatch(reply_key) or operation.get("status") != "PREPARED"
                    or operation.get("operation_id") != str(state.id)
                    or operation.get("detail_revision") != state.revision):
                return "برای تأیید همین انتقال بگویید «آره» یا «تأیید می‌کنم».", "CONFIRMATION_REQUIRED", None, None
            result = await self.call("confirm_transfer", context, state, source=state.source,
                                     destination=state.destination, amount_irr=state.amount_irr)
            if result["status"] != "CONFIRMED" or not result.get("sms_event"):
                return (*self.settled(state, result), None, "AFFIRM")
            sms = result.pop("sms_event")
            state.operation, state.expected = result, "OTP"
            return "رمز آزمایشی به صندوق پیامک نیوشا رسید. آن را در شبیه‌ساز وارد کنید.", "OTP_REQUIRED", sms, "AFFIRM"
        if stage == "OTP":
            return "رمز را در صندوق پیامک نیوشا وارد کنید.", "OTP_REQUIRED", None, None
        if stage == "AMOUNT":
            value, numeral = amount(text)
            if value is None and state.numeral and text in {"تومان", "تومن", "ریال"}:
                value = state.numeral * (1 if text == "ریال" else 10)
            state.amount_irr = value
            state.numeral = numeral or state.numeral
        elif stage in {"RECIPIENT_SELECTION", "SOURCE", "DESTINATION_ACCOUNT"}:
            chosen = selection(text, state.options)
            if chosen is None:
                return self.options(state, "لطفاً یکی از گزینه‌ها را انتخاب کنید."), "CLARIFICATION_REQUIRED", None, None
            if stage == "SOURCE":
                state.source = UUID(chosen["reference"])
                state.source_mask = chosen["mask"]
            elif stage == "DESTINATION_ACCOUNT":
                self.choose_owned_account(state, chosen)
            else:
                self.choose_recipient(state, chosen)
        elif stage == "DESTINATION":
            if state.method != "CARD_TO_CARD":
                state.recipient_name = text
                return (*(await self.advance(context, state)), None, "PROVIDE_INFORMATION")
            issue = await self.resolve_card(context, state, text)
            if issue:
                return *issue, None, "PROVIDE_INFORMATION"
        return (*(await self.advance(context, state)), None, "PROVIDE_INFORMATION")

    async def otp(self, context, state, challenge_id, code):
        verified = await self.call("verify_mock_otp", context, state, challenge_id=challenge_id, otp=code)
        if verified["status"] == "AUTHORIZED":
            verified = await self.call("execute_transfer", context, state)
        if verified["status"] in {"SUCCEEDED", "FAILED", "CANCELLED", "UNCERTAIN", "AUTHORIZED", "OTP_REQUIRED"}:
            return self.settled(state, verified)
        errors = {"OTP_INCORRECT": "رمز واردشده درست نیست.", "OTP_EXHAUSTED": "تعداد تلاش‌های مجاز به پایان رسید.",
                  "OTP_EXPIRED": "رمز منقضی شده است.", "REVISION_MISMATCH": "این رمز به نسخهٔ قبلی انتقال مربوط است."}
        return errors.get(verified["status"], "این رمز برای انتقال جاری معتبر نیست."), "OTP_REJECTED"
