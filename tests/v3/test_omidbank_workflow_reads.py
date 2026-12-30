import asyncio
from copy import deepcopy
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry
from app.v3.application.banking.fixtures import MockBankingReader
from app.v3.infrastructure.llm.provider import Reply
from test_m04_tools_graph import SETTINGS, DAY, banking_context, native
from test_m08_hybrid_context import Scenario

CFG=SETTINGS.model_copy(update={'banking_provider':'omidbank','tool_catalog_mode':'hybrid','workflow_first_enabled':True,'capture':True})

class RemoteReader:
    async def snapshot_with_metadata(self,ctx):
        data=await MockBankingReader(DAY).snapshot(ctx)
        for result in data.values(): result['source']='omidbank-simulator-v1'
        meta={'remote':True,'unavailable':['installments'],'unavailable_loans':[], 'available_balances':{r['account_id']:r['balance_rial'] for r in data['accounts']['items']},'transaction_categories':{r['transaction_id']:'UNKNOWN' for r in data['transactions']['items']}}
        return data,meta
    async def read(self,ctx,entity,**kwargs):
        data,_=await self.snapshot_with_metadata(ctx)
        return deepcopy(data[entity])


def test_remote_terminal_account_and_aggregate():
    async def run(name,args):
        run,ctx=banking_context(); events=[]
        async def record(k,p): events.append((k,p))
        caps=banking_registry(RemoteReader(),settings=CFG)
        assert 'card_details' in caps and 'installment_affordability' in caps
        provider=Scenario(Reply('',(native(name,args),)))
        result=await execute(provider,CFG,run,[],record,ctx,caps,return_rendered=True)
        assert result.terminal_workflow==name
        assert ('۱٬۱۷۰٬۰۰۰٬۰۰۰ ریال' if name=='account_overview' else '۱۱۷٬۰۰۰٬۰۰۰ تومان') in result.content
        assert len(provider.requests)==1
    asyncio.run(run('account_overview',{'presentation':'metric'}))
    asyncio.run(run('aggregate_and_present',{'entity':'accounts','operation':'SUM','field':'balance_toman'}))


def test_financial_contracts_are_not_read_client_operations():
    import pytest
    from app.v3.infrastructure.omidbank.financial_contracts import validate_payload
    from app.v3.infrastructure.omidbank.client import OPS
    assert 'transfer_to_own' not in OPS and 'pay_installment' not in OPS
    with pytest.raises(ValueError,match='INVALID_FINANCIAL_PAYLOAD'):
        validate_payload('transfer_to_own',{'amount':1000})


def test_completed_payment_dates_require_remote_evidence():
    import pytest
    from app.v3.domain.queries.contracts import QueryArguments
    from app.v3.application.data_access.service import SemanticBankingService
    from app.v3.application.ports.storage import StorageUnavailable

    class Completed(RemoteReader):
        recorded=False

        async def snapshot_with_metadata(self,ctx):
            data,meta=await super().snapshot_with_metadata(ctx)
            meta['unavailable']=[]
            paid=[i for i in data['installments']['items'] if i['status']=='PAID']
            assert paid
            if self.recorded:
                meta['payment_dates']={i['installment_id']:'2024-01-03' for i in paid}
            return data,meta

    async def scenario():
        _,ctx=banking_context()
        reader=Completed()
        service=SemanticBankingService(reader,settings=CFG)
        args=QueryArguments(entity='payment_records',include=['installment'])
        with pytest.raises(StorageUnavailable,match='OMIDBANK_ENTITY_UNAVAILABLE'):
            await service.query(ctx,args)
        reader.recorded=True
        result=await service.query(ctx,args)
        assert result['items'] and all(i['paid_date']=='2024-01-03' for i in result['items'])
    asyncio.run(scenario())
