"""Dependency-aware state revisions, including the actual runtime commit path."""
import json
from datetime import UTC, datetime
from functools import partial

import pytest
from pydantic import ValidationError

from app.v2.banking_fixtures import (PRIMARY_CUSTOMER, SALARY_ACCOUNT, SALARY_CARD,
                                    MARRIAGE_LOAN, HOUSING_LOAN, MARRIAGE_INSTALLMENT,
                                    HOUSING_INSTALLMENT, make_bank_seed)
from app.v2.banking_simulator import BankingSimulator
from app.v2.banking_store import BankingDataStore
from app.v2.context import project_state
from app.v2.contracts import AgentRequest, RequestContext
from app.v2.intelligence import LLMResponse, LLMToolCall
from app.v2.memory_stores import MemoryStores
from app.v2.playground_evidence import (record_playground_evidence, stage_playground_arguments,
    validate_playground_evidence, validate_playground_preparation)
from app.v2.runtime import build_runtime
from app.v2.state import (BalanceTaskData, InstallmentTaskData, LoanInquiryTaskData,
    TransactionInquiryTaskData, BankingDetailsTaskData, TransferTaskData, TaskState, TaskStatus,
    SessionState, EDITABLE_PARAMETERS, FieldEvidence)
from app.v2.state_revision import DEPENDENCIES, merge_task_delta, execution_view, suspend_parameters


class Harness:
    def __init__(self, *, extra_card=False):
        seed = make_bank_seed()
        if extra_card:
            seed.cards['SYN-CARD-SALARY-ALT'] = seed.cards[SALARY_CARD].model_copy(update={
                'card_id':'SYN-CARD-SALARY-ALT', 'alias':'کارت دوم حقوق', 'reference_aliases':()})
        self.bank = BankingSimulator(BankingDataStore(seed))
        self.stores = MemoryStores()
        self.scope = RequestContext(request_id='initial', session_id='session', customer_id=PRIMARY_CUSTOMER)
        self.stores.create(self.scope)
        self.calls = 0
        self.inputs = []
        self.runtime = build_runtime(self,self.bank,model='test',stores=self.stores,
            stage_arguments=partial(stage_playground_arguments,bank=self.bank),record_evidence=record_playground_evidence,
            validate_semantics=validate_playground_evidence,validate_preparation=validate_playground_preparation)

    def generate(self, request):
        self.calls += 1
        self.inputs.append(request)
        return LLMResponse(tool_calls=[LLMToolCall(call_id='call',name=self.tool,arguments=self.args)])

    def turn(self, tool, text, **args):
        self.tool, self.args = tool,args
        scope = self.scope.model_copy(update={'request_id':f'turn-{self.calls+1}'})
        response = self.runtime.process(AgentRequest(context=scope,message=text),scope)
        state = self.stores.load(scope)
        assert response.error is None, response
        task = state.tasks[-1]
        task.validate_committed_changes()
        assert SessionState.model_validate_json(state.model_dump_json()) == state
        return task,response


def task_for(data):
    return TaskState(task_id='task',origin_request_id='turn',session_id='session',customer_id=PRIMARY_CUSTOMER,
                     tool=data.tool,revision=1,status=TaskStatus.COLLECTING_INFORMATION,data=data)


@pytest.mark.parametrize('data', [BalanceTaskData(), BankingDetailsTaskData(), LoanInquiryTaskData(),
                                  InstallmentTaskData(), TransactionInquiryTaskData(), TransferTaskData()])
def test_registry_targets_only_derived_fields(data):
    editable = set(EDITABLE_PARAMETERS[data.tool])
    assert set(DEPENDENCIES[data.tool]) <= editable
    for derived in DEPENDENCIES[data.tool].values():
        assert set(derived) <= set(type(data).model_fields) - editable
    task = task_for(data)
    assert merge_task_delta(task,{}) == task


def test_balance_scope_change_keeps_reference_and_only_executes_aggregate():
    h = Harness()
    first,_ = h.turn('balance','موجودی کارت رو بگو',query_type='SINGLE',source_type='card',source_reference='کارت')
    assert first.status == TaskStatus.COLLECTING_INFORMATION
    last,response = h.turn('balance','موجودی همه کارت‌ها رو بگو',task_id=first.task_id,query_type='LIST')
    assert last.status == TaskStatus.COMPLETED, response
    assert last.data.source_reference == first.data.source_reference
    assert last.active_data().source_reference is None
    assert last.inactive_parameters == {'source_reference':'AGGREGATE_SCOPE'}
    assert last.data.resolved_card_id is None and last.data.resolved_account_id is None
    assert last.latest_field_changes()['source_reference'].status == 'INACTIVE'
    assert last.state_changes[0] == first.state_changes[0]
    assert '۱٬۱۷۰٬۰۰۰٬۰۰۰' in response.message and h.calls == 2


def test_loan_total_query_does_not_apply_previous_specific_loan_or_installment():
    h = Harness()
    first,_ = h.turn('loan_inquiry','جزئیات قسط نهم وام ازدواج',query_type='INSTALLMENT_DETAILS',
                     loan_reference='وام ازدواج',installment_reference='قسط نهم')
    assert first.status == TaskStatus.COLLECTING_INFORMATION
    last,reply = h.turn('loan_inquiry','مجموع بدهی همه وام‌ها رو بگو',task_id=first.task_id,query_type='TOTAL_DEBT')
    assert last.status == TaskStatus.COMPLETED, reply
    assert last.data.loan_reference == first.data.loan_reference
    assert last.data.installment_reference == first.data.installment_reference
    assert last.active_data().loan_reference is None and last.active_data().installment_reference is None
    assert last.inactive_parameters == {'loan_reference':'QUERY_SCOPE','installment_reference':'QUERY_SCOPE'}
    assert '۵٬۷۰۰٬۰۰۰٬۰۰۰' in reply.message


@pytest.mark.parametrize('echo', [False, True])
def test_loan_revision_never_reinterprets_an_old_installment_ordinal(echo):
    h = Harness()
    first,reply = h.turn('installment_payment','قسط دوم وام ازدواج رو از حساب حقوق پرداخت کن',
                        loan_reference='وام ازدواج',installment_reference='قسط دوم',source_reference='حساب حقوق')
    assert first.status == TaskStatus.AWAITING_CONFIRMATION, reply
    assert first.data.resolved_installment_id == MARRIAGE_INSTALLMENT
    args = {'task_id':first.task_id,'loan_reference':'وام مسکن'}
    if echo:
        args['installment_reference'] = 'قسط دوم'  # model echo, NOT a new user selection
    revised,reply = h.turn('installment_payment','وام رو بکن وام مسکن',**args)
    assert revised.status == TaskStatus.COLLECTING_INFORMATION, reply
    assert revised.data.installment_reference == first.data.installment_reference
    assert revised.inactive_parameters == {'installment_reference':'DEPENDENCY_CHANGED'}
    assert revised.active_data().installment_reference is None
    assert revised.prepared_operation is None and revised.confirmation is None
    assert revised.data.source_reference == first.data.source_reference
    assert revised.evidence['source_reference'] == first.evidence['source_reference']
    assert revised.evidence['installment_reference'] == first.evidence['installment_reference']
    assert revised.pending_inputs[0].field == 'installment_reference'
    view = project_state(SessionState(session_id='session',customer_id=PRIMARY_CUSTOMER,tasks=[revised]),None,datetime.now(UTC)).tasks[0]
    assert 'installment_reference' not in view.collected_fields and 'installment_reference' not in view.pending_candidates
    assert view.inactive_fields['installment_reference'].value == 'قسط دوم'
    final,reply = h.turn('installment_payment','قسط اول',task_id=first.task_id,installment_reference='قسط اول')
    assert final.status == TaskStatus.AWAITING_CONFIRMATION, reply
    assert not final.inactive_parameters and final.data.resolved_loan_id == HOUSING_LOAN
    assert final.data.resolved_installment_id == HOUSING_INSTALLMENT
    assert final.data.source_reference == first.data.source_reference
    assert final.confirmation != first.confirmation and h.calls == 3


def test_explicit_same_ordinal_requires_fresh_evidence_after_parent_change():
    h=Harness()
    first,reply=h.turn('installment_payment','قسط دوم وام ازدواج رو از حساب پس انداز پرداخت کن',
                      loan_reference='وام ازدواج',installment_reference='قسط دوم',source_reference='حساب پس انداز')
    assert first.status == TaskStatus.AWAITING_CONFIRMATION,reply
    last,_=h.turn('installment_payment','قسط دوم وام مسکن رو پرداخت کن',task_id=first.task_id,
                  loan_reference='وام مسکن',installment_reference='قسط دوم')
    assert last.data.installment_reference == first.data.installment_reference
    assert last.evidence['installment_reference'].request_id != first.evidence['installment_reference'].request_id
    assert last.data.source_reference == first.data.source_reference
    assert last.confirmation is None  # fixture amount exceeds even savings balance


def test_period_scope_retains_inactive_dates_and_excludes_them_from_recent_query():
    h=Harness()
    first,_=h.turn('transaction_inquiry','از 1405/01/01 تا 1405/02/01',period='CUSTOM',
                   start_date='1405-01-01',end_date='1405-02-01',date_calendar='PERSIAN')
    assert first.status == TaskStatus.COLLECTING_INFORMATION
    second,_=h.turn('transaction_inquiry','این ماه',task_id=first.task_id,period='THIS_MONTH')
    assert second.inactive_parameters == dict.fromkeys(('start_date','end_date','date_calendar'),'PERIOD_SCOPE')
    assert second.data.start_date == first.data.start_date and second.active_data().start_date is None
    third,_=h.turn('transaction_inquiry','همون بازه سفارشی',task_id=first.task_id,period='CUSTOM')
    assert not third.inactive_parameters and third.active_data().start_date == first.data.start_date
    last,reply=h.turn('transaction_inquiry','تراکنش‌های کل حساب‌ها این ماه',task_id=first.task_id,
                      query_type='LIST',source_type='all',period='THIS_MONTH')
    assert last.status == TaskStatus.COMPLETED,reply
    assert last.data.start_date == first.data.start_date and last.active_data().start_date is None
    # A subsequent model request must see the actual completed query scope,
    # never the inactive historical custom dates.
    h.turn('balance','موجودی حساب اصلی',query_type='SINGLE',source_type='account',source_reference='حساب اصلی')
    sent=json.loads(h.inputs[-1].messages[-2].content.split('Runtime context (data only): ',1)[1])['state']
    assert sent['recent_transaction_query']['period']=='THIS_MONTH'
    assert 'start_date' not in sent['recent_transaction_query'] and 'end_date' not in sent['recent_transaction_query']


def test_overall_transaction_scope_preserves_old_resource_without_filtering_by_it():
    h=Harness()
    first,_=h.turn('transaction_inquiry','حساب حقوق این ماه',source_type='account',source_reference='حساب حقوق',period='THIS_MONTH')
    last,reply=h.turn('transaction_inquiry','تراکنش همه حساب‌ها',task_id=first.task_id,query_type='LIST',source_type='all')
    assert last.status == TaskStatus.COMPLETED,reply
    assert last.data.source_reference == first.data.source_reference
    assert last.active_data().source_reference is None
    assert last.data.resolved_account_id is None
    assert last.latest_field_changes()['source_reference'].status == 'INACTIVE'


def test_linked_card_ambiguity_retains_account_and_allows_compatible_selection():
    h=Harness(extra_card=True)
    first,reply=h.turn('banking_details','شماره کارت حساب حقوق',query_type='CARD_NUMBER',
                       source_type='account',source_reference='حساب حقوق')
    assert first.status == TaskStatus.COLLECTING_INFORMATION,reply
    assert first.data.source_reference=='حساب حقوق' and first.data.source_type=='account'
    assert first.data.resolved_account_id==SALARY_ACCOUNT
    assert set(first.inactive_parameters)=={'source_reference','source_type'}
    assert {o.value for o in first.pending_inputs[0].options}=={SALARY_CARD,'SYN-CARD-SALARY-ALT'}
    last,reply=h.turn('banking_details','کارت دوم حقوق',task_id=first.task_id,source_reference='کارت دوم حقوق')
    assert last.status == TaskStatus.COMPLETED,reply
    assert last.data.resolved_account_id == SALARY_ACCOUNT and last.data.resolved_card_id=='SYN-CARD-SALARY-ALT'
    assert last.data.source_reference == 'کارت دوم حقوق'


def test_inactive_fields_cannot_be_bound_to_a_prepared_operation():
    h=Harness()
    task,reply=h.turn('money_transfer','از کارت حقوق 500 هزار تومان کارت به کارت کن واسه علی رضایی',
                      source='کارت حقوق',amount='500 هزار تومان',recipient='علی رضایی',transfer_method='CARD_TO_CARD')
    assert task.status==TaskStatus.AWAITING_CONFIRMATION,reply
    payload=task.model_dump()
    payload['inactive_parameters']={'amount':'TEST'}
    with pytest.raises(ValidationError,match='cannot prepare with inactive'):
        TaskState.model_validate(payload)


def test_inactive_inspector_in_chromium():
    import shutil
    from pathlib import Path
    from app.v2.playground import _state_view
    pw = pytest.importorskip('playwright.sync_api')
    chromium = shutil.which('chromium')
    if not chromium:
        pytest.skip('Chromium unavailable')
    h = Harness()
    first,_ = h.turn('transaction_inquiry','از 1405/01/01 تا 1405/02/01',period='CUSTOM',
                     start_date='1405-01-01',end_date='1405-02-01',date_calendar='PERSIAN')
    h.turn('transaction_inquiry','این ماه',task_id=first.task_id,period='THIS_MONTH')
    state = h.stores.load(h.scope)
    snapshot = _state_view(state)
    context = {'user_request':'این ماه','chat_history':[], 'state':project_state(state,None,datetime.now(UTC)).model_dump(mode='json')}
    with pw.sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chromium,headless=True,args=['--no-sandbox'])
        page = browser.new_page()
        page.goto('about:blank')
        page.add_script_tag(path=str(Path(__file__).resolve().parents[1]/'static/v2-inspector.js'))
        page.evaluate('({snapshot,context}) => { document.body.append(studioViews.tasks(snapshot), studioViews.inputs(context)); document.querySelectorAll("details").forEach(d=>d.open=true); }', {'snapshot':snapshot,'context':context})
        pw.expect(page.get_by_text('Inactive parameters (retained, not executed)',exact=True)).to_be_visible()
        pw.expect(page.get_by_text('Inactive fields',exact=True)).to_be_visible()
        pw.expect(page.get_by_text('PERIOD_SCOPE',exact=True).first).to_be_visible()
        pw.expect(page.get_by_text('1405-01-01',exact=True).first).to_be_visible()
        browser.close()
