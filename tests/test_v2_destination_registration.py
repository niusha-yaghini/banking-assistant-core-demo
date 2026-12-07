"""Regression cases for synthetic destination entry and its bound change action."""

import pytest

from app.v2.banking import BankingError
from app.v2.banking_fixtures import PRIMARY_CUSTOMER
from app.v2.banking_models import SimulatorPolicy
from app.v2.banking_simulator import BankingSimulator
from app.v2.business_workflows import MoneyTransferWorkflow
from app.v2.contracts import RequestContext
from app.v2.destination_collection import (
    CHANGE_DESTINATION_TYPE, DESTINATION_CHOICES, DestinationSubmission,
    destination_submission, validate_destination_identifier,
)
from app.v2.response_generator import render_response
from app.v2.state import DestinationCollection, PendingInput, TaskState, TaskStatus, TransferTaskData
from app.v2.tools import MoneyTransferInput
from app.v2.workflows import WorkflowContext


def scope():
    return RequestContext(request_id="SYN-REG-REQUEST", session_id="SYN-REG-SESSION", customer_id=PRIMARY_CUSTOMER)


@pytest.mark.parametrize(("kind", "raw", "expected"), [
    ("card", "۱۲۳۴-۵۶۷۸", "12345678"),
    ("card", "1234567890123456", "1234567890123456"),
    ("account", "۱۲۳۴۵۶", "123456"),
    ("iban", "ir ۱۲۳۴۵۶", "IR123456"),
    ("iban", "۱۲۳۴۵۶", "IR123456"),
])
def test_relaxed_simulator_format(kind, raw, expected):
    assert validate_destination_identifier(kind, raw, r"90[0-9]{8}", strict=False) == expected
    assert validate_destination_identifier(kind, raw, r"90[0-9]{8}", strict=True) is None


@pytest.mark.parametrize(("kind", "raw"), [("card", "IR123"), ("account", "abc123"), ("iban", "IR"), ("card", "")])
def test_relaxed_format_still_requires_numeric_identifier(kind, raw):
    assert validate_destination_identifier(kind, raw, r"90[0-9]{8}", strict=False) is None


def test_registration_keeps_duplicate_check_and_optional_strict_mode():
    bank = BankingSimulator.from_scenario()
    context = scope()
    dest = bank.register_destination(context, recipient_id=None, name="ساسان", kind="iban", identifier="12345")
    assert dest.masked_reference == "IR •••• 2345"
    with pytest.raises(BankingError) as duplicate:
        bank.register_destination(context, recipient_id=None, name="سارا", kind="iban", identifier="IR12345")
    assert duplicate.value.error.code == "DUPLICATE_DESTINATION"
    strict_bank = BankingSimulator.from_scenario(policy=SimulatorPolicy(strict_destination_validation=True))
    with pytest.raises(BankingError) as invalid:
        strict_bank.register_destination(context, recipient_id=None, name="ساسان", kind="card", identifier="12345")
    assert invalid.value.error.code == "INVALID_DESTINATION_DETAILS"


def collecting_task(method=None, kind="card"):
    context = scope()
    return TaskState(task_id="SYN-REG-TASK", origin_request_id="SYN-ORIGIN", session_id=context.session_id,
                     customer_id=context.customer_id, tool="money_transfer", status=TaskStatus.COLLECTING_INFORMATION,
                     revision=1, data=TransferTaskData(amount="۲۰ هزار تومان", recipient="ساسان", transfer_method=method,
                     source="کارت اصلی" if method == "CARD_TO_CARD" else None,
                     destination_collection=DestinationCollection(recipient_name="ساسان", status="IDENTIFIER", selected_type=kind)),
                     pending_inputs=[PendingInput(field="recipient", reason="DESTINATION_IDENTIFIER_REQUIRED")])


def choose(workflow, task, value, *, bound=True):
    context = scope()
    token = destination_submission.set(DestinationSubmission(context, task.task_id, task.revision, value) if bound else None)
    try:
        return workflow.resume(WorkflowContext(request=context, call_id="SYN-REG-CALL"), task,
                               MoneyTransferInput(task_id=task.task_id, recipient=value))
    finally:
        destination_submission.reset(token)


@pytest.mark.parametrize(("kind", "hint"), [("card", "۱۶ رقم"), ("account", "۱۰ رقم"), ("iban", "۲۴ رقم پس از IR")])
def test_change_action_and_length_guidance(kind, hint):
    workflow = MoneyTransferWorkflow(BankingSimulator.from_scenario())
    task = collecting_task()
    menu = choose(workflow, task, CHANGE_DESTINATION_TYPE)
    assert menu.proposed_task.task_id == task.task_id
    assert menu.proposed_task.data.destination_collection.status == "CHANGE_TYPE"
    assert {opt.value for opt in menu.result.required_inputs[0].options} == set(DESTINATION_CHOICES.values())
    entry = choose(workflow, menu.proposed_task, DESTINATION_CHOICES[kind])
    assert entry.proposed_task.data.destination_collection.selected_type == kind
    assert entry.proposed_task.data.destination_collection.status == "IDENTIFIER"
    assert entry.proposed_task.data.recipient == task.data.recipient
    assert entry.proposed_task.data.amount == task.data.amount
    assert [opt.value for opt in entry.result.required_inputs[0].options] == [CHANGE_DESTINATION_TYPE]
    reply = render_response(scope().request_id, "SYN-ASSISTANT", [entry], [])
    assert hint in reply.message
    assert [opt.value for opt in reply.options] == [CHANGE_DESTINATION_TYPE]


def test_incompatible_type_change_invalidates_method_but_preserves_funding():
    workflow = MoneyTransferWorkflow(BankingSimulator.from_scenario())
    task = collecting_task("CARD_TO_CARD")
    menu = choose(workflow, task, CHANGE_DESTINATION_TYPE).proposed_task
    assert menu.data.transfer_method == "CARD_TO_CARD"
    same = choose(workflow, menu, DESTINATION_CHOICES["card"]).proposed_task
    assert same.data.transfer_method == "CARD_TO_CARD" and same.data.source == "کارت اصلی"
    changed = choose(workflow, menu, DESTINATION_CHOICES["iban"]).proposed_task
    assert changed.data.transfer_method == task.data.transfer_method and changed.data.source == task.data.source
    assert changed.inactive_parameters == {"transfer_method": "DESTINATION_TYPE_CHANGED"}
    assert changed.active_data().transfer_method is None
    assert changed.data.destination_collection.selected_type == "iban"
    assert changed.data.amount == task.data.amount and changed.data.recipient == task.data.recipient
    assert changed.prepared_operation is None and changed.confirmation is None
    rejected = choose(workflow, task, CHANGE_DESTINATION_TYPE, bound=False)
    assert rejected.proposed_task is None and rejected.result.error.code == "REGISTRATION_SELECTION_REQUIRED"


@pytest.mark.parametrize(("method", "expected_type"), [
    ("CARD_TO_CARD", "card"), ("PAYA", "iban"), ("SATNA", "iban"), (None, None),
])
@pytest.mark.parametrize("bound", [True, False])
def test_consent_uses_established_rail_or_asks_for_type(method, expected_type, bound):
    from app.v2.destination_collection import REGISTER_DESTINATION, DECLINE_DESTINATION
    from app.v2.contracts import ResponseOption

    workflow = MoneyTransferWorkflow(BankingSimulator.from_scenario())
    task = collecting_task(method)
    task = task.model_copy(update={
        "data": task.data.model_copy(update={"destination_collection": DestinationCollection(recipient_name="ساسان")}),
        "pending_inputs": [PendingInput(field="recipient", reason="DESTINATION_REGISTRATION_CONSENT", options=[
            ResponseOption(label="بله", value=REGISTER_DESTINATION),
            ResponseOption(label="خیر", value=DECLINE_DESTINATION),
        ])],
    })
    entry = choose(workflow, task, REGISTER_DESTINATION, bound=bound)
    proposed = entry.proposed_task
    assert proposed.task_id == task.task_id
    assert proposed.data.amount == task.data.amount and proposed.data.recipient == task.data.recipient
    assert proposed.data.transfer_method == method and proposed.data.source == task.data.source
    assert proposed.data.destination_collection.selected_type == expected_type
    reply = render_response(scope().request_id, "SYN-ASSISTANT", [entry], [])
    if expected_type:
        assert proposed.data.destination_collection.status == "IDENTIFIER"
        assert proposed.pending_inputs[0].reason == "DESTINATION_IDENTIFIER_REQUIRED"
        assert [opt.value for opt in reply.options] == [CHANGE_DESTINATION_TYPE]
        assert "چه شماره‌ای" not in reply.message
    else:
        assert proposed.data.destination_collection.status == "TYPE"
        assert proposed.pending_inputs[0].reason == "DESTINATION_REGISTRATION_TYPE"
        assert {opt.value for opt in reply.options} == set(DESTINATION_CHOICES.values())


def test_private_number_entry_after_switching_from_card_to_account(monkeypatch):
    """Exercise the browser binding, model projection, runtime and simulator together."""
    import json
    from types import SimpleNamespace
    from uuid import uuid4

    from app.v2.destination_collection import DESTINATION_INPUT, REGISTER_DESTINATION
    from app.v2.intelligence import LLMResponse, LLMToolCall
    from app.v2.playground import Playground, MessageSubmission, _BrowserSession

    # No morphological matching is needed for these exact Persian names/labels.
    # Isolate Hazm initialization so this regression can also run without its assets.
    monkeypatch.setattr("app.v2.playground.load_persian_text", lambda: object())

    class Provider:
        config = SimpleNamespace(model="synthetic-test-model")

        def __init__(self):
            self.requests = []
            self.proposal = None

        def generate(self, request):
            self.requests.append(request)
            if callable(self.proposal):
                return self.proposal(request)
            return self.proposal

    provider = Provider()
    playground = Playground(provider)
    session = _BrowserSession()
    playground.runtime.stores.create(session.scope())

    def proposal(**kwargs):
        return LLMResponse(tool_calls=[LLMToolCall(call_id="SYN-CALL", name="money_transfer", arguments=kwargs)])

    def send(text, proposed, *, action=None, allow_error=False):
        provider.proposal = proposed
        result = playground.submit(session, MessageSubmission(request_id=uuid4(), message=text, action=action))
        if not allow_error:
            assert result["response"]["error"] is None, result["response"]
        return result

    def click(turn, text, value):
        action, = [item["action"] for item in turn["actions"] if item["text"] == text]
        return send(text, proposal(task_id=task_id, recipient=value), action=action)

    first = send("از کارت حقوق ۵۰۰ تومان کارت به کارت کن واسه ساسان", proposal(
        amount="۵۰۰ تومان", transfer_method="CARD_TO_CARD", recipient="ساسان", source="کارت حقوق"))
    task_id = first["state"]["tasks"][0]["task_id"]
    turn = send("۵۰۰ هزار تومان", proposal(task_id=task_id, amount="۵۰۰ هزار تومان"))
    assert turn["state"]["tasks"][0]["data"]["destination_collection"]["status"] == "CONSENT"
    original_funding = turn["state"]["tasks"][0]["data"]["funding_identity"]
    original_evidence = turn["state"]["tasks"][0]["evidence"]["source"]
    assert original_funding["resource_id"] == "SYN-CARD-SALARY"
    turn = send("بله", proposal(task_id=task_id, recipient=REGISTER_DESTINATION))
    assert turn["response"]["message"] == "لطفاً شماره کارت را وارد کنید (۱۶ رقم)."
    assert [item["text"] for item in turn["actions"]] == ["تغییر نوع شماره مقصد"]
    turn = click(turn, "تغییر نوع شماره مقصد", CHANGE_DESTINATION_TYPE)
    assert {item["text"] for item in turn["actions"]} == {"شماره کارت", "شماره حساب", "شماره شبا"}
    turn = click(turn, "شماره حساب", DESTINATION_CHOICES["account"])
    assert turn["response"]["message"] == "لطفاً شماره حساب را وارد کنید (۱۰ رقم)."
    assert turn["state"]["tasks"][0]["data"]["transfer_method"] == "CARD_TO_CARD"
    assert turn["state"]["tasks"][0]["inactive_parameters"] == {"transfer_method": "DESTINATION_TYPE_CHANGED"}
    assert turn["state"]["tasks"][0]["data"]["source"] == "کارت حقوق"
    assert turn["state"]["tasks"][0]["data"]["funding_identity"] == original_funding
    assert turn["state"]["tasks"][0]["evidence"]["source"] == original_evidence

    raw = "8765439999"
    before = playground.banking.snapshot()

    def protected_proposal(request):
        # Even the displayed last four digits must not enter the model's current request.
        assert request.messages[-1].content == "شماره مقصد به‌صورت محرمانه وارد شد."
        assert raw not in request.model_dump_json()
        assert "۹۹۹۹" not in request.messages[-1].content and "9999" not in request.messages[-1].content
        model_state = json.loads(request.messages[-2].content.removeprefix("Runtime context (data only): "))["state"]
        assert model_state["selected_interaction"]["selected_value"] == DESTINATION_INPUT
        assert model_state["selected_interaction"]["task_id"] == task_id
        return proposal(task_id=task_id, recipient=DESTINATION_INPUT)

    # A model that nevertheless returns raw digits must still fail closed.
    rejected = send(raw, proposal(task_id=task_id, recipient=raw), allow_error=True)
    assert rejected["response"]["error"]["code"] == "SENSITIVE_DESTINATION_OUTPUT"
    assert rejected["state"]["tasks"] == turn["state"]["tasks"]
    assert playground.banking.snapshot() == before
    accepted = send(raw, protected_proposal)
    task, = accepted["state"]["tasks"]
    assert task["task_id"] == task_id
    assert task["data"]["destination_collection"] is None
    assert task["data"]["resolved_destination_reference_id"] is not None
    assert task["evidence"]["recipient"]["source"] == "registration"
    assert task["confirmation"] is None and task["prepared_operation"] is None
    assert task["pending_inputs"][0]["field"] == "transfer_method"
    assert not accepted["response"]["confirmations"]
    assert raw not in json.dumps(accepted, ensure_ascii=False)
    assert "شماره مقصد: •••• 9999" in [item["content"] for item in accepted["chat"]]
    recipients = [item for item in playground.bank.get_customer_recipients(session.scope()) if item.name == "ساسان"]
    assert len(recipients) == 1 and len(recipients[0].destinations()) == 1
    assert recipients[0].destinations()[0].destination_type == "account"
    assert recipients[0].destinations()[0].masked_reference == "•••• 9999"
    assert playground.banking.snapshot().transactions == before.transactions
    assert len(provider.requests) == 7  # one inference for each attempted user turn
    assert task["data"]["funding_identity"] == original_funding
    assert task["evidence"]["source"] == original_evidence
    method_action, = [item["action"] for item in accepted["actions"] if item["text"] == "پایا"]
    final = send("پایا", proposal(task_id=task_id, transfer_method="PAYA"), action=method_action)
    task, = final["state"]["tasks"]
    assert task["status"] == "AWAITING_CONFIRMATION", final["response"]
    assert task["data"]["source"] == "کارت حقوق"
    assert task["data"]["funding_identity"] == original_funding
    assert task["evidence"]["source"] == original_evidence
    assert task["prepared_operation"]["arguments"]["source_account_id"] == "SYN-ACCOUNT-SALARY"
    assert task["prepared_operation"]["arguments"]["source_card_id"] is None
    assert len(provider.requests) == 8
    assert playground.banking.snapshot().transactions == before.transactions


@pytest.mark.parametrize("label", ["شماره مقصد: •••• 9999", "شماره مقصد: IR •••• 9999", "شماره مقصد: ••••"])
def test_masked_destination_labels_are_digit_free_in_model_history(label):
    from app.v2.context import project_chat, project_user_text
    from app.v2.storage import ChatRecord

    assert project_user_text(label) == "شماره مقصد به‌صورت محرمانه وارد شد."
    record = ChatRecord(message_id="SYN-MESSAGE", session_id="SYN-SESSION", request_id="SYN-REQUEST",
                        role="user", origin="user", content=label)
    assert project_chat((record,))[0].content == project_user_text(label)
    assert record.content == label
    assert project_user_text("۹۹۹۹ تومان") == "۹۹۹۹ تومان"


@pytest.mark.parametrize("method", ["PAYA", "SATNA"])
def test_consent_preserves_explicit_compatible_account_qualifier(method):
    from app.v2.destination_collection import REGISTER_DESTINATION
    from app.v2.contracts import ResponseOption

    workflow = MoneyTransferWorkflow(BankingSimulator.from_scenario())
    task = collecting_task(method)
    task = task.model_copy(update={
        "data": task.data.model_copy(update={"recipient": "حساب ساسان",
            "destination_collection": DestinationCollection(recipient_name="ساسان")}),
        "pending_inputs": [PendingInput(field="recipient", reason="DESTINATION_REGISTRATION_CONSENT", options=[
            ResponseOption(label="بله", value=REGISTER_DESTINATION),
        ])],
    })
    entry = choose(workflow, task, REGISTER_DESTINATION, bound=False)
    assert entry.proposed_task.data.destination_collection.selected_type == "account"
    assert entry.proposed_task.data.transfer_method == method
    assert entry.proposed_task.data.recipient == "حساب ساسان"
    assert render_response(scope().request_id, "SYN-ASSISTANT", [entry], []).message == "لطفاً شماره حساب را وارد کنید (۱۰ رقم)."
