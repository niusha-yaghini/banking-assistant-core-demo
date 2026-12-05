"""Source-only cases for the bounded linguistic matcher and its scoped evidence adapter."""

from sys import modules
from types import SimpleNamespace

import pytest

from app.v2 import persian_text
from app.v2.banking_fixtures import PRIMARY_CUSTOMER
from app.v2.banking_models import Card
from app.v2.contracts import AgentRequest, RequestContext
from app.v2.playground_evidence import _source_span, scoped_source_span


def test_process_processor_is_cached_after_success(monkeypatch):
    sentinel = object()
    attempts = []

    def initialize():
        attempts.append(1)
        return sentinel

    monkeypatch.setattr(persian_text, "_processor", None)
    monkeypatch.setattr(persian_text, "PersianText", initialize)
    assert persian_text.load_persian_text() is persian_text.load_persian_text() is sentinel
    assert attempts == [1]


def test_missing_packaged_resources_fail_initialization(monkeypatch):
    def unavailable(**options):
        raise FileNotFoundError("test-only lexical resource path")

    monkeypatch.setitem(modules, "hazm", SimpleNamespace(
        Normalizer=unavailable, WordTokenizer=object, InformalNormalizer=object,
    ))
    with pytest.raises(persian_text.PersianTextUnavailable, match="Hazm 0.12.1"):
        persian_text.PersianText()


def test_informal_candidate_stream_and_windows_are_bounded(monkeypatch):
    candidates_read = []

    def many_candidates(word):
        for index in range(1000):
            candidates_read.append(index)
            yield "حقوقم است"

    monkeypatch.setitem(modules, "hazm", SimpleNamespace(
        Normalizer=lambda **options: SimpleNamespace(normalize=lambda word: word),
        WordTokenizer=lambda **options: SimpleNamespace(tokenize=lambda word: [word]),
        InformalNormalizer=lambda **options: SimpleNamespace(normalized_word=many_candidates),
    ))
    processor = persian_text.PersianText()
    assert processor.find_reference_span("حقوقمه " * 9, "حقوق", "card") == (None, "comparison_limit")
    assert processor.find_reference_span(" " * 4001, "حقوق", "card") == (None, "comparison_limit")
    assert candidates_read == []
    assert processor.find_reference_span("کارت حقوقمه", "حقوق", "card") == (None, "unsupported_informal_suffix")
    assert len(candidates_read) == 9


def test_object_marker_uses_bounded_composition_when_hazm_has_no_expansion(monkeypatch):
    monkeypatch.setitem(modules, "hazm", SimpleNamespace(
        Normalizer=lambda **options: SimpleNamespace(normalize=lambda word: word),
        WordTokenizer=lambda **options: SimpleNamespace(tokenize=lambda word: [word]),
        InformalNormalizer=lambda **options: SimpleNamespace(normalized_word=lambda word: [word]),
    ))
    processor = persian_text.PersianText()
    for wording in ("اصلیامو", "اصلی‌امو", "اصلیمو"):
        message = f"موجودی حساب {wording} بگو"
        span, reason = processor.find_reference_span(message, "حساب اصلی", "account")
        assert reason == "matched"
        assert span.original == message[span.start:span.end] == f"حساب {wording}"
    assert processor.find_reference_span("حقوقمه", "حقوق", "card") == (None, "unsupported_informal_suffix")
    assert processor.find_reference_span("حقوقامو", "حقوق", "card") == (None, "unsupported_informal_suffix")
    assert processor.find_reference_span("ناحقوقمو", "حقوق", "card") == (None, "no_supported_span")


@pytest.mark.parametrize(("labels", "message", "expected"), [
    (("کارت حقوق", "کارت حقوق"), "کارت حقوقم", "ambiguous_scoped_reference"),
    (("کارت حقوق", "کارت حقوقم"), "کارت حقوقم", "conflicting_scoped_alias"),
])
def test_colliding_scoped_aliases_are_rejected(labels, message, expected):
    cards = [
        Card(card_id=f"card-{index}", account_id=f"account-{index}", masked_reference="SYN-****",
             alias=label)
        for index, label in enumerate(labels)
    ]
    context = RequestContext(request_id="request", session_id="session", customer_id=PRIMARY_CUSTOMER)
    request = AgentRequest(context=context, message=message)
    bank = SimpleNamespace(get_customer_cards=lambda scope: cards if scope == context else [])
    assert scoped_source_span(
        request, "حقوق", "card", bank=bank, persian=persian_text.load_persian_text(),
    ) == (None, expected)


def test_literal_evidence_preserves_protected_values():
    message = "به مریم وام نده و از کارت ۱۲۳-۴۵۶، ۲۰ هزار تومان منتقل نکن"
    for value in ("مریم", "وام", "کارت", "۲۰ هزار تومان", "نده", "نکن"):
        span = _source_span(message, value)
        assert span.original == value == message[span.start:span.end]
    assert _source_span(message, "مر", reference=True) is None
    assert _source_span(message, "123", reference=True) is None
    assert _source_span(message, "۲۰ میلیون تومان") is None
    assert _source_span(message, "بده") is None
    assert persian_text.literal_key("مريم کارت وام نکن") == "مريم کارت وام نکن"
