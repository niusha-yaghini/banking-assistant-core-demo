from functools import partial

import pytest

from app.v2.banking_fixtures import PRIMARY_CUSTOMER, make_bank_seed
from app.v2.banking_simulator import BankingSimulator
from app.v2.banking_store import BankingDataStore
from app.v2.contracts import AgentRequest, RequestContext
from app.v2.intelligence import LLMResponse, LLMToolCall
from app.v2.memory_stores import MemoryStores
from app.v2.playground_evidence import (stage_playground_arguments, record_playground_evidence,
    validate_playground_evidence, validate_playground_preparation,
    BoundInteraction, Interaction, current_interaction)
from app.v2.runtime import build_runtime


@pytest.mark.parametrize('amount,method,expected_error', [
    ('80 میلیون تومان', 'SATNA', 'INSUFFICIENT_FUNDS'),
    ('5 میلیون تومان', 'SATNA', None),
    ('5 میلیون تومان', 'PAYA', None),
])
def test_card_to_account_method_revision(amount, method, expected_error):
    bank = BankingSimulator(BankingDataStore(make_bank_seed()))
    stores = MemoryStores()
    class Provider:
        args = None
        def generate(self, request):
            return LLMResponse(tool_calls=[LLMToolCall(call_id='call', name='money_transfer', arguments=self.args)])
    provider = Provider()
    runtime = build_runtime(provider, bank, model='test', stores=stores,
        stage_arguments=partial(stage_playground_arguments, bank=bank),
        record_evidence=record_playground_evidence, validate_semantics=validate_playground_evidence,
        validate_preparation=validate_playground_preparation)
    def turn(i, message, args, selection=None):
        scope = RequestContext(request_id=f'request-{i}', session_id='session', customer_id=PRIMARY_CUSTOMER)
        if i == 0: stores.create(scope)
        provider.args = args
        token = current_interaction.set(BoundInteraction(scope.session_id, scope.request_id, selection)) if selection else None
        try:
            reply = runtime.process(AgentRequest(context=scope,message=message),scope)
        finally:
            if token is not None: current_interaction.reset(token)
        return stores.load(scope).tasks[-1], reply
    task, reply = turn(0,'از کارت حقوق 500 هزار تومن کارت به کارت کن واسه علی رضایی',
        {'source':'کارت حقوق','amount':'500 هزار تومن','recipient':'علی رضایی','transfer_method':'CARD_TO_CARD'})
    assert task.status == 'AWAITING_CONFIRMATION', reply
    old_confirmation = task.confirmation
    original_identity, original_evidence = task.data.funding_identity, task.evidence['source']
    task, reply = turn(1, f'مبلغ رو بکن {amount}', {'task_id':task.task_id,'amount':amount})
    if expected_error:
        assert task.business_error == 'TRANSFER_LIMIT'
        option = next(o for p in task.pending_inputs for o in p.options if o.value == 'transfer_method')
        selection = Interaction('token',task.task_id,task.revision,reply.assistant_message_id,'clarify',option.label,option.value)
        task, reply = turn(2, option.label, {'task_id':task.task_id,'clarify':'transfer_method'}, selection)
        option = next(o for p in task.pending_inputs for o in p.options if o.value == method)
        selection = Interaction('token',task.task_id,task.revision,reply.assistant_message_id,'transfer_method',option.label,option.value)
        task, reply = turn(3, option.label, {'task_id':task.task_id,'transfer_method':method}, selection)
    else:
        task, reply = turn(2, 'ساتنا' if method == 'SATNA' else 'پایا', {'task_id':task.task_id,'transfer_method':method})
    assert task.data.source == 'کارت حقوق', reply
    assert task.data.funding_identity == original_identity
    assert task.evidence['source'] == original_evidence
    assert task.data.resolved_source_account_id == 'SYN-ACCOUNT-SALARY'
    assert task.data.resolved_source_card_id is None
    assert task.business_error == expected_error, reply
    if expected_error:
        assert task.confirmation is None
        assert task.prepared_operation is None
        task, reply = turn(4, 'مبلغ رو بکن 5 میلیون تومان', {'task_id':task.task_id,'amount':'5 میلیون تومان'})
        assert task.status == 'AWAITING_CONFIRMATION', reply
        assert task.prepared_operation.arguments.source_account_id == 'SYN-ACCOUNT-SALARY'
        assert task.confirmation != old_confirmation
    else:
        assert task.status == 'AWAITING_CONFIRMATION', reply
        assert task.confirmation != old_confirmation
        assert task.prepared_operation.arguments.source_account_id == 'SYN-ACCOUNT-SALARY'
        assert task.prepared_operation.arguments.source_card_id is None


@pytest.mark.parametrize('multiple,explicit', [(False,False),(True,False),(True,True)])
def test_account_to_card_method_revision(multiple, explicit):
    seed = make_bank_seed()
    if multiple:
        seed.cards['SYN-CARD-SALARY-ALT'] = seed.cards['SYN-CARD-SALARY'].model_copy(update={
            'card_id':'SYN-CARD-SALARY-ALT','alias':'کارت دوم حقوق'})
    bank = BankingSimulator(BankingDataStore(seed))
    stores = MemoryStores()
    class Provider:
        args = None
        def generate(self, request):
            return LLMResponse(tool_calls=[LLMToolCall(call_id='call',name='money_transfer',arguments=self.args)])
    provider = Provider()
    runtime = build_runtime(provider,bank,model='test',stores=stores,
        stage_arguments=partial(stage_playground_arguments,bank=bank),record_evidence=record_playground_evidence,
        validate_semantics=validate_playground_evidence,validate_preparation=validate_playground_preparation)
    scope = RequestContext(request_id='request-0',session_id='session',customer_id=PRIMARY_CUSTOMER)
    stores.create(scope)
    provider.args = {'source':'حساب حقوق','amount':'500 هزار تومن','recipient':'علی رضایی','transfer_method':'SATNA'}
    reply = runtime.process(AgentRequest(context=scope,message='از حساب حقوق 500 هزار تومن ساتنا کن واسه علی رضایی'),scope)
    task = stores.load(scope).tasks[-1]
    assert task.status == 'AWAITING_CONFIRMATION', reply
    original_identity, original_evidence = task.data.funding_identity, task.evidence['source']
    scope = scope.model_copy(update={'request_id':'request-1'})
    provider.args = {'task_id':task.task_id,'transfer_method':'CARD_TO_CARD'}
    if explicit: provider.args['source'] = 'کارت اصلی'
    reply = runtime.process(AgentRequest(context=scope,message='کارت به کارت از کارت اصلی' if explicit else 'روش انتقال رو بکن کارت به کارت'),scope)
    task = stores.load(scope).tasks[-1]
    if multiple and not explicit:
        assert task.data.source == 'حساب حقوق'
        assert task.data.funding_identity == original_identity
        assert task.evidence['source'] == original_evidence
        assert task.data.resolved_source_card_id is None
        assert task.confirmation is None
        assert any(p.field == 'source' for p in task.pending_inputs)
        assert {o.value for p in task.pending_inputs for o in p.options} == {'SYN-CARD-SALARY', 'SYN-CARD-SALARY-ALT'}
    else:
        assert task.status == 'AWAITING_CONFIRMATION', reply
        assert task.prepared_operation.arguments.source_card_id == ('SYN-CARD-MAIN' if explicit else 'SYN-CARD-SALARY')
        if not explicit:
            assert task.data.funding_identity == original_identity
            assert task.evidence['source'] == original_evidence
            assert task.data.source == 'حساب حقوق'
        else:
            assert task.data.source == 'کارت اصلی'
            assert task.data.funding_identity.account_id == 'SYN-ACCOUNT-MAIN'


@pytest.mark.parametrize('structured', [False, True])
def test_initial_transfer_limit_with_linked_source(structured):
    bank = BankingSimulator(BankingDataStore(make_bank_seed()))
    stores = MemoryStores()
    class Provider:
        name = 'balance'
        args = None
        def generate(self, request):
            return LLMResponse(tool_calls=[LLMToolCall(call_id='call', name=self.name, arguments=self.args)])
    provider = Provider()
    runtime = build_runtime(provider, bank, model='test', stores=stores,
        stage_arguments=partial(stage_playground_arguments, bank=bank),
        record_evidence=record_playground_evidence, validate_semantics=validate_playground_evidence,
        validate_preparation=validate_playground_preparation)
    def turn(i, message, args, selection=None):
        scope = RequestContext(request_id=f'request-{i}', session_id='session', customer_id=PRIMARY_CUSTOMER)
        if i == 0: stores.create(scope)
        provider.args = args
        token = current_interaction.set(BoundInteraction(scope.session_id, scope.request_id, selection)) if selection else None
        try:
            reply = runtime.process(AgentRequest(context=scope,message=message),scope)
        finally:
            if token is not None: current_interaction.reset(token)
        return stores.load(scope).tasks[-1], reply
    turn(0, 'موجودی حساب حقوقیم رو بگو', {'query_type':'SINGLE','source_type':'account','source_reference':'حساب حقوق'})
    provider.name = 'money_transfer'
    task, reply = turn(1, 'حالا از همین کارت 80 میلیون کارت به کارت کن واسه علی رضایی',
        {'source':'SYN-CARD-SALARY','amount':'80 میلیون','recipient':'علی رضایی','transfer_method':'CARD_TO_CARD'})
    assert task.business_error == 'TRANSFER_LIMIT'
    assert task.data.resolved_source_account_id is None
    assert task.data.funding_identity.account_id == 'SYN-ACCOUNT-SALARY'
    assert task.data.funding_identity.resource_id == 'SYN-CARD-SALARY'
    assert task.evidence['source'].relationship == 'linked_card'
    original_identity, original_evidence = task.data.funding_identity, task.evidence['source']
    task_id = task.task_id
    if structured:
        option = next(o for p in task.pending_inputs for o in p.options if o.value == 'transfer_method')
        selection = Interaction('token',task.task_id,task.revision,reply.assistant_message_id,'clarify',option.label,option.value)
        task, reply = turn(2, option.label, {'task_id':task_id,'clarify':'transfer_method'}, selection)
        option = next(o for p in task.pending_inputs for o in p.options if o.value == 'SATNA')
        selection = Interaction('token',task.task_id,task.revision,reply.assistant_message_id,'transfer_method',option.label,option.value)
        task, reply = turn(3, option.label, {'task_id':task_id,'transfer_method':'SATNA'}, selection)
    else:
        task, reply = turn(2, 'ساتنا کن', {'task_id':task_id,'transfer_method':'SATNA'})
    assert task.task_id == task_id
    assert task.data.source == 'SYN-CARD-SALARY', reply
    assert task.data.resolved_source_account_id == 'SYN-ACCOUNT-SALARY'
    assert task.data.resolved_source_card_id is None
    assert task.data.funding_identity == original_identity
    assert task.evidence['source'] == original_evidence
    assert task.business_error == 'INSUFFICIENT_FUNDS', reply
    assert task.confirmation is None and task.prepared_operation is None
    task, reply = turn(4, 'مبلغ رو بکن 5 میلیون تومان', {'task_id':task_id,'amount':'5 میلیون تومان'})
    assert task.status == 'AWAITING_CONFIRMATION', reply
    assert task.prepared_operation.arguments.source_account_id == 'SYN-ACCOUNT-SALARY'
