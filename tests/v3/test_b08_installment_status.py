import asyncio
import pytest
from pydantic import ValidationError
from app.v3.domain.queries.contracts import QueryArguments
from app.v3.application.data_access.tool_arguments import normalize_query_arguments
from app.v3.domain.queries.fixture_view import semantic_view
from app.v3.application.computation.contracts import AnalysisArguments
from app.v3.application.computation.engine import analyze_rows
from test_m05_semantic_queries import setup

@pytest.mark.parametrize('operand,expected',[('OUTSTANDING',{'UNPAID','OVERDUE'}),('UNPAID',{'UNPAID','OVERDUE'}),('NOT_OVERDUE',{'UNPAID'}),('OVERDUE',{'OVERDUE'}),('PAID',{'PAID'})])
def test_model_status_query_and_computation(operand,expected):
    async def run():
        _,ctx,reader,service=setup()
        _,rows=semantic_view(await reader.snapshot(ctx),ctx.customer_id)
        q=QueryArguments.model_validate(normalize_query_arguments({'entity':'installments','filter':{'field':'status','op':'EQ','value':operand}},[]))
        _,day,matched,_,order,coverage=await service.analysis_rows(ctx,q)
        assert len(matched)==sum(r['status'] in expected for r in rows['installments'])
        assert all(r['status'] in expected for r in matched)
        result=await service.query(ctx,q)
        assert all(r['status'] in expected for r in result['items'])
        result=analyze_rows(matched,AnalysisArguments(query=q,operation='SUM',field='amount_rial'),day,order,coverage)
        assert result['input_count']==len(matched)
    asyncio.run(run())

def test_period_group_and_raw_status():
    async def run():
        _,ctx,reader,service=setup()
        q=QueryArguments(entity='installments',period={'kind':'CURRENT_MONTH'},filter={'op':'AND','children':[{'field':'status','op':'IN','value':['OUTSTANDING']},{'field':'amount_rial','op':'GT','value':0}]})
        _,_,matched,_,_,coverage=await service.analysis_rows(ctx,q)
        _,rows=semantic_view(await reader.snapshot(ctx),ctx.customer_id)
        lo,hi=coverage['effective']['from'],coverage['effective']['to']
        assert len(matched)==sum(r['status'] in ('UNPAID','OVERDUE') and lo<=r['due_date']<=hi and r['amount_rial']>0 for r in rows['installments'])
        raw=QueryArguments(entity='installments',filter={'field':'status','op':'EQ','value':'UNPAID'})
        _,_,matched,_,_,_=await service.analysis_rows(ctx,raw)
        assert all(r['status']=='UNPAID' for r in matched)
    asyncio.run(run())

def test_alias_not_valid_for_other_entities():
    with pytest.raises(ValidationError):
        QueryArguments(entity='accounts',filter={'field':'status','op':'EQ','value':'OUTSTANDING'})
