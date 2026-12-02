import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.ollama import OllamaConfig
from app.ollama_prompts import P2_1, P2_2
from app.simulated_executor import SimulationFailure, simulate


def proposal(kind, tool="money_transfer", **slots):
    return {"kind": kind, "tool": tool, **({"slots": slots} if slots else {})}


@pytest.fixture
def playground(monkeypatch):
    config = OllamaConfig(prompt_profile="p2.2", output_mode="json", context_mode="compact")
    monkeypatch.setattr("app.main.load_config", lambda: config)
    requests = []
    planned = []
    simulations = []

    def transport(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": config.model}]})
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={
            "model": config.model, "done": True, "done_reason": "stop",
            "message": {"role": "assistant", "content": json.dumps(planned.pop(0), ensure_ascii=False)},
        })

    def recorded_simulation(task):
        simulations.append(task.task_id)
        return simulate(task)

    monkeypatch.setattr("app.state.simulate", recorded_simulation)
    with TestClient(create_app(transport=httpx.MockTransport(transport))) as client:
        url = "/api/sessions/" + client.post("/api/sessions").json()["session_id"]

        def send(message, decision, status=200):
            planned.append(decision)
            response = client.post(f"{url}/messages", json={"message": message})
            assert response.status_code == status
            return response.json()

        yield send, lambda: client.get(url).json(), requests, simulations


def task(payload):
    return payload["inference"]["committed_task"]


def last_calls(payload):
    return payload["full_tools_history"][-1]["tool_calls"]


def pending_transfer(send):
    send("20 تومن انتقال بده", proposal("START", amount="20 تومن"))
    send("20 هزار تومن", proposal("CONTINUE", amount="۲۰ هزار تومن"))
    return send("به علی", proposal("CONTINUE", recipient_name="علی", transfer_method="recipient",
                                   transfer_method_evidence="علی"))


@pytest.mark.parametrize(("message", "slots"), [
    ("به علی", dict(recipient_name="علی", transfer_method="recipient", transfer_method_evidence="علی")),
    ("علی", dict(recipient_name="علی", transfer_method="recipient", transfer_method_evidence="علی")),
    ("به کارت علی بزن", dict(destination_reference="کارت علی", transfer_method="card", transfer_method_evidence="به کارت")),
    ("به حساب علی", dict(destination_reference="حساب علی", transfer_method="account", transfer_method_evidence="به حساب")),
])
def test_grounded_destination_requests_confirmation(playground, message, slots):
    send, _, requests, simulations = playground
    original = send("20 تومن انتقال بده", proposal("START", amount="20 تومن"))
    send("20 هزار تومن", proposal("CONTINUE", amount="۲۰ هزار تومن"))
    pending = send(message, proposal("CONTINUE", **slots))
    settled = task(pending)
    assert settled["task_id"] == task(original)["task_id"]
    assert settled["status"] == "AWAITING_CONFIRMATION"
    assert settled["slots"]["amount"]["amount_rial"] == 200000
    assert settled["slots"]["destination_reference"] == slots.get("destination_reference")
    assert settled["verification"] == "UNVERIFIED"
    assert "۲۰٬۰۰۰ تومان" in pending["messages"][-1]["content"]
    assert pending["inference"]["output"]["decision"]["type"] == "ASK_CONFIRMATION"
    assert not last_calls(pending) and not simulations
    assert requests[-1]["messages"][0]["content"] == P2_2
    assert P2_2.startswith(P2_1 + "\n\n")


def test_confirmation_executes_once_and_records_simulation(playground):
    send, _, requests, simulations = playground
    pending = pending_transfer(send)
    assert not simulations
    completed = send("بله انجام بده", proposal("CONFIRM"))
    assert task(completed)["status"] == "COMPLETED"
    assert task(completed)["task_id"] == task(pending)["task_id"]
    assert "AWAITING_CONFIRMATION" in requests[-1]["messages"][1]["content"]
    assert "task_revision" not in requests[-1]["messages"][1]["content"]
    call, = last_calls(completed)
    assert call["status"] == "success"
    assert call["result"] == {"status": "SUCCESS", "execution_mode": "SIMULATED",
                              "tool": "money_transfer", "amount_rial": 200000, "recipient_name": "علی"}
    repeated = send("بله انجام بده", proposal("CONFIRM"))
    assert repeated["inference"]["output"]["decision"]["type"] == "ASK_TASK_REFERENCE"
    assert len(simulations) == 1 and not last_calls(repeated)


def test_no_task_and_ambiguous_confirmation(playground):
    send, _, _, simulations = playground
    assert not last_calls(send("بله انجام بده", proposal("CONFIRM")))
    pending_transfer(send)
    send("قسط وام مسکنم رو بده", proposal("START", "installment_payment", loan_reference="وام مسکنم"))
    ambiguous = send("بله انجام بده", proposal("CONFIRM"))
    assert ambiguous["inference"]["output"]["decision"]["type"] == "ASK_TASK_REFERENCE"
    assert not simulations
    approved = send("قسط را تایید میکنم", proposal("CONFIRM", "installment_payment"))
    assert task(approved)["status"] == "COMPLETED"
    assert last_calls(approved)[0]["result"]["tool"] == "installment_payment"
    repeated = send("تایید میکنم", proposal("CONFIRM"))
    assert repeated["inference"]["output"]["decision"]["type"] == "ASK_TASK_REFERENCE"
    assert len(simulations) == 1


def test_correction_and_cancellation_invalidate_confirmation(playground):
    send, _, _, simulations = playground
    pending = pending_transfer(send)
    paused = send("مبلغش رو تغییر بده", proposal("CORRECT"))
    assert task(paused)["status"] == "READY"
    assert not last_calls(send("تایید میکنم", proposal("CONFIRM")))
    corrected = send("مبلغش رو به 50 هزار تومن تغییر بده", proposal("CORRECT", amount="50 هزار تومن"))
    assert task(corrected)["task_id"] == task(pending)["task_id"]
    assert task(corrected)["state_version"] > task(pending)["state_version"]
    assert task(corrected)["status"] == "AWAITING_CONFIRMATION"
    assert "۵۰٬۰۰۰ تومان" in corrected["messages"][-1]["content"]
    assert task(send("نه لغوش کن", proposal("CANCEL")))["status"] == "CANCELLED"
    assert not last_calls(send("تایید میکنم", proposal("CONFIRM")))
    assert not simulations


@pytest.mark.parametrize(("message", "decision"), [
    ("به علی", proposal("CONTINUE", amount="20 هزار تومن", recipient_name="علی")),
    ("به کارت علی بزن", proposal("CONTINUE", destination_reference="کارت رضا")),
    ("خیلی ممنون", proposal("CONFIRM")),
    ("تایید میکنم", proposal("CONFIRM", amount="30 هزار تومن")),
])
def test_unsupported_evidence_and_confirmation_preserve_state(playground, message, decision):
    send, snapshot, _, simulations = playground
    pending_transfer(send)
    before = snapshot()
    rejected = send(message, decision, 502)
    assert rejected["turn_committed"] is False
    assert snapshot() == before
    assert not simulations


def test_failed_simulation_and_balance_selection(playground, monkeypatch):
    send, _, _, _ = playground
    balance = send("موجودی کارت اصلیم رو بگو",
                   proposal("START", "balance", source_type="card", source_reference="کارت اصلیم"))
    assert task(balance)["status"] == "SELECTED"
    assert last_calls(balance)[0]["result"] is None
    pending_transfer(send)

    def fail(_):
        raise SimulationFailure("synthetic test failure")

    monkeypatch.setattr("app.state.simulate", fail)
    failed = send("تایید میکنم", proposal("CONFIRM"))
    assert task(failed)["status"] == "EXECUTION_FAILED"
    assert last_calls(failed)[0]["status"] == "failed"
    assert last_calls(failed)[0]["result"]["execution_mode"] == "SIMULATED"
    assert "ناموفق" in failed["messages"][-1]["content"]
