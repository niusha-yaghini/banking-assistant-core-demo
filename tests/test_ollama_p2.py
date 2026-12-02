import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.ollama import OllamaConfig, OllamaRuntime, load_planner_config
from app.ollama_prompts import P2_1
from app.openrouter_smoke import SmokeError
from app.structured_proposal import STRUCTURED_FORMAT
from scripts.smoke_test_openrouter import synthetic_context


MODEL = "qwen3:4b-instruct-2507-q4_K_M"
AMBIGUOUS = ("20 تومن انتقال بده", {"kind": "START", "tool": "money_transfer", "slots": {"amount": "20 تومن"}})
RESOLVED = (
    "20 هزار تومان انتقال بده",
    {"kind": "START", "tool": "money_transfer", "slots": {"amount": "20 هزار تومان"}},
)


@pytest.mark.parametrize(("key", "value", "setting"), [
    ("OLLAMA_PROMPT_PROFILE", "unrecognized", "OLLAMA_PROMPT_PROFILE"),
    ("OLLAMA_OUTPUT_MODE", "native", "P2.1 requires"),
    ("LLM_REASONING_ENABLED", "true", "P2.1 requires"),
    ("OLLAMA_TOP_P", "nan", "OLLAMA_TOP_P"),
    ("OLLAMA_MIN_P", "1.1", "OLLAMA_MIN_P"),
    ("OLLAMA_TOP_K", "-1", "OLLAMA_TOP_K"),
    ("OLLAMA_SEED", "1.5", "OLLAMA_SEED"),
    ("LLM_TEMPERATURE", "3", "LLM_TEMPERATURE"),
    ("LLM_MAX_TOKENS", "4096", "LLM_MAX_TOKENS"),
])
def test_invalid_profile_configuration(monkeypatch, key, value, setting):
    environment = {"LLM_PROVIDER": "ollama", "OLLAMA_PROMPT_PROFILE": "p2.1"}
    environment[key] = value
    monkeypatch.setattr("app.ollama.read_environment", lambda _: environment)
    with pytest.raises(SmokeError, match=setting):
        load_planner_config()


@pytest.fixture
def playground(monkeypatch):
    environment = {
        "LLM_PROVIDER": "ollama", "LLM_MODEL": MODEL, "OLLAMA_PROMPT_PROFILE": "p2.1",
        "OLLAMA_NUM_GPU": "0", "OLLAMA_NUM_THREAD": "8", "OLLAMA_FEW_SHOT": "true",
        "LLM_SYNTHETIC_DEVELOPMENT_MODE": "true",
    }
    monkeypatch.setattr("app.ollama.read_environment", lambda _: environment)
    monkeypatch.setattr("app.main.load_config", load_planner_config)
    requests = []
    proposals = []

    def transport(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": MODEL}]})
        assert request.url.path == "/api/chat"
        requests.append(json.loads(request.content))
        proposal = proposals.pop(0)
        content = proposal if isinstance(proposal, str) else json.dumps(proposal, ensure_ascii=False)
        return httpx.Response(200, json={
            "model": MODEL, "done": True, "done_reason": "stop",
            "message": {"role": "assistant", "content": content, "thinking": "private trace"},
            "prompt_eval_count": 200, "prompt_eval_cached_count": 90, "eval_count": 30,
        })

    with TestClient(create_app(transport=httpx.MockTransport(transport))) as client:
        session = client.post("/api/sessions").json()["session_id"]
        yield client, f"/api/sessions/{session}", requests, proposals


@pytest.mark.parametrize(("prior", "message", "proposal", "decision"), [
    (None, *AMBIGUOUS, "ASK_CLARIFICATION"),
    (AMBIGUOUS, "20 هزار تومان",
     {"kind": "CONTINUE", "tool": "money_transfer", "slots": {"amount": "۲۰ هزار تومان"}}, "ASK_CLARIFICATION"),
    (RESOLVED, "به کارت علی بزن", {"kind": "CONTINUE", "tool": "money_transfer", "slots": {
        "transfer_method": "card", "transfer_method_evidence": "به کارت", "destination_reference": "کارت علی",
    }}, "TOOL_REQUEST"),
    (None, "موجودی حساب اصلیم رو بگو", {"kind": "START", "tool": "balance", "slots": {
        "source_type": "account", "source_reference": "حساب اصلیم",
    }}, "TOOL_REQUEST"),
    (None, "قسط وام ازدواجم رو پرداخت کن", {"kind": "START", "tool": "installment_payment",
     "slots": {"loan_reference": "وام ازدواجم"}}, "TOOL_REQUEST"),
    (RESOLVED, "بیخیال لغوش کن", {"kind": "CANCEL", "tool": "money_transfer"}, "CANCEL_TASK"),
    (None, "سلام خوبی؟", {"kind": "RESPOND", "response": "greeting"}, "SOCIAL_RESPONSE"),
    (None, "یه شعر برام بگو", {"kind": "RESPOND", "response": "unsupported"}, "UNSUPPORTED_REQUEST"),
    (None, "دویست هزار تومن بریز به کارت مریم", {"kind": "START", "tool": "money_transfer", "slots": {
        "amount": "دویست هزار تومن", "transfer_method": "card", "transfer_method_evidence": "به کارت",
        "destination_reference": "کارت مریم",
    }}, "ASK_CLARIFICATION"),
    (RESOLVED, "نه مبلغش رو ۷۵ هزار تومان کن",
     {"kind": "CORRECT", "tool": "money_transfer", "slots": {"amount": "۷۵ هزار تومان"}}, "ASK_CLARIFICATION"),
    (None, "موجودی کارت حقوقم رو میخوام", {"kind": "START", "tool": "balance", "slots": {
        "source_type": "card", "source_reference": "کارت حقوقم",
    }}, "TOOL_REQUEST"),
    (None, "قسط دوم وام مسکنم رو بده", {"kind": "START", "tool": "installment_payment", "slots": {
        "loan_reference": "وام مسکنم", "installment_reference": "قسط دوم",
    }}, "TOOL_REQUEST"),
    (RESOLVED, "دیگه نمیخوام انجامش بدی", {"kind": "CANCEL", "tool": "money_transfer"}, "CANCEL_TASK"),
    (None, "۵۰ هزار تومان", {"kind": "RESPOND", "response": "unsupported"}, "UNSUPPORTED_REQUEST"),
])
def test_p2_synthetic_scenarios(playground, prior, message, proposal, decision):
    client, url, requests, proposals = playground
    if prior:
        proposals.append(prior[1])
        response = client.post(f"{url}/messages", json={"message": prior[0]})
        assert response.status_code == 200
        task_id = response.json()["inference"]["committed_task"]["task_id"]
    proposals.append(proposal)
    response = client.post(f"{url}/messages", json={"message": message, "acknowledge_synthetic": True})
    assert response.status_code == 200
    inspection = response.json()["inference"]
    assert inspection["semantic_proposal"] == proposal
    assert inspection["output"]["decision"]["type"] == decision
    diagnostics = inspection["diagnostics"]
    assert diagnostics["attempted_decision"]["status"] == "committed"
    assert diagnostics["ollama"]["cached_prompt_tokens"] == 90
    if prior:
        assert inspection["committed_task"]["task_id"] == task_id
    if message == "20 هزار تومان":
        amount = diagnostics["normalized_slot_updates"]["amount"]
        assert diagnostics["digit_equivalence"] == "recovered"
        assert amount["raw_text"] == message
        assert amount["amount_rial"] == 200000
    if message.startswith("دویست"):
        assert inspection["committed_task"]["slots"]["amount"]["amount_rial"] is None

    body = requests[-1]
    assert len(requests) == (2 if prior else 1)
    assert body["model"] == MODEL and body["stream"] is False and body["keep_alive"] == "30m"
    assert body["format"] == "json" and "think" not in body and "tools" not in body
    assert body["options"] == {
        "temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0, "seed": 42,
        "num_gpu": 0, "num_thread": 8, "num_ctx": 4096, "num_predict": 256,
    }
    assert body["messages"][0] == {"role": "system", "content": P2_1}
    assert body["messages"][1]["content"].startswith("Context data (JSON): ")
    assert body["messages"][2:-1] == inspection["pre_inference"]["chat_history"]
    assert body["messages"][-1] == {"role": "user", "content": message}
    assert diagnostics["actual_ollama_request"]["few_shot"] == ""
    assert json.loads(diagnostics["actual_ollama_request"]["body"]) == body
    assert "private trace" not in response.text


@pytest.mark.parametrize(("message", "proposal", "category"), [
    ("سلام", "not JSON", "malformed_structured_json"),
    ("سلام", "[]", "invalid_proposal_object"),
    ("سلام", {"kind": "RESPOND", "response": "greeting", "tool": "balance"}, "extra_forbidden"),
    ("سلام", {"kind": "RESPOND", "response": "other"}, "literal_error"),
    ("سلام", {"kind": "CONTINUE", "tool": "money_transfer", "task_id": "invented"}, "invalid_task_reference"),
    ("به کارت علی بزن", {"kind": "CONTINUE", "tool": "money_transfer",
                         "slots": {"destination_reference": "کارت رضا"}}, "ungrounded_slot"),
    ("به کارت علی بزن", {"kind": "CONTINUE", "tool": "money_transfer",
                         "slots": {"loan_reference": "کارت علی"}}, "invalid_slot"),
    ("20 هزار تومان", {"kind": "CONTINUE", "tool": "money_transfer",
                       "slots": {"amount": "۲۱ هزار تومان"}}, "ungrounded_slot"),
    ("20 هزار تومان یا ٢٠ هزار تومان", {"kind": "CONTINUE", "tool": "money_transfer",
                                      "slots": {"amount": "۲۰ هزار تومان"}}, "ungrounded_slot"),
])
def test_json_rejection_preserves_committed_turn(playground, message, proposal, category):
    client, url, _, proposals = playground
    proposals.extend((AMBIGUOUS[1], proposal))
    assert client.post(f"{url}/messages", json={"message": AMBIGUOUS[0]}).status_code == 200
    before = client.get(url).json()
    result = client.post(f"{url}/messages", json={"message": message})
    assert result.status_code == 502
    failure = result.json()["diagnostics"]["validation_failure"]
    assert failure["category"] == category
    assert client.get(url).json() == before


@pytest.mark.parametrize(("mode", "expected"), [("native", None), ("structured", STRUCTURED_FORMAT)])
def test_legacy_generation_modes(mode, expected):
    def transport(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": MODEL}]})
        body = json.loads(request.content)
        assert body.get("format") == expected
        assert ("tools" in body) == (mode == "native")
        assert body["think"] is False and body["messages"][0]["content"] != P2_1
        return httpx.Response(200, json={
            "model": MODEL, "done": True, "done_reason": "stop",
            "message": {"role": "assistant", "content": '{"kind":"RESPOND","response":"greeting"}'},
        })

    runtime = OllamaRuntime(OllamaConfig(model=MODEL, output_mode=mode), httpx.MockTransport(transport))
    try:
        assert runtime.plan(synthetic_context("سلام"), {}).decision.type == "SOCIAL_RESPONSE"
    finally:
        runtime.close()
