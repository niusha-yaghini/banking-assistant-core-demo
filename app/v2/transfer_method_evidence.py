"""Validate a proposed rail against bounded Persian method evidence."""

import re

from .contracts import TransferMethod
from .persian_text import EvidenceSpan, reference_key


METHOD_LABELS: dict[TransferMethod, str] = {
    "CARD_TO_CARD": "کارت به کارت",
    "PAYA": "پایا",
    "SATNA": "ساتنا",
    "INTERNAL_TRANSFER": "انتقال داخلی",
}
METHOD_REAFFIRMATION_REQUIRED = "METHOD_REAFFIRMATION_REQUIRED"
_TERMS = {tuple(label.split()): method for method, label in METHOD_LABELS.items()}
_INTRODUCERS = (("با", "روش"), ("از", "طریق"), ("به", "روش"), ("با",))
_STOP = {
    "نه", "اگر", "اگه", "چنانچه", "فرض", "کاش", "شاید", "احتمالا", "احتمالاً", "یا", "ولی", "اما",
    "نکن", "نکنید", "نکنم", "نفرست", "نفرستید", "نزن", "نزنید", "نده", "ندهید", "نباشه", "نیست",
    "چیه", "چیست", "چرا", "چطور", "چگونه", "مثلا", "مثلاً", "فرق", "تفاوت", "بهتر", "توضیح",
    "کارمزد", "مقایسه", "گفت", "گفته", "میگه", "آیا", "ندارم", "نخواستم", "نخوام", "نخواهید",
    "بدونم", "بدانم", "بدونید", "درصورت", "مشروط", "موجودی",
}
_REWRITE = {"روش", "عوض", "تغییر", "اصلاح", "جایگزین"}
_UNRELATED_OBJECTS = {"عکس", "پیام", "فایل", "فیلم", "لینک", "ایمیل", "مدرک", "تصویر"}
_UNSAFE_PHRASES = (("در", "صورت"), ("به", "شرط"), ("در", "مورد"), ("در", "خصوص"), ("تا", "وقتی"))
_CLAUSE_BREAK = {".", "!", "،", ",", "؛", ";", ":", "\n", "\r"}
_QUOTES_OR_QUESTIONS = frozenset("«»‹›“”‘’\"'؟?")
_COMMANDS = (
    ("انتقال", "بده"), ("منتقل", "کن"), ("انتقال", "بفرست"),
    ("انتقال", "بدم"), ("منتقل", "کنم"),
)
_SEND = {"بزن", "بفرست", "بزنید", "بفرستید", "بزنم", "بفرستم"}
_DO = {"کن", "بکن", "کنید"}
_DESIRE = (("میخوام",), ("میخواهم",), ("می", "خوام"), ("می", "خواهم"))
_MONEY = {"پول", "وجه", "مبلغ", "تومان", "تومن", "ریال"}
_TOKEN = re.compile(r"[^\W_]+|[\r\n]|[^\s\u200c]")


def _contains(words, phrase):
    return any(words[index:index + len(phrase)] == phrase for index in range(len(words)))


def _introduced(words, start):
    return any(start >= len(prefix) and words[start - len(prefix):start] == prefix for prefix in _INTRODUCERS)


def transfer_method_span(message: str, proposed: TransferMethod, *, awaiting: bool, amendment: bool):
    """Return only an original span for the proposed enum, or a bounded reason."""
    if len(message) > 4000:
        return None, "method_comparison_limit"
    tokens = tuple(_TOKEN.finditer(message))
    if len(tokens) > 256:
        return None, "method_comparison_limit"
    words = tuple("\n" if token.group() in {"\n", "\r"} else reference_key(token.group()) for token in tokens)
    mentions = [(index, index + len(term), method)
                for index in range(len(words)) for term, method in _TERMS.items()
                if words[index:index + len(term)] == term]
    if not mentions:
        return None, "no_method_mention"
    if len(mentions) != 1 or mentions[0][2] != proposed:
        return None, "conflicting_method_evidence"
    if (_QUOTES_OR_QUESTIONS.intersection(message) or _QUOTES_OR_QUESTIONS.intersection(words) or _STOP.intersection(words)
            or any(_contains(words, phrase) for phrase in _UNSAFE_PHRASES)
            or any(word.startswith(("نمی", "نخواه")) for word in words)):
        return None, "unsafe_method_context"

    start, end, _ = mentions[0]
    trimmed = len(words)
    while trimmed and words[trimmed - 1] in {".", "!", "\n", "\r"}:
        trimmed -= 1
    before, after = words[:start], words[end:trimmed]
    if amendment:
        if (before not in {("روش", "انتقال", "را", "به"), ("روش", "انتقال", "رو", "به")}
                or after not in {("تغییر", "بده"), ("عوض", "کن")}):
            return None, "method_amendment_not_explicit"
        category = "explicit_method_amendment"
    elif awaiting and not after and (not before or before in _INTRODUCERS):
        category = "pending_method_answer"
    else:
        left = next((i + 1 for i in range(start - 1, -1, -1) if words[i] in _CLAUSE_BREAK), 0)
        right = next((i for i in range(end, trimmed) if words[i] in _CLAUSE_BREAK), trimmed)
        clause = words[left:right]
        prior, following = words[left:start], words[end:right]
        introduced = _introduced(clause, start - left)
        self_describing = proposed in {"CARD_TO_CARD", "INTERNAL_TRANSFER"}
        if (_UNRELATED_OBJECTS.intersection(words) or (_REWRITE - {"روش"}).intersection(words)
                or (not introduced and not self_describing)):
            return None, "method_not_explicit"
        # Keep the command and the method in one short clause. Bare generic
        # send verbs need money context, except directly after a transfer phrase.
        window = words[max(left, start - 10):min(right, end + 10)]
        desire = any(_contains(clause, phrase) for phrase in _DESIRE)
        command = any(
            (desire or item[-1] not in {"بدم", "کنم"})
            and (_contains(prior[-10:], item) or _contains(following[:10], item))
            for item in _COMMANDS
        )
        send_verbs = _SEND if desire else _SEND - {"بزنم", "بفرستم"}
        send = bool(send_verbs.intersection(window)) and (
            bool(_MONEY.intersection(clause)) or (self_describing and following[:1] and following[0] in send_verbs)
        )
        direct = (self_describing and following[:1] and (
            following[0] in _DO or (desire and following[0] == "کنم")
            or following[:2] in {("انجام", "بده"), ("انجام", "بدید")}
        ))
        if not (command or send or direct):
            return None, "method_not_explicit"
        category = "explicit_method"
    first, last = tokens[start].start(), tokens[end - 1].end()
    return EvidenceSpan(first, last, message[first:last], category), "matched"
