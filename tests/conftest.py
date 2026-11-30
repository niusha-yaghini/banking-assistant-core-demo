import json

import httpx
import pytest

from app.context_builder import ContextBuilder
from app.contracts import InferenceInspection
from app.main import create_app
from app.openrouter_smoke import OpenRouterConfig
from app.rule_based_processor import process_request
from app.state import SessionStore


@pytest.fixture
def legacy_store():
    return SessionStore(lambda staged: InferenceInspection(
        pre_inference=ContextBuilder().build(staged),
        output=process_request(staged.latest_request),
        diagnostics={},
    ))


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
            answers = {
                "موجودی کارت اصلی": ("balance", {"source": "اصلی"}),
                "پرداخت قسط ازدواج": ("installment_payment", {"destination": "ازدواج"}),
                "پرداخت قسط دوم": ("installment_payment", {"destination": "دوم"}),
                "۵۰۰۰۰ منتقل علی": ("money_transfer", {"amount": "۵۰۰۰۰", "destination": "علی"}),
                "کارت": ("balance", {"source": None}),
                "سلام": (None, None),
            }
            return completion(*answers[body["messages"][-1]["content"]])

        return create_app(transport=httpx.MockTransport(handle))

    return make_app


def completion(tool, arguments):
    message = {"role": "assistant"}
    if tool:
        message["tool_calls"] = [{
            "id": "call_mock", "type": "function",
            "function": {"name": tool, "arguments": json.dumps(arguments)},
        }]
    else:
        message["content"] = "سلام! چطور می‌توانم کمک کنم؟"
    return httpx.Response(200, json={
        "choices": [{"message": message, "finish_reason": "tool_calls" if tool else "stop"}],
        "usage": {"prompt_tokens": 4, "completion_tokens": 3, "total_tokens": 7, "cost": 0},
        "model": "mock-returned-model", "provider": "Mock Provider",
    })
