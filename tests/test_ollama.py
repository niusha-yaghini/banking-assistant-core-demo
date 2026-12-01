import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.amount_policy import interpret_amount
from app.compact_planner import current_evidence, derive_output
from app.contracts import State
from app.main import create_app
from app.ollama import STRUCTURED_EXAMPLES, STRUCTURED_FOLLOW_UP, OllamaConfig, OllamaRuntime, load_planner_config
from app.openrouter_smoke import SmokeError, native_slot_evidence
from app.structured_proposal import STRUCTURED_FORMAT, validate_semantic_proposal
from app.task_policy import CLARIFICATIONS, SOCIAL_REPLIES, apply_proposal
from app.tools_catalog import TOOLS_CATALOG
from conftest import BALANCE, BALANCE_EMPTY, INSTALLMENT, TRANSFER, TRANSFER_MESSAGE, semantic_wire, envelope, wire_slots
from scripts.smoke_test_openrouter import synthetic_context
from scripts.smoke_test_ollama import BALANCE_REPRO, _diagnose_balance, _inspect_message


MODEL = "qwen3:4b"


def native_call(name="balance", **arguments):
    return {"function": {"name": name, "arguments": wire_slots(arguments)}}


def native_response(*calls, content="", **overrides):
    return {
        "model": MODEL, "done": True, "done_reason": "stop",
        "message": {"role": "assistant", "content": content, "tool_calls": list(calls),
                    "thinking": "private model trace"},
        "load_duration": 3_000_000, "prompt_eval_duration": 100_000_000,
        "eval_duration": 200_000_000, "total_duration": 303_000_000,
        "prompt_eval_count": 40, "prompt_eval_cached_count": 10, "eval_count": 20,
        **overrides,
    }


@pytest.fixture
def local_app(monkeypatch):
    monkeypatch.setattr("app.main.load_config", OllamaConfig)

    def build(chat, *, model=None):
        def handle(request):
            assert request.url.host == "127.0.0.1"
            assert "authorization" not in request.headers
            if request.url.path == "/api/tags":
                assert request.method == "GET"
                return httpx.Response(200, json={"models": [model or {"name": MODEL}]})
            assert request.method == "POST" and request.url.path == "/api/chat"
            return chat(json.loads(request.content))

        return create_app(transport=httpx.MockTransport(handle))

    return build


def session(client):
    initial = client.post("/api/sessions").json()
    return f"/api/sessions/{initial['session_id']}", initial


@pytest.mark.parametrize(("synthetic", "acknowledge", "message", "capture_expected"), [
    (True, True, "\u0633\u0644\u0627\u0645", True),
    (True, False, "hello", False),
    (False, True, "hello", False),
    (True, True, "The password is fake-development-text", False),
])
def test_exact_request_inspection_gates_and_preserves_failed_attempt(
    monkeypatch, synthetic, acknowledge, message, capture_expected,
):
    config = OllamaConfig(synthetic_development_mode=synthetic, output_mode="structured", few_shot=True)
    monkeypatch.setattr("app.main.load_config", lambda: config)
    bodies = []

    def handle(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": MODEL}]})
        assert request.url.path == "/api/chat"
        assert "authorization" not in request.headers
        bodies.append(request.content)
        if len(bodies) == 2:
            raise httpx.ReadTimeout("private timeout detail", request=request)
        return httpx.Response(200, json=native_response(content='{"kind":"RESPOND","response":"greeting"}'))

    with TestClient(create_app(transport=httpx.MockTransport(handle))) as client:
        url, initial = session(client)
        assert initial["inspection_acknowledgement_available"] is synthetic
        result = client.post(f"{url}/messages", json={"message": message, "acknowledge_synthetic": acknowledge})
        assert result.status_code == 200
        before = client.get(url).json()
        capture = before["inference"]["diagnostics"].get("actual_ollama_request")
        assert (capture is not None) is capture_expected
        if capture:
            assert capture["body"].encode("utf-8") == bodies[0]
            body = json.loads(capture["body"])
            assert body["messages"][0]["content"].endswith(capture["few_shot"])
            assert body["messages"][-1] == {"role": "user", "content": message}
            assert body["format"] == STRUCTURED_FORMAT
            assert "private model trace" not in capture["body"]
        failed = client.post(f"{url}/messages", json={"message": "hello again"})
        assert failed.status_code == 504
        failed_capture = failed.json()["diagnostics"].get("actual_ollama_request")
        assert (failed_capture is not None) is capture_expected
        if failed_capture:
            assert failed_capture["body"].encode("utf-8") == bodies[1]
            assert failed_capture["request_id"] != capture["request_id"]
        assert client.get(url).json() == before


@pytest.mark.parametrize(("message", "call", "content", "expected", "reply"), [
    ("موجودی کارت اصلی", native_call(**BALANCE), "", envelope(
        operation="CREATE_TASK", tool="balance", slots=BALANCE,
        decision={"type": "TOOL_REQUEST", "tool": "balance"},
    ), "balance"),
    ("موجودی چقدره؟", native_call(**BALANCE_EMPTY), "", envelope(
        operation="CREATE_TASK", tool="balance", slots=BALANCE_EMPTY,
        decision={"type": "ASK_CLARIFICATION", "slot": "source_type"},
    ), CLARIFICATIONS["source_type"]),
    ("پرداخت قسط ازدواج", native_call("installment_payment", **INSTALLMENT), "", envelope(
        operation="CREATE_TASK", tool="installment_payment", slots=INSTALLMENT,
        decision={"type": "TOOL_REQUEST", "tool": "installment_payment"},
    ), "installment_payment"),
    (TRANSFER_MESSAGE, native_call("money_transfer", **TRANSFER), "", envelope(
        operation="CREATE_TASK", tool="money_transfer", slots=TRANSFER,
        decision={"type": "TOOL_REQUEST", "tool": "money_transfer"},
    ), "money_transfer"),
    ("سلام", None, json.dumps(semantic_wire(envelope())), envelope(), SOCIAL_REPLIES["greeting"]),
])
def test_local_chat_contract_and_diagnostics(local_app, message, call, content, expected, reply):
    requests = []

    def chat(body):
        requests.append(body)
        return httpx.Response(200, json=native_response(*([call] if call else []), content=content))

    with TestClient(local_app(chat)) as client:
        url, initial = session(client)
        result = client.post(f"{url}/messages", json={"message": message}).json()
        expected_entities = native_slot_evidence(expected["state_update"]["slots"], message) if call else []
        if call and (proof := call["function"]["arguments"].get("transfer_method_evidence")):
            expected_entities.append(current_evidence("transfer_method", proof, message))
        assert result["inference"]["output"] == {
            **expected, "entities": expected_entities,
        }
        assert len(requests) == 1
        request = requests[0]
        assert request["model"] == MODEL
        assert request["think"] is request["stream"] is False
        assert request["keep_alive"] == "30m"
        assert request["options"] == {"temperature": 0, "num_ctx": 4096, "num_predict": 1024}
        before = result["inference"]["pre_inference"]
        assert len(before) == 6 and before["state"] == initial["planner_input"]["state"]
        assert request["messages"][-1] == {"role": "user", "content": message}
        assert [item["function"]["name"] for item in request["tools"]] == [item["name"] for item in before["tools_catalog"]]
        assert result["messages"][-1]["content"] == reply
        diagnostics = result["inference"]["diagnostics"]
        assert diagnostics["model"] == MODEL and diagnostics["provider"] == "ollama"
        assert diagnostics["schema_validation"] == "passed"
        assert diagnostics["external_http_request_count"] == 2
        assert diagnostics["prompt_tokens"] == 40 and diagnostics["completion_tokens"] == 20
        assert diagnostics["timings_ms"]["total_backend"] >= 0
        assert diagnostics["ollama"] == {
            "model_load_duration_ms": 3, "prompt_evaluation_duration_ms": 100,
            "generation_duration_ms": 200, "ollama_total_duration_ms": 303,
            "prompt_tokens_per_second": 300, "generation_tokens_per_second": 100,
            "cached_prompt_tokens": 10,
        }
        assert "private model trace" not in json.dumps(result)
        assert client.post(f"{url}/reset").json() == initial


@pytest.mark.parametrize("fault", [
    "malformed", "multiple", "unknown", "missing", "timeout", "connection", "redirect",
    "incomplete", "text_tool", "thinking_markup", "malformed_native", "empty",
])
def test_local_failure_does_not_commit_or_retry(local_app, fault):
    calls = 0

    def fail(body):
        nonlocal calls
        calls += 1
        if fault == "malformed":
            return httpx.Response(200, text="invalid body")
        if fault == "timeout":
            raise httpx.ReadTimeout("private upstream details")
        if fault == "connection":
            raise httpx.ConnectError("private upstream details")
        if fault == "redirect":
            return httpx.Response(307, headers={"Location": "https://example.invalid/api/chat"})
        payload = {
            "multiple": native_response(native_call(source=None), native_call(source=None)),
            "unknown": native_response(native_call("not_a_tool")),
            "missing": native_response(native_call()),
            "incomplete": native_response(done=False),
            "text_tool": native_response(content='{"name":"balance","arguments":{"source":null}}'),
            "thinking_markup": native_response(content="<think>private trace</think>"),
            "malformed_native": native_response({"function": {"name": "balance", "arguments": "private string"}}),
            "empty": native_response(),
        }[fault]
        return httpx.Response(200, json=payload)

    with TestClient(local_app(fail)) as client:
        url, initial = session(client)
        result = client.post(f"{url}/messages", json={"message": "پیام ساختگی"})
        assert result.status_code == (504 if fault == "timeout" else 502) and calls == 1
        assert result.json()["turn_committed"] is False
        assert "private" not in result.text
        expected = {
            "malformed": "other_schema_validation_error", "multiple": "multiple_tool_calls",
            "unknown": "unknown_tool", "missing": "missing_required_argument",
            "text_tool": "textual_tool_call", "thinking_markup": "internal_markup",
            "malformed_native": "malformed_native_tool_call", "empty": "empty_response",
        }
        diagnostics = result.json()["diagnostics"]
        assert "native_inspection" not in diagnostics
        if fault in expected:
            assert diagnostics["validation_failure"]["category"] == expected[fault]
        assert client.get(url).json() == initial


@pytest.mark.parametrize("inspect_native", [False, True])
def test_standalone_balance_diagnostic_changes_only_wire_tools(capsys, inspect_native):
    requests = []

    def handle(request):
        if request.method == "GET":
            return httpx.Response(200, json={"models": [{"name": MODEL}]})
        body = json.loads(request.content)
        requests.append(body)
        payload = (
            native_response(content='{"name":"balance","arguments":{"source":"حساب اصلیم"}}')
            if len(requests) == 1 else native_response(native_call(source_type="account", source_reference="حساب اصلیم"))
        )
        return httpx.Response(200, json=payload)

    runtime = OllamaRuntime(OllamaConfig(), httpx.MockTransport(handle))
    try:
        assert _diagnose_balance(runtime, inspect_native) == 1
    finally:
        runtime.close()
    first, second = requests
    assert first["tools"][:1] == second["tools"]
    assert len(first["tools"]) == 3
    assert {k: v for k, v in first.items() if k != "tools"} == {
        k: v for k, v in second.items() if k != "tools"
    }
    assert first["messages"][-1]["content"] == BALANCE_REPRO
    assert '"tool_calls": []' in first["messages"][1]["content"]
    captured = capsys.readouterr().out
    assert "private model trace" not in captured
    reports = [json.loads(line) for line in captured.splitlines()]
    assert reports[0]["diagnostics"]["validation_failure"]["category"] == "textual_tool_call"
    assert reports[1]["exact_decision_match"] is True
    assert all(("native_inspection" in report) == inspect_native for report in reports)


def test_native_inspection_redacts_thought_markup_and_credentials():
    message = {
        "content": "<think>hidden reasoning</think>",
        "tool_calls": [native_call(source_type="account", source_reference="Bearer private-token")],
        "thinking": "also hidden",
    }
    displayed = json.dumps(_inspect_message(message))
    assert "hidden" not in displayed and "private-token" not in displayed


def test_local_remote_alias_rejected_before_chat(local_app):
    def unexpected(body):
        pytest.fail("Prompt sent to remote alias")

    with TestClient(local_app(unexpected, model={"name": MODEL, "remote_host": "https://ollama.com"})) as client:
        url, initial = session(client)
        result = client.post(f"{url}/messages", json={"message": "پیام ساختگی"})
        assert result.status_code == 502
        assert result.json()["diagnostics"]["external_http_request_count"] == 1
        assert client.get(url).json() == initial


@pytest.mark.parametrize("overrides", [
    {"base_url": "https://ollama.com"}, {"base_url": "http://127.0.0.1.evil.test"},
    {"base_url": "http://127.0.0.1:11434/api"}, {"base_url": "http://127.0.0.1@evil.test"},
    {"model": "qwen3:cloud"}, {"model": "qwen3:1.7b-cloud"}, {"data_collection": "allow"},
])
def test_ollama_rejects_cloud_configuration(overrides):
    with pytest.raises(SmokeError):
        OllamaConfig(**overrides)


def test_env_explicitly_selects_ollama_without_credentials(monkeypatch):
    monkeypatch.setattr("app.ollama.read_environment", lambda path: {"LLM_PROVIDER": "ollama"})
    assert load_planner_config() == OllamaConfig()
    monkeypatch.setattr("app.ollama.read_environment", lambda path: {"LLM_PROVIDER": "unexpected"})
    with pytest.raises(SmokeError, match="LLM_PROVIDER"):
        load_planner_config()


def test_timeout_uses_existing_environment_setting(tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_BASE_URL", OllamaConfig.base_url)
    monkeypatch.setenv("LLM_MODEL", OllamaConfig.model)
    monkeypatch.setenv("LLM_DATA_COLLECTION", "deny")
    monkeypatch.delenv("LLM_TIMEOUT_SECONDS", raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_TIMEOUT_SECONDS=120\n", encoding="utf-8")
    assert load_planner_config(env_file).timeout == 120
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "90")
    assert load_planner_config(env_file).timeout == 90


@pytest.mark.parametrize(("exception", "kind", "stage"), [
    (httpx.ConnectTimeout, "connect", "completion_request"),
    (httpx.ReadTimeout, "read", "completion_request"),
    (httpx.PoolTimeout, "pool", "completion_request"),
    (httpx.WriteTimeout, "write", "completion_request"),
    (httpx.ReadTimeout, "read", "local_model_catalog_request"),
])
def test_timeout_reports_pre_inference_sizes_and_preserves_session(monkeypatch, exception, kind, stage):
    config = OllamaConfig(timeout=120, output_mode="structured", few_shot=True, num_gpu=0, num_thread=8)
    monkeypatch.setattr("app.main.load_config", lambda: config)
    requests = []
    selected = envelope(operation="CREATE_TASK", tool="balance", slots=BALANCE,
                        decision={"type": "TOOL_REQUEST", "tool": "balance"})

    def handle(request):
        requests.append(request)
        if request.url.path == "/api/tags":
            if len(requests) == 3 and stage == "local_model_catalog_request":
                raise exception("private exception details", request=request)
            return httpx.Response(200, json={"models": [{"name": MODEL}]})
        if len(requests) == 2:
            return httpx.Response(200, json=native_response(content=json.dumps(semantic_wire(selected), ensure_ascii=False)))
        raise exception("private exception details", request=request)

    with TestClient(create_app(transport=httpx.MockTransport(handle))) as client:
        url, _ = session(client)
        assert client.post(f"{url}/messages", json={"message": "موجودی کارت اصلی رو بگو"}).status_code == 200
        before = client.get(url).json()
        result = client.post(f"{url}/messages", json={"message": "20 تومن منتقل کن"})
        assert result.status_code == 504
        body = result.json()
        assert body["turn_committed"] is False
        assert "private exception details" not in result.text and "20 تومن منتقل کن" not in result.text
        diagnostics = body["diagnostics"]
        assert diagnostics["ollama_timeout"] == {"kind": kind, "stage": stage}
        assert diagnostics["ollama_timeout_seconds"] == dict.fromkeys(("connect", "read", "pool", "write"), 120)
        assert diagnostics["schema_validation"] == "not run"
        assert diagnostics["validation_failure"] is None
        assert diagnostics["prompt_tokens"] is diagnostics["completion_tokens"] is None
        sizes = diagnostics["ollama_request_size"]
        assert sizes["planner_input_chars"] > 0
        assert sizes["requested_num_ctx"] == 4096 and sizes["requested_num_predict"] == 1024
        assert 0 < sizes["few_shot_chars"] < sizes["system_prompt_chars"]
        if stage == "completion_request":
            sent = requests[-1]
            wire = json.loads(sent.content)
            assert sizes["system_prompt_chars"] == len(wire["messages"][0]["content"])
            assert sizes["request_body_bytes"] == len(sent.content)
            assert sizes["structured_schema_bytes"] == len(json.dumps(
                wire["format"], ensure_ascii=False, separators=(",", ":"),
            ).encode("utf-8"))
        assert len(requests) == (4 if stage == "completion_request" else 3)
        assert client.get(url).json() == before


@pytest.mark.parametrize("settings", [
    {"num_gpu": -1}, {"num_gpu": True}, {"num_thread": 0},
    {"output_mode": "automatic"}, {"few_shot": True},
])
def test_invalid_execution_settings(settings):
    with pytest.raises(SmokeError):
        OllamaConfig(**settings)


def test_environment_preserves_explicit_zero(monkeypatch):
    monkeypatch.setattr("app.ollama.read_environment", lambda path: {
        "LLM_PROVIDER": "ollama", "OLLAMA_NUM_GPU": "0", "OLLAMA_NUM_THREAD": "8",
        "OLLAMA_OUTPUT_MODE": "structured", "OLLAMA_FEW_SHOT": "true",
    })
    config = load_planner_config()
    assert (config.num_gpu, config.num_thread, config.output_mode, config.few_shot) == (
        0, 8, "structured", True,
    )


def transfer_proposal(message, raw, *, method=None, recipient=None, destination=None):
    amount = interpret_amount(raw) if raw else None
    slots = {
        "amount": amount.model_dump() if amount else None,
        "transfer_method": method, "source_reference": None,
        "recipient_name": recipient, "destination_reference": destination,
    }
    return envelope(
        operation="CREATE_TASK", tool="money_transfer", slots=slots,
        entities=native_slot_evidence(slots, message),
        decision={"type": "ASK_CLARIFICATION", "slot": (
            "amount" if amount is None else "amount.scale" if amount.status == "AMBIGUOUS_SCALE" else "amount.number"
        )},
    )


SCALE_REPLY = "۲۰ هزار تومان یا ۲۰ میلیون تومان؟"


@pytest.mark.parametrize(("message", "decision", "reply"), [
    ("20 تومن انتقال بده", transfer_proposal("20 تومن انتقال بده", "20 تومن"), SCALE_REPLY),
    ("20 تومن به کارت علی پول بزن",
     transfer_proposal("20 تومن به کارت علی پول بزن", "20 تومن", method="card", recipient="علی", destination="کارت علی"),
     SCALE_REPLY),
    ("پول بزن به علی", transfer_proposal("پول بزن به علی", None, method="recipient", recipient="علی"), CLARIFICATIONS["amount"]),
    ("پنجاه هزار تومان بزن به علی",
     transfer_proposal("پنجاه هزار تومان بزن به علی", "پنجاه هزار تومان", method="recipient", recipient="علی"),
     CLARIFICATIONS["amount.number"]),
    ("چقد پول دارم", envelope(
        operation="CREATE_TASK", tool="balance", slots=BALANCE_EMPTY,
        decision={"type": "ASK_CLARIFICATION", "slot": "source_type"},
    ), CLARIFICATIONS["source_type"]),
    ("موجودی کارت اصلیم رو بگو", envelope(
        operation="CREATE_TASK", tool="balance",
        slots={"source_type": "card", "source_reference": "کارت اصلیم"},
        decision={"type": "TOOL_REQUEST", "tool": "balance"},
    ), "balance"),
    ("قسط وام ازدواجم رو بده", envelope(
        operation="CREATE_TASK", tool="installment_payment",
        slots={**INSTALLMENT, "loan_reference": "وام ازدواجم"},
        decision={"type": "TOOL_REQUEST", "tool": "installment_payment"},
    ), "installment_payment"),
    ("سلام", envelope(), SOCIAL_REPLIES["greeting"]),
    ("خداحافظ", envelope(decision={"type": "SOCIAL_RESPONSE", "response_id": "goodbye"}), SOCIAL_REPLIES["goodbye"]),
    ("هوا امروز چطوره", envelope(decision={"type": "UNSUPPORTED_REQUEST"}), "این درخواست در این نسخه پشتیبانی نمی‌شود."),
])
def test_structured_adapter_commits_canonical_decisions(local_app, monkeypatch, message, decision, reply):
    monkeypatch.setattr("app.main.load_config", lambda: OllamaConfig(
        num_gpu=0, num_thread=8, output_mode="structured", few_shot=True,
    ))

    def infer(body):
        assert "tools" not in body and body["think"] is False
        assert body["options"]["num_gpu"] == 0 and body["options"]["num_thread"] == 8
        assert "Synthetic examples" in body["messages"][0]["content"]
        assert "Synthetic examples" not in body["messages"][1]["content"]
        catalog = json.loads(body["messages"][1]["content"].split("Tools Catalog (JSON): ")[1])
        assert [item["name"] for item in catalog] == ["balance", "installment_payment", "money_transfer"]
        assert all(set(item) == {"name", "description"} for item in catalog)
        assert body["messages"][-1] == {"role": "user", "content": message}
        format_schema = body["format"]
        assert "$ref" not in json.dumps(format_schema) and "discriminator" not in json.dumps(format_schema)
        assert format_schema == STRUCTURED_FORMAT
        return httpx.Response(200, json=native_response(content=json.dumps(semantic_wire(decision), ensure_ascii=False)))

    with TestClient(local_app(infer)) as client:
        url, _ = session(client)
        result = client.post(f"{url}/messages", json={"message": message})
        assert result.status_code == 200
        payload = result.json()
        assert payload["inference"]["output"]["decision"] == decision["decision"]
        assert payload["inference"]["semantic_proposal"] == semantic_wire(decision)
        assert payload["messages"][-1]["content"] == reply
        state = payload["planner_input"]["state"]
        history, = payload["full_tools_history"]
        update = decision["state_update"]
        kind = decision["decision"]["type"]
        if update["operation"] == "NO_CHANGE":
            assert state == {"version": 0, "tasks": []}
            assert history["tool_calls"] == []
        else:
            task, = state["tasks"]
            assert task["tool"] == update["tool"] and task["slots"] == update["slots"]
            if kind == "ASK_CLARIFICATION":
                assert task["status"] == "COLLECTING_SLOTS"
                assert task["awaiting_clarification_slot"] == decision["decision"]["slot"]
                assert history["tool_calls"] == []
            else:
                assert task["status"] == "SELECTED"
                call, = history["tool_calls"]
                assert call["result"] is None
        assert len(payload["inference"]["pre_inference"]) == 6
        assert payload["inference"]["diagnostics"]["ollama_execution"] == {
            "requested_num_gpu": 0, "requested_num_thread": 8, "output_mode": "structured", "few_shot": True,
        }
        assert "private model trace" not in result.text


@pytest.mark.parametrize(("message", "example"), STRUCTURED_EXAMPLES)
def test_structured_examples_pass_canonical_and_task_validation(message, example):
    output = derive_output(validate_semantic_proposal(example), synthetic_context(message))
    assert output.model_dump() == example
    apply_proposal(State(), output, "REQ_example", message, {tool.name for tool in TOOLS_CATALOG})


def test_structured_follow_up_example_matches_its_prior_task():
    catalog = {tool.name for tool in TOOLS_CATALOG}
    _, message, example = STRUCTURED_FOLLOW_UP
    original_message, original = next(
        (text, output) for text, output in STRUCTURED_EXAMPLES
        if output.get("tool") == "money_transfer"
    )
    state, _, _ = apply_proposal(State(), derive_output(validate_semantic_proposal(original), synthetic_context(original_message)),
                                 "REQ_first", original_message, catalog)
    context = synthetic_context(message).model_copy(update={"state": state})
    updated, _, selected = apply_proposal(state, derive_output(validate_semantic_proposal(example), context),
                                         "REQ_followup", message, catalog)
    assert selected is None
    assert updated.tasks[0].awaiting_clarification_slot == "destination_reference"


def test_structured_follow_up_keeps_final_request_and_prior_roles(local_app, monkeypatch):
    monkeypatch.setattr("app.main.load_config", lambda: OllamaConfig(output_mode="structured", few_shot=True))
    first = "موجودی کارت اصلی رو بگو"
    follow_up = "20 تومن انتقال بده"
    selected = envelope(operation="CREATE_TASK", tool="balance", slots=BALANCE,
                        decision={"type": "TOOL_REQUEST", "tool": "balance"})
    proposal = transfer_proposal(follow_up, "20 تومن")
    proposal["state_update"]["expected_version"] = 1

    def infer(body):
        messages = body["messages"]
        if messages[-1]["content"] == first:
            output = selected
        else:
            assert messages[-3:] == [
                {"role": "user", "content": first}, {"role": "assistant", "content": "balance"},
                {"role": "user", "content": follow_up},
            ]
            assert sum(follow_up in message["content"] for message in messages) == 1
            assert "Selected tools were never executed" in messages[0]["content"]
            output = proposal
        return httpx.Response(200, json=native_response(content=json.dumps(semantic_wire(output), ensure_ascii=False)))

    with TestClient(local_app(infer)) as client:
        url, _ = session(client)
        assert client.post(f"{url}/messages", json={"message": first}).status_code == 200
        result = client.post(f"{url}/messages", json={"message": follow_up})
        assert result.status_code == 200
        payload = result.json()
        assert [task["tool"] for task in payload["planner_input"]["state"]["tasks"]] == ["balance", "money_transfer"]
        assert payload["messages"][-1]["content"] == SCALE_REPLY
        assert payload["full_tools_history"][-1]["tool_calls"] == []


@pytest.mark.parametrize(("content", "finish"), [
    ("{", "stop"),
    ('{"type":"FINAL_ANSWER","message":"سلام"}', "stop"),
    ('{"kind":"START","tool":"unknown"}', "stop"),
    ('{"kind":"START","tool":"balance","slots":{"source_reference":12}}', "stop"),
    ('{"kind":"START","tool":"balance","slots":{"extra":"hidden-value"}}', "stop"),
    ('{"state_update":{"operation":"NO_CHANGE","expected_version":0},"decision":{},"decision":{}}', "stop"),
    (json.dumps(envelope()), "length"),
])
def test_invalid_structured_decisions_remain_atomic(local_app, monkeypatch, content, finish):
    monkeypatch.setattr("app.main.load_config", lambda: OllamaConfig(output_mode="structured"))
    with TestClient(local_app(lambda body: httpx.Response(200, json=native_response(
        content=content, done_reason=finish,
    )))) as client:
        url, initial = session(client)
        result = client.post(f"{url}/messages", json={"message": "پیام ساختگی"})
        assert result.status_code == 502
        assert result.json()["diagnostics"]["schema_validation"] == "failed"
        assert "hidden-value" not in result.text
        assert client.get(url).json() == initial


def test_rejects_retired_action_fields_without_changing_commit(local_app, monkeypatch):
    monkeypatch.setattr("app.main.load_config", lambda: OllamaConfig(output_mode="structured", context_mode="compact"))
    proposal = {"kind": "START", "tool": "money_transfer", "slots": {"amount": "20 تومن"}}

    def infer(_):
        return httpx.Response(200, json=native_response(content=json.dumps(proposal, ensure_ascii=False)))

    with TestClient(local_app(infer)) as client:
        url, _ = session(client)
        assert client.post(f"{url}/messages", json={"message": "20 تومن منتقل کن"}).status_code == 200
        before = client.get(url).json()
        proposal = {"kind": "CONTINUE", "tool": "money_transfer", "slots": {"amount": "20 هزار تومن"},
                    "action": "CALL_TOOL"}
        result = client.post(f"{url}/messages", json={"message": "20 هزار تومن"})
        assert result.status_code == 502
        diagnostics = result.json()["diagnostics"]
        assert diagnostics["context_mode"] == "compact"
        attempt = diagnostics["attempted_decision"]
        assert (attempt["status"], attempt["stage"], attempt["category"], attempt["field_path"]) == (
            "rejected", "output_validation", "extra_forbidden", ["action"],
        )
        assert attempt["kind"] == "CONTINUE" and attempt["action"] == "CALL_TOOL"
        assert client.get(url).json() == before


@pytest.mark.parametrize("mode", ["full", "compact"])
def test_destination_follow_up_and_latest_attempt(local_app, monkeypatch, mode):
    monkeypatch.setattr("app.main.load_config", lambda: OllamaConfig(output_mode="structured", context_mode=mode))
    responses = []
    requests = []

    def infer(body):
        requests.append(body)
        return httpx.Response(200, json=native_response(content=json.dumps(responses.pop(0), ensure_ascii=False)))

    with TestClient(local_app(infer)) as client:
        url, _ = session(client)
        responses.append({"kind": "START", "tool": "money_transfer",
                          "slots": {"amount": "20 تومن"}})
        first = client.post(f"{url}/messages", json={"message": "20 تومن منتقل کن"}).json()
        task, = first["planner_input"]["state"]["tasks"]
        task_id = task["task_id"]
        assert first["messages"][-1]["content"] == SCALE_REPLY

        responses.append({"kind": "CONTINUE", "tool": "money_transfer",
                          "slots": {"amount": "20 هزار تومن"}})
        second = client.post(f"{url}/messages", json={"message": "20 هزار تومن"}).json()
        assert second["messages"][-1]["content"] == "به چه کسی؟"
        second_context = second["inference"]["diagnostics"]["model_context"]["context"]
        pending_task, = second_context["state"]["tasks"]
        assert pending_task["slots"]["amount"]["digit"] == 20
        assert pending_task["slots"]["amount"]["unit"] == "toman"
        assert pending_task["ambiguous_slots"] == ["amount.scale"]
        assert pending_task["awaiting_clarification_slot"] == "amount.scale"

        responses.append({"kind": "CONTINUE", "task_id": task_id,
                          "slots": {"transfer_method": "account"}})
        rejection = client.post(f"{url}/messages", json={"message": "20 هزار تومن"})
        assert rejection.status_code == 502
        diagnostics = rejection.json()["diagnostics"]
        attempt = diagnostics["attempted_decision"]
        assert attempt["status"] == "rejected" and attempt["proposal_validated"] is False
        assert attempt["request_id"] != second["planner_input"]["user_request"]["request_id"]
        assert attempt["stage"] == "proposal_validation"
        assert attempt["category"] == "ungrounded_transfer_method" and attempt["field_path"] == ["slots", "transfer_method"]
        assert attempt["task_reference"] == task_id and attempt["open_task_match"] is True
        assert attempt["slot_values"] == {"transfer_method": "account"}
        assert attempt["kind"] == "CONTINUE"
        committed = client.get(url).json()
        assert committed["planner_input"] == second["planner_input"]
        assert committed["inference"]["output"] == second["inference"]["output"]
        assert committed["inference"]["diagnostics"]["attempted_decision"] == second["inference"]["diagnostics"]["attempted_decision"]
        assert committed["messages"] == second["messages"]

        wire = requests[-1]["messages"][1]["content"].splitlines()[0].removeprefix("Context data (JSON): ")
        projection = diagnostics["model_context"]
        assert projection["mode"] == mode and projection["context"] == json.loads(wire)
        active, = projection["context"]["state"]["tasks"]
        assert active["task_id"] == task_id and active["slots"]["amount"]["normalized_amount"] == 20000
        if mode == "compact":
            assert "version" not in projection["context"]["state"]
            assert "amount_evidence" not in active and "tools_history" not in projection["context"]
            assert projection["context"]["tools_catalog"][2]["slots"] == list(TRANSFER)
        else:
            assert active["amount_evidence"] and projection["context"]["tools_history"]

        responses.append({"kind": "CONTINUE", "tool": "money_transfer",
                          "slots": {"transfer_method": "card", "transfer_method_evidence": "به کارت",
                                    "destination_reference": "کارت علی"}})
        final = client.post(f"{url}/messages", json={"message": "به کارت علی بزن"}).json()
        assert final["inference"]["diagnostics"]["attempted_decision"]["status"] == "committed"
        updated, = final["planner_input"]["state"]["tasks"]
        assert updated["task_id"] == task_id and updated["slots"]["amount"]["amount_rial"] == 200000
        assert updated["slots"]["transfer_method"] == "card"
        assert final["inference"]["diagnostics"]["task_resolution"] == {
            "outcome": "unique_open_task", "task_id": task_id,
        }
        call, = final["full_tools_history"][-1]["tool_calls"]
        assert call["result"] is None and call["status"] == "selected"


@pytest.mark.parametrize(("proposal", "message", "stage", "category", "path"), [
    ({"kind": "START", "tool": "balance", "slots": {"source_reference": 42}},
     "موجودی کارتم", "output_validation", "string_type", ["slots", "source_reference"]),
    ({"kind": "START", "tool": "balance", "slots": {"source_type": "card", "source_reference": "null"}},
     "موجودی کارت null", "session_validation", "ungrounded_slot", ["slots", "source_reference"]),
])
def test_attempt_retains_only_bounded_information(local_app, monkeypatch, proposal, message, stage, category, path):
    monkeypatch.setattr("app.main.load_config", lambda: OllamaConfig(output_mode="structured"))
    def infer(_):
        return httpx.Response(200, json=native_response(content=json.dumps(proposal, ensure_ascii=False)))

    with TestClient(local_app(infer)) as client:
        url, initial = session(client)
        response = client.post(f"{url}/messages", json={"message": message})
        assert response.status_code == 502
        attempt = response.json()["diagnostics"]["attempted_decision"]
        assert attempt["status"] == "rejected" and attempt["stage"] == stage
        assert attempt["category"] == category and attempt["field_path"] == path
        assert attempt["proposal_validated"] is (stage == "session_validation")
        assert "private model trace" not in response.text
        assert client.get(url).json() == initial
