"""Canonical intent stays stable when an execution rail or a dependent value changes."""
from functools import partial

import pytest

from app.v2.banking_fixtures import PRIMARY_CUSTOMER, SALARY_ACCOUNT, SALARY_CARD, MAIN_CARD, make_bank_seed
from app.v2.banking_simulator import BankingSimulator
from app.v2.banking_store import BankingDataStore
from app.v2.contracts import AgentRequest, RequestContext
from app.v2.diagnostic_export import ExportPrivacy
from app.v2.intelligence import LLMResponse, LLMToolCall
from app.v2.memory_stores import MemoryStores
from app.v2.playground import _state_view
from app.v2.playground_evidence import (record_playground_evidence, stage_playground_arguments,
    validate_playground_evidence, validate_playground_preparation)
from app.v2.runtime import build_runtime
from app.v2.state import (BalanceTaskData, TransferTaskData, InstallmentTaskData, LoanInquiryTaskData,
    TransactionInquiryTaskData, BankingDetailsTaskData, TaskState, TaskStatus, SessionState, EDITABLE_PARAMETERS)


class Harness:
    def __init__(self, *, extra_card=False):
        seed = make_bank_seed()
        self.source = 'کارت اول حقوق' if extra_card else 'کارت حقوق'
        if extra_card:
            seed.cards[SALARY_CARD] = seed.cards[SALARY_CARD].model_copy(update={'alias':self.source})
            seed.cards['SYN-CARD-SALARY-ALT'] = seed.cards[SALARY_CARD].model_copy(update={
                'card_id':'SYN-CARD-SALARY-ALT', 'alias':'کارت دوم حقوق', 'reference_aliases':()})
        self.bank_store = BankingDataStore(seed)
        bank = BankingSimulator(self.bank_store)
        self.stores = MemoryStores()
        self.calls = 0
        self.args = None
        self.scope = RequestContext(request_id='initial', session_id='session', customer_id=PRIMARY_CUSTOMER)
        self.stores.create(self.scope)
        self.runtime = build_runtime(self, bank, model='test', stores=self.stores,
            stage_arguments=partial(stage_playground_arguments, bank=bank),
            record_evidence=record_playground_evidence, validate_semantics=validate_playground_evidence,
            validate_preparation=validate_playground_preparation)

    def generate(self, request):
        self.calls += 1
        return LLMResponse(tool_calls=[LLMToolCall(call_id='call', name='money_transfer', arguments=self.args)])

    def turn(self, text, **args):
        self.args = args
        scope = self.scope.model_copy(update={'request_id':f'turn-{self.calls+1}'})
        result = self.runtime.process(AgentRequest(context=scope,message=text),scope)
        return self.stores.load(scope).tasks[-1], result

    def start(self):
        return self.turn(f'از {self.source} 500 هزار تومان کارت به کارت کن واسه علی رضایی',
                         source=self.source,amount='500 هزار تومان',recipient='علی رضایی',transfer_method='CARD_TO_CARD')


@pytest.mark.parametrize('data', [BalanceTaskData(),TransferTaskData(),InstallmentTaskData(),
    LoanInquiryTaskData(),TransactionInquiryTaskData(),BankingDetailsTaskData()])
def test_parameter_partition_for_each_tool(data):
    task = TaskState(task_id='task',origin_request_id='turn',session_id='session',customer_id=PRIMARY_CUSTOMER,
                     tool=data.tool,status=TaskStatus.COLLECTING_INFORMATION,revision=1,data=data)
    views = task.parameter_views()
    assert set(views['parameters']) == set(EDITABLE_PARAMETERS[data.tool])
    assert not set(views['parameters']) & set(views['derived_parameters'])
    assert set(views['parameters']) | set(views['derived_parameters']) == set(type(data).model_fields) - {'tool','destination_collection'}
    state = SessionState(session_id='session',customer_id=PRIMARY_CUSTOMER,tasks=[task])
    # The storage representation remains round-trip compatible. Diagnostics are a separate view.
    raw = state.model_dump(mode='json')
    assert 'parameters' not in raw['tasks'][0]
    assert SessionState.model_validate_json(state.model_dump_json()) == state
    assert _state_view(state)['tasks'][0]['parameters'] == views['parameters']


def test_rail_round_trip_preserves_exact_original_card_even_with_multiple_cards():
    h = Harness(extra_card=True)
    first, reply = h.start()
    assert first.status == 'AWAITING_CONFIRMATION', reply
    identity, evidence = first.data.funding_identity, first.evidence['source']
    assert identity.resource_id == SALARY_CARD and identity.account_id == SALARY_ACCOUNT
    for method, text, card in [('SATNA','ساتنا کن',None),('PAYA','پایا کن',None),('CARD_TO_CARD','کارت به کارت کن',SALARY_CARD)]:
        task, reply = h.turn(text, task_id=first.task_id,transfer_method=method)
        assert task.status == 'AWAITING_CONFIRMATION', reply
        assert task.data.source == first.data.source
        assert task.data.funding_identity == identity and task.evidence['source'] == evidence
        assert task.data.amount == first.data.amount and task.data.recipient == first.data.recipient
        assert task.prepared_operation.arguments.source_card_id == card
        assert task.prepared_operation.arguments.source_account_id == SALARY_ACCOUNT
        assert task.confirmation != first.confirmation
        assert 'source' not in task.state_changes[-1].changes
    assert h.calls == 4
    # A real explicit change supersedes the canonical selection, without touching unrelated fields.
    task, reply = h.turn('از کارت اصلی انتقال بده',task_id=first.task_id,source='کارت اصلی')
    assert task.status == 'AWAITING_CONFIRMATION', reply
    assert task.data.funding_identity.resource_id == MAIN_CARD
    assert task.data.source == 'کارت اصلی' and task.evidence['source'] != evidence
    assert task.data.amount == first.data.amount and task.data.recipient == first.data.recipient


def test_blocked_original_card_is_not_silently_substituted():
    h = Harness(extra_card=True)
    first, reply = h.start()
    assert first.status == 'AWAITING_CONFIRMATION', reply
    with h.bank_store.transaction() as bank:
        bank.cards[SALARY_CARD] = bank.cards[SALARY_CARD].model_copy(update={'status':'BLOCKED'})
    task, reply = h.turn('ساتنا کن',task_id=first.task_id,transfer_method='SATNA')
    assert task.data.source == first.data.source and task.data.funding_identity == first.data.funding_identity
    assert task.confirmation is None and task.prepared_operation is None
    assert any(p.field=='source' and p.reason=='INELIGIBLE_REFERENCE' for p in task.pending_inputs)


def test_ungrounded_funding_candidate_is_not_authorization_for_linked_source():
    h = Harness()
    first, reply = h.turn('500 هزار تومان کارت به کارت کن واسه علی رضایی',source='کارت حقوق',
                         amount='500 هزار تومان',recipient='علی رضایی',transfer_method='CARD_TO_CARD')
    assert 'source' not in first.evidence
    assert first.confirmation is None
    task, reply = h.turn('ساتنا کن',task_id=first.task_id,transfer_method='SATNA')
    assert task.confirmation is None and task.prepared_operation is None
    assert any(p.field=='source' for p in task.pending_inputs)


def test_funding_reference_fields_are_redacted_in_diagnostic_export():
    privacy = ExportPrivacy(lambda _:False, set())
    data = {'reference':'1234567890','resource_id':'1234567890','resolved_source_card_id':'1234567890',
            'resolved_source_account_id':'1234567890','amount_rial':1234567890}
    scrubbed = privacy.scrub(data)
    assert scrubbed == {key:'[redacted]' if key!='amount_rial' else value for key,value in data.items()}
