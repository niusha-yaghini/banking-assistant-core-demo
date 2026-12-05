"""Bounded Persian comparison over detached text, with original span offsets."""

import re
from dataclasses import dataclass
from itertools import islice
from threading import Lock
from unicodedata import normalize


_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_LETTERS = str.maketrans("يك", "یک")
_REFERENCE = _DIGITS | _LETTERS | {ord("\u200c"): " "}
_TYPE_LABELS = {"account": "حساب", "card": "کارت"}
_INFORMAL_MARKERS = {"ه": "است", "و": "را"}
_PLAIN_POSSESSIVE_ENDINGS = "ایوه"
_MAX_MESSAGE = 4000
_MAX_REFERENCE = 80
_MAX_WORDS = 8
_MAX_TOKEN = 32
_MAX_WINDOWS = 8
_MAX_CANDIDATES = 8
_NORMALIZER_OPTIONS = dict(
    correct_spacing=False, remove_diacritics=False, remove_specials_chars=False,
    decrease_repeated_chars=False, persian_style=False, persian_numbers=False,
    unicodes_replacement=False, seperate_mi=False,
)


def fold_digits(text: str) -> str:
    return text.translate(_DIGITS)


def literal_key(text: str) -> str:
    return " ".join(fold_digits(text).split())


def reference_key(text: str) -> str:
    return " ".join(normalize("NFKC", text).translate(_REFERENCE).casefold().split())


def persian_words(value: str) -> bool:
    return bool(value) and all(
        character == " " or (character.isalpha() and "آ" <= character <= "ی") for character in value
    )


def eligible_reference_text(value: str) -> bool:
    if len(value) > _MAX_REFERENCE:
        return False
    key = reference_key(value)
    return persian_words(key) and len(key.split()) <= _MAX_WORDS and len(key.split()[-1]) <= _MAX_TOKEN


def possessive_forms(label: str, *, allow_short: bool = False) -> set[str]:
    if (not allow_short and " " not in label) or not persian_words(label):
        return set()
    forms = {label + " من", label + "م", label + " م"}
    if label[-1] in _PLAIN_POSSESSIVE_ENDINGS:
        forms.update({label + "ام", label + " ام"})
    return forms


def compound_possessive_suffix(key: str, label: str) -> str | None:
    """Compare detached text with bounded compound forms of an authoritative base."""
    if not eligible_reference_text(label) or len(key) > _MAX_REFERENCE:
        return None
    possessives = ("م", "ام") if label[-1] in _PLAIN_POSSESSIVE_ENDINGS else ("م",)
    terminal = label.rsplit(" ", 1)[-1]
    for possessive in possessives:
        for marker in _INFORMAL_MARKERS:
            suffix = possessive + marker
            if key in {label + suffix, label + " " + suffix} and len(terminal + suffix) <= _MAX_TOKEN:
                return suffix
    return None


@dataclass(frozen=True)
class EvidenceSpan:
    start: int
    end: int
    original: str
    category: str
    comparison_operations: tuple[str, ...] = ()


def conflicting_source_type(message: str, start: int, value: str, source_type: str | None) -> bool:
    prefix = reference_key(message[:start]).split()
    opposite = {"account": "کارت", "card": "حساب"}.get(source_type)
    return bool(opposite and prefix and prefix[-1] == opposite
                and reference_key(value).partition(" ")[0] not in _TYPE_LABELS.values())


class PersianTextUnavailable(RuntimeError):
    """The required V2 linguistic dependency or its packaged resources failed to initialize."""


class PersianText:
    def __init__(self):
        try:
            from hazm import InformalNormalizer, Normalizer, WordTokenizer

            self._normalizer = Normalizer(**_NORMALIZER_OPTIONS)
            self._tokenizer = WordTokenizer(join_verb_parts=False)
            self._informal = InformalNormalizer(seperation_flag=False, **_NORMALIZER_OPTIONS)
        except Exception as error:
            raise PersianTextUnavailable("Hazm 0.12.1 and its packaged linguistic resources are required for V2.") from error
        self._lock = Lock()

    def supports_informal_suffix(self, token: str, base: str, suffix: str) -> bool:
        possessive, marker = suffix[:-1], suffix[-1:]
        expansion = _INFORMAL_MARKERS.get(marker)
        if (expansion is None or possessive not in {"م", "ام"}
                or len(token) > _MAX_TOKEN or not persian_words(token.replace("\u200c", ""))):
            return False
        if possessive == "ام" and base[-1:] not in _PLAIN_POSSESSIVE_ENDINGS:
            return False
        allowed = {f"{base}{possessive} {expansion}", f"{base} {possessive} {expansion}"}
        with self._lock:
            word = self._normalizer.normalize(token)
            if self._tokenizer.tokenize(word) != [word]:
                return False
            candidates = tuple(islice(self._informal.normalized_word(word), _MAX_CANDIDATES + 1))
        if len(candidates) > _MAX_CANDIDATES:
            return False
        generated = {
            reference_key(candidate) for candidate in candidates if len(candidate) <= _MAX_REFERENCE
        }
        # The attached object marker has a bounded compositional reading even
        # when Hazm's dictionary does not produce it for a registered label.
        if marker == "و" and reference_key(word) in {f"{base}{suffix}", f"{base} {suffix}"}:
            generated.add(f"{base}{possessive} را")
        return not allowed.isdisjoint(generated)

    def find_reference_span(self, message: str, value: str, source_type: str | None = None) -> tuple[EvidenceSpan | None, str]:
        """Search only windows anchored to an already-authorized comparison base."""
        if len(message) > _MAX_MESSAGE or len(value) > _MAX_REFERENCE:
            return None, "comparison_limit"
        if not eligible_reference_text(value):
            return None, "protected_or_unsupported_reference"
        words = reference_key(value).split()
        base = r"[\s\u200c]+".join(map(re.escape, words))
        pattern = rf"(?<![\w\u200c]){base}(?P<suffix>\u200c?(?:ام|م)[هو]?)?(?![\w\u200c])"
        windows = tuple(islice(re.finditer(pattern, message.translate(_LETTERS)), _MAX_WINDOWS + 1))
        if len(windows) > _MAX_WINDOWS:
            return None, "comparison_limit"
        if len(windows) > 1:
            return None, "ambiguous_evidence_span"
        if not windows:
            return None, "no_supported_span"
        match = windows[0]
        if conflicting_source_type(message, match.start(), value, source_type):
            return None, "incompatible_source_qualifier"
        suffix = (match["suffix"] or "").lstrip("\u200c")
        category = "character_or_spacing"
        if suffix in {"م", "ام"}:
            if suffix == "ام" and words[-1][-1] not in _PLAIN_POSSESSIVE_ENDINGS:
                return None, "unsupported_possessive"
            category = "possessive"
        elif suffix:
            token = words[-1] + match["suffix"]
            if not self.supports_informal_suffix(token, words[-1], suffix):
                return None, "unsupported_informal_suffix"
            category = "informal_possessive"
        base_end = match.start("suffix") if suffix else match.end()
        operations = []
        if message[match.start():base_end] != value:
            operations.append("character_or_spacing")
        if suffix:
            operations.append("possessive")
        if category == "informal_possessive":
            operations.append("attached_colloquial_marker")
        return EvidenceSpan(match.start(), match.end(), message[match.start():match.end()], category,
                            tuple(operations)), "matched"


_initialization_lock = Lock()
_processor: PersianText | None = None


def load_persian_text() -> PersianText:
    global _processor
    with _initialization_lock:
        if _processor is None:
            _processor = PersianText()
        return _processor
