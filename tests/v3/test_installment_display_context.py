"""Regression: default loan names are bound to actual installment records."""
import asyncio
import pytest
from test_m16_workflow_expansion import terminal
from test_m16_workflow_first import run, call, CFG
from test_m08_hybrid_context import Scenario, names
from test_m04_tools_graph import native
from app.v3.infrastructure.llm.provider import Reply

@pytest.mark.parametrize('extra',[{}, {'fields':['amount_toman','due_date','status'],'include':[]}, {'fields':['loan.alias','amount_toman','status'],'include':['loan']}])
def test_installment_list_includes_authoritative_parent(extra):
    result,events,_=terminal('query_and_present',{'entity':'installments',**extra})
    obs=next(v['observation']['data'] for k,v in events if k=='OBSERVATION_CREATED')
    assert 'loan.alias' in obs['fields']
    assert {row['loan.alias'] for row in obs['items']}=={'وام ازدواج','وام مسکن'}
    assert all(row['loan.alias'] in result.content for row in obs['items'])
    assert 'loan_id' not in result.content
    assert 'نام وام' in result.content
    if 'due_date' in obs['fields']:
        assert '۱۴۰' in result.content


def test_installment_chart_preserves_two_field_projection():
    result,events,_=terminal('query_and_present',{'entity':'installments','fields':['due_date','amount_toman'],'presentation':'bar'})
    obs=next(v['observation']['data'] for k,v in events if k=='OBSERVATION_CREATED')
    assert obs['fields']==['due_date','amount_toman']
    assert any(b.type=='chart' for b in result.blocks)


def test_trace_shape_reaches_second_inference_after_discovery():
    # Recorded first-step shape: two independent reads plus discovery.
    # The captured discovery arguments were redacted, its observation records the name.
    first=Reply('',(native('query_and_present',{'entity':'accounts','fields':['alias','balance_toman','status'],'completion':'continue'}),
        native('query_and_present',{'entity':'installments','fields':['amount_toman','due_date','status'],'sort':[{'field':'amount_toman','direction':'ASC'}],'completion':'continue'}),
        native('discover_capabilities',{'names':['calculate_and_present']})))
    def next_step(messages,tools):
        assert 'calculate_and_present' in names(tools)
        assert len([m for m in messages if m['role']=='tool'])==3
        # Probe context handoff only, not a claim that the original financial question is answered.
        raise RuntimeError('SECOND_INFERENCE_REACHED')
    p=Scenario(first,next_step)
    events=[]
    with pytest.raises(RuntimeError,match='SECOND_INFERENCE_REACHED'):
        asyncio.run(run(p,events=events,config=CFG.model_copy(update={'num_ctx':16384,'max_output_tokens':2048}),request='کدوم یکی از قسط هام رو میتونم با کمتر از نصف موجودی حساب حقوقم پرداخت کنم؟'))
    assert len(p.requests)==2
    second=[v for k,v in events if k=='INFERENCE_STARTED'][1]
    assert second['budget_evicted_workflows']==['aggregate_and_present']
    assert second['context_bytes']<=14336
    assert 'aggregate_and_present' not in names(p.requests[1][1])
    discovery=next(t for t in p.requests[1][1] if t['function']['name']=='discover_capabilities')
    assert 'aggregate_and_present' in discovery['function']['parameters']['properties']['names']['items']['enum']
    assert sum(k=='OBSERVATION_CREATED' for k,v in events)==3
