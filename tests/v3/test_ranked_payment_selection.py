import pytest
from app.v3.application.workflows.routing import RankedInstallments, InstallmentRequest, resolve_installment
from app.v3.application.workflows.ranked_installments import resolve, selection_view, select
from app.v3.domain.financial.transfer_slots import ground_transfer
from app.v3.domain.financial.contracts import TransferRequest, Plan, Revision
from app.v3.domain.financial.rules import directory
from test_m17_installment_funding import seed_bank


def test_ambiguous_toman():
    req=ground_transfer(TransferRequest(kind='financial_transfer_request',amount=5,unit='TOMAN'),'5 تومن بزن به کارت علی')
    assert req.scale=='AMBIGUOUS'
    assert 'scale' in Plan(kind='TRANSFER',amount=req.amount,unit=req.unit,scale=req.scale).missing()


def test_ranked_selection():
    _,ctx,bank=seed_bank()
    rows=directory(bank['data'],bank['workflow_data'],ctx.customer_id)
    card=next(c for c in rows['cards'] if c['status']=='ACTIVE')
    req=RankedInstallments(source_alias=card['alias'],count=3)
    first,tail=resolve(req,bank,ctx.customer_id)
    assert first.source_account_id==card['account_id']
    assert resolve_installment(InstallmentRequest(source_alias=card['alias']),bank,ctx.customer_id).source_account_id==card['account_id']
    row={'plan':first.model_dump(),'sequence_tail':tail}
    view=selection_view(row,bank,ctx.customer_id)
    amounts=[o['amount_rial'] for o in view['options']]
    assert amounts==sorted(amounts) and len(amounts)==3
    with pytest.raises(ValueError): select(row,bank,ctx.customer_id,{'ranked_selection':['unknown']})
    with pytest.raises(ValueError): select(row,bank,ctx.customer_id,{'ranked_selection':[view['options'][0]['id']]*2})
    account=next(a for a in bank['data']['accounts']['items'] if a['account_id']==first.source_account_id)
    account.update(balance_rial=0,balance_toman=0)
    total=sum(a['balance_rial'] for a in bank['data']['accounts']['items'])
    bank['data']['accounts']['summary'].update(total_balance_rial=total,total_balance_toman=total//10)
    with pytest.raises(ValueError): select(row,bank,ctx.customer_id,{'ranked_selection':[view['options'][0]['id']]})
