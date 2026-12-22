"""M16 follow-up: synthetic OTP boundary and deterministic Persian date display."""
import asyncio
import json
from datetime import date, datetime, timedelta, timezone
import pytest
from pydantic import ValidationError
from app.v3.domain.calendar import jalali_display
from app.v3.application.workflows import mock_otp
from app.v3.domain.financial.contracts import Confirm, OtpRequest, TransferRequest
from app.v3.application.workflows.proposals import parse_proposal
from app.v3.application.workflows.transfers import resolve_transfer
from app.v3.domain.financial.rules import apply, quote, CONFIRM_PERMISSION
from app.v3.infrastructure.llm.provider import Reply, ProviderError
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry
from app.v3.application.banking.fixtures import MockBankingReader
from app.v3.domain.queries.fixture_view import semantic_view
from app.v3.application.observability.evaluation import redact
from test_m11_financial_workflows import fixture, transfer, DAY
from test_m03_agent import Scripted
from test_m16_workflow_first import CFG


@pytest.mark.parametrize('iso,expected',[
    ('2024-03-19','۱۴۰۲/۱۲/۲۹'),('2024-03-20','۱۴۰۳/۰۱/۰۱'),
    ('2025-03-20','۱۴۰۳/۱۲/۳۰'),('2025-03-21','۱۴۰۴/۰۱/۰۱'),
    ('2026-12-08','۱۴۰۵/۰۹/۱۷'),('2026-12-09','۱۴۰۵/۰۹/۱۸')])
def test_jalali_dates(iso,expected):
    assert jalali_display(iso)==expected


def test_otp_is_bound_expires_and_locks(monkeypatch):
    stamp=datetime(2026,12,9,tzinfo=timezone.utc)
    code,hashed,expiry=mock_otp.issue('a'*32,stamp+timedelta(minutes=10),stamp)
    assert code=='1234' and len(hashed)==64 and expiry==stamp+timedelta(minutes=2)
    row={'challenge':'a'*32,'otp_digest':hashed,'otp_expires_at':expiry,'otp_attempts':0}
    assert mock_otp.check(row,code,stamp) is None
    assert mock_otp.check(row,'1235',stamp)=='OTP_INVALID'
    assert mock_otp.check({**row,'challenge':'b'*32},code,stamp)=='OTP_INVALID'
    assert mock_otp.check(row,code,expiry)=='OTP_EXPIRED'
    assert mock_otp.check({**row,'otp_attempts':5},code,stamp)=='OTP_LOCKED'
    assert mock_otp.check({},code,stamp)=='OTP_NOT_ISSUED'
    assert mock_otp.issue('a'*32,stamp+timedelta(seconds=10),stamp)[2]==stamp+timedelta(seconds=10)
    assert redact({'otp':code,'demo_code':code,'otp_digest':hashed,'ok':True})=={'ok':True}


def test_confirmation_requires_four_digit_code():
    body=dict(client_event_id='event',expected_version=1,revision=0,digest='a'*64,challenge='b'*32,action='CONFIRM_MOCK')
    for value in (None,123456,'12345','１２３４５６','abcdef'):
        with pytest.raises(ValidationError):Confirm(**body,otp=value)
    with pytest.raises(ValidationError):Confirm(**body)
    assert Confirm(**body,otp='1234').otp=='1234'


def test_resolve_transfer_and_book_two_legs_without_model():
    _,ctx,s=fixture();bank={'data':s,'workflow_data':{}}
    proposal=TransferRequest(kind='financial_transfer_request',source_alias='حساب پس‌انداز',target_alias='حساب اصلی',amount=5_000_000,unit='TOMAN')
    plan=resolve_transfer(proposal,bank,ctx.customer_id)
    q,status=quote(plan,s,{},ctx.customer_id)
    assert status=='AWAITING_CONFIRMATION' and q['amount_rial']==50_000_000
    updated,meta,receipt=apply(plan,q,s,{},ctx.customer_id,'a'*32,DAY)
    _,rows=semantic_view(updated,ctx.customer_id,metadata=meta)
    new=rows['transactions'][:2]
    assert [(r['direction'],r['amount_toman'],r['category']) for r in new]==[('DEBIT',5_000_000,'TRANSFER'),('CREDIT',5_000_000,'TRANSFER')]
    assert updated['accounts']['summary']==s['accounts']['summary']
    assert updated['accounts']['items'][2]['balance_toman']==75_000_000
    assert updated['accounts']['items'][0]['balance_toman']==30_000_000
    assert receipt['executed_date']==DAY.isoformat()
    unknown=resolve_transfer(proposal.model_copy(update={'target_alias':'نام ناشناس'}),bank,ctx.customer_id)
    assert unknown.missing()==['destination']


def test_one_inference_name_transfer_proposal_no_authority():
    async def scenario():
        run,ctx,_=fixture();run=run.model_copy(update={'original_request':'از حساب پس انداز پنج میلیون تومان به حساب اصلی منتقل کن'})
        ctx=ctx.model_copy(update={'permissions':ctx.permissions-{'mock_banking.confirm'}})
        cfg=CFG.model_copy(update={'financial_workflows_enabled':True})
        raw=json.dumps({'kind':'financial_transfer_request','source_alias':'حساب پس انداز','target_alias':'حساب اصلی','amount':5_000_000,'unit':'TOMAN'})
        provider=Scripted(Reply(raw));events=[]
        async def record(k,p):events.append((k,p))
        from app.v3.application.contracts import ConversationState
        from app.v3.application.state.memory import MemorySession
        memory=MemorySession(ctx,run,ConversationState(**run.scope.model_dump(),active_run_ref=run.run_id))
        r=await execute(provider,cfg,run,[],record,ctx,banking_registry(MockBankingReader(DAY),settings=cfg),memory=memory,return_rendered=True,allow_interactions=True,allow_financial=True)
        assert isinstance(r.financial_plan,TransferRequest) and len(provider.requests)==1
        assert sum(k=='INFERENCE_STARTED' for k,_ in events)==1
        assert 'هنوز هیچ عملیات مالی انجام نشده' in r.content
        with pytest.raises(ProviderError):parse_proposal(raw,allowed=False,context=ctx,run=run)
    asyncio.run(scenario())


def test_latest_same_day_transactions_are_first_in_semantic_query():
    from app.v3.application.data_access.service import SemanticBankingService
    from app.v3.domain.queries.contracts import QueryArguments
    _,ctx,s=fixture();p=transfer(s,amount=5000);q,_=quote(p,s,{},ctx.customer_id)
    changed,metadata,_=apply(p,q,s,{},ctx.customer_id,'f'*32,DAY)
    class Reader:
        async def snapshot_with_metadata(self,context):return changed,metadata
        async def snapshot(self,context):return changed
    async def scenario():
        r=await SemanticBankingService(Reader()).query(ctx,QueryArguments(entity='transactions',fields=['date','amount_toman','direction','category'],limit=2))
        assert [(x['amount_toman'],x['direction'],x['category']) for x in r['items']]==[(5000,'DEBIT','TRANSFER'),(5000,'CREDIT','TRANSFER')]
    asyncio.run(scenario())


def test_schema_six_required_for_sequential_financial_runtime():
    from contextlib import asynccontextmanager
    from app.v3.composition.postgres import PostgresRepository
    from app.v3.application.ports.storage import StorageUnavailable
    class Cursor:
        def __init__(self,row):self.row=row
        async def fetchone(self):return self.row
    class Connection:
        def __init__(self,versions):self.versions=versions
        async def execute(self,sql,params=None):
            if 'array_agg' in sql:return Cursor({'versions':self.versions})
            assert 'to_regclass' in sql
            return Cursor({'present':len(params[0])})
    class Repo(PostgresRepository):
        versions=[1,2,3,4,5,6]
        @asynccontextmanager
        async def connection(self):yield Connection(self.versions)
    async def scenario():
        repo=Repo(CFG.model_copy(update={'financial_workflows_enabled':True}))
        await repo.health()
        repo.versions=[1,2,3,4,5]
        with pytest.raises(StorageUnavailable,match='SCHEMA_VERSION_MISMATCH'):await repo.health()
        repo.settings=repo.settings.model_copy(update={'financial_workflows_enabled':False})
        await repo.health()
    asyncio.run(scenario())
