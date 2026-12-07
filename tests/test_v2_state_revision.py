"""Regression tests for the first, backward-compatible state migration slice."""
import json
from datetime import UTC, datetime
from functools import partial

import pytest

from app.v2.banking_fixtures import PRIMARY_CUSTOMER
from app.v2.banking_simulator import BankingSimulator
from app.v2.business_workflows import (
    BalanceWorkflow, BankingDetailsWorkflow, InstallmentPaymentWorkflow,
    LoanInquiryWorkflow, MoneyTransferWorkflow, TransactionInquiryWorkflow,
)
from app.v2.context import project_state
from app.v2.contracts import AgentRequest, RequestContext, ResponseOption
from app.v2.intelligence import LLMResponse, LLMToolCall
from app.v2.memory_stores import MemoryStores
from app.v2.playground_evidence import (stage_playground_arguments, record_playground_evidence,
    validate_playground_evidence, validate_playground_preparation)
from app.v2.runtime import build_runtime
from app.v2.state import PendingInput, SessionState, TaskFocus, TaskState, TaskStatus
from app.v2.state_revision import merge_parameter_delta
from app.v2.task_alternatives import pending_choice_index, MODEL_CHOICE_LIMIT
from app.v2.tools import MoneyTransferInput


def task_for(workflow, data, **extra):
    return TaskState(task_id='task', origin_request_id='turn-0', session_id='session',
                     customer_id=PRIMARY_CUSTOMER, tool=workflow.tool, revision=1,
                     status=TaskStatus.COLLECTING_INFORMATION,
                     data=workflow.data_model(**data), **extra)


@pytest.mark.parametrize('workflow,initial,delta,derived', [
    (MoneyTransferWorkflow, dict(amount='500 هزار تومان', amount_rial=5000000, recipient='علی رضایی',
        source='کارت حقوق', transfer_method='CARD_TO_CARD', resolved_source_account_id='account'),
        dict(amount='600 هزار تومان'), {'amount_rial'}),
    (BalanceWorkflow, dict(query_type='SINGLE', source_type='account', source_reference='حساب حقوق',
        resolved_account_id='account'), dict(source_reference='حساب اصلی'), {'resolved_account_id','resolved_card_id'}),
    (BankingDetailsWorkflow, dict(query_type='DETAILS', source_type='card', source_reference='کارت حقوق',
        resolved_card_id='card'), dict(query_type='CARD_NUMBER'), {'resolved_account_id','resolved_card_id'}),
    (LoanInquiryWorkflow, dict(query_type='INSTALLMENT_DETAILS', loan_reference='loan', installment_reference='one',
        resolved_loan_id='loan', resolved_installment_id='one'), dict(installment_reference='two'), {'resolved_installment_id'}),
    (InstallmentPaymentWorkflow, dict(loan_reference='loan', installment_reference='one', source_reference='account',
        resolved_loan_id='loan', resolved_installment_id='one', resolved_source_account_id='account'),
        dict(installment_reference='two'), {'resolved_installment_id'}),
    (TransactionInquiryWorkflow, dict(query_type='LIST', period='THIS_MONTH', direction='CREDIT',
        source_type='account', source_reference='حساب حقوق', resolved_account_id='account'),
        dict(direction='DEBIT'), set()),
])
def test_shared_delta_preserves_unmentioned_fields(workflow, initial, delta, derived):
    task = task_for(workflow, initial)
    before = task.data.model_dump()
    result = merge_parameter_delta(task, delta, workflow.derived_by_field)
    expected = before | delta | dict.fromkeys(derived)
    assert result.model_dump() == expected
    assert task.data.model_dump() == before
    assert merge_parameter_delta(task, {}, workflow.derived_by_field) == task.data


def test_model_null_is_omission_not_explicit_deletion():
    args = MoneyTransferInput(task_id='task', source=None, amount='600 هزار تومان')
    assert args.parameter_values() == {'amount':'600 هزار تومان'}
    task = task_for(MoneyTransferWorkflow, {'source':'کارت حقوق','amount':'500 هزار تومان'})
    assert merge_parameter_delta(task, args.parameter_values(), MoneyTransferWorkflow.derived_by_field).source == 'کارت حقوق'
    # Only a trusted backend caller may deliberately invalidate a value.
    assert merge_parameter_delta(task, {'source':None}, MoneyTransferWorkflow.derived_by_field).source is None
    with pytest.raises(ValueError):
        merge_parameter_delta(task, {'resolved_source_account_id':'untrusted'}, MoneyTransferWorkflow.derived_by_field)
    with pytest.raises(ValueError):
        merge_parameter_delta(task, {'amount':'600 هزار تومان'}, {'amount':('source',)})


def test_focused_choices_bounded_and_no_global_alternatives():
    choices = [ResponseOption(label=f'choice {i}', value=f'account-{i}') for i in range(20)]
    task = task_for(MoneyTransferWorkflow, {}, pending_inputs=[PendingInput(field='source', reason='MISSING_SOURCE', options=choices),
        PendingInput(field='recipient', reason='MISSING_RECIPIENT', options=[ResponseOption(label='other', value='other')])])
    second = task.model_copy(update={'task_id':'another'})
    focus = TaskFocus(task_id='task', task_revision=1, awaiting_field='source', assistant_message_id='message')
    state = SessionState(session_id='session', customer_id=PRIMARY_CUSTOMER, tasks=[task,second], focus=focus)
    view = project_state(state, None, datetime.now(UTC)).model_dump(mode='json')
    assert all('alternatives' not in item for item in view['tasks'])
    assert view['focus']['choice_count'] == 20
    assert [o['value'] for o in view['focus']['choices']] == [o.value for o in choices[:MODEL_CHOICE_LIMIT]]
    index = pending_choice_index(state)
    assert set(index) == {'task'} and set(index['task']) == {'source'}
    assert index['task']['source'].options == choices[:MODEL_CHOICE_LIMIT]
    assert len(task.pending_inputs[0].options) == 20  # UI not truncated
    assert pending_choice_index(state.model_copy(update={'focus':None})) == {}


def test_runtime_delta_and_history_preserve_other_parameters():
    bank = BankingSimulator.from_scenario()
    stores = MemoryStores()
    class Provider:
        calls = 0
        args = None
        def generate(self, request):
            self.calls += 1
            context = json.loads(request.messages[-2].content.split('Runtime context (data only): ',1)[1])
            assert all('alternatives' not in task for task in context['state']['tasks'])
            return LLMResponse(tool_calls=[LLMToolCall(call_id='call', name='money_transfer', arguments=self.args)])
    provider = Provider()
    runtime = build_runtime(provider,bank,model='test',stores=stores,
        stage_arguments=partial(stage_playground_arguments,bank=bank),record_evidence=record_playground_evidence,
        validate_semantics=validate_playground_evidence,validate_preparation=validate_playground_preparation)
    scope = RequestContext(request_id='turn-0',session_id='session',customer_id=PRIMARY_CUSTOMER)
    stores.create(scope)
    provider.args = dict(source='کارت حقوق', amount='500 هزار تومان', recipient='علی رضایی', transfer_method='CARD_TO_CARD')
    reply = runtime.process(AgentRequest(context=scope,message='از کارت حقوق 500 هزار تومان کارت به کارت کن واسه علی رضایی'),scope)
    first = stores.load(scope).tasks[-1]
    assert first.status == 'AWAITING_CONFIRMATION', reply
    for i, amount in enumerate(['600 هزار تومان','700 هزار تومان','800 هزار تومان'],1):
        scope = scope.model_copy(update={'request_id':f'turn-{i}'})
        provider.args = {'task_id':first.task_id,'amount':amount,'source':None,'recipient':None,'transfer_method':None}
        reply = runtime.process(AgentRequest(context=scope,message=f'مبلغ رو بکن {amount}'),scope)
        last = stores.load(scope).tasks[-1]
        assert last.status == 'AWAITING_CONFIRMATION', reply
        assert last.task_id == first.task_id
        assert last.data.source == first.data.source
        assert last.data.recipient == first.data.recipient
        assert last.data.transfer_method == first.data.transfer_method
        assert last.evidence['source'] == first.evidence['source']
        assert last.state_changes[0] == first.state_changes[0]
        assert set(last.state_changes[-1].changes) == {'amount'}
        assert last.confirmation != first.confirmation
        last.validate_committed_changes()
    assert [e.changes['amount'].value for e in last.state_changes] == ['500 هزار تومان','600 هزار تومان','700 هزار تومان','800 هزار تومان']
    assert provider.calls == 4


def test_pending_choice_privacy_and_positional_order():
    from app.v2.task_alternatives import visible_pending_options
    first = ResponseOption(label='حساب حقوق',value='SYN-ACCOUNT-SALARY')
    private = ResponseOption(label='شماره کارت خصوصی',value='1234567812345678')
    last = ResponseOption(label='حساب اصلی',value='SYN-ACCOUNT-MAIN')
    pending = PendingInput(field='source',reason='MISSING_SOURCE',options=[first,private,last])
    assert visible_pending_options(pending) == [first]
    assert pending.options == [first,private,last]
