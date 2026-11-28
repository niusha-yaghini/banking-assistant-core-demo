"""Fast tests for grounding, authorization, and versioned dialogue."""
import asyncio
import time
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from niusha.api import create_app
from niusha.banking import BankingContext, DEMO_USER, FixtureRepository, ReadInput, run_read, signed
from niusha.contracts import BankingResult, EntityCandidate, NLUResult
from niusha.conversation import ConversationOrchestrator, DialogueState, money
from niusha.nlu import BoundedInference, InferenceUnavailable, decode_spans
from niusha.parser import RoutingError, parse_read_plan, parse_tasks
from tools.niusha_mvp.prepare import BIO, normalize

COMPOUND = "ببین آخرین تراکنشم چقد بوده و الان چقد پول تو کارتمه؟"
HISTORY = "ACCOUNT_CARD_INQUIRY"
BALANCE = "BALANCE_INQUIRY"


def result(text, labels=(HISTORY, BALANCE), entities=()):
    normalized, _ = normalize(text)
    return NLUResult(normalized_text=normalized, predicted_capabilities=labels,
                     intent_scores={label: .9 for label in labels}, entities=entities,
                     model_identifier="test-double", model_revision="test", inference_ms=1)


class DemoModel:
    def infer(self, text):
        return result(text)


class Executor:
    def __init__(self, fail_history=False):
        self.calls = []
        self.fail_history = fail_history

    async def start(self):
        pass

    async def close(self):
        pass

    async def execute(self, context, task, reference=None):
        self.calls.append(task.expected_operation)
        if self.fail_history and task.expected_operation == "get_recent_transactions":
            return BankingResult(status="UNAVAILABLE")
        request = ReadInput(context=signed(context, b"test"), reference=reference,
                            kind=task.resource_kind, hint=None if reference else task.resource_hint,
                            limit=1)
        return run_read(task.expected_operation, request, b"test", FixtureRepository())


def context(user=DEMO_USER):
    return BankingContext(request_id="test", user_reference=user, session_id="session",
                          expires_at=int(time.time()) + 15)


@pytest.mark.parametrize("text, expected", [
    (COMPOUND, ("get_recent_transactions", "get_balance")),
    ("آخرین تراکنشم چقدر بوده و موجودی کارتم چقدره؟", ("get_recent_transactions", "get_balance")),
    ("موجودیمو بگو و آخرین تراکنشم رو هم چک کن.", ("get_balance", "get_recent_transactions")),
    ("اول ببین آخرین پولی که جابه‌جا کردم چقدر بوده، بعد موجودی حسابمو بگو.",
     ("get_recent_transactions", "get_balance")),
    ("چقدر تو کارتم پول دارم؟", ("get_balance",)),
    ("آخرین تراکنش حسابم چی بوده؟", ("get_recent_transactions",)),
    ("موجودی حسابم رو بررسی کن.", ("get_balance",)),
    ("هوا امروز خوبه، لطفاً موجودی حسابم را اعلام کنید.", ("get_balance",)),
    ("می‌خوام بدونم بعد از خرید دیروز چقدر تو کارتم مونده.", ("get_balance",)),
])
def test_grounding_order_and_spans(text, expected):
    tasks = parse_tasks(text, result(text))
    assert tuple(t.expected_operation for t in tasks) == expected
    assert [t.requested_order for t in tasks] == list(range(1, len(tasks) + 1))
    assert all(0 <= a < b <= len(text) for a, b in (t.source_span for t in tasks))
    assert all(a.source_span[1] <= b.source_span[0] for a, b in zip(tasks, tasks[1:]))
    assert len({t.candidate_id for t in tasks}) == len(tasks)
    assert all(not t.depends_on for t in tasks)


def test_model_evidence_and_unsupported_are_required():
    for text, nlu, expected in (
        ("موجودی کارتم چقدره؟", result("موجودی کارتم چقدره؟", (HISTORY,)), "CLARIFICATION_REQUIRED"),
        ("موجودیمو بگو و قبض رو پرداخت کن", result("موجودیمو بگو و قبض رو پرداخت کن"), "UNSUPPORTED"),
    ):
        with pytest.raises(RoutingError) as exc:
            parse_tasks(text, nlu)
        assert exc.value.outcome == expected


def test_compound_keeps_grounded_clauses_when_one_label_is_missing():
    restored = parse_read_plan(COMPOUND, result(COMPOUND, (HISTORY,)))
    assert [task.expected_operation for task in restored.tasks] == ["get_recent_transactions", "get_balance"]
    assert restored.tasks[1].resource_kind == "card"
    assert not restored.needs_clarification

    balance_only = parse_read_plan(COMPOUND, result(COMPOUND, (BALANCE,)))
    assert [task.expected_operation for task in balance_only.tasks] == ["get_balance"]
    assert balance_only.needs_clarification

    text = "آخرین تراکنشم رو بگو و موجودی کارت کدوم بانک بهتره؟"
    history_only = parse_read_plan(text, result(text, (HISTORY,)))
    assert [task.expected_operation for task in history_only.tasks] == ["get_recent_transactions"]
    assert history_only.needs_clarification


def test_entity_association_and_original_span():
    text = "آخرین تراکنشم را بگو و موجودی كارت   کبود را اعلام کن"
    normalized, alignment = normalize(text)
    a = normalized.index("کبود")
    e = EntityCandidate(entity_id="e1", entity_type="SOURCE_CARD",
                        original_span=(text.index("کبود"), text.index("کبود") + 4),
                        normalized_span=(a, a + 4))
    first, second = parse_tasks(text, result(text, entities=(e,)))
    assert not first.entity_ids and second.entity_ids == ("e1",)
    assert second.resource_hint == "کبود"
    decoded = decode_spans(normalized, alignment, [[a, a + 2], [a + 2, a + 4]],
                           [BIO.index("B-SOURCE_CARD"), BIO.index("O")])
    assert decoded[0].original_span == e.original_span


def test_independent_banking_auth_masking_and_limits():
    repo = FixtureRepository()
    active = signed(context(), b"test")
    history = run_read("get_recent_transactions", ReadInput(context=active, limit=1), b"test", repo)
    assert history.transactions[0].amount_irr == 2_500_000
    assert history.transactions[0].masked_resource == "\u2022\u2022\u2022\u2022 1200"
    for name in ("get_recent_transactions", "get_balance"):
        assert run_read(name, ReadInput(context=active, reference="c-foreign"), b"test", repo).status == "UNAUTHORIZED_RESOURCE"
        assert run_read(name, ReadInput(context=context()), b"test", repo).status == "INVALID_SESSION"
    for limit in (0, 21, True, "1"):
        with pytest.raises(ValidationError):
            ReadInput(context=active, limit=limit)
    assert money(123) == "۱۲۳ ریال"


def test_partial_result_is_authoritative():
    async def go():
        executor = Executor(fail_history=True)
        worker = BoundedInference(DemoModel())
        try:
            state = DialogueState()
            response = await ConversationOrchestrator(worker, executor).turn(
                COMPOUND, state, context(), "formal", True)
            assert executor.calls == ["get_recent_transactions", "get_balance"]
            assert state.version == 1 and state.active is None
            assert [t.status for t in state.tasks] == ["FAILED", "COMPLETED"]
            assert [t.version for t in state.tasks] == [2, 2]
            assert response["response_type"] == "PARTIAL_RESULT"
            assert "۳٬۴۰۰٬۰۰۰" in response["message"] and "۲۵۰٬۰۰۰" not in response["message"]
        finally:
            await worker.close()
    asyncio.run(go())


def test_timed_out_inference_remains_bounded():
    class Slow:
        def infer(self, text):
            time.sleep(.1)
            return result(text)

    async def go():
        worker = BoundedInference(Slow(), capacity=1, timeout=.01)
        try:
            with pytest.raises(InferenceUnavailable):
                await worker.infer(COMPOUND)
            with pytest.raises(InferenceUnavailable, match="queue"):
                await worker.infer(COMPOUND)
        finally:
            await worker.close()
    asyncio.run(go())


def test_version_replay_clarification_and_isolation():
    async def go():
        executor = Executor()
        app = create_app(DemoModel, lambda: executor, diagnostics=False)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
                session = (await client.post("/api/v1/sessions", json={"fixture": "multiple_cards"})).json()
                other = (await client.post("/api/v1/sessions", json={})).json()
                payload = {"session_id": session["session_id"], "request_id": str(uuid4()),
                           "expected_state_version": 0, "message": "موجودی کارتم چقدره؟"}
                token = {"Authorization": "Bearer " + session["token"]}
                private_input = "synthetic-sensitive-value"
                invalid = await client.post("/api/v1/chat", json={**payload, "session_id": private_input},
                                            headers=token)
                assert invalid.status_code == 422 and private_input not in invalid.text
                bad = await client.post("/api/v1/chat", json=payload, headers={"Authorization": "Bearer " + other["token"]})
                assert bad.status_code == 401
                first = (await client.post("/api/v1/chat", json=payload, headers=token)).json()
                assert first["response_type"] == "CLARIFICATION_REQUIRED"
                assert "3201" in first["message"] and "3202" in first["message"]
                assert "diagnostics" not in first
                assert (await client.post("/api/v1/chat", json=payload, headers=token)).json() == first
                continuation = {**payload, "request_id": str(uuid4()), "message": "دومی"}
                assert (await client.post("/api/v1/chat", json=continuation, headers=token)).status_code == 409
                continuation["expected_state_version"] = 1
                second = (await client.post("/api/v1/chat", json=continuation, headers=token)).json()
                assert second["response_type"] == "RESULT" and second["state_version"] == 2
                assert "۳۳٬۰۰۰" in second["message"]
                assert executor.calls == ["get_balance", "get_balance"]
    asyncio.run(go())


def test_contextual_acceptance_and_compound_continuation():
    async def go():
        executor = Executor()
        worker = BoundedInference(DemoModel())
        try:
            conversation = ConversationOrchestrator(worker, executor)
            state = DialogueState()
            first = await conversation.turn("آخرین تراکنشم رو بگو", state, context(), "formal", True)
            assert first["response_type"] == "OFFER"
            assert executor.calls == []
            accepted = await conversation.turn("اوکی بگو", state, context(), "formal", True)
            assert accepted["response_type"] == "RESULT"
            assert accepted["diagnostics"]["dialogue_context"]["control"] == "AFFIRM"
            await conversation.turn("آخرین تراکنشم رو بگو", state, context(), "formal", True)
            combined = await conversation.turn(
                "آره همون تراکنش رو بگو، بعدش موجودی کارتم رو هم بررسی کن.",
                state, context(), "formal", True)
            assert combined["response_type"] == "RESULT"
            assert executor.calls == ["get_recent_transactions", "get_recent_transactions", "get_balance"]
        finally:
            await worker.close()
    asyncio.run(go())
