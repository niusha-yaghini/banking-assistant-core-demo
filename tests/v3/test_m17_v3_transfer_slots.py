"""Regression: unit/scale, scoped cards, queued payment, no invented unit."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock
import pytest
from pydantic import ValidationError
from app.v3.application.contracts import ConversationState
from app.v3.domain.security.context import AccessDenied
from app.v3.domain.financial.contracts import Plan, TransferRequest, Revision
from app.v3.domain.financial.rules import quote, apply, directory, Rejected
from app.v3.application.workflows.routing import SequenceRequest, SequenceMember
from app.v3.composition.banking import local_workflow
from app.v3.application.workflows.service import resolve_queued_step
from app.v3.application.workflows.transfers import resolve_transfer, complete_card_slots
from app.v3.application.workflows.stateful import next_step, transfer_changes
from app.v3.domain.financial.transfer_slots import ground_transfer, matching_aliases
from app.v3.application.workflows.routing import TransferContinuation
from test_m11_financial_workflows import fixture, DAY, transfer
from test_m16_financial_routing import run, CONFIG
from test_m16_workflow_first import call
from test_m08_hybrid_context import Scenario, names
from app.v3.domain.queries.fixture_view import semantic_view

QUESTION='از حساب اصلیم دو میلیون به حساب پس اندازم منتقل کن و قسط ازدواجم رو هم بده'
BAD_ARGS={'steps':[{'kind':'TRANSFER','source_alias':'حساب اصلیم','target_alias':'حساب پس‌اندازم','amount':2_000_000,'unit':'IRR'}, {'kind':'PAY_INSTALLMENT','loan_alias':'وام ازدواجم'}]}


def change(plan, changes):
    return Plan.model_validate({**plan.model_dump(), **changes})


def test_actual_router_and_preparation_boundary_rejects_guessed_unit(monkeypatch):
    # Reproduce the observed symptom; trace redacts actual model parameters.
    # The injected model result is a regression fixture, not a recovered trace.
    provider=Scenario(call('prepare_sequence',BAD_ARGS))
    rendered,events=asyncio.run(run(provider,question=QUESTION))
    assert len(provider.requests)==1
    assert rendered.terminal_workflow=='prepare_sequence'
    r,ctx,seed=fixture();r=r.model_copy(update={'original_request':QUESTION})
    state=ConversationState(**r.scope.model_dump(),active_run_ref=r.run_id)
    bank={'data':seed,'workflow_data':{},'generation':1,'bank_revision':0}
    monkeypatch.setattr('app.v3.persistence.banking.load_bank',AsyncMock(return_value=bank))
    service=local_workflow(SimpleNamespace(settings=SimpleNamespace(financial_workflows_enabled=True)))
    # Keep real domain/prepare_for_run; only replace the database insert seam.
    service._create=AsyncMock(return_value={})
    asyncio.run(service.prepare_for_run(None,ctx,state,r,rendered.financial_plan))
    args=service._create.call_args.args;tail=service._create.call_args.kwargs['sequence_tail']
    p=args[4];base=deepcopy(seed)
    assert p.source_account_id==seed['accounts']['items'][0]['account_id']
    assert p.destination_account_id==seed['accounts']['items'][2]['account_id']
    assert p.unit is None and p.amount==2_000_000 and p.transfer_method=='UNSELECTED'
    assert next_step(p,seed,{},ctx.customer_id)['slot']=='unit'
    assert quote(p,seed,{},ctx.customer_id)[1]=='WAITING_INPUT'
    p=change(p,{'unit':'TOMAN'})
    assert next_step(p,seed,{},ctx.customer_id)['slot']=='transfer_method'
    assert quote(p,seed,{},ctx.customer_id)[1]=='WAITING_INPUT'
    p=change(p,{'transfer_method':'INTERNAL'})
    q,status=quote(p,seed,{},ctx.customer_id)
    assert status=='AWAITING_CONFIRMATION' and q['amount_rial']==20_000_000 and seed==base
    changed,meta,receipt=apply(p,q,seed,{},ctx.customer_id,'a'*32,DAY)
    assert changed['accounts']['items'][0]['balance_rial']==230_000_000
    assert changed['accounts']['items'][2]['balance_rial']==820_000_000
    second=resolve_queued_step(tail[0],{'plan':p.model_dump(),'status':'SUCCEEDED','receipt':receipt}, {'data':changed,'workflow_data':meta},ctx.customer_id)
    assert second.loan_id==seed['loans']['items'][0]['loan_id'] and second.installment_id is None
    choice=next_step(second,changed,meta,ctx.customer_id)
    assert choice['slot']=='installment_id' and len(choice['options'])==2
    chosen=next(o for o in choice['options'] if '30,000,000 ریال' in o['label'])
    second=change(second,chosen['changes'])
    choice=next_step(second,changed,meta,ctx.customer_id)
    assert choice['slot']=='source_account_id'
    assert any('230,000,000 ریال' in o['label'] for o in choice['options'])
    second=change(second,next(o['changes'] for o in choice['options'] if 'حقوق' in o['label']))
    q2,status=quote(second,changed,meta,ctx.customer_id);assert status=='AWAITING_CONFIRMATION'
    final,meta2,receipt2=apply(second,q2,changed,meta,ctx.customer_id,'b'*32,DAY)
    assert final['accounts']['items'][1]['balance_rial']==90_000_000
    assert next(i for i in final['installments']['items'] if i['installment_id']==second.installment_id)['status']=='PAID'
    assert final['loans']['items'][0]['remaining_debt_rial']==1_170_000_000
    assert final['transactions']['items'][0]['amount_rial']==30_000_000
    _,rows=semantic_view(final,ctx.customer_id,metadata=meta2)
    assert any(r['installment_id']==second.installment_id for r in rows['payment_records'])
    assert len(provider.requests)==1  # both operation domain paths did not invoke the model


@pytest.mark.parametrize('unit,expected', [('IRR',2_000_000),('TOMAN',20_000_000)])
def test_amount_scale_and_unit_are_independent(unit,expected):
    _,ctx,seed=fixture();bank={'data':seed,'workflow_data':{}}
    req=TransferRequest(kind='financial_transfer_request',source_alias='حساب اصلیم',target_alias='حساب پس اندازم',amount=2,scale='MILLION',amount_phrase='دو میلیون',unit='IRR')
    p=resolve_transfer(ground_transfer(req,QUESTION),bank,ctx.customer_id,require_method=True)
    assert p.unit is None and p.scale=='MILLION'
    p=change(p,{'unit':unit,'transfer_method':'INTERNAL'})
    assert quote(p,seed,{},ctx.customer_id)[0]['amount_rial']==expected


def test_amount_literal_with_missing_scale_and_conflicting_unit():
    req=TransferRequest(kind='financial_transfer_request',amount=2,unit='IRR')
    p=ground_transfer(req,'دو میلیون منتقل کن')
    assert p.scale=='MILLION' and p.unit is None
    p=ground_transfer(req,'دو میلیون تومان منتقل کن')
    assert p.unit is None # conflict with proposed IRR: ask, don't reinterpret silently
    p=ground_transfer(req.model_copy(update={'unit':'TOMAN'}),'دو میلیون تومان منتقل کن')
    assert p.unit=='TOMAN' and p.scale=='MILLION'
    p=ground_transfer(req.model_copy(update={'unit':'TOMAN'}),'دو میلیون منتقل کن و قسط سه میلیون تومان را بده')
    assert p.unit is None # unit from different amount is not reused


def test_missing_unit_precedes_even_unresolved_account():
    _,ctx,seed=fixture();p=Plan(kind='TRANSFER',amount=2,scale='MILLION',transfer_method='UNSELECTED')
    assert next_step(p,seed,{},ctx.customer_id)['slot']=='unit'
    p=change(p,{'unit':'IRR'});assert next_step(p,seed,{},ctx.customer_id)['slot']=='transfer_method'
    p=change(p,{'transfer_method':'INTERNAL'});assert next_step(p,seed,{},ctx.customer_id)['slot']=='source_account_id'


def test_cards_resolved_and_bound_to_scoped_accounts():
    _,ctx,seed=fixture();bank={'data':seed,'workflow_data':{}}
    p=resolve_transfer(TransferRequest(kind='financial_transfer_request',source_alias='کارت اصلیم',target_alias='کارت پس‌اندازم',amount=2,scale='MILLION',unit='IRR',transfer_method='CARD_TO_CARD'),bank,ctx.customer_id,require_method=True)
    cards=seed['cards']['items'];assert p.source_card_id==cards[0]['card_id'] and p.destination_card_id==cards[2]['card_id']
    q,status=quote(p,seed,{},ctx.customer_id);assert status=='AWAITING_CONFIRMATION' and q['transfer_method']=='CARD_TO_CARD'
    assert q['source_card_label']==cards[0]['alias'] and q['target_card_label']==cards[2]['alias']
    with pytest.raises(Rejected,match='INVALID_CARD_ACCOUNT'):quote(change(p,{'source_card_id':cards[1]['card_id']}),seed,{},ctx.customer_id)
    with pytest.raises(AccessDenied):quote(change(p,{'source_card_id':'foreign'}),seed,{},ctx.customer_id)
    r,_,_=apply(p,q,seed,{},ctx.customer_id,'c'*32,DAY);assert r['accounts']['items'][2]['balance_rial']==802_000_000
    unknown=change(p,{'transfer_method':'INTERBANK'});assert quote(unknown,seed,{},ctx.customer_id)[1]=='WAITING_INPUT'
    assert next(o for o in next_step(unknown,seed,{},ctx.customer_id)['options'] if o['changes']['transfer_method']=='INTERBANK')['disabled']


def test_card_method_auto_links_only_unique_active_cards():
    _,ctx,seed=fixture();bank={'data':seed,'workflow_data':{}}
    p=transfer(seed,transfer_method='CARD_TO_CARD')
    assert quote(p,seed,{},ctx.customer_id)[1]=='WAITING_INPUT'
    p=complete_card_slots(p,bank,ctx.customer_id)
    assert p.source_card_id and p.destination_card_id and quote(p,seed,{},ctx.customer_id)[1]=='AWAITING_CONFIRMATION'
    _,rows=semantic_view(seed,ctx.customer_id,metadata={'financial_enabled':True})
    assert [r['execution_enabled'] for r in rows['transfer_methods']]==[True,True,False]


def test_sequence_dependency_only_explicit_and_late():
    _,ctx,seed=fixture();bank={'data':seed,'workflow_data':{}}
    p=transfer(seed);q,_=quote(p,seed,{},ctx.customer_id)
    changed,meta,receipt=apply(p,q,seed,{},ctx.customer_id,'d'*32,DAY)
    inst=next(r for r in changed['installments']['items'] if r['status']=='UNPAID')
    next_plan=Plan(kind='PAY_INSTALLMENT',installment_id=inst['installment_id'])
    entry={'plan':next_plan.model_dump(),'source_from_previous':'DESTINATION'}
    row={'plan':p.model_dump(),'status':'SUCCEEDED','receipt':receipt}
    actual=resolve_queued_step(entry,row,{'data':changed,'workflow_data':meta},ctx.customer_id)
    assert actual.source_account_id==p.destination_account_id
    assert resolve_queued_step({**entry,'source_from_previous':None},row,bank,ctx.customer_id).source_account_id is None
    assert resolve_queued_step(entry,{**row,'status':'FAILED'},bank,ctx.customer_id).source_account_id is None
    assert resolve_queued_step(next_plan.model_dump(),row,bank,ctx.customer_id)==next_plan # old queue compatibility
    with pytest.raises(ValidationError):SequenceRequest(steps=[SequenceMember(kind='TRANSFER',source_from_previous='SOURCE'),SequenceMember(kind='PAY_INSTALLMENT')])


def test_continuation_cannot_guess_unit_and_keeps_other_slots():
    _,ctx,seed=fixture();bank={'data':seed,'workflow_data':{}}
    req=TransferContinuation(operation_id='draft',revision=0,unit='IRR',source_alias='حساب حقوقم')
    req=ground_transfer(req,'از حساب حقوقم',continuation=True)
    changes=transfer_changes(req,bank,ctx.customer_id)
    assert 'unit' not in changes and 'amount' not in changes
    assert changes['source_account_id']==seed['accounts']['items'][1]['account_id']
    req=TransferContinuation(operation_id='draft',revision=0,unit='TOMAN')
    assert transfer_changes(ground_transfer(req,'تومن',continuation=True),bank,ctx.customer_id)=={'unit':'TOMAN'}


def test_account_alias_collision_never_guesses():
    a=[{'alias':'حساب اصلی','id':1},{'alias':'حساب اصلیم','id':2}]
    assert len(matching_aliases(a,'حساب اصلیم'))==2
