"""Only isolated test identities, stubbed bank traffic and the dedicated test DB."""
import asyncio
import json
from datetime import timedelta
from uuid import uuid4

import pytest
from app.v3.infrastructure.omidbank.client import Client
from app.v3.infrastructure.omidbank.financial_client import FinancialClient, OutcomeUnknown
from app.v3.infrastructure.omidbank.identity import owner
from app.v3.infrastructure.omidbank.reader import OmidBankReader
from app.v3.infrastructure.omidbank.receipt_lookup import lookup_receipt
from app.v3.composition.banking import local_transactions
from app.v3.application.banking.fixtures import make_snapshot
from app.v3.infrastructure.settings import V3Settings
from app.v3.composition.foundation import build_conversations
from app.v3.application.ports.storage import StorageUnavailable, VersionConflict
from app.v3.composition.postgres import PostgresRepository
from app.v3.storage.migrate import migrate
from app.v3.domain.financial.contracts import Plan, Prepare, Revision, OtpRequest, RemoteConfirm, BatchPlan, BatchMember
from app.v3.domain.financial.rules import digest
from test_m02_postgres_integration import settings, now, run, make_chat
from types import SimpleNamespace


def config(database_url):
    identity = dict(username='demo2', password=uuid4().hex, national_code=uuid4().hex,
                    mobile_number='synthetic', display_name='Demo')
    return V3Settings(enabled=True, storage_enabled=True, agent_enabled=True,
        intelligence_provider='mock', database_url=database_url, banking_provider='omidbank',
        omidbank_base_url='http://127.0.0.1:1', omidbank_api_key=uuid4().hex,
        omidbank_demo_users=json.dumps([identity]), mock_banking_enabled=True,
        workflow_first_enabled=True, tool_catalog_mode='hybrid', financial_workflows_enabled=True), identity


def test_local_effects_unavailable_and_otp_repr():
    cfg, _ = config('postgresql://localhost/unused')
    with pytest.raises(StorageUnavailable):
        local_transactions(PostgresRepository(cfg))
    body = RemoteConfirm(action='CONFIRM_OMIDBANK', revision=1, expected_version=1,
        client_event_id='event', challenge='a'*32, digest='b'*64, otp='839214', cvv2='721')
    assert body.otp not in repr(body) and body.cvv2 not in repr(body)


class BankDouble:
    def __init__(self):
        self.sent = []
        self.proof = 'SUCCEEDED'
        self.low = False
        self.issued = None

    async def snapshot(self, context, *, private=None):
        if private is None:
            private={}
        data = make_snapshot(context, now().date())
        for entity in data.values():
            entity['source'] = 'omidbank-simulator-v1'
        accounts = data['accounts']['items']
        private['accounts'] = {a['account_id']: {'depositNumber': str(111111 + n),
            'depositState':'OPEN','availableBalance':a['balance_rial']} for n,a in enumerate(accounts)}
        private['cards'] = {c['card_id']:{'cardNumber':str(1111111111111111+n)}
                            for n,c in enumerate(data['cards']['items'])}
        private['guards'] = {i['installment_id']:{'mode':'EXACT_TARGET','loan_number':'SYN',
            'installment_id':i['installment_id'],'amount_irr':i['amount_rial']} for i in data['installments']['items']}
        limits = [{'transferType':n,'minTransfer':1,'maxTransfer':10**10,
                   'transferLimitToday':10**10,'transferLimitMonthly':10**10} for n in (1,2,3,4,6,7)]
        return data, dict(remote=True,unavailable=[],limits={a['account_id']:limits for a in accounts},
            positions={i:pos for pos,i in enumerate(private['guards'],1)},
            available_balances={a['account_id']:0 if self.low else a['balance_rial'] for a in accounts},
            transaction_categories={t['transaction_id']:'UNKNOWN' for t in data['transactions']['items']})

    async def call(self, operation, payload, **kwargs):
        if operation=='validate_smart_transfer':
            dst=payload['destinationNumber']
            return dict(mySelf=dst in ('111111','111112','111113'),destinationCardInfo='Demo',
                receiverDepositNumber=dst,receiverFirstName='Demo',receiverLastName='Test',receiverCardNumber=dst,receiverIbanNumber=dst,
                items=[dict(transferType=n,wage=0,isActive=True) for n in (1,2,3,4,6,7)])
        if operation=='transfer_to_other_step1':
            return dict(payload,transactionTransferId=14,recieverName='Demo',recieverLastName='Test')
        if operation in ('transfer_to_other_step2','paya','satna','pol'):
            return {'tracker':'synthetic'}
        if operation=='inquiry_destination_card':
            return dict(destinationCardInfo='Demo',referenceNumber='ref')
        if operation=='get_withdraw_payment_token':
            return dict(amount=payload['amount'],serviceId=7,transactionToken='synthetic')
        if operation=='send_harim_otp':
            return None
        self.sent.append((operation, kwargs['tracking'], kwargs['guard'], payload.get('amount',1000)))
        raise OutcomeUnknown()  # simulate committed debit, lost HTTP response

    async def extension(self, name, fields):
        assert name=='operations/status'
        op, tracking, guard, amount=self.sent[-1]
        assert fields==tracking
        return dict(found=True,proof_id='evidence',record_revision=1,bank_operation=op,
                    outcome=self.proof, effect_committed=self.proof=='SUCCEEDED',provider_ref='71',
                    allocation_evidence=dict(guard_digest=digest(guard),amount_irr=amount,currency='IRR',
                                             outstanding_after_irr=0))

    def install(self, monkeypatch):
        async def login(client):
            client.headers['Authorization']=uuid4().hex
            return client

        async def invoke(client, operation, payload, **kwargs):
            if operation in ('transfer_to_other_step2','send_harim_otp','paya','satna','pol'):
                self.issued = client.headers['Authorization']
            if operation in ('transfer_to_other_step3','card_transfer','approve_paya','approve_satna','approve_pol'):
                assert self.issued==client.headers['Authorization']
            from app.v3.infrastructure.omidbank.financial_contracts import validate_payload
            validate_payload(operation,payload)
            return await self.call(operation,payload,**kwargs)

        async def detail(client,name,payload):
            assert name=='get_transaction_detail' and payload=={'transactionId':71}
            values=dict(transactionId='71',amount=self.sent[-1][-1],success=True,dateTime=now().isoformat())
            return {'items':[dict(key=k,value=v) for k,v in values.items()]}

        monkeypatch.setattr(Client,'__aenter__',login)
        monkeypatch.setattr(Client,'call',detail)
        monkeypatch.setattr(Client,'extension',self.extension)
        monkeypatch.setattr(FinancialClient,'financial_call',invoke)
        monkeypatch.setattr(OmidBankReader,'snapshot_with_metadata',self.snapshot)


async def setup(settings, monkeypatch):
    cfg, identity = config(settings.database_url)
    await migrate(cfg)
    repo=PostgresRepository(cfg)
    bank=BankDouble()
    bank.install(monkeypatch)
    token=await repo.issue_bank_identity(owner(identity),now()+timedelta(days=1))
    session=await build_conversations(cfg,repo).identify(token)
    _, ctx=await make_chat(repo,session)
    service=repo.workflow
    options=await service.options(ctx)
    return service, ctx, options, bank


def binding(op):
    return {k:op[k] for k in ('revision','expected_version','challenge','digest')}


def confirm(op, **extra):
    return RemoteConfirm(**binding(op),client_event_id=uuid4().hex,action='CONFIRM_OMIDBANK',**extra)


def test_dashboard_transfer_draft_to_confirmation_without_dispatch(settings,monkeypatch):
    async def scenario():
        service,ctx,opts,bank=await setup(settings,monkeypatch)
        op=await service.prepare(ctx,Prepare(expected_version=0,client_event_id='start',
            plan=Plan(kind='TRANSFER',transfer_method='UNSELECTED')))
        for slot in ('amount','transfer_method','destination','source_account_id'):
            assert not op['confirmable'] and op['next_step']['slot']==slot
            step=op['next_step']
            if slot=='amount':
                changes={'amount':12500,'unit':'TOMAN','scale':None}
            else:
                changes=next(o['changes'] for o in step['options'] if not o.get('disabled'))
            op=await service.change(ctx,op['operation_id'],Revision(client_event_id=uuid4().hex,
                expected_version=op['expected_version'],revision=op['revision'],changes=changes),'REVISE')
        assert op['status']=='AWAITING_CONFIRMATION' and op['confirmable']
        assert op['quote']['amount_rial']==125000 and not bank.sent
    run(scenario())


def test_durable_unknown_duplicate_restart_then_dependency(settings,monkeypatch):
    async def scenario():
        service,ctx,opts,bank=await setup(settings,monkeypatch)
        src,dest=[a['account_id'] for a in opts['accounts'][:2]]
        transfer=Plan(kind='TRANSFER',source_account_id=src,destination_account_id=dest,
                      amount=1000,unit='IRR',transfer_method='INTERNAL')
        payment=Plan(kind='PAY_INSTALLMENT',source_account_id=dest,
                     installment_id=next(i['installment_id'] for i in opts['installments'] if i['status']!='PAID'))
        group=BatchPlan(kind='BATCH',members=[BatchMember(plan=transfer),BatchMember(plan=payment)])
        op=await service.prepare(ctx,Prepare(expected_version=0,client_event_id='prepare',plan=group))
        key=op['operation_id']
        assert op['otp_status']=='NOT_REQUIRED'
        bank.low=True
        stale=await service.change(ctx,key,confirm(op),'CONFIRM')
        assert not stale['confirmable'] and stale['error_code']=='REQUOTE_REQUIRED'
        assert not bank.sent
        bank.low=False
        with pytest.raises(VersionConflict):
            await service.change(ctx,key,confirm(op),'CONFIRM')
        op=await service.change(ctx,key,Revision(expected_version=stale['expected_version'],
            revision=stale['revision'],client_event_id=uuid4().hex,changes={}), 'REVISE')
        bank.proof='UNKNOWN'
        body=confirm(op)
        first=await service.change(ctx,key,body,'CONFIRM')
        assert first['status']=='UNKNOWN' and not first.get('next_operation_id')
        read_only_repo = PostgresRepository(service.repo.settings.model_copy(update={'financial_workflows_enabled': False}))
        with pytest.raises(VersionConflict, match='RECONCILIATION_REQUIRED'):
            await read_only_repo.delete(ctx, first['expected_version'])
        service=PostgresRepository(service.repo.settings).workflow
        assert (await service.change(ctx,key,body,'CONFIRM'))['status']=='UNKNOWN'
        with pytest.raises(VersionConflict):
            await service.change(ctx,key,confirm(op),'CONFIRM')
        assert len(bank.sent)==1
        bank.proof='SUCCEEDED'
        result=await service.get(ctx,key)
        assert result['status']=='SUCCEEDED' and result['receipt']['transaction_id']=='71'
        second=await service.get(ctx,result['next_operation_id'])
        assert second['plan']['source_account_id']==dest and second['confirmable']
        body=confirm(second)
        async def submit():
            return await service.change(ctx,second['operation_id'],body,'CONFIRM')
        await asyncio.gather(submit(),submit())
        assert len(bank.sent)==2 and bank.sent[-1][2]['installment_id']==payment.installment_id
        assert (await service.get(ctx,second['operation_id']))['status']=='SUCCEEDED'
    run(scenario())


@pytest.mark.parametrize('method,rail,destination,operation',[
    ('INTERNAL',None,'5555555555555','transfer_to_other_step3'),
    ('CARD_TO_CARD',None,'5555555555555555','card_transfer'),
    *(('INTERBANK',r,'IR'+'5'*24,'approve_'+r.lower()) for r in ('PAYA','SATNA','POL'))])
def test_session_bound_otp_and_rejection(settings,monkeypatch,method,rail,destination,operation):
    async def scenario():
        service,ctx,opts,bank=await setup(settings,monkeypatch)
        src=opts['accounts'][0]['account_id']
        plan=Plan(kind='TRANSFER',source_account_id=src,amount=1000,unit='IRR',target_hint='Demo',
                  transfer_method=method,rail=rail)
        draft=await service.prepare(ctx,Prepare(expected_version=0,client_event_id='prepare',plan=plan))
        key=draft['operation_id']
        op=await service.change(ctx,key,Revision(expected_version=draft['expected_version'],revision=0,
            client_event_id='revise',changes={'destination_input':destination}),'REVISE')
        assert destination not in str(op) and op['otp_status']=='NOT_ISSUED'
        otp='839214'
        credentials=dict(cvv2='351',expire_year='09',expire_month='11') if method=='CARD_TO_CARD' else {}
        body=confirm(op,otp=otp,**credentials)
        with pytest.raises(VersionConflict):
            await service.change(ctx,key,body,'CONFIRM')
        await service.issue_otp(ctx,key,OtpRequest(**binding(op)))
        restarted=PostgresRepository(service.repo.settings).workflow
        assert (await restarted.get(ctx,key))['otp_status']=='EXPIRED'
        with pytest.raises(VersionConflict):
            await restarted.issue_otp(ctx,key,OtpRequest(**binding(op)))
        with pytest.raises(VersionConflict):
            await service.change(ctx.model_copy(update={'session_id':'another'}),key,body,'CONFIRM')
        assert not bank.sent
        bank.proof='REJECTED_FINAL'
        result=await service.change(ctx,key,body,'CONFIRM')
        assert result['status']=='FAILED' and bank.sent[0][0]==operation
        assert otp not in str(result) and destination not in str(result)
        assert (await service.change(ctx,key,body,'CONFIRM'))['status']=='FAILED'
        assert len(bank.sent)==1
    run(scenario())


def test_unbound_condition_is_preserved_and_false_stops_before_dispatch(settings,monkeypatch):
    from app.v3.application.workflows.conditional_transfer import ConditionalTransferRequest, resolve
    async def scenario():
        service,ctx,opts,bank=await setup(settings,monkeypatch)
        snapshot=await service.bank.load(None,ctx)
        plan=resolve(ConditionalTransferRequest(op='GT',threshold_phrase='ده میلیون تومن',
                     comparison_phrase='بیشتر از',amount_phrase='دو میلیون تومان'),
                     snapshot,ctx.customer_id,'اگه موجودیم بیشتر از ده میلیون تومنه، دو میلیون تومان منتقل کن.')
        assert plan.balance_condition.amount_rial==100_000_000 and not plan.source_account_id
        draft=await service.prepare(ctx,Prepare(expected_version=0,client_event_id='prepare',plan=plan))
        assert not draft['confirmable']
        assert draft['next_step']['slot']=='source_account_id'
        bank.low=True
        src=opts['accounts'][0]['account_id']
        result=await service.change(ctx,draft['operation_id'],Revision(expected_version=draft['expected_version'],
            revision=draft['revision'],client_event_id='select',changes={'source_account_id':src}), 'REVISE')
        assert result['status']=='FAILED' and result['goal_state']['condition']=='NOT_MET'
        assert result['plan']['balance_condition']['account_id']==src
        assert not result['confirmable'] and not bank.sent
    run(scenario())


def test_scoped_date_tie_excludes_other_installments_and_undated_rows(settings,monkeypatch):
    from app.v3.application.workflows.routing import resolve_installment, InstallmentRequest
    from app.v3.application.workflows.stateful import next_step
    async def scenario():
        service,ctx,_,bank=await setup(settings,monkeypatch)
        snapshot=await service.bank.load(None,ctx)
        data,meta=snapshot['data'],snapshot['workflow_data']
        unpaid=[i for i in data['installments']['items'] if i['status']!='PAID']
        for item,day in zip(unpaid,['2025-01-01','2025-01-01',None]):
            item['due_date']=day
        plan=resolve_installment(InstallmentRequest(selector='FIRST_UNPAID'),snapshot,ctx.customer_id)
        step=next_step(plan.model_dump(),data,meta,ctx.customer_id)
        assert not plan.installment_id and len(step['options'])==2
        assert {o['changes']['installment_id'] for o in step['options']}=={i['installment_id'] for i in unpaid[:2]}
        assert not bank.sent
    run(scenario())


def test_late_dispatch_acknowledgement_preserves_terminal_evidence(settings, monkeypatch):
    async def scenario():
        service, ctx, opts, bank = await setup(settings, monkeypatch)
        src, dest = [a['account_id'] for a in opts['accounts'][:2]]
        plan = Plan(kind='TRANSFER', source_account_id=src, destination_account_id=dest,
                    amount=1000, unit='IRR', transfer_method='INTERNAL')
        op = await service.prepare(ctx, Prepare(expected_version=0, client_event_id='prepare', plan=plan))
        key = (ctx.customer_id, ctx.conversation_id, op['operation_id'])
        bank.proof = 'UNKNOWN'
        await service.change(ctx, op['operation_id'], confirm(op), 'CONFIRM')
        tracking = bank.sent[0][1]
        # Exercise only the journal publication logic, never another bank debit.
        async def late_response(*args, **kwargs):
            return {'transactionId': '71'}
        client = SimpleNamespace(financial_call=late_response)
        await service.dispatch.send(ctx, tracking, client, 'transfer_to_own', {}, None)
        async def journal():
            async with service.repo.connection() as conn:
                return await (await conn.execute('''SELECT status,transaction_id FROM niusha_v3.remote_dispatch
                    WHERE customer_id=%s AND conversation_id=%s AND operation_id=%s''', key)).fetchone()
        assert await journal() == {'status': 'ACKNOWLEDGED', 'transaction_id': '71'}
        bank.proof = 'REJECTED_FINAL'
        assert (await service.get(ctx, op['operation_id']))['status'] == 'UNKNOWN'
        bank.proof = 'SUCCEEDED'
        assert (await service.get(ctx, op['operation_id']))['status'] == 'SUCCEEDED'
        await service.dispatch.send(ctx, tracking, client, 'transfer_to_own', {}, None)
        assert await journal() == {'status': 'SUCCEEDED', 'transaction_id': '71'}
        assert len(bank.sent) == 1
    run(scenario())


def test_dispatch_publication_sql_without_postgres():
    # SQLite exercises the conditional UPDATE predicates only; PostgreSQL
    # concurrency and transaction behavior are covered by the integration test.
    import sqlite3
    from contextlib import asynccontextmanager
    from app.v3.infrastructure.omidbank.dispatch import RemoteDispatch
    db = sqlite3.connect(':memory:')
    db.execute("ATTACH DATABASE ':memory:' AS niusha_v3")
    db.create_function('now', 0, lambda: 'now')
    db.execute('CREATE TABLE niusha_v3.remote_dispatch (customer_id text, conversation_id text, operation_id text, status text, transaction_id text, updated_at text)')
    db.execute("INSERT INTO niusha_v3.remote_dispatch VALUES ('c','chat','op','UNKNOWN',NULL,NULL)")
    class Connection:
        async def execute(self, sql, args):
            return db.execute(sql.replace('%s', '?'), args)
    @asynccontextmanager
    async def connection():
        yield Connection()
    from app.v3.persistence.financial_ledger import PostgresLedger
    dispatch = RemoteDispatch(SimpleNamespace(connection=connection), PostgresLedger())
    ctx = SimpleNamespace(customer_id='c', conversation_id='chat')
    async def ack(*args, **kwargs):
        return {'transactionId': '71'}
    async def lost(*args, **kwargs):
        raise OutcomeUnknown()
    async def publish(call):
        await dispatch.send(ctx, {'operation_ref':'op'}, SimpleNamespace(financial_call=call), 'transfer_to_own', {}, None)
    def state():
        return db.execute('SELECT status,transaction_id FROM niusha_v3.remote_dispatch').fetchone()
    async def scenario():
        await publish(ack)
        assert state() == ('ACKNOWLEDGED','71')
        await publish(lost)
        assert state() == ('ACKNOWLEDGED','71')
        db.execute("UPDATE niusha_v3.remote_dispatch SET status='SUCCEEDED'")
        await publish(ack)
        assert state() == ('SUCCEEDED','71')
        await publish(lost)
        assert state() == ('SUCCEEDED','71')
    try:
        run(scenario())
    finally:
        db.close()


def test_local_reader_rejects_remote_configuration_before_connection():
    from app.v3.persistence.banking import PostgresBankingReader
    cfg, _ = config('postgresql://localhost/unused')
    async def scenario():
        with pytest.raises(StorageUnavailable, match='BANKING_PROVIDER_MISMATCH'):
            await PostgresBankingReader(SimpleNamespace(settings=cfg)).snapshot_with_metadata(None)
    run(scenario())


def test_composition_shares_reader_and_workflow_only_within_one_store():
    from app.v3.composition.agent_runtime import AgentRuntime
    from app.v3.application.agent.registry import banking_registry

    settings, _ = config("postgresql://localhost/unused")
    first = PostgresRepository(settings)
    second = PostgresRepository(settings)
    agent = AgentRuntime(settings, first)
    assert agent.bank is first.banking.reader is first.workflow.bank.reader
    assert agent.financial is first.workflow
    assert second.workflow is not first.workflow
    assert second.workflow.bank is not first.workflow.bank
    assert second.banking.reader is not first.banking.reader
    with pytest.raises(StorageUnavailable, match="BANKING_PROVIDER_MISMATCH"):
        banking_registry(settings=settings)
    with pytest.raises(StorageUnavailable, match="BANKING_PROVIDER_MISMATCH"):
        AgentRuntime(settings, first, bank=second.banking.reader)
    read_only = PostgresRepository(settings.model_copy(update={"financial_workflows_enabled": False}))
    assert AgentRuntime(read_only.settings, read_only).financial is None
    with pytest.raises(StorageUnavailable):
        _ = read_only.workflow
