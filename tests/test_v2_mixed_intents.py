import pytest
from app.v2.banking_fixtures import PRIMARY_CUSTOMER
from app.v2.banking_simulator import BankingSimulator
from app.v2.contracts import AgentRequest, RequestContext
from app.v2.intelligence import LLMResponse, LLMToolCall
from app.v2.memory_stores import MemoryStores
from app.v2.runtime import AgentRuntime
from app.v2.tool_composition import build_tool_registry
from app.v2.workflows import CONVERSATION_OPENINGS
from app.v2.tools import ConversationType

@pytest.mark.parametrize('social', [None, 'GREETING', 'GRATITUDE', 'WELLBEING_INQUIRY'])
def test_mixed_intent_runtime(social):
    calls = [LLMToolCall(call_id='balance-1', name='balance', arguments={'query_type':'SINGLE','source_type':'account','source_reference':'حساب حقوق'})]
    if social:
        calls.insert(0, LLMToolCall(call_id='social-1', name='conversation', arguments={'type':social}))
    class Provider:
        count = 0
        def generate(self, request):
            self.count += 1
            assert 'identify ALL independent intents' in request.messages[0].content
            return LLMResponse(tool_calls=calls)
    provider = Provider()
    bank = BankingSimulator.from_scenario()
    stores = MemoryStores()
    scope = RequestContext(request_id='request-1', session_id='session-1', customer_id=PRIMARY_CUSTOMER)
    stores.create(scope)
    runtime = AgentRuntime(provider, bank, build_tool_registry(bank), stores, model='test')
    prefix = {None:'', 'GREETING':'سلام، ', 'GRATITUDE':'مرسی، ', 'WELLBEING_INQUIRY':'چطوری؟ '}[social]
    reply = runtime.process(AgentRequest(context=scope,message=prefix+'موجودی حساب حقوقم رو بگو'),scope)
    assert reply.error is None
    assert '120,000,000' in reply.message
    assert provider.count == 1
    assert len(stores.load(scope).tasks) == 1
    if social:
        assert reply.message.startswith(CONVERSATION_OPENINGS[ConversationType(social)])
        assert 'چطور می‌تونم کمکتون کنم' not in reply.message
    else:
        assert reply.message.startswith('موجودی')

@pytest.mark.parametrize('social_types', [
    ['WELLBEING_INQUIRY'],
    ['GREETING', 'WELLBEING_INQUIRY'],
    ['WELLBEING_INQUIRY', 'GREETING'],
    ['GREETING', 'WELLBEING_INQUIRY', 'WELLBEING_INQUIRY'],
])
@pytest.mark.parametrize('with_balance', [False, True])
def test_overlapping_social_intents(social_types, with_balance):
    calls = [LLMToolCall(call_id=f'social-{i}', name='conversation', arguments={'type':kind})
             for i, kind in enumerate(social_types)]
    if with_balance:
        calls.append(LLMToolCall(call_id='balance-1', name='balance', arguments={
            'query_type':'SINGLE','source_type':'account','source_reference':'حساب حقوق'}))
    class Provider:
        count = 0
        def generate(self, request):
            self.count += 1
            return LLMResponse(tool_calls=calls)
    provider = Provider()
    bank = BankingSimulator.from_scenario()
    stores = MemoryStores()
    scope = RequestContext(request_id='request-1', session_id='session-1', customer_id=PRIMARY_CUSTOMER)
    stores.create(scope)
    runtime = AgentRuntime(provider, bank, build_tool_registry(bank), stores, model='test')
    message = 'سلام خوبی؟' + (' موجودی حساب حقوقم رو بگو' if with_balance else '')
    reply = runtime.process(AgentRequest(context=scope,message=message),scope)
    assert reply.error is None
    assert reply.message.count('سلام!') == 1
    assert reply.message.startswith(CONVERSATION_OPENINGS[ConversationType.WELLBEING_INQUIRY])
    assert reply.message.count('چطور می‌تونم کمکتون کنم') == (0 if with_balance else 1)
    assert ('120,000,000' in reply.message) == with_balance
    assert provider.count == 1
    assert len(stores.load(scope).tasks) == int(with_balance)
