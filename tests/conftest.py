import json

import httpx
import pytest

from app.context_builder import ContextBuilder
from app.contracts import InferenceInspection
from app.main import create_app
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


def completion(tool, arguments, *, version=0, output=None):
    message = {"role": "assistant"}
    if tool:
        message["tool_calls"] = [{
            "id": "call_mock", "type": "function",
            "function": {"name": tool, "arguments": json.dumps(arguments)},
        }]
    else:
        message["content"] = json.dumps(envelope(version) if output is None else output, ensure_ascii=False)
    return httpx.Response(200, json={
        "choices": [{"message": message, "finish_reason": "tool_calls" if tool else "stop"}],
        "usage": {"prompt_tokens": 4, "completion_tokens": 3, "total_tokens": 7, "cost": 0},
        "model": "mock-returned-model", "provider": "Mock Provider",
    })
