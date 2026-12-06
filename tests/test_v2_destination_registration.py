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


def test_incompatible_type_change_invalidates_method_and_funding_but_same_type_preserves_them():
    workflow = MoneyTransferWorkflow(BankingSimulator.from_scenario())
    task = collecting_task("CARD_TO_CARD")
    menu = choose(workflow, task, CHANGE_DESTINATION_TYPE).proposed_task
    assert menu.data.transfer_method == "CARD_TO_CARD"
    same = choose(workflow, menu, DESTINATION_CHOICES["card"]).proposed_task
    assert same.data.transfer_method == "CARD_TO_CARD" and same.data.source == "کارت اصلی"
    changed = choose(workflow, menu, DESTINATION_CHOICES["iban"]).proposed_task
    assert changed.data.transfer_method is None and changed.data.source is None
    assert changed.data.destination_collection.selected_type == "iban"
    assert changed.data.amount == task.data.amount and changed.data.recipient == task.data.recipient
    assert changed.prepared_operation is None and changed.confirmation is None
    rejected = choose(workflow, task, CHANGE_DESTINATION_TYPE, bound=False)
    assert rejected.proposed_task is None and rejected.result.error.code == "REGISTRATION_SELECTION_REQUIRED"
