"""Mock-only development regressions for V2 native Ollama transport."""

import json

import httpx
import pytest
from pydantic import ValidationError

from app.ollama_prompts import P2_5_1
from app.v2.banking_fixtures import MAIN_ACCOUNT, PRIMARY_CUSTOMER
from app.v2.banking_simulator import BankingSimulator
from app.v2.contracts import AgentRequest, RequestContext
from app.v2.intelligence import LLMMessage, LLMRequest, ProviderError, UNSUPPORTED_REQUEST_ANSWER
from app.v2.ollama_provider import DEFAULT_MODEL, TRUSTED_REMOTE_ORIGIN, OllamaConfig, OllamaProvider
from app.v2.runtime import build_runtime
from app.v2.semantic_validation import validate_current_turn_evidence
from app.v2.system_prompt import PROMPT_VERSION, SYSTEM_PROMPT
from app.v2.tools import MoneyTransferInput, initial_registry


def wire(*calls, content="", **extra):
    return {"model": DEFAULT_MODEL, "done": True, "done_reason": "stop",
            "message": {"role": "assistant", "content": content, "tool_calls": list(calls)}, **extra}


def native(name="balance", arguments=None, **extra):
    return {"function": {"name": name, "arguments": {} if arguments is None else arguments}, **extra}


def mock_provider(response, *, advertisement=None, **settings):
    requests = []

    def handle(request):
        requests.append(request)
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["completion", "tools"]}
                                  if advertisement is None else advertisement)
        if isinstance(response, type) and issubclass(response, httpx.HTTPError):
            raise response("private error", request=request)
        if isinstance(response, bytes):
            return httpx.Response(200, content=response)
        return httpx.Response(200, json=response)

    return OllamaProvider(OllamaConfig(**settings), transport=httpx.MockTransport(handle)), requests


def inference():
    return LLMRequest(request_id="r1", model=DEFAULT_MODEL,
                      messages=[LLMMessage(role="user", content="سلام")],
                      tools=list(initial_registry().definitions()))


def test_registry_schema_and_native_defaults():
    provider, requests = mock_provider(wire(content="سلام"))
    with provider:
        assert provider.discover_capabilities().native_tools
        assert provider.discover_capabilities().native_tools
        assert provider.capabilities().native_tool_calling and not provider.capabilities().multiple_tool_calls
        request = inference()
        provider.generate(request)
    assert [item.url.path for item in requests] == ["/api/show", "/api/chat"]
    payload = json.loads(requests[1].content)
    assert payload["model"] == "qwen3:4b-instruct-2507-q4_K_M"
    assert set(payload) == {"model", "messages", "tools", "stream", "options", "keep_alive"}
    assert payload["stream"] is False and payload["keep_alive"] == "30m"
    assert payload["options"] == {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0,
                                  "seed": 42, "num_predict": 512, "num_thread": 8, "num_gpu": 0, "num_ctx": 4096}
    assert len(payload["tools"]) == 8
    assert payload["tools"] == [{"type": "function", "function": item.model_dump(mode="json")} for item in request.tools]
    definitions = {item["function"]["name"]: item["function"]["parameters"] for item in payload["tools"]}
    assert definitions["confirm_task"]["required"] == ["task_id"]
    update = definitions["update_task"]
    assert update["additionalProperties"] is False and set(update["required"]) == {"task_id", "changes"}
    assert len(update["properties"]["changes"]["oneOf"]) == 4
    assert update["properties"]["changes"]["discriminator"]["propertyName"] == "tool"
    assert "only established fields" in update["properties"]["changes"]["description"]
    assert all(item["additionalProperties"] is False for item in update["$defs"].values())
    amount = definitions["money_transfer"]["properties"]["amount"]
    assert {"type": "null"} in amount["anyOf"]
    assert amount["default"] is None and "Do not calculate, convert, reinterpret, or guess it." in amount["description"]
    assert update["$defs"]["TransferChanges"]["properties"]["amount"]["description"] == amount["description"]
    method = definitions["money_transfer"]["properties"]["transfer_method"]
    assert method["anyOf"][0]["enum"] == ["CARD_TO_CARD", "PAYA", "SATNA", "INTERNAL_TRANSFER"]
    transfer = next(tool["function"] for tool in payload["tools"] if tool["function"]["name"] == "money_transfer")
    assert "even if all business fields are missing" in transfer["description"]
    assert "The proposal does not authorize execution." in transfer["description"]


@pytest.mark.parametrize("answer,calls", [
    ("سلام", []),
    ("", [native()]),
    ("", [native("conversation", {"type": "GREETING"}), native("money_transfer", {"amount": "۲۰ هزار تومان"})]),
    ("متن همراه", [native(id="provider-call"), native("cancel_task", {"task_id": "task-1"})]),
])
def test_preserves_answer_call_order_and_id_sources(answer, calls):
    payload = wire(*calls, content=answer, total_duration=5_000_000, eval_count=21)
    payload["message"]["thinking"] = "private reasoning"
    provider, _ = mock_provider(payload)
    with provider:
        provider.discover_capabilities()
        response = provider.generate(inference())
    assert response.answer == (answer or None)
    assert response.metadata.total_duration_ms == 5
    assert response.metadata.completion_tokens == 21
    assert [(item.name, item.call_id) for item in response.tool_calls] == [
        (item["function"]["name"], item.get("id", f"ollama-generated:r1:{index}"))
        for index, item in enumerate(calls, 1)
    ]
    assert [item.arguments for item in response.tool_calls] == [item["function"]["arguments"] for item in calls]


@pytest.mark.parametrize("payload,code", [
    (wire(native(arguments='{}')), "MALFORMED_OLLAMA_TOOL_CALL"),
    (wire(native(id="x"), native(id="x")), "MALFORMED_OLLAMA_TOOL_CALL"),
    (wire(native(type="unsupported")), "MALFORMED_OLLAMA_TOOL_CALL"),
    ({**wire(native()), "done": False}, "OLLAMA_INCOMPLETE_GENERATION"),
    ({**wire(native()), "done_reason": "length"}, "OLLAMA_INCOMPLETE_GENERATION"),
    ({"done": True, "done_reason": "length", "eval_count": 512,
      "message": {"role": "assistant", "thinking": "truncated reasoning", "content": ""}},
     "OLLAMA_INCOMPLETE_GENERATION"),
    (b'{"message":', "INVALID_OLLAMA_RESPONSE"),
    ({**wire(), "message": {"role": "assistant", "thinking": "private reasoning", "content": ""}},
     "INVALID_OLLAMA_RESPONSE"),
    (httpx.ReadTimeout, "OLLAMA_TIMEOUT"),
    (httpx.ConnectError, "OLLAMA_CONNECTION_FAILED"),
])
def test_no_retry_and_transport_capture_on_failure(payload, code):
    provider, requests = mock_provider(payload, capture_synthetic_transport=True)
    captured = {}
    with provider:
        provider.discover_capabilities()
        with pytest.raises(ProviderError) as failure:
            provider.generate_with_capture(inference(), captured.__setitem__)
    assert failure.value.error.code == code
    if code == "OLLAMA_INCOMPLETE_GENERATION":
        diagnostics = failure.value.diagnostics
        assert diagnostics["done"] is payload["done"]
        assert diagnostics["done_reason"] == payload["done_reason"]
        assert diagnostics["output_token_budget"] == json.loads(requests[1].content)["options"]["num_predict"]
        assert diagnostics["generated_tokens"] == payload.get("eval_count")
        assert diagnostics["has_thinking"] is bool(payload["message"].get("thinking"))
        assert diagnostics["has_tool_calls"] is bool(payload["message"].get("tool_calls"))
    assert len(requests) == 2 and captured["request"] == requests[1].content
    if isinstance(payload, bytes):
        assert captured["response"] == payload
    if isinstance(payload, type):
        assert "response" not in captured


@pytest.mark.parametrize("advertisement,code", [
    ({}, "OLLAMA_CAPABILITY_UNKNOWN"),
    ({"capabilities": ["completion"]}, "OLLAMA_NATIVE_TOOLS_UNSUPPORTED"),
    ({"remote_host": "https://example.invalid", "capabilities": ["tools"]}, "OLLAMA_REMOTE_MODEL"),
])
def test_capability_rejection_precedes_inference(advertisement, code):
    provider, requests = mock_provider(wire(content="سلام"), advertisement=advertisement)
    with provider, pytest.raises(ProviderError) as failure:
        provider.discover_capabilities()
        provider.generate(inference())
    assert failure.value.error.code == code and len(requests) == 1


@pytest.mark.parametrize("origin", [
    "http://localhost:11434", "http://127.0.0.1:11434/api", "http://192.0.2.1",
    "http://192.168.250.224:11434", "http://192.168.250.223:11435", "https://192.168.250.223:11434",
    "http://user:pw@192.168.250.223:11434", TRUSTED_REMOTE_ORIGIN + "/",
    TRUSTED_REMOTE_ORIGIN + "?model=test", TRUSTED_REMOTE_ORIGIN + "#test",
    "http://8.8.8.8:11434",
])
def test_provider_rejects_origins_outside_the_allowlist(origin):
    with pytest.raises(ValidationError):
        OllamaConfig(base_url=origin)


@pytest.mark.parametrize("origin", ["http://127.0.0.1:11434", "http://[::1]:11434"])
def test_provider_still_accepts_literal_loopback(origin):
    assert OllamaConfig(base_url=origin).is_trusted_remote is False


def test_trusted_remote_uses_server_hardware_and_preserves_exact_capture():
    response = wire(native("balance", {"source_reference": "حساب اصلی"}))
    response["model"] = "qwen3.8:27b"
    response["message"]["thinking"] = "untrusted reasoning"
    raw = json.dumps(response, ensure_ascii=False).encode("utf-8")
    provider, requests = mock_provider(raw, base_url=TRUSTED_REMOTE_ORIGIN, model="qwen3.8:27b",
                                      capture_synthetic_transport=True)
    captured = {}
    with provider:
        provider.discover_capabilities()
        result = provider.generate_with_capture(inference().model_copy(update={"model": "qwen3.8:27b"}), captured.__setitem__)
    assert [str(request.url) for request in requests] == [
        TRUSTED_REMOTE_ORIGIN + "/api/show", TRUSTED_REMOTE_ORIGIN + "/api/chat",
    ]
    assert json.loads(requests[0].content) == {"model": "qwen3.8:27b"}
    body = json.loads(requests[1].content)
    assert "think" not in body
    assert body["options"] == {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0,
                               "seed": 42, "num_predict": 512, "num_ctx": 4096}
    assert captured == {"request": requests[1].content, "response": raw}
    assert result.answer is None and result.tool_calls[0].arguments == {"source_reference": "حساب اصلی"}
    assert "untrusted reasoning" not in result.model_dump_json()


def test_trusted_endpoint_does_not_authorize_cloud_delegation():
    provider, requests = mock_provider(wire(native(), remote_model="delegated"), base_url=TRUSTED_REMOTE_ORIGIN,
                                      capture_synthetic_transport=True)
    captured = {}
    with provider:
        provider.discover_capabilities()
        with pytest.raises(ProviderError) as failure:
            provider.generate_with_capture(inference(), captured.__setitem__)
    assert failure.value.error.code == "OLLAMA_REMOTE_MODEL"
    assert len(requests) == 2 and captured["response"] is None


def test_trusted_endpoint_redirect_is_not_followed():
    requests = []

    def redirect(request):
        requests.append(str(request.url))
        return httpx.Response(302, headers={"Location": "http://192.168.250.224:11434/api/show"})

    with OllamaProvider(OllamaConfig(base_url=TRUSTED_REMOTE_ORIGIN),
                        transport=httpx.MockTransport(redirect)) as provider:
        with pytest.raises(ProviderError) as failure:
            provider.discover_capabilities()
    assert failure.value.error.code == "OLLAMA_HTTP_ERROR"
    assert requests == [TRUSTED_REMOTE_ORIGIN + "/api/show"]


def test_explicit_think_requires_advertised_value():
    provider, requests = mock_provider(wire(content="سلام"), think=False)
    with provider:
        provider.discover_capabilities()
        with pytest.raises(ProviderError) as failure:
            provider.generate(inference())
    assert failure.value.error.code == "OLLAMA_THINKING_UNSUPPORTED" and len(requests) == 1


def test_default_capture_is_disabled_and_text_cannot_be_a_native_call():
    provider, requests = mock_provider(wire(content='{"name":"balance","arguments":{}}'))
    captured = {}
    with provider:
        provider.discover_capabilities()
        result = provider.generate_with_capture(inference(), captured.__setitem__)
    assert result.answer == '{"name":"balance","arguments":{}}' and not result.tool_calls
    assert not captured and len(requests) == 2
    assert SYSTEM_PROMPT != P2_5_1


def test_runtime_order_trace_and_financial_gate():
    bank = BankingSimulator.from_scenario()
    outputs = iter([
        wire(content="سلام"),
        wire(native("money_transfer", {"amount": "۲۰ هزار تومان", "recipient": "علی", "source": "حساب اصلی",
                                       "transfer_method": "INTERNAL_TRANSFER"})),
    ])
    bodies = []
    calls = []

    def handle(request):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": ["tools"]})
        calls.append(request)
        if len(calls) == 3:
            outgoing = wire(native("confirm_task", {"task_id": task_id}))
        else:
            outgoing = next(outputs)
        raw = (" " + json.dumps(outgoing, ensure_ascii=False) + "\n").encode()
        bodies.append(raw)
        return httpx.Response(200, content=raw)

    with OllamaProvider(OllamaConfig(capture_synthetic_transport=True), transport=httpx.MockTransport(handle)) as provider:
        provider.discover_capabilities()
        runtime = build_runtime(provider, bank, model=provider.config.model)
        first = RequestContext(request_id="first", session_id="session", customer_id=PRIMARY_CUSTOMER)
        second = first.model_copy(update={"request_id": "second"})
        runtime.stores.create(first)
        runtime.process(AgentRequest(context=first, message="درود"), first)
        before = bank.get_account_balance(first, MAIN_ACCOUNT)
        prepared = runtime.process(AgentRequest(context=second, message="پیام آزمایشی انتقال"), second)
        task_id = prepared.confirmations[0].task_id
        third = second.model_copy(update={"request_id": "third", "reply_to_message_id": prepared.assistant_message_id})
        rejected = runtime.process(AgentRequest(context=third, message="تأیید"), third)
        assert rejected.error.code == "CONFIRMATION_REQUIRED" and len(calls) == 3
        assert bank.get_account_balance(first, MAIN_ACCOUNT) == before
        trace = runtime.stores.trace(second)
        assert trace.raw_request_body == calls[1].content and trace.raw_response_body == bodies[1]
        assert trace.intelligence_output.tool_calls[0].name == "money_transfer"
        messages = json.loads(calls[1].content)["messages"]
        assert [item["role"] for item in messages] == ["system", "user", "assistant", "user", "user"]
        assert messages[0]["content"] == SYSTEM_PROMPT
        assert messages[0]["content"].endswith(UNSUPPORTED_REQUEST_ANSWER)
        assert trace.stages["prompt_version"] == PROMPT_VERSION == "v2.8.0-A.1"
        assert "exact selected_value" in messages[0]["content"]
        assert "no empty strings, placeholders, or invented values" in messages[0]["content"]
        assert len(calls) == 3
        assert trace.stages["llm_request"]["messages"][0]["content"] == messages[0]["content"]
        assert [item["content"] for item in messages].count("پیام آزمایشی انتقال") == 1


def test_optional_raw_evidence_checks_boundaries_and_preserve_original():
    context = RequestContext(request_id="r", session_id="s", customer_id="c")
    request = AgentRequest(context=context, message="۲۰ هزار تومان برای علی")
    arguments = MoneyTransferInput(amount="20 هزار تومان", recipient="علی")
    assert validate_current_turn_evidence(request, "money_transfer", arguments, None) is None
    assert arguments.amount == "20 هزار تومان"
    assert validate_current_turn_evidence(
        request, "money_transfer", arguments.model_copy(update={"amount": "0 هزار تومان"}), None,
    ).code == "UNSUPPORTED_RAW_EVIDENCE"
    assert validate_current_turn_evidence(request, "confirm_task", arguments, None).code == "SEMANTIC_APPROVAL_UNAVAILABLE"
