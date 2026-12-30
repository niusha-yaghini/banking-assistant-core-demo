import asyncio
from datetime import date
import pytest
from app.v3.domain.calendar import resolve_period
from app.v3.domain.queries.contracts import SemanticPeriod, QueryArguments
from app.v3.application.data_access.tool_arguments import normalize_query_arguments
from app.v3.application.agent.repair_constraints import constraints, enforce
from app.v3.application.agent.tool_validation import CallEnvelopeError
from app.v3.application.computation.contracts import AnalysisArguments
from app.v3.application.computation.engine import analyze_rows
from app.v3.domain.queries.fixture_view import semantic_view
from test_m05_semantic_queries import setup

PERIOD={'kind':'CURRENT_MONTH'}
FILTER={'field':'status','op':'IN','value':['UNPAID','OVERDUE']}
Q={'entity':'installments','period':PERIOD,'filter':FILTER}

def call(q): return [{'function':{'name':'query_and_present','arguments':q}}]

def test_calendar_full_month_and_history():
    p=SemanticPeriod(**PERIOD); anchor=date(2026,12,13)
    assert resolve_period(p,anchor,full_current=True)==(date(2026,11,22),date(2026,12,21))
    assert resolve_period(p,anchor)[1]==anchor
    assert resolve_period(SemanticPeriod(kind='NEXT_MONTH'),anchor)==(date(2026,12,22),date(2027,1,20))

@pytest.mark.parametrize('entity,field',[('installments','due_date'),('payment_records','paid_date')])
def test_temporal_query_and_analysis(entity,field):
    async def run():
        _,ctx,reader,service=setup()
        day,rows=semantic_view(await reader.snapshot(ctx),ctx.customer_id)
        q=QueryArguments(entity=entity,period=PERIOD,fields=[field,'amount_rial'],**({'filter':FILTER} if entity=='installments' else {}))
        lo,hi=resolve_period(q.period,day,full_current=entity=='installments')
        expected=[r for r in rows[entity] if r[field] and lo.isoformat()<=r[field]<=hi.isoformat() and (entity!='installments' or r['status'] in FILTER['value'])]
        result=await service.query(ctx,q)
        assert result['page']['total_matches']==len(expected)
        assert result['coverage']['effective']=={'from':lo.isoformat(),'to':hi.isoformat()}
        _,day,matched,_,order,coverage=await service.analysis_rows(ctx,q)
        assert len(matched)==len(expected)
        for op in ('COUNT','SUM'):
            args=AnalysisArguments(query=q,operation=op,**({'field':'amount_rial'} if op=='SUM' else {}))
            result=analyze_rows(matched,args,day,order,coverage)
            assert result['input_count']==len(expected)
    asyncio.run(run())

def test_enum_singleton_and_bad_multi_value():
    q=normalize_query_arguments({**Q,'filter':{**FILTER,'value':'UNPAID'}},[])
    assert QueryArguments.model_validate(q).filter.value==['OUTSTANDING']
    with pytest.raises(Exception): normalize_query_arguments({**Q,'filter':{**FILTER,'value':'UNPAID,OVERDUE'}},[])

def test_repair_cannot_drop_period_or_filter():
    old=constraints(call(Q))
    enforce(old,call(Q))
    for key in ('period','filter'):
        with pytest.raises(CallEnvelopeError): enforce(old,call({k:v for k,v in Q.items() if k!=key}))

def test_remote_undated_coverage_survives_count_and_sum():
    from test_omidbank_workflow_reads import RemoteReader
    from test_m04_tools_graph import banking_context
    from app.v3.application.data_access.service import SemanticBankingService
    class Reader(RemoteReader):
        async def snapshot_with_metadata(self,ctx):
            data,meta=await super().snapshot_with_metadata(ctx)
            meta['unavailable']=[]
            row=next(i for i in data['installments']['items'] if i['status']=='UNPAID')
            row['due_date']=None
            return data,meta
    async def run():
        _,ctx=banking_context(); service=SemanticBankingService(Reader())
        q=QueryArguments.model_validate(Q)
        result=await service.query(ctx,q)
        assert result['coverage']['undated_count']==1 and not result['coverage']['complete']
        _,day,rows,_,order,coverage=await service.analysis_rows(ctx,q)
        result=analyze_rows(rows,AnalysisArguments(query=q,operation='COUNT'),day,order,coverage)
        assert not result['complete'] and result['evidence'][0]['undated_count']==1
    asyncio.run(run())
