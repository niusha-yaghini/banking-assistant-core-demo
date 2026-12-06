"""Source-only integration cases for the isolated synthetic V2 Playground."""

import json
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main, ollama
from app.v2.banking_fixtures import (
    ALI, HOUSING_INSTALLMENT, HOUSING_LOAN, MAIN_ACCOUNT, MAIN_CARD, MARRIAGE_INSTALLMENT, MARRIAGE_LOAN,
    PRIMARY_CUSTOMER, SALARY_ACCOUNT, SALARY_CARD, SAVINGS_ACCOUNT, SAVINGS_CARD, SECOND_CUSTOMER,
    Scenario, make_bank_seed,
)
from app.v2.intelligence import UNSUPPORTED_REQUEST_ANSWER
from app.v2.contracts import AgentRequest, RequestContext
from app.v2.playground import Playground
from app.v2.playground_evidence import (
    BoundInteraction, Interaction, current_interaction, stage_playground_arguments, validate_playground_evidence,
)
from app.v2.ollama_provider import DEFAULT_MODEL
from app.v2.persian_text import PersianTextUnavailable
from app.v2.state import PendingInput, TaskState
from app.v2.tools import MoneyTransferInput


def native(name, **arguments):
    return {"function": {"name": name, "arguments": arguments}}


class Script:
    def __init__(self):
        self.replies = []
        self.requests = []
        self.raw = []
        self.closed = False
        self.advertisement = ["completion", "tools"]

    def handle(self, request):
        self.requests.append(request)
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"capabilities": self.advertisement})
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, bytes):
            body = item
        else:
            body = (" " + json.dumps({"done": True, "done_reason": "stop", "message": {
                "role": "assistant", "content": item if isinstance(item, str) else "",
                "tool_calls": item if isinstance(item, list) else [],
            }}, ensure_ascii=False) + "\n").encode("utf-8")
        self.raw.append(body)
        return httpx.Response(200, content=body)

    def transport(self):
        class TrackingTransport(httpx.MockTransport):
            def close(inner):
                self.closed = True

        return TrackingTransport(self.handle)

    def chats(self):
        return [item for item in self.requests if item.url.path == "/api/chat"]


def client_for(monkeypatch, script, *, enabled=True, capture=True, scenario=Scenario.NORMAL, model=None,
               base_url=None, input_profile="full", max_tokens=None, v1_max_tokens=None, num_ctx=None):
    settings = {"NIUSHA_V2_ENABLED": str(enabled).lower(), "NIUSHA_V2_CAPTURE": str(capture).lower(),
                "LLM_PROVIDER": "ollama", "LLM_MODEL": "qwen3:1.7b"}
    if model is not None:
        settings["NIUSHA_V2_MODEL"] = model
    if input_profile is not None:
        settings["NIUSHA_V2_INPUT_PROFILE"] = input_profile
    if max_tokens is not None:
        settings["NIUSHA_V2_MAX_TOKENS"] = max_tokens
    if num_ctx is not None:
        settings["NIUSHA_V2_NUM_CTX"] = num_ctx
    if v1_max_tokens is not None:
        settings["LLM_MAX_TOKENS"] = v1_max_tokens
    if base_url is not None:
        settings["NIUSHA_V2_BASE_URL"] = base_url
        settings["LLM_BASE_URL"] = "http://127.0.0.1:11435"
    monkeypatch.setattr(main, "read_environment", lambda: settings)
    monkeypatch.setattr(ollama, "read_environment", lambda _path=None: settings)
    monkeypatch.setattr(main, "V2Playground",
                        lambda provider, **kwargs: Playground(provider, scenario=scenario, **kwargs))
    app = main.create_app(v2_transport=script.transport())
    return TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000))


def boot(client):
    assert client.get("/api/v2/readiness").json()["status"] == "configured"
    assert client.post("/api/v2/readiness").json()["status"] == "advertised_ready"
    return client.post("/api/v2/session").json()


def send(client, script, text, proposal, action=None, *, request_id=None):
    script.replies.append(proposal)
    payload = {"request_id": request_id or str(uuid4()), "message": text}
    if action is not None:
        payload["action"] = action
    response = client.post("/api/v2/messages", json=payload)
    assert response.status_code == 200
    return response.json()


def balance(client):
    accounts = client.get("/api/v2/banking").json()["accounts"]
    return next(item["balance_rial"] for item in accounts if item["account_id"] == MAIN_ACCOUNT)


def by_field(turn, field):
    return next(item for item in turn["actions"] if item["field"] == field)


GREETING_REPLY = "سلام! ممنون، خوبم. 😊 چطور می‌تونم کمکتون کنم؟"


def test_conversation_is_stateless_and_keeps_pending_confirmation(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        greeting = send(client, script, "حال شما چطوره؟", [native("conversation", type="GREETING")])
        assert greeting["response"]["message"] == GREETING_REPLY and greeting["state"]["tasks"] == []
        assert len(script.chats()) == 1
        before = balance(client)
        _, _, prepared = prepare(client, script)
        action = by_field(prepared, "confirm")
        reply = send(client, script, "سلام دوباره", [native("conversation", type="GREETING")])
        assert reply["state"]["tasks"] == prepared["state"]["tasks"]
        assert reply["state"]["focus"] == prepared["state"]["focus"]
        assert by_field(reply, "confirm") == action and balance(client) == before
        request_id = reply["response"]["request_id"]
        exported = client.get("/api/v2/diagnostic-export", params={"request_id": request_id}).json()
        trace = exported["attempt"]["trace"]
        record, = trace["tool_records"]
        assert record["task_id"] is record["result"]["task_id"] is None
        assert record["validated_arguments"] == {"type": "GREETING"}
        assert record["result"]["data"] == {"kind": "conversation", "type": "GREETING", "text": GREETING_REPLY}
        assert trace["response"]["message"] == GREETING_REPLY
        assert trace["stages"]["inference_invocations"] == 1 and len(script.chats()) == 4
        confirmed = send(client, script, action["text"], [
            native("confirm_task", task_id=action["task_id"]),
        ], action["action"])
        assert confirmed["state"]["tasks"][0]["status"] == "COMPLETED"


@pytest.mark.parametrize(("message", "banking", "has_error"), [
    ("سلام، موجودی حساب اصلیم چنده؟", native("balance", source_reference="حساب اصلی"), False),
    ("سلام، موجودی حساب اصلیم چنده؟", native("balance", source_type=7), True),
])
def test_native_batch_preserves_order_and_composes_conversation_with_banking(monkeypatch, message, banking, has_error):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        calls = [{**banking, "id": "read-call"}, {**native("conversation", type="GREETING"), "id": "social-call"}]
        raw = json.dumps({"done": True, "done_reason": "tool_calls", "message": {
            "role": "assistant", "content": "رسید جعلی", "tool_calls": calls,
        }}, ensure_ascii=False).encode()
        turn = send(client, script, message, raw)
        trace = client.get("/api/v2/trace").json()["trace"]
        assert [call["call_id"] for call in trace["intelligence_output"]["tool_calls"]] == ["read-call", "social-call"]
        assert [record["call_id"] for record in trace["tool_records"]] == ["read-call", "social-call"]
        assert trace["intelligence_output"]["answer"] == "رسید جعلی"
        assert trace["stages"]["inference_invocations"] == len(script.chats()) == 1
        first, bank_reply = turn["response"]["message"].split("\n", 1)
        assert first == GREETING_REPLY and "رسید جعلی" not in bank_reply
        if has_error:
            assert turn["response"]["error"]["code"] == "INVALID_ARGUMENTS"
            assert bank_reply == "اطلاعات ابزار نامعتبر است."
        else:
            assert "موجودی حساب اصلی" in bank_reply


def test_conversation_and_transfer_preserve_clarification_and_independent_approval(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        turn = send(client, script, "سلام، ۲۰ هزار تومان به علی از حساب اصلی انتقال بده", [
            native("conversation", type="GREETING"),
            native("money_transfer", amount="۲۰ هزار تومان", recipient="علی", source="حساب اصلی"),
        ])
        assert turn["response"]["message"].startswith(GREETING_REPLY + "\n")
        assert turn["response"]["input_type"] == "choice_or_text" and len(script.chats()) == 1
        action = next(item for item in turn["actions"] if item["field"] == "transfer_method" and item["text"] == "انتقال داخلی")
        prepared = send(client, script, action["text"], [
            native("money_transfer", task_id=action["task_id"], transfer_method="INTERNAL_TRANSFER"),
        ], action["action"])
        assert prepared["state"]["tasks"][0]["status"] == "AWAITING_CONFIRMATION"
        denied = send(client, script, "ممنون", [
            native("conversation", type="GRATITUDE"), native("confirm_task", task_id=action["task_id"]),
        ])
        assert denied["response"]["error"]["code"] == "CONFIRMATION_REQUIRED"
        assert denied["state"]["tasks"] == prepared["state"]["tasks"] and balance(client) == before


@pytest.mark.parametrize(("message", "answer", "expected", "policy"), [
    ("آخرین تراکنشم رو بگو", UNSUPPORTED_REQUEST_ANSWER, UNSUPPORTED_REQUEST_ANSWER, "explicit_unsupported"),
    ("نرخ ارز چنده؟", f"  {UNSUPPORTED_REQUEST_ANSWER}\n", UNSUPPORTED_REQUEST_ANSWER, "explicit_unsupported"),
    ("سلام", "سلام!", "متأسفانه نتوانستم درخواست شما را پردازش کنم.", "unusable_answer_only"),
    ("میخوام کارت به کارت کنم", "مبلغ را بفرمایید.", "متأسفانه نتوانستم درخواست شما را پردازش کنم.", "unusable_answer_only"),
    ("از طریق انتقال داخلی بفرست", "لطفاً مقصد را بگویید.", "متأسفانه نتوانستم درخواست شما را پردازش کنم.", "unusable_answer_only"),
    ("پایا بهتره یا ساتنا؟", "اطلاعات انتقال را وارد کنید.", "متأسفانه نتوانستم درخواست شما را پردازش کنم.", "unusable_answer_only"),
    ("کارت به کارت نکن", "انتقال لغو شد.", "متأسفانه نتوانستم درخواست شما را پردازش کنم.", "unusable_answer_only"),
    ("موجودی حسابم چقدره", "موجودی شما ۴۸ میلیون ریال است.", "متأسفانه نتوانستم درخواست شما را پردازش کنم.", "unusable_answer_only"),
    ("سلام", "سلام! قسط وام شما پرداخت شده است.", "متأسفانه نتوانستم درخواست شما را پردازش کنم.", "unusable_answer_only"),
    ("چطوری؟", "خوبم. بدهی وام شما صفر است.", "متأسفانه نتوانستم درخواست شما را پردازش کنم.", "unusable_answer_only"),
    ("سلام", "سلام! کارت مقصد متعلق به شماست.", "متأسفانه نتوانستم درخواست شما را پردازش کنم.", "unusable_answer_only"),
    ("چه کارهایی می‌تونی انجام بدی؟", "می‌توانم نرخ ارز اعلام کنم.", "متأسفانه نتوانستم درخواست شما را پردازش کنم.", "unusable_answer_only"),
    ("آخرین تراکنشم", UNSUPPORTED_REQUEST_ANSWER + " انتقال هم انجام شد.",
     "متأسفانه نتوانستم درخواست شما را پردازش کنم.", "unusable_answer_only"),
])
def test_answer_only_response_policy_without_a_task(monkeypatch, message, answer, expected, policy):
    script = Script()
    with client_for(monkeypatch, script, input_profile="compact") as client:
        boot(client)
        before = balance(client)
        turn = send(client, script, message, answer)
        inspection = client.get("/api/v2/trace").json()
        trace = inspection["trace"]
        applied = trace["stages"]["response_policy"]
        assert turn["response"]["message"] == trace["response"]["message"] == expected
        assert trace["intelligence_output"]["answer"] == answer
        assert inspection["transport"]["response"]["text"].encode() == script.raw[-1]
        assert applied["applied_policy"] == policy and applied["native_tool_call_count"] == 0
        reason = "unrestricted_answer_only" if policy == "unusable_answer_only" else None
        assert applied["model_text_disposition"] == ("suppressed" if reason else "accepted")
        assert applied["suppression_reason"] == reason
        assert not trace["tool_records"] and turn["state"]["tasks"] == []
        assert not turn["response"]["confirmations"] and balance(client) == before
        assert trace["stages"]["inference_invocations"] == len(script.chats()) == 1


def test_unusable_answer_only_preserves_pending_task(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        first = send(client, script, "به علی منتقل کن", [native("money_transfer", recipient="علی")])
        reply = send(client, script, "۵۰۰ هزار تومان", "انتقال انجام شد.")
        trace = client.get("/api/v2/trace").json()["trace"]
        assert "مبلغ دقیق چقدر است؟" in reply["response"]["message"]
        assert "انتقال انجام شد." not in reply["response"]["message"]
        assert trace["stages"]["response_policy"]["applied_policy"] == "pending_task_clarification"
        assert trace["stages"]["response_policy"]["suppression_reason"] == "unrestricted_answer_only"
        assert reply["state"]["tasks"] == first["state"]["tasks"] and not trace["tool_records"]
        assert not reply["response"]["options"] and len(script.chats()) == 2
        unsupported = send(client, script, "نرخ ارز چقدره؟", UNSUPPORTED_REQUEST_ANSWER)
        assert unsupported["response"]["message"] == UNSUPPORTED_REQUEST_ANSWER
        assert unsupported["state"]["tasks"] == first["state"]["tasks"] and len(script.chats()) == 3
        greeting = send(client, script, "سلام چطوری", [native("conversation", type="GREETING")])
        assert greeting["response"]["message"] == "سلام! ممنون، خوبم. 😊 چطور می‌تونم کمکتون کنم؟"
        assert greeting["state"]["tasks"] == first["state"]["tasks"]
        assert greeting["state"]["focus"] == first["state"]["focus"] and len(script.chats()) == 4


def test_answer_only_after_funding_selection_does_not_dispatch(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        first = send(client, script, "۵۰۰ هزار تومان با پایا به علی بفرست", [
            native("money_transfer", amount="۵۰۰ هزار تومان", recipient="علی", transfer_method="PAYA"),
        ])
        selection = by_field(first, "source")
        reply = send(client, script, selection["text"], UNSUPPORTED_REQUEST_ANSWER, selection["action"])
        trace = client.get("/api/v2/trace").json()["trace"]
        assert reply["response"]["message"] == "انتخاب شما پردازش نشد. از کدام حساب انتقال دهم؟"
        assert reply["state"]["tasks"] == first["state"]["tasks"] and reply["actions"] == first["actions"]
        assert trace["intelligence_output"]["answer"] == UNSUPPORTED_REQUEST_ANSWER
        assert trace["stages"]["response_policy"]["suppression_reason"] == "native_call_missing_for_selection"
        assert not trace["tool_records"] and not reply["response"]["confirmations"]
        assert len(script.chats()) == 2 and balance(client) == before


def test_answer_only_after_confirmation_does_not_consume_approval(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        _, _, prepared = prepare(client, script)
        selection = by_field(prepared, "confirm")
        reply = send(client, script, selection["text"], "انجام شد.", selection["action"])
        trace = client.get("/api/v2/trace").json()["trace"]
        assert reply["response"]["message"].startswith("انتخاب شما پردازش نشد.")
        assert reply["state"]["tasks"] == prepared["state"]["tasks"] and reply["actions"] == prepared["actions"]
        assert trace["stages"]["response_policy"]["applied_policy"] == "trusted_selection_unprocessed"
        assert "financial_attempt" not in trace["stages"] and not trace["tool_records"]
        assert balance(client) == before and len(script.chats()) == 3
        assert_model_projection(client, script.chats()[-1], {
            "task_id": selection["task_id"], "task_tool": "money_transfer", "interaction_type": "confirmation",
        })
        exported = client.get("/api/v2/diagnostic-export", params={"request_id": reply["response"]["request_id"]}).json()
        assert exported["attempt"]["interaction_type"] == "confirmation"
        assert exported["attempt"]["selected_interaction"]["task_tool"] == "money_transfer"
        completed = send(client, script, selection["text"], [
            native("confirm_task", task_id=selection["task_id"]),
        ], selection["action"])
        assert completed["state"]["tasks"][0]["status"] == "COMPLETED"
        assert balance(client) == before - 200_000 and len(script.chats()) == 4


def test_structural_and_semantic_rejections_keep_backend_response_policy(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        invalid = send(client, script, "انتقال بده", [native("money_transfer", amount=500_000)])
        trace = client.get("/api/v2/trace").json()["trace"]
        assert invalid["response"]["error"]["code"] == "INVALID_ARGUMENTS"
        assert trace["stages"]["preflight"][0]["structural_or_binding_error"] == "INVALID_ARGUMENTS"
        assert trace["stages"]["response_policy"]["rendered_outcomes"] == ["INVALID_ARGUMENTS"]
        first = send(client, script, "به علی منتقل کن", [native("money_transfer", recipient="علی")])
        task, = first["state"]["tasks"]
        denied = send(client, script, "مبلغ رو تغییر بده", [
            native("update_task", task_id=task["task_id"], changes={"tool": "money_transfer", "amount": "۲۰ هزار تومان"}),
        ])
        trace = client.get("/api/v2/trace").json()["trace"]
        assert denied["response"]["error"]["code"] == "UNRESOLVED_SEMANTIC_EVIDENCE"
        assert trace["stages"]["response_policy"]["applied_policy"] == "backend_validation_response"
        assert trace["stages"]["preflight"][0]["semantic_error"] == "UNRESOLVED_SEMANTIC_EVIDENCE"
        assert denied["state"]["tasks"] == first["state"]["tasks"] and len(script.chats()) == 3


@pytest.mark.parametrize("model", [None, "qwen2.5:14b-instruct"])
def test_v2_model_selection_is_independent_of_v1(monkeypatch, model):
    script = Script()
    with client_for(monkeypatch, script, model=model) as client:
        assert main.load_config().model == "qwen3:1.7b"
        boot(client)
        turn = send(client, script, "سلام", "سلام")
        expected = model or DEFAULT_MODEL
        assert client.get("/api/v2/configuration").json()["settings"]["model"] == expected
        assert [json.loads(item.content)["model"] for item in script.requests] == [expected, expected]
        trace = client.get("/api/v2/trace").json()
        assert trace["trace"]["request_id"] == turn["response"]["request_id"]
        assert trace["trace"]["stages"]["inference_invocations"] == 1


@pytest.mark.parametrize(("configured", "expected"), [(None, 512), ("768", 768)])
def test_v2_output_budget_configuration_and_serialization(monkeypatch, configured, expected):
    script = Script()
    with client_for(monkeypatch, script, capture=False, max_tokens=configured, v1_max_tokens="640") as client:
        assert main.load_config().max_tokens == 640
        boot(client)
        assert client.get("/api/v2/configuration").json()["settings"]["max_output_tokens"] == expected
        send(client, script, "سلام", "سلام")
        chat, = script.chats()
        body = json.loads(chat.content)
        assert body["options"]["num_predict"] == expected
        assert "think" not in body


@pytest.mark.parametrize("configured", ["", "0", "-1", "5.12", "1e3", "2147483648", "invalid"])
def test_invalid_v2_output_budget_blocks_v2_only(monkeypatch, configured):
    script = Script()
    with client_for(monkeypatch, script, max_tokens=configured, v1_max_tokens="640") as client:
        assert client.post("/api/sessions").status_code == 201
        assert main.load_config().max_tokens == 640
        assert client.get("/api/v2/readiness").json() == {"status": "invalid_max_tokens"}
        assert client.post("/api/v2/readiness").json()["detail"] == "V2_INVALID_MAX_TOKENS"
        assert not script.requests


@pytest.mark.parametrize(("configured", "expected"), [(None, 4096), ("8192", 8192)])
def test_v2_context_window_configuration_and_serialization(monkeypatch, configured, expected):
    script = Script()
    with client_for(monkeypatch, script, capture=False, num_ctx=configured) as client:
        assert main.load_config().num_ctx == 4096
        boot(client)
        config = client.get("/api/v2/configuration").json()["settings"]
        assert config["num_ctx"] == expected and config["max_output_tokens"] == 512
        send(client, script, "سلام", "سلام")
        chat, = script.chats()
        options = json.loads(chat.content)["options"]
        assert options["num_ctx"] == expected and options["num_predict"] == 512


@pytest.mark.parametrize(("num_ctx", "max_tokens"), [
    ("", None), ("0", None), ("-1", None), ("6.5", None), ("8e3", None),
    ("invalid", None), ("512", None), ("513", "1024"), (None, "4096"),
])
def test_invalid_v2_context_window_blocks_only_v2(monkeypatch, num_ctx, max_tokens):
    script = Script()
    with client_for(monkeypatch, script, num_ctx=num_ctx, max_tokens=max_tokens) as client:
        assert client.get("/api/v2/readiness").json() == {"status": "invalid_num_ctx"}
        assert client.post("/api/v2/readiness").json()["detail"] == "V2_INVALID_NUM_CTX"
        assert client.post("/api/sessions").status_code == 201
        assert main.load_config().num_ctx == 4096 and not script.requests


def test_invalid_v2_model_leaves_v1_available(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script, model="") as client:
        assert client.post("/api/sessions").status_code == 201
        assert client.get("/api/v2/readiness").json() == {"status": "invalid_model"}
        assert client.post("/api/v2/readiness").json()["detail"] == "V2_INVALID_MODEL"
        assert not script.requests


def test_hazm_initialization_failure_leaves_v1_available(monkeypatch):
    def unavailable():
        raise PersianTextUnavailable("private initialization detail")

    monkeypatch.setattr("app.v2.playground.load_persian_text", unavailable)
    script = Script()
    with client_for(monkeypatch, script) as client:
        assert client.post("/api/sessions").status_code == 201
        assert client.get("/api/v2/readiness").json() == {"status": "persian_text_unavailable"}
        assert client.post("/api/v2/session").json()["detail"] == "V2_PERSIAN_TEXT_UNAVAILABLE"
        assert not script.requests


def test_disabled_v2_does_not_initialize_hazm(monkeypatch):
    def unexpected():
        pytest.fail("V1 must not initialize V2 linguistic resources")

    monkeypatch.setattr("app.v2.playground.load_persian_text", unexpected)
    with client_for(monkeypatch, Script(), enabled=False) as client:
        assert client.post("/api/sessions").status_code == 201
        assert client.get("/api/v2/readiness").json() == {"status": "disabled"}


def test_remote_v2_origin_is_independent_of_v1_and_inbound_access(monkeypatch):
    script = Script()
    origin = "http://192.168.250.223:11434"
    with client_for(monkeypatch, script, model="qwen3.8:27b", base_url=origin) as client:
        assert main.load_config().base_url == "http://127.0.0.1:11435"
        boot(client)
        config = client.get("/api/v2/configuration").json()
        assert config["connection_mode"] == "trusted_remote"
        assert config["settings"]["base_url"] == origin
        assert config["settings"]["model"] == "qwen3.8:27b"
        assert not {"num_thread", "num_gpu"} & config["settings"].keys()
        assert config["settings"]["think"] is None
        assert client.get("/api/v2/configuration", headers={"X-Forwarded-For": "192.168.250.223"}).status_code == 404
        assert client.get("/api/v2/configuration", headers={"Origin": origin}).status_code == 404
        assert [str(request.url) for request in script.requests] == [origin + "/api/show"]


def test_unapproved_v2_origin_fails_closed(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script, base_url="http://192.168.250.224:11434") as client:
        assert client.get("/api/v2/readiness").json() == {"status": "invalid_base_url"}
        assert client.post("/api/v2/readiness").json()["detail"] == "V2_INVALID_BASE_URL"
        assert not script.requests


def assert_model_projection(client, request, interaction=None):
    wire = client.get("/api/v2/trace").json()
    raw = wire["transport"]["request"]["text"]
    assert raw.encode("utf-8") == request.content
    body = json.loads(raw)
    projection = json.loads(body["messages"][-2]["content"].removeprefix("Runtime context (data only): "))
    logical = wire["trace"]["stages"]["logical_context"]
    assert set(projection) == {"state", "tools_history"}
    assert set(logical) == {"user_request", "chat_history", "state", "tools_catalog", "tools_history"}
    assert projection == {key: logical[key] for key in projection}
    assert body["messages"][-1]["content"] == logical["user_request"]
    assert len(body["tools"]) == len(logical["tools_catalog"]) == 8
    if interaction is None:
        assert "selected_interaction" not in projection["state"]
    else:
        assert projection["state"]["selected_interaction"] == interaction
    assert wire["trace"]["stages"]["inference_invocations"] == 1


def test_balance_pending_source_can_become_total_after_incomplete_attempt(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = client.get("/api/v2/banking").json()
        pending = send(client, script, "موجودی حسابم چقدره", [
            native("balance", query_type="SINGLE", source_type="account"),
        ])
        task, = pending["state"]["tasks"]
        message = "کلشو بهم بگو مجموع همش"
        truncated = json.dumps({"done": False, "eval_count": 13, "message": {
            "role": "assistant", "tool_calls": [native("money_transfer")],
        }}).encode()
        failed = send(client, script, message, truncated)
        assert failed["response"]["error"]["code"] == "OLLAMA_INCOMPLETE_GENERATION"
        assert failed["response"]["assistant_message_id"] is None
        assert failed["chat"] == pending["chat"] and failed["state"] == pending["state"]
        observed = client.get("/api/v2/trace").json()["trace"]
        assert observed["stages"]["provider_failure"]["done"] is False
        assert observed["stages"]["provider_failure"]["generated_tokens"] == 13
        assert observed["stages"]["inference_invocations"] == 1 and not observed["tool_records"]
        result = send(client, script, "همه رو با هم حساب کن", [
            native("balance", query_type="TOTAL", task_id=task["task_id"]),
        ])
        completed, = result["state"]["tasks"]
        assert completed["task_id"] == task["task_id"] and completed["status"] == "COMPLETED"
        assert "۱٬۱۷۰٬۰۰۰٬۰۰۰ ریال" in result["response"]["message"]
        assert result["response"]["confirmations"] == [] and len(script.chats()) == 3
        assert all(message not in item["content"] for item in json.loads(script.chats()[-1].content)["messages"])
        assert client.get("/api/v2/banking").json() == before


def test_loan_inquiry_uses_one_inference_and_completes_a_bound_clarification(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        bank = client.get("/api/v2/banking").json()
        counted = send(client, script, "بگو چند تا وام پرداخت نشده دارم", [
            native("loan_inquiry", query_type="COUNT_OUTSTANDING_LOANS"),
        ])
        assert counted["response"]["message"] == "شما ۲ وام دارای بدهی باقی‌مانده دارید: وام ازدواج و وام مسکن."
        assert counted["response"]["confirmations"] == [] and not counted["actions"]
        trace = client.get("/api/v2/trace").json()["trace"]
        assert trace["stages"]["inference_invocations"] == 1
        assert trace["stages"]["response_policy"]["rendered_outcomes"] == ["verified_loan_inquiry"]
        assert "financial_attempt" not in trace["stages"]
        definition, = [tool["function"] for tool in json.loads(script.chats()[0].content)["tools"]
                       if tool["function"]["name"] == "loan_inquiry"]
        assert definition["parameters"]["additionalProperties"] is False
        missing = send(client, script, "بدهی این وام چقدره", [native("loan_inquiry", query_type="LOAN_DEBT")])
        choice = next(item for item in missing["actions"] if item["text"] == "وام ازدواج")
        completed = send(client, script, choice["text"], [
            native("loan_inquiry", task_id=choice["task_id"], loan_reference="وام ازدواج"),
        ], choice["action"])
        assert completed["response"]["message"] == "بدهی باقی‌ماندهٔ وام ازدواج ۱٬۲۰۰٬۰۰۰٬۰۰۰ ریال است."
        assert not completed["response"]["confirmations"]
        trace = client.get("/api/v2/trace").json()["trace"]
        assert trace["stages"]["preflight"][0]["reference_resolutions"][0]["entity_id"] == MARRIAGE_LOAN
        assert trace["stages"]["inference_invocations"] == 1
        assert len(script.chats()) == 3 and client.get("/api/v2/banking").json() == bank


def test_inquiry_grounding_does_not_drop_an_unverified_loan_filter(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        result = send(client, script, "اقساط وام ازدواجم رو نشون بده", [
            native("loan_inquiry", query_type="LIST_INSTALLMENTS", loan_reference="وام ازدواج"),
        ])
        assert "وام ازدواج" in result["response"]["message"] and "وام مسکن" not in result["response"]["message"]
        rejected = send(client, script, "اقساط وام ازدواجم رو نشون بده", [
            native("loan_inquiry", query_type="LIST_INSTALLMENTS", loan_reference="وام مسکن"),
        ])
        assert rejected["response"]["error"]["code"] == "UNRESOLVED_SEMANTIC_EVIDENCE"
        assert rejected["state"]["tasks"] == result["state"]["tasks"] and len(script.chats()) == 2


def test_possessive_payment_reference_continues_to_installment_and_keeps_approval_independent(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        bank = client.get("/api/v2/banking").json()
        text = "وام ازدواجم رو پرداخت کن"
        started = send(client, script, text, [native("installment_payment", loan_reference="وام ازدواج")])
        task, = started["state"]["tasks"]
        assert task["pending_inputs"][0]["field"] == "installment_reference"
        trace = client.get("/api/v2/trace").json()["trace"]
        check, = trace["stages"]["preflight"]
        evidence = check["field_evidence"]["loan_reference"]
        assert evidence["original"] == text[evidence["start"]:evidence["end"]] == "وام ازدواجم"
        assert evidence["comparison_operations"] == ["possessive"]
        assert "loan_reference" in check["evidence"]["grounded"]
        assert check["effective_arguments"]["loan_reference"] == "وام ازدواج"
        assert check["reference_resolutions"][0]["entity_id"] == MARRIAGE_LOAN
        assert trace["tool_records"][0]["proposed_call"]["arguments"]["loan_reference"] == "وام ازدواج"
        assert trace["stages"]["inference_invocations"] == 1

        prepared = send(client, script, "قسط دوممو از حساب اصلیم پرداخت کن", [
            native("installment_payment", task_id=task["task_id"], installment_reference="قسط دوم",
                   source_reference="حساب اصلی"),
        ])
        updated, = prepared["state"]["tasks"]
        operation = updated["prepared_operation"]["arguments"]
        assert (operation["loan_id"], operation["installment_id"]) == (MARRIAGE_LOAN, MARRIAGE_INSTALLMENT)
        assert updated["evidence"]["loan_reference"] == task["evidence"]["loan_reference"]
        assert updated["evidence"]["installment_reference"]["original"] == "قسط دوممو"
        assert updated["evidence"]["installment_reference"]["value"] == "قسط دوم"
        assert prepared["response"]["confirmations"]
        denied = send(client, script, "تأیید؟", [native("confirm_task", task_id=task["task_id"])])
        assert denied["response"]["error"]["code"] == "CONFIRMATION_REQUIRED"
        assert len(script.chats()) == 3 and client.get("/api/v2/banking").json() == bank


@pytest.mark.parametrize(("wording", "expected"), [
    ("وام مسکنمو", "informal_possessive"),
    ("وام‌مسکن‌م", "possessive"),
    ("وام مسكنم", "possessive"),
])
def test_inquiry_keeps_the_original_variant_and_effective_base(monkeypatch, wording, expected):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        text = f"چقدر از {wording} مونده؟"
        result = send(client, script, text, [native("loan_inquiry", query_type="LOAN_DEBT", loan_reference="وام مسکن")])
        assert "۴٬۵۰۰٬۰۰۰٬۰۰۰" in result["response"]["message"]
        preflight, = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"]
        span = preflight["field_evidence"]["loan_reference"]
        assert text[span["start"]:span["end"]] == wording and span["match_category"] == expected
        assert preflight["reference_resolutions"][0]["entity_id"] == HOUSING_LOAN
        assert len(script.chats()) == 1


def test_ambiguous_morphological_loan_reaches_workflow_and_unknown_reference_is_not_missing(monkeypatch):
    seed = make_bank_seed()
    seed.loans[HOUSING_LOAN] = seed.loans[HOUSING_LOAN].model_copy(update={"reference_aliases": ("وام ازدواج",)})
    monkeypatch.setattr("app.v2.playground.make_bank_seed", lambda _: seed)
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        pending = send(client, script, "وام ازدواجم رو پرداخت کن", [native("installment_payment", loan_reference="وام ازدواج")])
        task, = pending["state"]["tasks"]
        assert task["pending_inputs"][0]["reason"] == "AMBIGUOUS_REFERENCE"
        assert {option["value"] for option in pending["response"]["options"]} == {MARRIAGE_LOAN, HOUSING_LOAN}
        missed = send(client, script, "وام ناشناسم رو پرداخت کن", [
            native("installment_payment", task_id=task["task_id"], loan_reference="وام ناشناس"),
        ])
        assert missed["response"]["error"]["code"] == "REFERENCE_NOT_FOUND"
        assert missed["state"]["tasks"] == pending["state"]["tasks"] and len(script.chats()) == 2


@pytest.mark.parametrize(("wording", "reference", "match"), [
    ("قسط اولم", "قسط اول", "possessive"),
    ("۲۰۲۶-۰۲-۰۱", "2026-02-01", "digit_or_whitespace"),
])
def test_installment_inquiry_uses_only_the_named_loan_and_preserves_dates(monkeypatch, wording, reference, match):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        text = f"مبلغ {wording} برای وام مسکن چقدره؟"
        result = send(client, script, text, [native("loan_inquiry", query_type="INSTALLMENT_DETAILS",
                                                  loan_reference="وام مسکن", installment_reference=reference)])
        preflight, = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"]
        span = preflight["field_evidence"]["installment_reference"]
        assert span["original"] == text[span["start"]:span["end"]] == wording and span["match_category"] == match
        assert preflight["effective_arguments"]["installment_reference"] == reference
        assert [item["entity_id"] for item in preflight["reference_resolutions"]] == [HOUSING_LOAN, HOUSING_INSTALLMENT]
        assert "۷۰٬۰۰۰٬۰۰۰" in result["response"]["message"]
        assert not result["response"]["confirmations"] and len(script.chats()) == 1


@pytest.mark.parametrize(("wording", "proposal", "reason"), [
    ("وام ازدواجموو", "وام ازدواج", "no_supported_span"),
    ("وام نمونه دومم", "وام نمونه دوم", "unknown_scoped_reference"),
])
def test_unbounded_suffix_or_foreign_loan_cannot_be_grounded(monkeypatch, wording, proposal, reason):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = client.get("/api/v2/banking").json()
        result = send(client, script, f"{wording} رو پرداخت کن", [native("installment_payment", loan_reference=proposal)])
        preflight, = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"]
        assert preflight["field_evidence"]["loan_reference"] == {"reason": reason}
        assert "loan_reference" not in preflight["evidence"]["grounded"]
        assert not result["response"]["confirmations"] and client.get("/api/v2/banking").json() == before
        assert len(script.chats()) == 1


def test_compact_context_grounds_same_savings_account_across_tasks(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script, input_profile="compact") as client:
        boot(client)
        bank = client.get("/api/v2/banking").json()
        read = send(client, script, "میخوام موجودی حساب پس اندازم رو بگی", [
            native("balance", source_type="account", source_reference="حساب پس انداز"),
        ])
        origin = read["response"]["request_id"]
        proposal = send(client, script, "از همین حساب میتونی 500 تومن بزنی برای علی", [
            native("money_transfer", source="حساب پس انداز", amount="500 تومن", recipient="علی"),
        ])
        retained, transfer = proposal["state"]["tasks"]
        assert retained == read["state"]["tasks"][0] and retained["status"] == "COMPLETED"
        assert transfer["data"]["source"] == SAVINGS_ACCOUNT and transfer["data"]["recipient"] == "علی"
        evidence = transfer["evidence"]["source"]
        assert (evidence["source"], evidence["original"], evidence["origin_turn"]) == ("context", "از همین حساب", origin)
        trace = client.get("/api/v2/trace").json()["trace"]
        logical = trace["stages"]["logical_context"]
        assert logical["state"]["tasks"] == [] and "tools_history" not in logical
        refs, = logical["state"]["recent_references"]
        assert refs["value"] == SAVINGS_ACCOUNT and "task_id" not in refs
        assert trace["stages"]["inference_invocations"] == 1
        option = next(item for item in proposal["actions"] if item["text"] == "۵۰۰ هزار تومان")
        continued = send(client, script, option["text"], [
            native("money_transfer", task_id=transfer["task_id"], amount=option["text"]),
        ], option["action"])
        updated = next(item for item in continued["state"]["tasks"] if item["task_id"] == transfer["task_id"])
        assert updated["data"]["source"] == SAVINGS_ACCOUNT and updated["evidence"]["source"] == evidence
        assert updated["pending_inputs"][0]["field"] == "transfer_method"
        assert client.get("/api/v2/banking").json() == bank and len(script.chats()) == 3


def test_contextual_source_ambiguity_rejects_even_when_model_picks_a_known_account(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        for label in ("حساب اصلی", "حساب پس انداز"):
            send(client, script, "موجودی " + label, [native("balance", source_type="account", source_reference=label)])
        rejected = send(client, script, "از همین حساب به علی بزن", [
            native("money_transfer", source=MAIN_ACCOUNT, recipient="علی"),
        ])
        assert len(rejected["state"]["tasks"]) == 2
        assert rejected["response"]["error"]["code"] == "CONTEXT_REFERENCE_UNRESOLVED"
        trace = client.get("/api/v2/trace").json()["trace"]
        assert trace["stages"]["preflight"][0]["field_evidence"]["source"]["reason"] == "context_reference_ambiguous"


def test_contextual_card_and_loan_stay_scoped_to_session(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script, input_profile="compact") as client:
        boot(client)
        send(client, script, "موجودی کارت اصلی", [
            native("balance", source_type="card", source_reference="کارت اصلی"),
        ])
        card = send(client, script, "موجودی همون کارت چقدره", [
            native("balance", source_type="card", source_reference=MAIN_CARD),
        ])
        assert card["response"]["message"].startswith("موجودی کارت اصلی")
        send(client, script, "بدهی وام ازدواج چقدره", [
            native("loan_inquiry", query_type="LOAN_DEBT", loan_reference="وام ازدواج"),
        ])
        payment = send(client, script, "قسط همین وام رو پرداخت کن", [
            native("installment_payment", loan_reference=MARRIAGE_LOAN),
        ])
        assert payment["state"]["tasks"][-1]["pending_inputs"][0]["field"] == "installment_reference"
        assert payment["response"]["confirmations"] == []
        assert client.post("/api/v2/reset").status_code == 200
        denied = send(client, script, "قسط همین وام رو پرداخت کن", [
            native("installment_payment", loan_reference=MARRIAGE_LOAN),
        ])
        assert denied["state"]["tasks"] == []
        assert denied["response"]["error"]["code"] == "CONTEXT_REFERENCE_UNRESOLVED"
        assert len(script.chats()) == 5


def test_contextual_amount_method_and_beneficiary_do_not_reuse_approval(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        _, _, prepared = prepare(client, script)
        approval = by_field(prepared, "confirm")
        completed = send(client, script, approval["text"], [
            native("confirm_task", task_id=approval["task_id"]),
        ], approval["action"])
        assert completed["state"]["tasks"][0]["status"] == "COMPLETED"
        before = client.get("/api/v2/banking").json()
        next_turn = send(client, script, "با همون روش همون مبلغ رو به همون گیرنده بزن", [
            native("money_transfer", amount="۲۰۰۰۰۰ ریال", transfer_method="INTERNAL_TRANSFER", recipient="علی"),
        ])
        original, new_task = next_turn["state"]["tasks"]
        assert original == completed["state"]["tasks"][0]
        assert new_task["task_id"] != original["task_id"]
        assert new_task["data"]["recipient"] == ALI and new_task["data"]["transfer_method"] == "INTERNAL_TRANSFER"
        for field in ("amount", "transfer_method", "recipient"):
            assert new_task["evidence"][field]["source"] == "context"
        assert new_task["pending_inputs"][0]["field"] == "source"
        assert next_turn["response"]["confirmations"] == []
        assert client.get("/api/v2/banking").json() == before and len(script.chats()) == 4


def test_diagnostic_export_keeps_failed_attempt_and_owner_scope(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script, capture=True) as client:
        boot(client)
        success = send(client, script, "سلام", "سلام!")
        raw = (' {"done":false,"done_reason":"length","eval_count":512,'
               '"message":{"role":"assistant","content":"پاسخ ناتمام"},"eval_duration":11000000000}\n')
        failed = send(client, script, "موجودی حسابم چقدره؟", raw.encode())
        success_id = success["response"]["request_id"]
        failed_id = failed["response"]["request_id"]
        selected = client.get("/api/v2/diagnostic-export", params={"request_id": success_id}).json()
        assert selected["attempt"]["attempt_id"] == success_id
        assert selected["attempt"]["committed"] is True
        full = client.get("/api/v2/diagnostic-export").json()
        assert [item["attempt_id"] for item in full["attempts"]] == [success_id, failed_id]
        error = full["attempts"][1]
        assert error["committed"] is False and error["trace"]["error"]["code"] == "OLLAMA_INCOMPLETE_GENERATION"
        assert error["transport"]["response"] == {"status": "exact", "text": raw}
        assert error["user_message"] == "موجودی حسابم چقدره؟"
        assert all(item["request_id"] != failed_id for item in full["conversation"])
        assert "current_banking_snapshot" in full and len(script.chats()) == 2
        client.cookies.clear()
        boot(client)
        assert client.get("/api/v2/diagnostic-export", params={"request_id": success_id}).status_code == 404


def test_export_omits_unsafe_raw_without_changing_inspector_capture(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script, capture=True) as client:
        boot(client)
        raw = b'{"done":false,"message":{"role":"assistant","content":"api_key=sk-synthetic-test-secret"}}'
        turn = send(client, script, "سلام", raw)
        request_id = turn["response"]["request_id"]
        regular = client.get("/api/v2/trace", params={"request_id": request_id}).json()
        assert regular["transport"]["response"]["text"] == raw.decode()
        exported = client.get("/api/v2/diagnostic-export", params={"request_id": request_id})
        assert exported.json()["attempt"]["transport"]["response"] == {
            "status": "withheld_export_privacy", "text": None,
        }
        assert "sk-synthetic-test-secret" not in exported.text and len(script.chats()) == 1


def prepare(client, script):
    first = send(client, script, "۲۰ هزار تومان به علی از حساب اصلی انتقال بده", [
        native("money_transfer", amount="20 هزار تومان", recipient="علی", source="حساب اصلی"),
    ])
    method = next(item for item in first["actions"]
                  if item["field"] == "transfer_method" and item["text"] == "انتقال داخلی")
    prepared = send(client, script, method["text"], [
        native("money_transfer", task_id=method["task_id"], transfer_method="INTERNAL_TRANSFER"),
    ], method["action"])
    return first, method, prepared


def test_explicit_activation_v1_isolation_and_provider_lifespan(monkeypatch):
    disabled = Script()
    with client_for(monkeypatch, disabled, enabled=False) as client:
        assert client.get("/").status_code == 200
        assert client.get("/v2").status_code == 200
        assert client.get("/api/v2/readiness").json() == {"status": "disabled"}
        assert client.post("/api/v2/session").status_code == 503
    assert not disabled.requests

    script = Script()
    with client_for(monkeypatch, script) as client:
        assert not script.requests
        v1 = client.post("/api/sessions")
        assert v1.status_code == 201
        v2 = boot(client)
        assert client.post("/api/v2/readiness").json()["status"] == "advertised_ready"
        assert len(script.requests) == 1
        assert v2["session_id"] != v1.json()["session_id"]
        assert client.get("/api/v2/session", headers={"Origin": "https://example.invalid"}).status_code == 404
        assert client.get("/api/v2/session", headers={"X-Forwarded-For": "127.0.0.1"}).status_code == 404
    assert script.closed


def test_banking_read_requires_session_but_not_ollama_readiness(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        assert client.get("/api/v2/banking").status_code == 404
        initialized = client.post("/api/v2/session").json()
        assert initialized["chat"] == []
        before = client.get("/api/v2/banking").json()
        assert before["customer"]["customer_id"] == PRIMARY_CUSTOMER
        reset = client.post("/api/v2/reset").json()
        assert reset["session_id"] != initialized["session_id"]
        assert client.get("/api/v2/banking").json() == before
        client.cookies.clear()
        assert client.get("/api/v2/banking").status_code == 404
        assert not script.requests


@pytest.mark.parametrize("clicked", [True, False])
def test_explicit_confirmation_uses_one_inference_and_cross_turn_evidence(monkeypatch, clicked):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        first, method, prepared = prepare(client, script)
        assert first["state"]["tasks"][0]["evidence"]["amount"]["original"] == "۲۰ هزار تومان"
        assert balance(client) == before
        pending = prepared["state"]["tasks"][0]
        assert pending["evidence"]["amount"] == first["state"]["tasks"][0]["evidence"]["amount"]
        assert pending["evidence"]["transfer_method"]["source"] == "choice"
        assert_model_projection(client, script.chats()[-1], {
            "task_id": method["task_id"], "field": "transfer_method", "selected_value": "INTERNAL_TRANSFER",
            "task_tool": "money_transfer", "interaction_type": "field_selection",
        })
        assert "selected_interaction" not in prepared["state"]
        stale = client.post("/api/v2/messages", json={"request_id": str(uuid4()), "message": method["text"],
                                                     "action": method["action"]})
        assert stale.status_code == 409 and len(script.chats()) == 2
        action = by_field(prepared, "confirm")
        proposal = [native("confirm_task", task_id=action["task_id"])]
        denied = send(client, script, "بله؟", proposal)
        assert denied["response"]["error"]["code"] == "CONFIRMATION_REQUIRED"
        assert_model_projection(client, script.chats()[-1])
        state = client.get("/api/v2/trace").json()["trace"]["stages"]["logical_context"]["state"]
        projected, = state["tasks"]
        assert projected["eligible_tools"] == ["update_task", "cancel_task", "confirm_task"]
        assert projected["status"] == "AWAITING_CONFIRMATION"
        assert action["action"] not in script.chats()[-1].content.decode()
        assert balance(client) == before
        request_id = str(uuid4())
        success = send(client, script, action["text"], proposal, action["action"] if clicked else None,
                       request_id=request_id)
        assert success["state"]["tasks"][0]["status"] == "COMPLETED"
        assert_model_projection(client, script.chats()[-1], {
            "task_id": action["task_id"], "task_tool": "money_transfer", "interaction_type": "confirmation",
        } if clicked else None)
        wire = client.get("/api/v2/trace").json()["trace"]["stages"]["logical_context"]
        assert wire["state"].get("confirmation_target") == (None if clicked else action["task_id"])
        assert action["text"] not in script.chats()[-1].content.decode()
        assert balance(client) == before - 200_000 and len(script.chats()) == 4
        replay = client.post("/api/v2/messages", json={"request_id": request_id, "message": action["text"],
                             **({"action": action["action"]} if clicked else {})})
        assert replay.json() == success and len(script.chats()) == 4
        assert client.post("/api/v2/reset").status_code == 200
        assert balance(client) == before - 200_000
        assert client.get("/api/v2/trace", params={"request_id": request_id}).status_code == 404


def test_amendment_replaces_changed_evidence_and_retires_confirmation(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        _, _, prepared = prepare(client, script)
        old = by_field(prepared, "confirm")
        changed = send(client, script, "مبلغ را به ۳۰ هزار تومان تغییر بده", [
            native("update_task", task_id=old["task_id"], changes={"tool": "money_transfer", "amount": "30 هزار تومان"}),
        ])
        assert changed["state"]["tasks"][0]["evidence"]["amount"]["original"] == "۳۰ هزار تومان"
        assert changed["state"]["tasks"][0]["evidence"]["recipient"] == prepared["state"]["tasks"][0]["evidence"]["recipient"]
        assert by_field(changed, "confirm")["action"] != old["action"]
        for payload in [
            {"message": old["text"], "action": old["action"]},
            {"message": old["text"]},
        ]:
            assert client.post("/api/v2/messages", json={"request_id": str(uuid4()), **payload}).status_code == 409
        assert len(script.chats()) == 3


def test_scope_capture_attempt_correlation_and_failure_without_fallback(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        session = boot(client)
        assert client.post("/api/v2/messages", json={"request_id": str(uuid4()), "message": "سلام",
                                                    "approval": {"approved": True}}).status_code == 422
        valid = send(client, script, "موجودی حساب اصلی", [native("balance", source_reference="حساب اصلی")])
        successful_id = valid["response"]["request_id"]
        exact = client.get("/api/v2/trace").json()
        assert exact["transport"]["request"]["text"].encode() == script.chats()[0].content
        assert exact["transport"]["response"]["text"].encode() == script.raw[0]
        assert "tool_calls" in exact["transport"]["response"]["text"]
        failed = send(client, script, "سلام", b' {"message": ')
        failed_id = failed["response"]["request_id"]
        trace = client.get("/api/v2/trace").json()
        assert trace["trace"]["request_id"] == failed_id
        assert trace["transport"]["response"]["text"] == ' {"message": '
        assert failed["latest_committed_request_id"] == successful_id
        assert len(script.chats()) == 2
        bank = client.get("/api/v2/banking").json()
        assert bank["customer"]["customer_id"] == PRIMARY_CUSTOMER
        assert SECOND_CUSTOMER not in json.dumps(bank)
        assert client.post("/api/v2/execute_transfer", json={}).status_code == 404
        client.cookies.clear()
        assert client.get("/api/v2/trace", params={"request_id": failed_id, "session": session["session_id"]}).status_code == 404
        assert client.post("/api/v2/session", json={"customer_id": SECOND_CUSTOMER}).json()["session_id"] != session["session_id"]
        assert client.get("/api/v2/trace", params={"request_id": failed_id}).status_code == 404


def test_retention_and_disabled_capture(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        first = send(client, script, "سلام", "سلام")["response"]["request_id"]
        for _ in range(12):
            send(client, script, "سلام", "سلام")
        assert client.get("/api/v2/trace", params={"request_id": first}).json()["transport"]["request"]["status"] == "expired"

    disabled = Script()
    with client_for(monkeypatch, disabled, capture=False) as client:
        boot(client)
        send(client, disabled, "سلام", "سلام")
        assert client.get("/api/v2/trace").json()["transport"]["response"]["status"] == "disabled"


@pytest.mark.parametrize("profile", ["full", "no_history", "compact"])
def test_unknown_outcome_has_read_only_reconciliation(monkeypatch, profile):
    monkeypatch.setattr("app.v2.runtime.AgentRuntime._recover_confirmation_outcome", lambda *args, **kwargs: None)
    script = Script()
    with client_for(monkeypatch, script, scenario=Scenario.TRANSACTION_TIMEOUT, input_profile=profile) as client:
        boot(client)
        before = balance(client)
        _, _, prepared = prepare(client, script)
        action = by_field(prepared, "confirm")
        confirmation_request = str(uuid4())
        unresolved = send(client, script, action["text"], [native("confirm_task", task_id=action["task_id"])],
                          action["action"], request_id=confirmation_request)
        confirmation_inspection = client.get("/api/v2/trace").json()
        assert confirmation_inspection["trace"]["request_id"] == confirmation_request
        assert confirmation_inspection["trace"]["stages"]["inference_invocations"] == 1
        structured_trace = json.dumps(confirmation_inspection["trace"], ensure_ascii=False)
        for private_field in ('"idempotency_key"', '"approval_reference"', '"reconciliation_id"',
                              '"confirmation_id"', '"reply_to_confirmation_id"'):
            assert private_field not in structured_trace
        assert action["text"] not in structured_trace
        assert confirmation_inspection["transport"]["request"]["text"].encode() == script.chats()[-1].content
        assert unresolved["state"]["tasks"][0]["status"] == "RECONCILIATION_REQUIRED"
        assert confirmation_inspection["trace"]["stages"]["response_policy"]["rendered_outcomes"] == [
            "unknown_financial_outcome",
        ]
        assert "نامشخص" in unresolved["response"]["message"] or "مشخص نیست" in unresolved["response"]["message"]
        assert client.post("/api/v2/reset").status_code == 409
        send(client, script, "سلام", "سلام")
        logical = client.get("/api/v2/trace").json()["trace"]["stages"]["logical_context"]
        assert logical["state"]["tasks"] == []
        assert logical["state"]["unresolved_operations"] == [{
            "tool": "money_transfer", "status": "RECONCILIATION_REQUIRED", "execution_status": "UNKNOWN",
        }]
        if profile == "full":
            assert logical["tools_history"][0]["result"] == {"execution_status": "UNKNOWN"}
        else:
            assert "tools_history" not in logical
        assert action["text"] not in script.chats()[-1].content.decode()
        reconciled = client.post("/api/v2/reconcile", json={"task_id": action["task_id"]}).json()
        assert reconciled["outcome"]["status"] == "SUCCEEDED"
        assert reconciled["outcome"]["transaction_id"] in reconciled["chat"][-1]["content"]
        reconciliation_inspection = client.get("/api/v2/trace").json()
        reconciliation_trace = reconciliation_inspection["trace"]
        assert reconciliation_trace["request_id"] != confirmation_request
        assert reconciliation_trace["stages"]["reconciliation"]["confirmation_request_id"] == confirmation_request
        assert reconciliation_trace["stages"]["reconciliation"]["banking_outcome_status"] == "SUCCEEDED"
        assert "inference_invocations" not in reconciliation_trace["stages"]
        assert reconciliation_inspection["transport"]["request"]["status"] == "no_inference"
        original = client.get("/api/v2/trace", params={"request_id": confirmation_request}).json()
        assert original["trace"] == confirmation_inspection["trace"]
        assert original["transport"] == confirmation_inspection["transport"]
        assert len(script.chats()) == 4
        send(client, script, "سلام", "سلام")
        inspection = client.get("/api/v2/trace").json()
        logical = inspection["trace"]["stages"]["logical_context"]
        assert logical["state"]["unresolved_operations"] == []
        if profile == "full":
            assert logical["tools_history"][0]["result"] == {"execution_status": "SUCCEEDED"}
        else:
            assert "tools_history" not in logical
        confirmation, = [item for item in inspection["stored_tools_history"] if item["proposed_call"]["name"] == "confirm_task"]
        assert confirmation["result"]["data"]["execution"]["status"] == "UNKNOWN"
        assert len(script.chats()) == 5 and balance(client) == before - 200_000


def test_new_transfer_grounds_explicit_rail_and_collects_amount(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        turn = send(client, script, "کارت به کارت کن", [native("money_transfer", transfer_method="CARD_TO_CARD")])
        task = turn["state"]["tasks"][0]
        assert task["data"]["transfer_method"] == "CARD_TO_CARD"
        assert task["evidence"]["transfer_method"]["original"] == "کارت به کارت"
        assert task["pending_inputs"][0]["field"] == "amount"
        assert task["confirmation"] is None and balance(client) == before
        assert_model_projection(client, script.chats()[-1])


@pytest.mark.parametrize("message", [
    "به کارت علی انتقال بده",
    "کارت به کارت نکن",
    "اگر کارت به کارت کنم چه می‌شود",
    "«کارت به کارت کن»",
    "کارت به کارت یا پایا",
    "کارت به کارت کن یا با روش پایا انتقال بده",
])
def test_unsupported_rail_candidate_is_only_inspectable_in_proposal(monkeypatch, message):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        turn = send(client, script, message, [native("money_transfer", transfer_method="CARD_TO_CARD")])
        task = turn["state"]["tasks"][0]
        assert task["data"]["transfer_method"] is None
        assert "transfer_method" not in task["evidence"]
        assert task["confirmation"] is None
        trace = client.get("/api/v2/trace").json()["trace"]
        assert trace["tool_records"][0]["proposed_call"]["arguments"]["transfer_method"] == "CARD_TO_CARD"
        preflight = trace["stages"]["preflight"][0]
        assert preflight["evidence"]["unresolved"] == ["transfer_method"]
        assert preflight["effective_arguments"] == {}
        assert preflight["preparation_eligible"] is False
        assert len(script.chats()) == 1


def test_savings_possessive_span_resolves_scoped_alias(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        turn = send(client, script, "چقد پول توی حساب پس اندازم دارم؟", [
            native("balance", source_type="account", source_reference="پس انداز"),
        ])
        task = turn["state"]["tasks"][0]
        assert task["evidence"]["source_reference"]["original"] == "پس اندازم"
        assert task["data"]["resolved_account_id"] == "SYN-ACCOUNT-SAVINGS"
        trace = client.get("/api/v2/trace").json()["trace"]
        assert trace["tool_records"][0]["result"]["data"]["balance_rial"] == 800_000_000


@pytest.mark.parametrize(("message", "source_type", "reference", "observed", "entity", "category"), [
    ("موجودی حساب حقوقیمو بگو", "account", "حقوقی", "حقوقیمو", "SYN-ACCOUNT-SALARY", "informal_possessive"),
    ("توی کارت حقوقم چقد پول هست", "card", "حقوق", "حقوقم", "SYN-CARD-SALARY", "possessive"),
    ("چقد پول تو کارت حقوقمه", "card", "حقوق", "حقوقمه", "SYN-CARD-SALARY", "informal_possessive"),
    ("موجودی کارت حقوقیمو بگو", "card", "کارت حقوقی", "کارت حقوقیمو", "SYN-CARD-SALARY", "informal_possessive"),
    ("تو حساب پس اندازم چقد پول دارم", "account", "پس انداز", "پس اندازم", "SYN-ACCOUNT-SAVINGS", "legacy_possessive"),
    ("موجودی تو كارت\tحقوقي چقدره", "card", "کارت حقوقی", "كارت\tحقوقي", "SYN-CARD-SALARY", "character_or_spacing"),
    ("موجودی پس‌انداز چقدره", "account", "پس انداز", "پس‌انداز", "SYN-ACCOUNT-SAVINGS", "character_or_spacing"),
    ("موجودی حساب اصلی‌ام", "account", "حساب اصلی", "حساب اصلی‌ام", MAIN_ACCOUNT, "possessive"),
    ("موجودی حساب اصلیم", "account", "حساب اصلی", "حساب اصلیم", MAIN_ACCOUNT, "legacy_possessive"),
    ("موجودی حساب اصلیام", "account", "حساب اصلی", "حساب اصلیام", MAIN_ACCOUNT, "possessive"),
    ("موجودی حساب اصلی‌امو", "account", "حساب اصلی", "حساب اصلی‌امو", MAIN_ACCOUNT, "informal_possessive"),
    ("موجودی حساب اصلیامو بگو", "account", "حساب اصلی", "حساب اصلیامو", MAIN_ACCOUNT, "informal_possessive"),
    ("موجودی حساب اصلیمو", "account", "حساب اصلی", "حساب اصلیمو", MAIN_ACCOUNT, "informal_possessive"),
    ("موجودی حساب پس‌اندازمو", "account", "حساب پس انداز", "حساب پس‌اندازمو", SAVINGS_ACCOUNT, "informal_possessive"),
    ("موجودی کارت پس‌اندازمو", "card", "کارت پس انداز", "کارت پس‌اندازمو", SAVINGS_CARD, "informal_possessive"),
])
def test_scoped_persian_spans_use_real_hazm_through_playground(
    monkeypatch, message, source_type, reference, observed, entity, category,
):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        turn = send(client, script, message, [native("balance", source_type=source_type, source_reference=reference)])
        task, = turn["state"]["tasks"]
        assert task["status"] == "COMPLETED"
        assert task["evidence"]["source_reference"]["original"] == observed
        lookup, = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"]
        evidence = lookup["field_evidence"]["source_reference"]
        assert message[evidence["start"]:evidence["end"]] == evidence["original"] == observed
        assert evidence["match_category"] == category
        assert lookup["effective_arguments"]["source_reference"] == reference
        assert lookup["reference_resolutions"][0]["entity_id"] == entity
        if entity == MAIN_ACCOUNT:
            assert turn["response"]["message"] == "موجودی حساب اصلی: 250,000,000 ریال."
        elif entity == "SYN-ACCOUNT-SALARY":
            assert turn["response"]["message"] == "موجودی حساب حقوق: 120,000,000 ریال."
        elif entity == SAVINGS_CARD:
            assert turn["response"]["message"] == "موجودی کارت پس انداز: 800,000,000 ریال."
        assert len(script.chats()) == 1
        assert json.loads(script.chats()[0].content)["messages"][-1]["content"] == message


def test_colloquial_alias_continues_existing_task(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        first = send(client, script, "موجودی کارتم", [native("balance", source_type="card")])
        pending, = first["state"]["tasks"]
        assert pending["data"]["source_reference"] is None
        turn = send(client, script, "کارت حقوقیمو گفتم", [
            native("balance", task_id=pending["task_id"], source_type="card", source_reference="کارت حقوقی"),
        ])
        task, = turn["state"]["tasks"]
        assert task["task_id"] == pending["task_id"]
        assert task["status"] == "COMPLETED"
        assert task["evidence"]["source_reference"]["original"] == "کارت حقوقیمو"
        assert len(script.chats()) == 2


@pytest.mark.parametrize(("message", "kind", "proposal", "reason", "entity", "amount"), [
    ("تو حساب حقوقیم چقد پول هست", "account", "حساب حقوق", "no_supported_span",
     "SYN-ACCOUNT-SALARY", 120_000_000),
    ("موجودی حسابی که حقوقم بهش واریز میشه", "account", "حقوقی", "no_supported_span",
     "SYN-ACCOUNT-SALARY", 120_000_000),
    ("موجودی کارت حقوقیمو بگو", "card", "حقوق", "no_supported_span", SALARY_CARD, 120_000_000),
    ("کارت حقوقم یا حقوقمه", "card", "حقوق", "ambiguous_evidence_span", SALARY_CARD, 120_000_000),
    ("حساب اصلیهو چقدره", "account", "حساب اصلی", "no_supported_span", MAIN_ACCOUNT, 250_000_000),
    ("موجودی حساب پس اندازامو", "account", "حساب پس انداز", "unsupported_informal_suffix",
     SAVINGS_ACCOUNT, 800_000_000),
])
def test_balance_can_resolve_semantic_reference_without_lexical_span(
    monkeypatch, message, kind, proposal, reason, entity, amount,
):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = client.get("/api/v2/banking").json()
        turn = send(client, script, message, [native("balance", source_type=kind, source_reference=proposal)])
        task, = turn["state"]["tasks"]
        assert task["data"]["source_reference"] == proposal and task["status"] == "COMPLETED"
        assert "source_reference" not in task["evidence"]
        inspection = client.get("/api/v2/trace").json()
        trace = inspection["trace"]
        record, = trace["tool_records"]
        preflight, = trace["stages"]["preflight"]
        assert record["proposed_call"]["arguments"]["source_reference"] == proposal
        assert record["validated_arguments"]["source_reference"] == proposal
        assert preflight["field_evidence"]["source_reference"] == {
            "reason": reason, "acceptance_policy": "semantic_balance_reference", "lexical_evidence": "unavailable",
        }
        assert preflight["evidence"] == {"grounded": [], "missing": [], "unresolved": []}
        assert preflight["effective_arguments"] == {"source_type": kind, "source_reference": proposal}
        resolution, = preflight["reference_resolutions"]
        assert resolution["status"] == "RESOLVED" and resolution["entity_id"] == entity
        assert record["result"]["data"]["balance_rial"] == amount
        assert not turn["response"]["confirmations"] and client.get("/api/v2/banking").json() == before
        assert inspection["transport"]["response"]["text"].encode() == script.raw[-1]
        assert trace["stages"]["inference_invocations"] == len(script.chats()) == 1


def test_balance_semantic_policy_preserves_explicit_source_type_conflict(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        turn = send(client, script, "حساب حقوقم چقدره", [
            native("balance", source_type="card", source_reference="حقوق"),
        ])
        task, = turn["state"]["tasks"]
        assert task["data"]["source_reference"] is None
        trace = client.get("/api/v2/trace").json()["trace"]
        preflight, = trace["stages"]["preflight"]
        assert preflight["field_evidence"]["source_reference"] == {"reason": "incompatible_source_qualifier"}
        assert preflight["evidence"]["unresolved"] == ["source_reference"]
        assert preflight["reference_resolutions"][0]["status"] == "MISSING_REFERENCE"
        assert len(script.chats()) == 1


@pytest.mark.parametrize("message,reference,reason", [
    ("موجودی حساب اصلیم", "حساب", "GENERIC_REFERENCE"),
    ("موجودی حسابم", "حسابم", "GENERIC_REFERENCE"),
    ("موجودی 123-456", "123", "NO_MATCH"),
    ("موجودی را بگو", "SYN-ACCOUNT-OTHER", "NO_MATCH"),
    (f"موجودی {MAIN_ACCOUNT}", MAIN_ACCOUNT, None),
    ("موجودی حساب نمونه دوم", "حساب نمونه دوم", "NO_MATCH"),
])
def test_balance_clarifies_invented_partial_and_foreign_references(monkeypatch, message, reference, reason):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        turn = send(client, script, message, [native("balance", source_type="account", source_reference=reference)])
        task = turn["state"]["tasks"][0]
        if reason:
            assert task["pending_inputs"][0]["reason"] == reason
            assert task["data"]["resolved_account_id"] is None
        else:
            assert task["data"]["resolved_account_id"] == MAIN_ACCOUNT


@pytest.mark.parametrize(("message", "source_type", "reference", "status", "answer"), [
    ("موجودی کارتم", "card", None, "MISSING_REFERENCE", "موجودی کدام کارت را می‌خواهید؟"),
    ("موجودی کارتم", None, "کارتم", "GENERIC_REFERENCE", "موجودی کدام کارت را می‌خواهید؟"),
    ("موجودی کارت تجاری", "card", "کارت تجاری", "NO_MATCH",
     "کارت تجاری در کارت‌های ثبت‌شده شما پیدا نشد."),
    ("موجودی کارتم", "card", "کارت تجاری", "NO_MATCH", "مرجع پیشنهادی در کارت‌های ثبت‌شده شما پیدا نشد."),
    ("موجودی کارت نمونه دوم", "card", "کارت نمونه دوم", "NO_MATCH",
     "کارت نمونه دوم در کارت‌های ثبت‌شده شما پیدا نشد."),
])
def test_balance_response_distinguishes_reference_outcomes(monkeypatch, message, source_type, reference, status, answer):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        turn = send(client, script, message, [native("balance", source_type=source_type, source_reference=reference)])
        if status == "NO_MATCH":
            answer += " در صورت تمایل، یکی از کارت‌های زیر را انتخاب کنید تا موجودی آن را اعلام کنم."
        assert turn["response"]["message"] == answer
        assert {option["value"] for option in turn["response"]["options"]} == {MAIN_CARD, SALARY_CARD, SAVINGS_CARD}
        task, = turn["state"]["tasks"]
        assert task["data"]["resolved_account_id"] is None
        assert task["pending_inputs"][0]["reason"] == status
        trace = client.get("/api/v2/trace").json()["trace"]
        assert trace["stages"]["preflight"][0]["reference_resolutions"][0]["status"] == status
        assert trace["stages"]["response_policy"]["rendered_outcomes"] == [status]
        assert trace["tool_records"][0]["proposed_call"]["arguments"]["source_reference"] == reference
        assert len(script.chats()) == 1


def test_unknown_balance_source_without_eligible_choices_does_not_suggest_options(monkeypatch):
    seed = make_bank_seed()
    for card_id, card in seed.cards.items():
        seed.cards[card_id] = card.model_copy(update={"status": "BLOCKED"})
    monkeypatch.setattr("app.v2.playground.make_bank_seed", lambda _: seed)
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        turn = send(client, script, "موجودی کارت تجاری", [
            native("balance", source_type="card", source_reference="کارت تجاری"),
        ])
        assert turn["response"]["message"] == "کارت تجاری در کارت‌های ثبت‌شده شما پیدا نشد."
        assert not turn["response"]["options"]
        assert len(script.chats()) == 1


@pytest.mark.parametrize("message", ["موجودی کارت مشترک", "موجودی کارت مشترکیم"])
def test_balance_ambiguity_lists_only_matching_cards(monkeypatch, message):
    seed = make_bank_seed()
    for card_id in (MAIN_CARD, SALARY_CARD):
        seed.cards[card_id] = seed.cards[card_id].model_copy(update={"reference_aliases": ("کارت مشترک",)})
    monkeypatch.setattr("app.v2.playground.make_bank_seed", lambda _: seed)
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        turn = send(client, script, message, [
            native("balance", source_type="card", source_reference="کارت مشترک"),
        ])
        assert turn["response"]["message"] == "کدام‌یک از گزینه‌های مطابق را در نظر دارید؟"
        assert {option["value"] for option in turn["response"]["options"]} == {MAIN_CARD, SALARY_CARD}
        assert turn["state"]["tasks"][0]["pending_inputs"][0]["reason"] == "AMBIGUOUS_REFERENCE"
        assert len(script.chats()) == 1


@pytest.mark.parametrize("message", ["موجودی کارت پس‌اندازمو", "موجودی کارت پس‌اندازی‌ام"])
def test_balance_restricted_linked_card_is_not_a_missing_reference(monkeypatch, message):
    script = Script()
    with client_for(monkeypatch, script, scenario=Scenario.RESTRICTED_ACCESS) as client:
        boot(client)
        turn = send(client, script, message, [
            native("balance", source_type="card", source_reference="کارت پس انداز"),
        ])
        assert turn["response"]["message"] == "این حساب یا کارت برای استعلام موجودی در دسترس نیست."
        assert turn["response"]["options"] == []
        trace = client.get("/api/v2/trace").json()["trace"]
        assert trace["stages"]["preflight"][0]["reference_resolutions"][0]["status"] == "INELIGIBLE_REFERENCE"
        assert trace["tool_records"][0]["result"]["error"]["code"] == "ACCOUNT_RESTRICTED"
        assert len(script.chats()) == 1


@pytest.mark.parametrize(("arguments", "code"), [
    ({"source_type": "wallet", "source_reference": "حساب حقوق"}, "INVALID_ARGUMENTS"),
    ({"task_id": "NONEXISTENT", "source_type": "account", "source_reference": "حساب حقوق"}, "TASK_UNAVAILABLE"),
])
def test_balance_semantic_policy_starts_after_structural_and_task_checks(monkeypatch, arguments, code):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        turn = send(client, script, "تو حساب حقوقیم چقد پول هست", [native("balance", **arguments)])
        assert turn["state"]["tasks"] == [] and turn["response"]["error"]["code"] == code
        preflight, = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"]
        assert preflight["structural_or_binding_error"] == code
        assert "effective_arguments" not in preflight and "field_evidence" not in preflight
        assert len(script.chats()) == 1


def test_balance_selection_and_stale_task_do_not_use_semantic_policy(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        first = send(client, script, "موجودی کارتم", [native("balance", source_type="card")])
        action = next(option for option in first["actions"] if option["text"] == "کارت اصلی")
        other = send(client, script, action["text"], [
            native("balance", task_id=action["task_id"], source_reference=SALARY_CARD),
        ], action["action"])
        assert other["response"]["error"]["code"] == "INTERACTION_PROPOSAL_MISMATCH"
        assert other["state"]["tasks"] == first["state"]["tasks"]
        wrong_type = send(client, script, action["text"], [
            native("balance", task_id=action["task_id"], source_type="account", source_reference=MAIN_CARD),
        ], action["action"])
        assert wrong_type["response"]["error"]["code"] == "INTERACTION_PROPOSAL_MISMATCH"
        policy = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"][0]["argument_policy"]
        assert policy["source_reference"]["reason"] == "source_type_conflict"
        assert wrong_type["state"]["tasks"] == first["state"]["tasks"]
        completed = send(client, script, action["text"], [
            native("balance", task_id=action["task_id"], source_type="card", source_reference=MAIN_CARD),
        ], action["action"])
        assert completed["state"]["tasks"][0]["status"] == "COMPLETED"
        stale = client.post("/api/v2/messages", json={
            "request_id": str(uuid4()), "message": action["text"], "action": action["action"],
        })
        assert stale.status_code == 409 and stale.json()["detail"] == "STALE_INTERACTION"
        terminal = send(client, script, "موجودی کارت حقوقیمو بگو", [
            native("balance", task_id=action["task_id"], source_reference="حقوق"),
        ])
        assert terminal["response"]["error"]["code"] == "TASK_UNAVAILABLE"
        assert terminal["state"]["tasks"] == completed["state"]["tasks"] and len(script.chats()) == 5


def test_balance_amendment_still_requires_lexical_evidence(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        first = send(client, script, "موجودی حساب تجاری", [
            native("balance", source_type="account", source_reference="حساب تجاری"),
        ])
        task, = first["state"]["tasks"]
        turn = send(client, script, "منظورم حساب حقوقیم بود", [
            native("update_task", task_id=task["task_id"],
                   changes={"tool": "balance", "source_reference": "حساب حقوق"}),
        ])
        assert turn["response"]["error"]["code"] == "UNRESOLVED_SEMANTIC_EVIDENCE"
        assert turn["state"]["tasks"] == first["state"]["tasks"] and len(script.chats()) == 2


@pytest.mark.parametrize(("tool", "field"), [("money_transfer", "source"), ("installment_payment", "source_reference")])
def test_financial_funding_reference_still_requires_lexical_evidence(monkeypatch, tool, field):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = client.get("/api/v2/banking").json()
        turn = send(client, script, "از حساب حقوقیم", [native(tool, **{field: "حساب حقوق"})])
        task, = turn["state"]["tasks"]
        preflight, = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"]
        assert task["data"][field] is None and preflight["evidence"]["unresolved"] == [field]
        assert field not in preflight["effective_arguments"] and task["prepared_operation"] is None
        assert client.get("/api/v2/banking").json() == before and len(script.chats()) == 1


def test_unresolved_values_do_not_prepare_and_ungrounded_amendment_stays_rejected(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        result = send(client, script, "کارت به کارت کن", [
            native("money_transfer", transfer_method="CARD_TO_CARD", amount="۲۰ هزار تومان",
                   recipient="علی", source="حساب اصلی"),
        ])
        task = result["state"]["tasks"][0]
        assert all(task["data"][key] is None for key in ("amount", "recipient", "source"))
        amended = send(client, script, "مبلغ را عوض کن", [native("update_task", task_id=task["task_id"],
            changes={"tool": "money_transfer", "amount": "۳۰ هزار تومان"})])
        assert amended["response"]["error"]["code"] == "UNRESOLVED_SEMANTIC_EVIDENCE"
        assert amended["state"]["tasks"][0] == task
        assert result["response"]["confirmations"] == [] and balance(client) == before


def test_typed_rail_continuation_and_preparation_gate(monkeypatch):
    from app.v2 import playground

    original = playground.record_playground_evidence

    def omit_recipient_evidence(request, args, old, proposed, **kwargs):
        evidence = original(request, args, old, proposed, **kwargs)
        if proposed.prepared_operation is not None:
            evidence.pop("recipient", None)
        return evidence

    monkeypatch.setattr(playground, "record_playground_evidence", omit_recipient_evidence)
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        started = send(client, script, "۲۰ هزار تومان به علی از حساب اصلی انتقال بده", [
            native("money_transfer", amount="۲۰ هزار تومان", recipient="علی", source="حساب اصلی"),
        ])
        task = started["state"]["tasks"][0]
        assert task["pending_inputs"][0]["field"] == "transfer_method"
        turn = send(client, script, "انتقال داخلی", [
            native("money_transfer", task_id=task["task_id"], transfer_method="INTERNAL_TRANSFER"),
        ])
        trace = client.get("/api/v2/trace").json()["trace"]
        check = trace["stages"]["preflight"][0]
        assert check["evidence"]["grounded"] == ["transfer_method"]
        assert check["effective_arguments"]["transfer_method"] == "INTERNAL_TRANSFER"
        assert check["preparation_error"] == "PREPARATION_EVIDENCE_REQUIRED"
        assert turn["state"]["tasks"][0] == task and turn["response"]["confirmations"] == []
        assert balance(client) == before and len(script.chats()) == 2


def test_selected_method_keeps_continuation_and_correction_distinct(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        turn = send(client, script, "۲۰ هزار تومان به علی از حساب اصلی انتقال بده", [
            native("money_transfer", amount="۲۰ هزار تومان", recipient="علی", source="حساب اصلی"),
        ])
        choice = next(item for item in turn["actions"] if item["text"] == "انتقال داخلی")
        task_id = choice["task_id"]
        rejected = send(client, script, choice["text"], [
            native("update_task", task_id=task_id, changes={"tool": "money_transfer", "transfer_method": "INTERNAL_TRANSFER"}),
        ], choice["action"])
        assert rejected["response"]["error"]["code"] == "INTERACTION_PROPOSAL_MISMATCH"
        policy = client.get("/api/v2/trace").json()["trace"]["stages"]["response_policy"]
        assert policy["applied_policy"] == "backend_validation_response"
        assert policy["rendered_outcomes"] == ["INTERACTION_PROPOSAL_MISMATCH"]
        assert rejected["state"]["tasks"] == turn["state"]["tasks"]
        continued = send(client, script, choice["text"], [
            native("money_transfer", task_id=task_id, transfer_method="INTERNAL_TRANSFER"),
        ], choice["action"])
        assert continued["state"]["tasks"][0]["data"]["transfer_method"] == "INTERNAL_TRANSFER"
        field = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"][0]["field_evidence"]
        assert field["transfer_method"]["equivalence_method"] == "exact"
        assert field["transfer_method"]["source"] == "choice"
        assert continued["response"]["confirmations"]
        assert balance(client) == before
        assert len(script.chats()) == 3
        assert_model_projection(client, script.chats()[-1], {
            "task_id": task_id, "field": "transfer_method", "selected_value": "INTERNAL_TRANSFER",
            "task_tool": "money_transfer", "interaction_type": "field_selection",
        })


def test_selected_recipient_name_is_canonicalized_before_dispatch(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script, input_profile="compact") as client:
        boot(client)
        before = balance(client)
        started = send(client, script, "۵۰۰ هزار تومان منتقل کن", [native("money_transfer", amount="۵۰۰ هزار تومان")])
        choice = next(item for item in started["actions"] if item["text"] == "علی")
        continued = send(client, script, choice["text"], [
            native("money_transfer", task_id=choice["task_id"], recipient="علی"),
        ], choice["action"])
        task, = continued["state"]["tasks"]
        assert task["data"]["recipient"] == ALI
        assert task["evidence"]["recipient"]["source"] == "choice"
        assert task["evidence"]["recipient"]["value"] == ALI
        assert task["evidence"]["recipient"]["original"] == choice["text"]
        trace = client.get("/api/v2/trace").json()["trace"]
        preflight, = trace["stages"]["preflight"]
        record, = trace["tool_records"]
        assert record["proposed_call"]["arguments"]["recipient"] == "علی"
        assert record["validated_arguments"]["recipient"] == "علی"
        assert preflight["effective_arguments"]["recipient"] == ALI
        assert preflight["field_evidence"]["recipient"] == {
            "trusted_selected_value": ALI, "proposed_value": "علی", "canonical_value": ALI,
            "selection_outcome": "accepted", "equivalence_method": "label_or_alias",
            "reason": "equivalent", "source": "choice",
        }
        assert len(script.chats()) == 2 and balance(client) == before


@pytest.mark.parametrize(("arguments", "reason"), [
    ({"recipient": "مریم"}, "different_reference"),
    ({"recipient": "نام ناموجود"}, "unknown_reference"),
    ({}, "selected_argument_missing"),
    ({"recipient": "علی", "source": "حساب اصلی"}, None),
])
def test_selected_recipient_rejects_mismatch_and_ungrounded_additions(monkeypatch, arguments, reason):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        started = send(client, script, "۵۰۰ هزار تومان منتقل کن", [native("money_transfer", amount="۵۰۰ هزار تومان")])
        choice = next(item for item in started["actions"] if item["text"] == "علی")
        reply = send(client, script, choice["text"], [
            native("money_transfer", task_id=choice["task_id"], **arguments),
        ], choice["action"])
        policy = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"][0]["field_evidence"]["recipient"]
        if reason:
            assert reply["response"]["error"]["code"] == "INTERACTION_PROPOSAL_MISMATCH"
            assert policy["reason"] == reason and "canonical_value" not in policy
        else:
            assert policy["canonical_value"] == ALI
            assert reply["response"]["error"]["code"] == "UNRESOLVED_SEMANTIC_EVIDENCE"
        assert reply["state"]["tasks"] == started["state"]["tasks"] and len(script.chats()) == 2


def test_ambiguous_recipient_name_does_not_replace_exact_selected_id(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script, scenario=Scenario.AMBIGUOUS_DATA) as client:
        boot(client)
        started = send(client, script, "۵۰۰ هزار تومان منتقل کن", [native("money_transfer", amount="۵۰۰ هزار تومان")])
        choice = next(item for item in started["actions"] if item["text"] == f"علی ({ALI})")
        ambiguous = send(client, script, choice["text"], [
            native("money_transfer", task_id=choice["task_id"], recipient="علی"),
        ], choice["action"])
        assert ambiguous["response"]["error"]["code"] == "INTERACTION_PROPOSAL_MISMATCH"
        policy = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"][0]["field_evidence"]["recipient"]
        assert policy["reason"] == "ambiguous_reference"
        exact = send(client, script, choice["text"], [
            native("money_transfer", task_id=choice["task_id"], recipient=ALI),
        ], choice["action"])
        assert exact["state"]["tasks"][0]["data"]["recipient"] == ALI
        policy = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"][0]["field_evidence"]["recipient"]
        assert policy["equivalence_method"] == "exact" and len(script.chats()) == 3


def test_recipient_choice_requires_original_session_task_and_tool(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        started = send(client, script, "۵۰۰ هزار تومان منتقل کن", [native("money_transfer", amount="۵۰۰ هزار تومان")])
        choice = next(item for item in started["actions"] if item["text"] == "علی")
        for proposed in (
            native("money_transfer", task_id="SYN-WRONG-TASK", recipient="علی"),
            native("balance", task_id=choice["task_id"], source_reference="حساب اصلی"),
        ):
            reply = send(client, script, choice["text"], [proposed], choice["action"])
            assert reply["response"]["error"]["code"] == "TASK_UNAVAILABLE"
            assert reply["state"]["tasks"] == started["state"]["tasks"]
        client.cookies.clear()
        assert client.post("/api/v2/session").status_code == 200
        stale = client.post("/api/v2/messages", json={
            "request_id": str(uuid4()), "message": choice["text"], "action": choice["action"],
        })
        assert stale.status_code == 409 and stale.json()["detail"] == "STALE_INTERACTION"
        assert len(script.chats()) == 3


@pytest.mark.parametrize("binding", ["revision", "session", "request"])
def test_choice_staging_rejects_stale_internal_binding(monkeypatch, binding):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        started = send(client, script, "۵۰۰ هزار تومان منتقل کن", [native("money_transfer", amount="۵۰۰ هزار تومان")])
        task = TaskState.model_validate(started["state"]["tasks"][0])
        context = RequestContext(request_id="r-bound", session_id=task.session_id, customer_id=task.customer_id)
        request = AgentRequest(context=context, message="علی")
        choice = Interaction("action", task.task_id, task.revision + (binding == "revision"), "message",
                             "recipient", "علی", ALI)
        token = current_interaction.set(BoundInteraction(
            "different-session" if binding == "session" else task.session_id,
            "different-request" if binding == "request" else context.request_id,
            choice,
        ))
        try:
            arguments = MoneyTransferInput(task_id=task.task_id, recipient=ALI)
            staged = stage_playground_arguments(request, arguments, task)
        finally:
            current_interaction.reset(token)
        assert staged.error.code == "INTERACTION_PROPOSAL_MISMATCH"
        assert staged.arguments is arguments


def test_different_transfer_method_enum_is_not_equivalent_to_choice(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        started = send(client, script, "۵۰۰ هزار تومان به علی منتقل کن", [
            native("money_transfer", amount="۵۰۰ هزار تومان", recipient="علی"),
        ])
        choice = next(item for item in started["actions"] if item["text"] == "پایا")
        rejected = send(client, script, choice["text"], [
            native("money_transfer", task_id=choice["task_id"], transfer_method="SATNA"),
        ], choice["action"])
        assert rejected["response"]["error"]["code"] == "INTERACTION_PROPOSAL_MISMATCH"
        policy = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"][0]["field_evidence"]["transfer_method"]
        assert policy["reason"] == "different_transfer_method" and "canonical_value" not in policy
        assert rejected["state"]["tasks"] == started["state"]["tasks"]
        accepted = send(client, script, choice["text"], [
            native("money_transfer", task_id=choice["task_id"], transfer_method="PAYA"),
        ], choice["action"])
        assert accepted["state"]["tasks"][0]["data"]["transfer_method"] == "PAYA"
        assert len(script.chats()) == 3


@pytest.mark.parametrize(("scenario", "recipient", "amount", "field", "reason"), [
    (Scenario.NORMAL, "علی", "۵۰۰ میلیون تومان", None, None),
    (Scenario.NORMAL, "مریم", "۵۰۰ میلیون تومان", "recipient", "different_reference"),
    (Scenario.NORMAL, "علی", "۵۰۰ هزار تومان", "amount", "different_amount"),
    (Scenario.AMBIGUOUS_DATA, "علی", "۵۰۰ میلیون تومان", "recipient", "ambiguous_reference"),
])
def test_method_choice_checks_established_transfer_arguments(monkeypatch, scenario, recipient, amount, field, reason):
    script = Script()
    with client_for(monkeypatch, script, scenario=scenario) as client:
        boot(client)
        initial_balance = balance(client)
        original_amount = "۵۰۰ میلیون تومان"
        started = send(client, script, f"{original_amount} منتقل کن", [native("money_transfer", amount=original_amount)])
        label = "علی" if scenario == Scenario.NORMAL else f"علی ({ALI})"
        choice = next(item for item in started["actions"] if item["text"] == label)
        established = send(client, script, label, [
            native("money_transfer", task_id=choice["task_id"], recipient=ALI),
        ], choice["action"])
        previous, = established["state"]["tasks"]
        method = next(item for item in established["actions"] if item["text"] == "کارت به کارت")
        reply = send(client, script, method["text"], [
            native("money_transfer", task_id=method["task_id"], amount=amount, recipient=recipient,
                   transfer_method="CARD_TO_CARD"),
        ], method["action"])
        trace = client.get("/api/v2/trace").json()["trace"]
        preflight = trace["stages"]["preflight"][0]
        policy = preflight["argument_policy"]
        assert policy["transfer_method"]["classification"] == "trusted_selection"
        assert preflight["evidence"]["grounded"] == ["transfer_method"]
        original = trace["intelligence_output"]["tool_calls"][0]["arguments"]
        assert original["recipient"] == recipient and original["amount"] == amount
        if reason:
            assert reply["response"]["error"]["code"] == "UNRESOLVED_SEMANTIC_EVIDENCE"
            assert policy[field]["classification"] == "conflicting" and policy[field]["reason"] == reason
            assert reply["state"]["tasks"] == [previous]
        else:
            task, = reply["state"]["tasks"]
            assert reply["response"].get("error") is None
            assert task["task_id"] == previous["task_id"]
            assert task["data"]["transfer_method"] == "CARD_TO_CARD"
            assert task["data"]["recipient"] == ALI and task["data"]["amount"] == original_amount
            assert all(task["evidence"][name] == previous["evidence"][name] for name in ("recipient", "amount"))
            assert policy["amount"]["classification"] == "reused_established_exact"
            assert policy["recipient"]["classification"] == "reused_established_equivalent"
            assert policy["recipient"]["proposed_value"] == "علی" and policy["recipient"]["effective_value"] == ALI
            assert preflight["effective_arguments"]["recipient"] == ALI
            assert task["pending_inputs"][0]["reason"] == "TRANSFER_LIMIT"
            assert "100,000,000 ریال" in reply["response"]["message"]
            assert not reply["actions"]
            assert not reply["response"]["confirmations"]
        assert balance(client) == initial_balance and len(script.chats()) == 3


def test_typed_continuation_reuses_equivalent_funding_and_amount(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        initial_balance = balance(client)
        started = send(client, script, "۵۰۰ هزار تومان از حساب حقوق به علی انتقال بده", [
            native("money_transfer", amount="۵۰۰ هزار تومان", source="حساب حقوق", recipient="علی"),
        ])
        previous, = started["state"]["tasks"]
        reply = send(client, script, "پایا", [
            native("money_transfer", task_id=previous["task_id"], transfer_method="PAYA",
                   amount="۵۰۰۰۰۰۰ ریال", source=SALARY_ACCOUNT),
        ])
        task, = reply["state"]["tasks"]
        policy = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"][0]["argument_policy"]
        for name in ("amount", "source"):
            assert task["data"][name] == previous["data"][name]
            assert task["evidence"][name] == previous["evidence"][name]
            assert policy[name]["classification"] == "reused_established_equivalent"
        assert policy["transfer_method"]["classification"] == "newly_grounded"
        assert reply["response"]["confirmations"]
        denied = send(client, script, "تأیید؟", [native("confirm_task", task_id=task["task_id"])])
        assert denied["response"]["error"]["code"] == "CONFIRMATION_REQUIRED"
        assert denied["state"]["tasks"] == [task]
        assert balance(client) == initial_balance and len(script.chats()) == 3


@pytest.mark.parametrize("proof", ["missing", "invalid", "pending"])
def test_choice_cannot_reuse_recipient_without_established_evidence(monkeypatch, proof):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        started = send(client, script, "۵۰۰ هزار تومان به علی منتقل کن", [
            native("money_transfer", amount="۵۰۰ هزار تومان", recipient="علی"),
        ])
        task = TaskState.model_validate(started["state"]["tasks"][0])
        method = next(item for item in started["actions"] if item["text"] == "کارت به کارت")
        evidence = dict(task.evidence)
        if proof == "missing":
            del evidence["recipient"]
        elif proof == "invalid":
            evidence["recipient"] = evidence["recipient"].model_copy(update={"value": "مریم"})
        else:
            task = task.model_copy(update={
                "pending_inputs": [*task.pending_inputs, PendingInput(field="recipient", reason="NO_MATCH")],
            })
        task = task.model_copy(update={"evidence": evidence})
        context = RequestContext(request_id="r-bound", session_id=task.session_id, customer_id=task.customer_id)
        request = AgentRequest(context=context, message=method["text"])
        choice = Interaction("action", task.task_id, task.revision, "message",
                             "transfer_method", method["text"], "CARD_TO_CARD")
        arguments = MoneyTransferInput(task_id=task.task_id, recipient="علی", transfer_method="CARD_TO_CARD")
        token = current_interaction.set(BoundInteraction(task.session_id, context.request_id, choice))
        try:
            staged = stage_playground_arguments(request, arguments, task)
            assert staged.error is None and staged.arguments.recipient == "علی"
            issue = validate_playground_evidence(request, task.tool, staged.arguments, task)
        finally:
            current_interaction.reset(token)
        assert issue.code == "UNRESOLVED_SEMANTIC_EVIDENCE"
        assert staged.argument_policy["recipient"]["classification"] == "unresolved"
        assert staged.argument_policy["recipient"]["reason"] == (
            "pending_field" if proof == "pending" else "no_matching_prior_evidence"
        )


def test_choice_funding_equivalence_prepares_canonical_card_but_does_not_authorize(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        started = send(client, script, "۵۰۰ هزار تومان به علی کارت به کارت کن", [
            native("money_transfer", amount="۵۰۰ هزار تومان", recipient="علی", transfer_method="CARD_TO_CARD"),
        ])
        choice = next(item for item in started["actions"] if item["text"] == "کارت حقوق")
        mismatch = send(client, script, choice["text"], [
            native("money_transfer", task_id=choice["task_id"], source="حساب حقوق"),
        ], choice["action"])
        assert mismatch["response"]["error"]["code"] == "INTERACTION_PROPOSAL_MISMATCH"
        prepared = send(client, script, choice["text"], [
            native("money_transfer", task_id=choice["task_id"], source="کارت حقوق"),
        ], choice["action"])
        task, = prepared["state"]["tasks"]
        assert task["data"]["source"] == task["evidence"]["source"]["value"] == SALARY_CARD
        assert task["evidence"]["source"]["source"] == "choice"
        assert_model_projection(client, script.chats()[-1], {
            "task_id": choice["task_id"], "task_tool": "money_transfer", "interaction_type": "field_selection",
            "field": "source", "selected_value": SALARY_CARD,
        })
        assert task["prepared_operation"]["arguments"]["source_card_id"] == SALARY_CARD
        assert prepared["response"]["confirmations"]
        denied = send(client, script, "تأیید؟", [native("confirm_task", task_id=choice["task_id"])])
        assert denied["response"]["error"]["code"] == "CONFIRMATION_REQUIRED"
        assert denied["state"]["tasks"] == prepared["state"]["tasks"]
        assert len(script.chats()) == 4 and balance(client) == before


def test_typed_account_cannot_ground_a_card_via_an_unqualified_model_reference(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        started = send(client, script, "۵۰۰ هزار تومان به علی کارت به کارت کن", [
            native("money_transfer", amount="۵۰۰ هزار تومان", recipient="علی", transfer_method="CARD_TO_CARD"),
        ])
        task_id = started["state"]["tasks"][0]["task_id"]
        rejected = send(client, script, "از حساب اصلی", [
            native("money_transfer", task_id=task_id, source="اصلی"),
        ])
        task, = rejected["state"]["tasks"]
        preflight, = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"]
        assert preflight["field_evidence"]["source"]["reason"] == "incompatible_source_qualifier"
        assert task["data"]["source"] is None and task["prepared_operation"] is None
        assert rejected["response"]["message"] == "از کدام کارت انتقال دهم؟"
        assert len(script.chats()) == 2


def test_method_amendment_retires_card_funding_and_old_confirmation(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        prepared = send(client, script, "۵۰۰ هزار تومان از کارت حقوق به علی کارت به کارت کن", [
            native("money_transfer", amount="۵۰۰ هزار تومان", recipient="علی", source="کارت حقوق",
                   transfer_method="CARD_TO_CARD"),
        ])
        old = by_field(prepared, "confirm")
        previous, = prepared["state"]["tasks"]
        amended = send(client, script, "روش انتقال را به پایا تغییر بده", [
            native("update_task", task_id=old["task_id"], changes={"tool": "money_transfer", "transfer_method": "PAYA"}),
        ])
        task, = amended["state"]["tasks"]
        assert task["task_id"] == previous["task_id"] and task["data"]["transfer_method"] == "PAYA"
        assert task["data"]["source"] is None and task["data"]["resolved_source_account_id"] is None
        assert "source" not in task["evidence"] and task["prepared_operation"] is None
        assert amended["response"]["message"] == "از کدام حساب انتقال دهم؟"
        assert not amended["response"]["confirmations"]
        assert {option["value"] for option in amended["response"]["options"]} == {
            MAIN_ACCOUNT, SALARY_ACCOUNT, SAVINGS_ACCOUNT,
        }
        stale = client.post("/api/v2/messages", json={
            "request_id": str(uuid4()), "message": old["text"], "action": old["action"],
        })
        assert stale.status_code == 409
        assert balance(client) == before and len(script.chats()) == 2


def test_limit_does_not_clear_method_reaffirmation(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        started = send(client, script, "با پایا پول بفرست", [native("money_transfer", transfer_method="PAYA")])
        task_id = started["state"]["tasks"][0]["task_id"]
        held = send(client, script, "۵۰۰ میلیون تومان به علی بفرست", [
            native("money_transfer", task_id=task_id, amount="۵۰۰ میلیون تومان", recipient="علی",
                   transfer_method="SATNA"),
        ])
        task, = held["state"]["tasks"]
        assert task["data"]["transfer_method"] == "PAYA"
        assert task["pending_inputs"][0]["reason"] == "METHOD_REAFFIRMATION_REQUIRED"
        assert task["prepared_operation"] is None and not held["response"]["confirmations"]
        reaffirmed = send(client, script, "پایا", [
            native("money_transfer", task_id=task_id, transfer_method="PAYA"),
        ])
        assert reaffirmed["state"]["tasks"][0]["pending_inputs"][0]["reason"] == "TRANSFER_LIMIT"
        assert "500,000,000 ریال" in reaffirmed["response"]["message"]
        assert not reaffirmed["actions"] and len(script.chats()) == 3


def test_loan_choice_and_installment_date_are_scoped_to_selected_loan(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        started = send(client, script, "قسط وامم را بده", [native("installment_payment")])
        loan = next(item for item in started["actions"] if item["text"] == "وام ازدواج")
        continued = send(client, script, loan["text"], [
            native("installment_payment", task_id=loan["task_id"], loan_reference="وام ازدواج"),
        ], loan["action"])
        choice = next(item for item in continued["actions"] if item["text"].startswith("2026-02-01"))
        wrong = send(client, script, choice["text"], [
            native("installment_payment", task_id=loan["task_id"], installment_reference=HOUSING_INSTALLMENT),
        ], choice["action"])
        assert wrong["response"]["error"]["code"] == "INTERACTION_PROPOSAL_MISMATCH"
        dated = send(client, script, choice["text"], [
            native("installment_payment", task_id=loan["task_id"], installment_reference="2026-02-01"),
        ], choice["action"])
        task, = dated["state"]["tasks"]
        assert task["data"]["loan_reference"] == MARRIAGE_LOAN
        assert task["data"]["installment_reference"] == task["evidence"]["installment_reference"]["value"] == MARRIAGE_INSTALLMENT
        assert task["pending_inputs"][0]["field"] == "source_reference" and len(script.chats()) == 4
        funding = next(item for item in dated["actions"] if item["text"] == "حساب اصلی")
        initial_balance = balance(client)
        prepared = send(client, script, funding["text"], [
            native("installment_payment", task_id=loan["task_id"], source_reference=MAIN_ACCOUNT,
                   loan_reference="وام ازدواج", installment_reference="2026-02-01"),
        ], funding["action"])
        updated, = prepared["state"]["tasks"]
        policy = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"][0]["argument_policy"]
        for field in ("loan_reference", "installment_reference"):
            assert policy[field]["classification"] == "reused_established_equivalent"
            assert updated["data"][field] == task["data"][field]
            assert updated["evidence"][field] == task["evidence"][field]
        assert prepared["response"]["confirmations"]
        assert len(script.chats()) == 5 and balance(client) == initial_balance


def test_amount_choice_requires_unambiguous_equal_rials(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        started = send(client, script, "۲۰ تومن انتقال بده", [native("money_transfer", amount="۲۰ تومن")])
        choice = next(item for item in started["actions"] if item["text"] == "۲۰ هزار تومان")
        for incorrect in ("۲۰ تومن", "۲۰ میلیون تومان"):
            rejected = send(client, script, choice["text"], [
                native("money_transfer", task_id=choice["task_id"], amount=incorrect),
            ], choice["action"])
            assert rejected["response"]["error"]["code"] == "INTERACTION_PROPOSAL_MISMATCH"
        accepted = send(client, script, choice["text"], [
            native("money_transfer", task_id=choice["task_id"], amount="۲۰۰۰۰۰ ریال"),
        ], choice["action"])
        task, = accepted["state"]["tasks"]
        assert task["data"]["amount"] == task["evidence"]["amount"]["value"] == choice["text"]
        assert_model_projection(client, script.chats()[-1], {
            "task_id": choice["task_id"], "task_tool": "money_transfer", "interaction_type": "field_selection",
            "field": "amount", "selected_value": choice["text"],
        })
        policy = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"][0]["field_evidence"]["amount"]
        assert policy["equivalence_method"] == "equal_normalized_rial" and len(script.chats()) == 4


@pytest.mark.parametrize(("message", "method", "span"), [
    ("میخوام كارت‌به‌كارت کنم", "CARD_TO_CARD", "كارت‌به‌كارت"),
    ("کارت‌به‌کارت انجام بده", "CARD_TO_CARD", "کارت‌به‌کارت"),
    ("با پایا پول بفرست", "PAYA", "پایا"),
    ("۵۰۰ هزار تومان با پايا بزن به حساب علی", "PAYA", "پايا"),
    ("از طریق پایا انتقال بده", "PAYA", "پایا"),
    ("انتقال بده با روش پایا", "PAYA", "پایا"),
    ("با ساتنا انتقال بده", "SATNA", "ساتنا"),
    ("مبلغ رو از طریق ساتنا بفرست", "SATNA", "ساتنا"),
    ("از طریق انتقال داخلی بفرست", "INTERNAL_TRANSFER", "انتقال داخلی"),
    ("انتقال\tداخلی انجام بده", "INTERNAL_TRANSFER", "انتقال\tداخلی"),
])
def test_explicit_transfer_method_span_in_ordinary_requests(monkeypatch, message, method, span):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        turn = send(client, script, message, [native("money_transfer", transfer_method=method)])
        task, = turn["state"]["tasks"]
        assert task["data"]["transfer_method"] == method and task["prepared_operation"] is None
        trace = client.get("/api/v2/trace").json()["trace"]
        preflight, = trace["stages"]["preflight"]
        evidence = preflight["field_evidence"]["transfer_method"]
        assert message[evidence["start"]:evidence["end"]] == evidence["original"] == span
        assert evidence["match_category"] == "explicit_method" and evidence["source"] == "span"
        assert preflight["effective_arguments"]["transfer_method"] == method
        assert trace["tool_records"][0]["proposed_call"]["arguments"]["transfer_method"] == method
        assert balance(client) == before and len(script.chats()) == 1


@pytest.mark.parametrize(("message", "method", "reason"), [
    ("پایا یا ساتنا", "PAYA", "conflicting_method_evidence"),
    ("پایا بهتره یا ساتنا؟", "PAYA", "conflicting_method_evidence"),
    ("پایا نه، ساتنا", "SATNA", "conflicting_method_evidence"),
    ("نمیخوام پایا باشه", "PAYA", "unsafe_method_context"),
    ("اگر بخوام با ساتنا بفرستم", "SATNA", "unsafe_method_context"),
    ("در صورت نیاز با پایا پول بفرست", "PAYA", "unsafe_method_context"),
    ("«با پایا پول بفرست»", "PAYA", "unsafe_method_context"),
    ("با پایا چطور پول بفرستم؟", "PAYA", "unsafe_method_context"),
    ("با پایا عکس بفرست", "PAYA", "method_not_explicit"),
    ("با ناپایا پول بفرست", "PAYA", "no_method_mention"),
    ("با پایا. پول بفرست", "PAYA", "method_not_explicit"),
    ("با پایا\nپول بفرست", "PAYA", "method_not_explicit"),
    ("۵۰۰ هزار تومان بزن به کارت علی", "CARD_TO_CARD", "no_method_mention"),
    ("۵۰۰ هزار تومان بزن به حساب علی", "PAYA", "no_method_mention"),
    ("۵۰۰ هزار تومان بزن به حساب علی", "SATNA", "no_method_mention"),
    ("از کارت حقوقم بفرست", "CARD_TO_CARD", "no_method_mention"),
    ("از حساب اصلی انتقال بده", "INTERNAL_TRANSFER", "no_method_mention"),
    ("با پایا پول بفرست", "SATNA", "conflicting_method_evidence"),
])
def test_uncertain_transfer_method_is_omitted_with_reason(monkeypatch, message, method, reason):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        turn = send(client, script, message, [native("money_transfer", transfer_method=method)])
        trace = client.get("/api/v2/trace").json()["trace"]
        preflight, = trace["stages"]["preflight"]
        assert preflight["field_evidence"]["transfer_method"] == {"reason": reason}
        assert "transfer_method" not in preflight["effective_arguments"]
        assert trace["tool_records"][0]["validated_arguments"]["transfer_method"] == method
        assert turn["state"]["tasks"][0]["data"]["transfer_method"] is None
        assert not turn["response"]["confirmations"]
        assert len(script.chats()) == 1 and balance(client) == before


@pytest.mark.parametrize(("answer", "method"), [
    ("پایا", "PAYA"), ("با پایا", "PAYA"), ("از طریق پایا", "PAYA"),
    ("ساتنا", "SATNA"), ("کارت به کارت", "CARD_TO_CARD"),
])
def test_method_only_answer_requires_explicit_pending_task(monkeypatch, answer, method):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        first = send(client, script, "۵۰۰ هزار تومان به علی انتقال بده", [
            native("money_transfer", amount="۵۰۰ هزار تومان", recipient="علی"),
        ])
        task, = first["state"]["tasks"]
        assert task["pending_inputs"][0]["field"] == "transfer_method"
        rejected = send(client, script, answer, [native("money_transfer", transfer_method=method)])
        assert rejected["response"]["error"]["code"] == "TASK_REFERENCE_REQUIRED"
        continued = send(client, script, answer, [
            native("money_transfer", task_id=task["task_id"], transfer_method=method),
        ])
        assert continued["state"]["tasks"][0]["data"]["transfer_method"] == method
        trace = client.get("/api/v2/trace").json()["trace"]
        evidence = trace["stages"]["preflight"][0]["field_evidence"]["transfer_method"]
        assert evidence["match_category"] == "pending_method_answer"
        assert len(script.chats()) == 3


def test_omitted_and_invalid_method_do_not_infer_and_preserve_other_fields(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        text = "۵۰۰ هزار تومان به حساب علی از حساب اصلی با پایا بفرست"
        arguments = {"amount": "۵۰۰ هزار تومان", "recipient": "حساب علی", "source": "حساب اصلی"}
        invalid = send(client, script, text, [native("money_transfer", **arguments, transfer_method="OTHER")])
        assert invalid["response"]["error"]["code"] == "INVALID_ARGUMENTS"
        assert invalid["state"]["tasks"] == []
        omitted = send(client, script, text, [native("money_transfer", **arguments)])
        task, = omitted["state"]["tasks"]
        assert all(task["data"][name] == value for name, value in arguments.items())
        assert task["data"]["transfer_method"] is None
        assert task["pending_inputs"][0]["field"] == "transfer_method"
        assert len(script.chats()) == 2


def test_ordinary_ungrounded_method_keeps_valid_amount_recipient_and_source(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        arguments = {"amount": "۵۰۰ هزار تومان", "recipient": "حساب علی", "source": "حساب اصلی"}
        turn = send(client, script, "۵۰۰ هزار تومان به حساب علی از حساب اصلی بفرست", [
            native("money_transfer", **arguments, transfer_method="PAYA"),
        ])
        task, = turn["state"]["tasks"]
        assert all(task["data"][key] == value for key, value in arguments.items())
        assert task["data"]["transfer_method"] is None
        assert task["pending_inputs"][0]["field"] == "transfer_method"
        assert not turn["response"]["confirmations"]
        trace = client.get("/api/v2/trace").json()["trace"]
        assert trace["stages"]["preflight"][0]["effective_arguments"] == arguments
        assert len(script.chats()) == 1


def test_conflicting_method_does_not_clear_established_method_or_drop_new_fields(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        started = send(client, script, "با پایا پول بفرست", [native("money_transfer", transfer_method="PAYA")])
        old, = started["state"]["tasks"]
        proposed = {"task_id": old["task_id"], "amount": "۵۰۰ هزار تومان", "recipient": "علی", "source": "حساب اصلی",
                    "transfer_method": "SATNA"}
        turn = send(client, script, "۵۰۰ هزار تومان به علی از حساب اصلی بفرست", [native("money_transfer", **proposed)])
        task, = turn["state"]["tasks"]
        assert task["data"]["transfer_method"] == "PAYA"
        assert task["evidence"]["transfer_method"] == old["evidence"]["transfer_method"]
        assert all(task["data"][key] == proposed[key] for key in ("amount", "recipient", "source"))
        assert task["pending_inputs"][0]["reason"] == "METHOD_REAFFIRMATION_REQUIRED"
        assert task["prepared_operation"] is None and turn["response"]["confirmations"] == []
        trace = client.get("/api/v2/trace").json()["trace"]
        assert trace["stages"]["preflight"][0]["preparation_error"] == "METHOD_REAFFIRMATION_REQUIRED"
        assert "transfer_method" not in trace["stages"]["preflight"][0]["effective_arguments"]
        omitted = send(client, script, "ادامه بده", [native("money_transfer", task_id=old["task_id"])])
        assert omitted["state"]["tasks"][0]["pending_inputs"][0]["reason"] == "METHOD_REAFFIRMATION_REQUIRED"
        assert omitted["response"]["confirmations"] == []
        repeated = send(client, script, "ادامه بده", [
            native("money_transfer", task_id=old["task_id"], transfer_method="PAYA"),
        ])
        policy = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"][0]["argument_policy"]
        assert policy["transfer_method"]["prior_evidence_reason"] == "pending_field"
        assert repeated["state"]["tasks"][0]["pending_inputs"][0]["reason"] == "METHOD_REAFFIRMATION_REQUIRED"
        assert repeated["response"]["confirmations"] == []
        affirmed = send(client, script, "از طریق پایا", [
            native("money_transfer", task_id=old["task_id"], transfer_method="PAYA"),
        ])
        assert affirmed["response"]["confirmations"] and balance(client) == before
        assert len(script.chats()) == 5


def test_explicit_method_amendment_retires_old_confirmation(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        _, _, prepared = prepare(client, script)
        old = by_field(prepared, "confirm")
        proposal = [native("update_task", task_id=old["task_id"],
                           changes={"tool": "money_transfer", "transfer_method": "PAYA"})]
        denied = send(client, script, "انتقال داخلی نه، پایا", proposal)
        assert denied["response"]["error"]["code"] == "UNRESOLVED_SEMANTIC_EVIDENCE"
        assert denied["state"]["tasks"] == prepared["state"]["tasks"]
        changed = send(client, script, "روش انتقال رو به پایا تغییر بده", proposal)
        task, = changed["state"]["tasks"]
        assert task["data"]["transfer_method"] == "PAYA"
        assert task["prepared_operation"]["fee_rial"] == 20_000
        assert by_field(changed, "confirm")["action"] != old["action"]
        trace = client.get("/api/v2/trace").json()["trace"]
        method = trace["stages"]["preflight"][0]["field_evidence"]["transfer_method"]
        assert method["original"] == "پایا" and method["match_category"] == "explicit_method_amendment"
        assert client.post("/api/v2/messages", json={"request_id": str(uuid4()),
                           "message": old["text"], "action": old["action"]}).status_code == 409
        assert len(script.chats()) == 4 and balance(client) == before


def test_completed_balance_history_cannot_supply_transfer_task_id(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        first = send(client, script, "چقد پول تو کارتمه", [native("balance", source_type="card")])
        choice = next(item for item in first["actions"] if item["text"] == "کارت حقوق")
        old_id = choice["task_id"]
        finished = send(client, script, choice["text"], [
            native("balance", task_id=old_id, source_reference="SYN-CARD-SALARY"),
        ], choice["action"])
        assert finished["state"]["tasks"][0]["status"] == "COMPLETED"
        stored = client.get("/api/v2/trace").json()["stored_tools_history"]
        assert [item["result"]["status"] for item in stored] == ["NEEDS_INPUT", "COMPLETED"]
        assert all(item["task_id"] == old_id for item in stored)

        message = "حالا 50 تومن بزن به کارت علی"
        rejected = send(client, script, message, [
            native("money_transfer", task_id=old_id, amount="50 تومن", recipient="علی"),
        ])
        assert rejected["response"]["error"]["code"] == "TASK_UNAVAILABLE"
        inspection = client.get("/api/v2/trace").json()
        logical = inspection["trace"]["stages"]["logical_context"]
        assert logical["state"]["tasks"] == [] and logical["state"]["focus"] is None
        assert logical["tools_history"] == [{
            "tool": "balance", "status": "COMPLETED", "scope": "historical",
            "result": {"source": "کارت حقوق", "balance_rial": 120_000_000},
        }]
        assert inspection["stored_tools_history"][:2] == stored
        assert inspection["trace"]["tool_records"][0]["proposed_call"]["arguments"]["task_id"] == old_id
        assert old_id not in script.chats()[-1].content.decode()
        assert_model_projection(client, script.chats()[-1])

        started = send(client, script, message, [native("money_transfer", amount="50 تومن", recipient="علی")])
        transfer = next(task for task in started["state"]["tasks"] if task["tool"] == "money_transfer")
        assert transfer["task_id"] != old_id and transfer["status"] == "COLLECTING_INFORMATION"
        send(client, script, "سلام", "سلام")
        projected = client.get("/api/v2/trace").json()["trace"]["stages"]["logical_context"]["state"]
        task, = projected["tasks"]
        assert task["task_id"] == transfer["task_id"]
        assert task["collected_fields"] == {"recipient": "علی"}
        assert "amount" in task["unresolved_fields"] and "amount" not in task["collected_fields"]
        assert task["pending_inputs"] == [{"field": "amount", "reason": "AMBIGUOUS_SCALE"}]
        assert {"source", "transfer_method"} <= set(task["missing_fields"])
        assert len(script.chats()) == 5


def test_same_tool_tasks_and_independent_historical_balances_are_kept_separate(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        started = send(client, script, "موجودی دو حساب را بگو", [
            native("balance", source_type="account"), native("balance", source_type="account"),
        ])
        first, second = [task["task_id"] for task in started["state"]["tasks"]]
        assert first != second
        send(client, script, "حساب اصلی و حساب حقوق", [
            native("balance", task_id=first, source_reference="حساب اصلی"),
            native("balance", task_id=second, source_reference="حساب حقوق"),
        ])
        projected = client.get("/api/v2/trace").json()["trace"]["stages"]["logical_context"]
        assert [task["task_id"] for task in projected["state"]["tasks"]] == [first, second]
        send(client, script, "سلام", "سلام")
        inspection = client.get("/api/v2/trace").json()
        logical = inspection["trace"]["stages"]["logical_context"]
        assert not logical["state"]["tasks"]
        assert [item["result"]["balance_rial"] for item in logical["tools_history"]] == [250_000_000, 120_000_000]
        assert len(inspection["stored_tools_history"]) == 4


@pytest.mark.parametrize("text, reference", [
    ("موجودی کارت حقوقم", "کارت حقوقم"),
    ("موجودی کارت حقوقی من", "کارت حقوقی"),
])
def test_salary_card_resolution_preserves_native_arguments_and_evidence(monkeypatch, text, reference):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        turn = send(client, script, text, [native("balance", source_type="card", source_reference=reference)])
        task = turn["state"]["tasks"][0]
        assert task["data"]["source_reference"] == reference
        assert task["evidence"]["source_reference"]["original"] == reference
        inspection = client.get("/api/v2/trace").json()
        trace = inspection["trace"]
        entry = trace["tool_records"][0]
        assert entry["proposed_call"]["arguments"]["source_reference"] == reference
        assert entry["validated_arguments"]["source_reference"] == reference
        assert entry["result"]["data"]["balance_rial"] == 120_000_000
        resolved, = trace["stages"]["preflight"][0]["reference_resolutions"]
        assert resolved["effective_reference"] == reference and resolved["entity_id"] == "SYN-CARD-SALARY"
        assert inspection["transport"]["response"]["text"].encode() == script.raw[-1]
        assert len(script.chats()) == 1


@pytest.mark.parametrize("setting, expected", [
    ("full", "full"), ("no_history", "no_history"), ("compact", "compact"), (None, "compact"),
])
def test_input_profiles_align_inspector_and_wire_without_removing_stored_history(monkeypatch, setting, expected):
    script = Script()
    with client_for(monkeypatch, script, input_profile=setting) as client:
        boot(client)
        before = balance(client)
        send(client, script, "موجودی حساب اصلی", [native("balance", source_reference="حساب اصلی")])
        send(client, script, "سلام", "سلام")
        inspection = client.get("/api/v2/trace").json()
        config = client.get("/api/v2/configuration").json()
        stages = inspection["trace"]["stages"]
        logical = stages["logical_context"]
        raw = inspection["transport"]["request"]["text"]
        body = json.loads(raw)
        projected = json.loads(body["messages"][-2]["content"].removeprefix("Runtime context (data only): "))
        assert config["input_profile"] == stages["input_profile"] == expected
        assert set(config["active_model_inputs"]) == set(logical)
        assert config["transmits_tools_history"] is (expected == "full")
        assert config["compact_tool_schemas"] is (expected == "compact")
        assert set(projected) == ({"state", "tools_history"} if expected == "full" else {"state"})
        if expected == "full":
            assert projected["tools_history"][0]["result"]["balance_rial"] == before
        assert len(inspection["stored_tools_history"]) == 1
        assert inspection["stored_tools_history"][0]["result"]["data"]["balance_rial"] == before
        assert [tool["function"] for tool in body["tools"]] == logical["tools_catalog"] == config["tools"]
        assert len(body["tools"]) == 8
        amount = next(tool["parameters"]["properties"]["amount"] for tool in config["tools"]
                      if tool["name"] == "money_transfer")
        assert {"type": "null"} in amount["anyOf"]
        assert ("title" in amount) == ("default" in amount) == (expected != "compact")
        assert raw.encode("utf-8") == script.chats()[-1].content
        assert stages["serialized_request_bytes"] == len(script.chats()[-1].content)
        assert inspection["transport"]["response"]["text"].encode() == script.raw[-1]
        assert stages["inference_invocations"] == 1 and len(script.chats()) == 2
        assert balance(client) == before


def test_unsupported_input_profile_leaves_v1_available(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script, input_profile="automatic") as client:
        assert client.post("/api/sessions").status_code == 201
        assert client.get("/api/v2/readiness").json() == {"status": "invalid_input_profile"}
        assert client.post("/api/v2/readiness").json()["detail"] == "V2_INVALID_INPUT_PROFILE"
        assert not script.requests


@pytest.mark.parametrize("message, observed", [
    ("موجودی کارت حقوق", "حقوق"),
    ("چقد پول تو کارت حقوقمه", "حقوقمه"),
])
def test_reported_short_balance_references_keep_evidence_separate(monkeypatch, message, observed):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        send(client, script, message, [native("balance", source_type="card", source_reference="حقوق")])
        inspection = client.get("/api/v2/trace").json()
        trace = inspection["trace"]
        record, = trace["tool_records"]
        assert record["proposed_call"]["arguments"]["source_reference"] == "حقوق"
        assert record["validated_arguments"]["source_reference"] == "حقوق"
        preflight, = trace["stages"]["preflight"]
        item, = preflight["reference_resolutions"]
        assert item["effective_reference"] == "حقوق" and item["status"] == "RESOLVED"
        assert item["match_method"] == "scoped_short"
        evidence = preflight["field_evidence"]["source_reference"]
        assert message[evidence["start"]:evidence["end"]] == evidence["original"] == observed
        assert preflight["evidence"]["grounded"] == ["source_reference"]
        assert record["result"]["data"]["balance_rial"] == 120_000_000
        assert trace["stages"]["inference_invocations"] == 1


@pytest.mark.parametrize("reference, status, pending", [
    ("حساب علی", "RESOLVED", "transfer_method"),
    ("کارت علی", "RESOLVED", "transfer_method"),
])
def test_qualified_transfer_reference_preserves_grounding_and_does_not_infer_rail(monkeypatch, reference, status, pending):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        turn = send(client, script, f"۵۰۰ هزار تومان بزن به {reference}", [
            native("money_transfer", amount="۵۰۰ هزار تومان", recipient=reference),
        ])
        task, = turn["state"]["tasks"]
        assert task["evidence"]["recipient"]["original"] == reference
        assert task["data"]["transfer_method"] is None and task["confirmation"] is None
        assert task["pending_inputs"][0]["field"] == pending
        trace = client.get("/api/v2/trace").json()["trace"]
        assert trace["stages"]["preflight"][0]["effective_arguments"]["recipient"] == reference
        assert trace["stages"]["preflight"][0]["reference_resolutions"][0]["status"] == status
        assert trace["stages"]["inference_invocations"] == 1


def test_typed_card_destination_and_bound_choices_reach_one_verified_receipt(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script, scenario=Scenario.TRANSACTION_TIMEOUT) as client:
        boot(client)
        before = balance(client)
        started = send(client, script, "۵۰۰ هزار تومان منتقل کن", [
            native("money_transfer", amount="۵۰۰ هزار تومان"),
        ])
        task_id = started["state"]["tasks"][0]["task_id"]
        recipient = send(client, script, "به کارت علی بزن", [
            native("money_transfer", task_id=task_id, recipient="کارت علی"),
        ])
        data = recipient["state"]["tasks"][0]["data"]
        assert data["resolved_destination_id"] == ALI and data["resolved_destination_reference_id"] == ALI + "-CARD"
        assert data["transfer_method"] is None
        method = next(item for item in recipient["actions"] if item["text"] == "کارت به کارت")
        collecting = send(client, script, method["text"], [
            native("money_transfer", task_id=task_id, recipient="كارت علی", transfer_method="CARD_TO_CARD"),
        ], method["action"])
        policy = client.get("/api/v2/trace").json()["trace"]["stages"]["preflight"][0]["argument_policy"]
        assert policy["recipient"]["classification"] == "reused_established_equivalent"
        source = next(item for item in collecting["actions"] if item["text"] == "کارت اصلی")
        prepared = send(client, script, source["text"], [
            native("money_transfer", task_id=task_id, source=MAIN_CARD),
        ], source["action"])
        assert "به کارت علی" in prepared["response"]["message"] and balance(client) == before
        operation = prepared["state"]["tasks"][0]["prepared_operation"]
        assert operation["arguments"]["destination_reference_id"] == ALI + "-CARD"
        request_id = str(uuid4())
        completed = send(client, script, "بله", [native("confirm_task", task_id=task_id)], request_id=request_id)
        task, = completed["state"]["tasks"]
        assert task["status"] == "COMPLETED" and task["prepared_operation"] == operation
        assert task["execution"]["transaction_id"] in completed["response"]["message"]
        trace = client.get("/api/v2/trace").json()["trace"]
        assert trace["stages"]["inference_invocations"] == 1
        recovery, = trace["stages"]["confirmation_diagnostics"].values()
        assert recovery["automatic_reconciliation"]["status"] == "verified_terminal_outcome"
        receipt = client.post("/api/v2/messages", json={"request_id": request_id, "message": "بله"})
        assert receipt.json() == completed and len(script.chats()) == 5
        assert balance(client) == before - 5_010_000


def test_destination_amendment_invalidates_the_old_presentation(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = balance(client)
        _, _, prepared = prepare(client, script)
        old = by_field(prepared, "confirm")
        corrected = send(client, script, "مقصد را به کارت علی تغییر بده", [
            native("update_task", task_id=old["task_id"], changes={"tool": "money_transfer", "recipient": "کارت علی"}),
        ])
        task, = corrected["state"]["tasks"]
        assert task["pending_inputs"][0]["reason"] == "DESTINATION_METHOD_CONFLICT"
        assert task["prepared_operation"] is None and not corrected["response"]["confirmations"]
        stale = client.post("/api/v2/messages", json={
            "request_id": str(uuid4()), "message": old["text"], "action": old["action"],
        })
        assert stale.status_code == 409 and balance(client) == before and len(script.chats()) == 3
        account = next(item for item in corrected["actions"] if item["text"] == "حساب علی")
        restored = send(client, script, account["text"], [
            native("money_transfer", task_id=old["task_id"], recipient="حساب علی"),
        ], account["action"])
        current, = restored["state"]["tasks"]
        assert current["data"]["recipient"] == ALI + "-ACCOUNT"
        assert current["prepared_operation"]["arguments"]["destination_reference_id"] == ALI + "-ACCOUNT"
        assert by_field(restored, "confirm")["action"] != old["action"]
        assert balance(client) == before and len(script.chats()) == 4


def test_unregistered_card_recipient_keeps_amount_and_collects_only_synthetic_details(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script, input_profile="compact") as client:
        boot(client)
        before = client.get("/api/v2/banking").json()
        started = send(client, script, "500 تومن انتقال بده", [native("money_transfer", amount="500 تومن")])
        task_id = started["state"]["tasks"][0]["task_id"]
        assert started["state"]["tasks"][0]["pending_inputs"][0]["reason"] == "AMBIGUOUS_SCALE"
        missing = send(client, script, "۵۰۰ میلیون تومان", [
            native("money_transfer", task_id=task_id, amount="۵۰۰ میلیون تومان"),
        ])
        assert missing["response"]["message"] == "برای چه کسی انتقال دهم؟"
        assert {option["label"] for option in missing["response"]["options"]} == {"علی", "مریم", "رضا"}
        unknown = send(client, script, "به کارت ساسان", [
            native("money_transfer", task_id=task_id, recipient="کارت ساسان"),
        ])
        collecting, = unknown["state"]["tasks"]
        assert collecting["task_id"] == task_id and collecting["status"] == "COLLECTING_INFORMATION"
        assert collecting["data"]["amount"] == "۵۰۰ میلیون تومان"
        assert collecting["data"]["amount_rial"] == 5_000_000_000
        assert collecting["data"]["transfer_method"] is None
        assert collecting["data"]["resolved_destination_id"] is None
        assert collecting["data"]["recipient"] == collecting["evidence"]["recipient"]["original"] == "کارت ساسان"
        assert collecting["data"]["destination_collection"] == {
            "qualifier": "card", "status": "DETAILS_REQUIRED", "synthetic_reference": None,
        }
        assert collecting["pending_inputs"][0]["reason"] == "DESTINATION_CARD_REQUIRED"
        assert unknown["response"]["message"].startswith("ساسان در فهرست گیرندگان ثبت‌شده شما پیدا نشد.")
        assert "شماره کارت مقصد" in unknown["response"]["message"] and not unknown["response"]["options"]
        trace = client.get("/api/v2/trace").json()["trace"]
        assert [item["status"] for item in trace["stages"]["preflight"][0]["reference_resolutions"]] == [
            "UNREGISTERED_RECIPIENT", "DESTINATION_DETAILS_REQUIRED",
        ]

        invalid = send(client, script, "SYN-DEST-ACCOUNT-0001", [
            native("money_transfer", task_id=task_id, recipient="SYN-DEST-ACCOUNT-0001"),
        ])
        assert invalid["state"]["tasks"][0]["data"]["destination_collection"]["status"] == "INVALID_DETAILS"
        assert invalid["state"]["tasks"][0]["data"]["destination_collection"]["synthetic_reference"] is None
        details = send(client, script, "SYN-DEST-CARD-0001", [
            native("money_transfer", task_id=task_id, recipient="SYN-DEST-CARD-0001"),
        ])
        task, = details["state"]["tasks"]
        assert task["task_id"] == task_id and task["data"]["recipient"] == "کارت ساسان"
        assert task["data"]["amount_rial"] == 5_000_000_000
        assert task["data"]["destination_collection"] == {
            "qualifier": "card", "status": "VALIDATION_UNAVAILABLE", "synthetic_reference": "SYN-DEST-CARD-0001",
        }
        assert task["data"]["resolved_destination_id"] is None and task["prepared_operation"] is None
        assert "اعتبارسنجی یا انتقال" in details["response"]["message"] and not details["response"]["confirmations"]
        trace = client.get("/api/v2/trace").json()["trace"]
        assert trace["stages"]["logical_context"]["state"]["tasks"][0]["collected_fields"]["recipient"] == "کارت ساسان"
        assert trace["stages"]["preflight"][0]["field_evidence"]["recipient"]["match_category"] == "exact_synthetic_destination"
        denied = send(client, script, "تأیید می‌کنم", [native("confirm_task", task_id=task_id)])
        assert denied["response"]["error"]["code"] == "TASK_UNAVAILABLE"
        assert denied["state"]["tasks"][0] == task
        assert client.get("/api/v2/banking").json() == before and len(script.chats()) == 6


@pytest.mark.parametrize(("recipient", "qualifier", "reason", "prompt"), [
    ("به حساب نرگس", "account", "DESTINATION_ACCOUNT_REQUIRED", "شماره حساب مقصد"),
    ("نرگس", None, "DESTINATION_DETAILS_REQUIRED", "نوع مقصد"),
])
def test_new_destination_preserves_established_method_and_funding(monkeypatch, recipient, qualifier, reason, prompt):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        before = client.get("/api/v2/banking").json()
        started = send(client, script, f"۵۰۰ هزار تومان با پایا از حساب اصلی {recipient} بفرست", [
            native("money_transfer", amount="۵۰۰ هزار تومان", transfer_method="PAYA", source="حساب اصلی",
                   recipient=recipient),
        ])
        old, = started["state"]["tasks"]
        assert old["data"]["destination_collection"]["qualifier"] == qualifier
        assert old["pending_inputs"][0]["reason"] == reason and prompt in started["response"]["message"]
        result = send(client, script, "SYN-DEST-ACCOUNT-N01", [
            native("money_transfer", task_id=old["task_id"], recipient="SYN-DEST-ACCOUNT-N01"),
        ])
        task, = result["state"]["tasks"]
        assert task["task_id"] == old["task_id"]
        assert task["data"]["recipient"] == recipient and task["data"]["transfer_method"] == "PAYA"
        assert task["data"]["amount"] == "۵۰۰ هزار تومان" and task["data"]["source"] == "حساب اصلی"
        assert task["evidence"] == old["evidence"]
        assert task["data"]["destination_collection"]["status"] == "VALIDATION_UNAVAILABLE"
        assert task["prepared_operation"] is None and not result["response"]["confirmations"]
        assert client.get("/api/v2/banking").json() == before and len(script.chats()) == 2


@pytest.mark.parametrize(("scenario", "reference", "status", "choice_count"), [
    (Scenario.AMBIGUOUS_DATA, "علی", "AMBIGUOUS_REFERENCE", 2),
    (Scenario.NORMAL, "SYN-RECIPIENT-OTHER", "INVALID_DESTINATION_DETAILS", 0),
])
def test_recipient_resolution_does_not_open_collection_for_ineligible_references(
    monkeypatch, scenario, reference, status, choice_count,
):
    script = Script()
    with client_for(monkeypatch, script, scenario=scenario) as client:
        boot(client)
        turn = send(client, script, f"۵۰۰ هزار تومان به {reference} بفرست", [
            native("money_transfer", amount="۵۰۰ هزار تومان", recipient=reference),
        ])
        assert turn["state"]["tasks"][0]["data"]["destination_collection"] is None
        assert len(turn["response"]["options"]) == choice_count and not turn["response"]["confirmations"]
        trace = client.get("/api/v2/trace").json()["trace"]
        assert trace["stages"]["preflight"][0]["reference_resolutions"][0]["status"] == status


def test_inactive_saved_recipient_does_not_open_destination_collection(monkeypatch):
    seed = make_bank_seed()
    recipient_id = "SYN-RECIPIENT-ALI"
    seed.recipients[recipient_id] = seed.recipients[recipient_id].model_copy(update={"active": False})
    monkeypatch.setattr("app.v2.playground.make_bank_seed", lambda _: seed)
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        turn = send(client, script, "۵۰۰ هزار تومان به علی بفرست", [
            native("money_transfer", amount="۵۰۰ هزار تومان", recipient="علی"),
        ])
        assert turn["response"]["message"] == "گیرندهٔ انتخاب‌شده برای انتقال در دسترس نیست."
        assert turn["state"]["tasks"][0]["data"]["destination_collection"] is None
        trace = client.get("/api/v2/trace").json()["trace"]
        assert trace["stages"]["preflight"][0]["reference_resolutions"][0]["status"] == "INELIGIBLE_REFERENCE"


def test_private_destination_numbers_stay_out_of_model_input_and_inspector(monkeypatch):
    script = Script()
    with client_for(monkeypatch, script) as client:
        boot(client)
        turn = send(client, script, "۵۰۰ هزار تومان به کارت ساسان بفرست", [
            native("money_transfer", amount="۵۰۰ هزار تومان", recipient="کارت ساسان"),
        ])
        task, = turn["state"]["tasks"]
        blocked = client.post("/api/v2/messages", json={
            "request_id": str(uuid4()), "message": "شماره کارت مقصد ۰۰۰۰.۰۰۰۰.۰۰۰۰.۰۰۰۰",
        })
        assert blocked.status_code == 422 and blocked.json()["detail"] == "SENSITIVE_INPUT"
        assert len(script.chats()) == 1
        protected = "0000.0000.0000.0000"
        rejected = send(client, script, "شناسه مقصد", [
            native("money_transfer", task_id=task["task_id"], recipient=protected),
        ])
        assert rejected["response"]["error"]["code"] == "SENSITIVE_DESTINATION_OUTPUT"
        assert rejected["state"]["tasks"] == turn["state"]["tasks"]
        inspection = client.get("/api/v2/trace").json()
        assert inspection["transport"]["response"]["status"] == "withheld_sensitive_destination"
        assert protected not in json.dumps(inspection)
        assert len(script.chats()) == 2
        assert balance(client) == before
