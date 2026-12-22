import asyncio
import pytest
from app.v3.application.agent.tool_validation import repair_feedback
from app.v3.application.workflows.informational import field_hint
from test_m16_workflow_first import run, call
from test_m08_hybrid_context import Scenario

@pytest.mark.parametrize('args,table',[({},True),({'presentation':'table','include_total':True},True),({'presentation':'metric'},False)])
def test_balance_presentation_contract(args,table):
    result,_=asyncio.run(run(Scenario(call('account_overview',args))))
    assert any(b.type=='table' for b in result.blocks)==table
    assert any(b.type=='metric' for b in result.blocks)

def test_compact_status_map_and_repair_guidance():
    assert 'installments.status=PAID|OVERDUE|UNPAID' in field_hint()
    feedback=repair_feedback('account_overview',{'stage':'CALL_ENVELOPE','issues':[]})
    assert 'sole call' in feedback
    assert 'Do not replace a requested breakdown with a total' in feedback
