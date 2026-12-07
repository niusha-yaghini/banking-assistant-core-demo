import json
from functools import partial

import pytest

from app.v2.banking_fixtures import PRIMARY_CUSTOMER, make_bank_seed
from app.v2.banking_simulator import BankingSimulator
from app.v2.banking_store import BankingDataStore
from app.v2.contracts import AgentRequest, RequestContext
from app.v2.intelligence import LLMResponse, LLMToolCall
from app.v2.memory_stores import MemoryStores
from app.v2.playground_evidence import (stage_playground_arguments,
    record_playground_evidence, validate_playground_evidence, validate_playground_preparation)
from app.v2.runtime import build_runtime


@pytest.mark.parametrize('origin_kind,origin_label,source,relationship', [
    ('card', 'کارت اصلی', 'SYN-CARD-MAIN', None),
    ('account', 'حساب اصلی', 'SYN-CARD-MAIN', 'linked_card'),
])
def test_funding_reference_across_tasks(origin_kind, origin_label, source, relationship):
    bank = BankingSimulator(BankingDataStore(make_bank_seed()))
    stores = MemoryStores()
    span = None
    class Provider:
        count = 0
        def generate(self, request):
            self.count += 1
            if self.count == 1:
                args = {'query_type':'SINGLE','source_type':'card','source_reference':'کارت حقوق'}
            elif self.count == 2:
                args = {'query_type':'SINGLE','source_type':origin_kind,'source_reference':origin_label}
            else:
                context = json.loads(request.messages[-2].content.split('Runtime context (data only): ',1)[1])
                refs = context['state']['recent_references']
                assert refs[0]['label'] == origin_label
                assert refs[0]['value' if origin_kind == 'card' else 'linked_resource'] == source
                assert refs[1]['value'] == 'SYN-CARD-SALARY'
                args = {'amount':'500 هزار تومن','recipient':'علی رضایی','transfer_method':'CARD_TO_CARD','source':source}
            return LLMResponse(tool_calls=[LLMToolCall(call_id=f'call-{self.count}',name='balance' if self.count < 3 else 'money_transfer',arguments=args)])
    provider = Provider()
    runtime = build_runtime(provider, bank, model='test', stores=stores,
        stage_arguments=partial(stage_playground_arguments, source_span=span, bank=bank),
        record_evidence=partial(record_playground_evidence, source_span=span),
        validate_semantics=partial(validate_playground_evidence, source_span=span),
        validate_preparation=validate_playground_preparation)
    for i, message in enumerate(['موجودی کارت حقوق رو بگو',f'موجودی {origin_label} رو بگو','از همین کارت 500 هزار تومن کارت به کارت کن واسه علی رضایی']):
        scope = RequestContext(request_id=f'request-{i}',session_id='session',customer_id=PRIMARY_CUSTOMER)
        if i == 0: stores.create(scope)
        reply = runtime.process(AgentRequest(context=scope,message=message),scope)
        assert reply.error is None, reply
    task = stores.load(scope).tasks[-1]
    assert task.data.source == source
    assert task.evidence['source'].relationship == relationship
    assert task.evidence['source'].origin_turn == 'request-1'
    assert task.status == 'AWAITING_CONFIRMATION', reply
    assert provider.count == 3


def test_reference_group_and_multiple_linked_cards():
    seed = make_bank_seed()
    seed.cards['SYN-CARD-MAIN-ALT'] = seed.cards['SYN-CARD-MAIN'].model_copy(update={
        'card_id':'SYN-CARD-MAIN-ALT', 'alias':'کارت دوم اصلی',
    })
    bank = BankingSimulator(BankingDataStore(seed))
    stores = MemoryStores()
    class Provider:
        count = 0
        def generate(self, request):
            self.count += 1
            if self.count == 1:
                return LLMResponse(tool_calls=[LLMToolCall(call_id=f'balance-{i}',name='balance',arguments={
                    'query_type':'SINGLE','source_type':'account','source_reference':label})
                    for i,label in enumerate(['حساب اصلی','حساب حقوق'])])
            context = json.loads(request.messages[-2].content.split('Runtime context (data only): ',1)[1])
            refs = context['state']['recent_references']
            assert len(refs) == 2
            assert refs[0]['group'] == refs[1]['group']
            by_id = {r['value']:r for r in refs}
            assert 'linked_resource' not in by_id['SYN-ACCOUNT-MAIN']
            assert by_id['SYN-ACCOUNT-SALARY']['linked_resource'] == 'SYN-CARD-SALARY'
            return LLMResponse(tool_calls=[LLMToolCall(call_id='social',name='conversation',arguments={'type':'GREETING'})])
    provider = Provider()
    runtime = build_runtime(provider, bank, model='test', stores=stores)
    for i,message in enumerate(['موجودی حساب اصلی و حساب حقوق رو بگو','سلام']):
        scope = RequestContext(request_id=f'request-{i}',session_id='session',customer_id=PRIMARY_CUSTOMER)
        if i == 0: stores.create(scope)
        reply = runtime.process(AgentRequest(context=scope,message=message),scope)
        assert reply.error is None, reply
    assert provider.count == 2
