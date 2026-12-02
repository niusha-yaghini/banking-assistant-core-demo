import json

import httpx
import pytest

from app.context_builder import ContextBuilder
from app.contracts import InferenceInspection
from app.main import create_app
from app.ollama import OllamaConfig
from app.openrouter_smoke import OpenRouterConfig, parse_decision
from app.state import SessionStore


BALANCE = {"source_type": "card", "source_reference": "کارت اصلی"}
BALANCE_EMPTY = {"source_type": None, "source_reference": None}
INSTALLMENT = {"loan_reference": "ازدواج", "installment_reference": None, "source_reference": None}
TRANSFER_MESSAGE = "۵۰۰۰۰ تومان منتقل علی"
TRANSFER = {
    "amount": {
        "raw_text": "۵۰۰۰۰ تومان", "number_text": "۵۰۰۰۰", "digit": 50000,
        "unit_text": "تومان", "unit": "toman", "scale": 1, "normalized_amount": 50000,
        "amount_rial": 500000, "status": "RESOLVED",
    },
    "transfer_method": "recipient", "source_reference": None, "recipient_name": "علی",
    "destination_reference": None,
}
ANSWERS = {
    "موجودی کارت اصلی": ("balance", BALANCE),
    "پرداخت قسط ازدواج": ("installment_payment", INSTALLMENT),
    "پرداخت قسط دوم": ("installment_payment", {**INSTALLMENT, "loan_reference": "دوم"}),
    TRANSFER_MESSAGE: ("money_transfer", TRANSFER),
    "کارت": ("balance", BALANCE_EMPTY),
    "سلام": (None, None),
}


def envelope(version=0, *, operation="NO_CHANGE", decision=None, entities=(), **fields):
    decision = {"type": "SOCIAL_RESPONSE", "response_id": "greeting"} if decision is None else decision
    classification = {
        "CREATE_TASK": "BANKING", "UPDATE_TASK": "BANKING", "CANCEL_TASK": "CANCELLATION",
        "NO_CHANGE": "SOCIAL" if decision["type"] == "SOCIAL_RESPONSE" else "UNSUPPORTED",
    }[operation]
    return {
        "understanding": {"classification": classification, "banking_intent": fields.get("tool")},
        "entities": list(entities),
        "state_update": {"operation": operation, "expected_version": version, **fields},
        "decision": decision,
    }


def wire_slots(slots):
    amount = slots.get("amount")
    wire = {**slots, "amount": amount["raw_text"]} if isinstance(amount, dict) else dict(slots)
    if method := slots.get("transfer_method"):
        wire["transfer_method_evidence"] = {
            "recipient": slots.get("recipient_name"), "card": "به کارت", "account": "به حساب",
        }[method]
    return wire


def semantic_wire(output):
    update, decision = output["state_update"], output["decision"]
    kind = decision["type"]
    if kind in ("SOCIAL_RESPONSE", "UNSUPPORTED_REQUEST"):
        return {"kind": "RESPOND", "response": decision.get("response_id", "unsupported")}
    if kind == "CANCEL_TASK":
        return {"kind": "CANCEL", "task_id": update["task_id"]}
    proposal = {"kind": "CONTINUE" if update["operation"] == "UPDATE_TASK" else "START"}
    proposal.update({key: update[key] for key in ("tool", "task_id") if key in update})
    slots = wire_slots({key: value for key, value in update["slots"].items() if value is not None})
    if update["operation"] == "UPDATE_TASK":
        amount_qualifier = next(
            (entity["text"] for entity in output["entities"]
             if entity["source"] == "CURRENT_MESSAGE" and entity["slot"].startswith("amount.")), None,
        )
        if amount_qualifier:
            slots["amount"] = amount_qualifier
    proposal["slots"] = slots
    return proposal


@pytest.fixture
def legacy_store():
    def plan(staged):
        context = ContextBuilder().build(staged)
        native = completion(*ANSWERS[staged.latest_request.message], version=staged.state.version)
        return InferenceInspection(pre_inference=context, output=parse_decision(native.json(), context), diagnostics={})

    return SessionStore(plan)


@pytest.fixture
def provider_app(monkeypatch):
    def make_app(infer=None, **settings):
        config = OpenRouterConfig(api_key="mock-test-credential", **settings)
        monkeypatch.setattr("app.main.load_config", lambda: config)

        def handle(request):
            if request.method == "GET":
                return httpx.Response(200, json={"data": {"id": config.model, "endpoints": [{
                    "model_id": config.model, "tag": "test-provider",
                    "pricing": {"prompt": "0", "completion": "0"},
                    "supported_parameters": ["tools", "tool_choice", "temperature", "max_tokens"],
                    "supports_tool_choice": {"auto": True},
                }]}})
            body = json.loads(request.content)
            assert body["model"] == config.model
            assert body["provider"]["data_collection"] == config.data_collection
            if infer is not None:
                return infer(body)
            context_data = json.loads(body["messages"][1]["content"].split("Context data (JSON): ", 1)[1])
            return completion(*ANSWERS[body["messages"][-1]["content"]], version=context_data["state"]["version"])

        return create_app(transport=httpx.MockTransport(handle))

    return make_app


@pytest.fixture
def ollama_json_app(monkeypatch):
    def make_app(infer, *, profile="p2.3", local_development=True, **settings):
        config = OllamaConfig(prompt_profile=profile, context_mode="compact", output_mode="json", **settings)
        monkeypatch.setattr("app.main.load_config", lambda: config)

        def handle(request):
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": [{"name": config.model}]})
            assert request.url.path == "/api/chat"
            proposal = infer(json.loads(request.content))
            if isinstance(proposal, httpx.Response):
                return proposal
            content = proposal if isinstance(proposal, str) else json.dumps(proposal, ensure_ascii=False)
            return httpx.Response(200, json={
                "model": config.model, "done": True, "done_reason": "stop",
                "message": {"role": "assistant", "content": content},
            })

        return create_app(transport=httpx.MockTransport(handle), local_development=local_development)

    return make_app


def completion(tool, arguments, *, version=0, output=None):
    message = {"role": "assistant"}
    if tool:
        message["tool_calls"] = [{
            "id": "call_mock", "type": "function",
            "function": {"name": tool, "arguments": json.dumps(wire_slots(arguments))},
        }]
    else:
        message["content"] = json.dumps(
            {"kind": "RESPOND", "response": "greeting"} if output is None
            else semantic_wire(output) if "state_update" in output else output, ensure_ascii=False,
        )
    return httpx.Response(200, json={
        "choices": [{"message": message, "finish_reason": "tool_calls" if tool else "stop"}],
        "usage": {"prompt_tokens": 4, "completion_tokens": 3, "total_tokens": 7, "cost": 0},
        "model": "mock-returned-model", "provider": "Mock Provider",
    })
