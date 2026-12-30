"""Recorded M16 failure shapes and generic terminal workflows (controlled provider)."""
import asyncio
import pytest
from app.v3.infrastructure.llm.provider import ProviderError
from app.v3.application.computation.tools import workflow_analysis_native_schema
from test_m16_workflow_first import run, call
from test_m08_hybrid_context import Scenario, names

FILTERS=[{'field':'status','op':'EQ','value':'ACTIVE'},
         {'field':'balance_toman','op':'GT','value':20_000_000}]


def terminal(name,args,request='اطلاعات بانکی را نمایش بده'):
    p=Scenario(call(name,args))
    result,events=asyncio.run(run(p,request=request))
    assert result.terminal_workflow==name
    assert len(p.requests)==1
    assert sum(k=='INFERENCE_STARTED' for k,_ in events)==1
    assert not any(k in ('TOOL_REJECTED','RESPONSE_REJECTED') for k,_ in events)
    assert result.binding_refs
    return result,events,p


@pytest.mark.parametrize('direction,alias,amount',[('DESC','حساب پس انداز','۸۰٬۰۰۰٬۰۰۰'),('ASC','حساب حقوق','۱۲٬۰۰۰٬۰۰۰')])
def test_sorted_top_one_metric_keeps_identity(direction,alias,amount):
    r,e,_=terminal('query_and_present',{'entity':'accounts','fields':['alias','balance_toman'],
        'sort':[{'field':'balance_toman','direction':direction}],'limit':1,'presentation':'metric'})
    assert alias in r.content and amount in r.content
    assert '۱ از ۳' in r.content
    assert len([b for b in r.blocks if b.type=='metric'])==2
    assert len(r.binding_refs)==2


@pytest.mark.parametrize('filters,count',[(FILTERS,'۲'),([{'field':'balance_toman','op':'GT','value':90_000_000}],'۰'),([], '۳'),
    ([{'field':'status','op':'EQ','value':'active'},{'field':'balance_toman','op':'GT','value':'20000000'}],'۲')])
def test_count_shortcut(filters,count):
    r,e,p=terminal('count_and_present',{'entity':'accounts','all_of':filters})
    assert next(b for b in r.blocks if b.type=='metric').value==count
    assert 'count_and_present' in names(p.requests[0][1])
    obs=next(v['observation']['data'] for k,v in e if k=='OBSERVATION_CREATED')
    assert obs['items'][0]['result_count']==int(count)


def test_existing_nested_aggregate_with_and():
    r,_,_=terminal('aggregate_and_present',{'query':{'entity':'accounts','filter':{'op':'AND','children':FILTERS}},'operation':'COUNT'})
    assert next(b for b in r.blocks if b.type=='metric').value=='۲'


def test_nested_schema_contains_real_filter():
    schema=workflow_analysis_native_schema(None)
    assert schema['properties']['query']['properties']['filter']['$ref']=='#/$defs/Filter'
    assert {'field','op','value','children'}<=schema['$defs']['Filter']['properties'].keys()
    assert schema['$defs']['Filter']['properties']['children']['items']['$ref']=='#/$defs/Filter'
    assert 'limit' not in schema['properties']['query']['properties']


def test_range_is_exact_and_generic():
    r,_,_=terminal('aggregate_and_present',{'query':{'entity':'accounts'},'operation':'RANGE','field':'balance_toman'})
    assert '۶۸٬۰۰۰٬۰۰۰ تومان' in r.content
    r,_,_=terminal('aggregate_and_present',{'query':{'entity':'accounts','filter':{'field':'balance_toman','op':'GT','value':90_000_000}},'operation':'RANGE','field':'balance_toman'})
    assert not any(b.type=='metric' for b in r.blocks)


@pytest.mark.parametrize('args',[{'entity':'accounts','all_of':[{'field':'status','op':'EQ','value':'UNKNOWN'}]},
    {'entity':'accounts','all_of':[{'field':'balance_toman','op':'GT','value':True}]},
    {'entity':'accounts','all_of':[{'op':'OR','children':FILTERS}]},
    {'entity':'accounts','limit':1},{'entity':'accounts','customer_id':'other'},
    {'entity':'accounts','completion':'continue'}])
def test_count_shortcut_rejects_ambiguous_or_unapproved_inputs(args):
    events=[]
    with pytest.raises(ProviderError):
        asyncio.run(run(Scenario(call('count_and_present',args)),events=events))
    assert not any(k=='TOOL_STARTED' for k,_ in events)


def test_related_card_account_labels_terminal():
    r,_,_=terminal('query_and_present',{'entity':'cards','include':['account'],'fields':['alias','masked_reference','account.alias']})
    assert 'حساب' in r.content and 'account_id' not in r.content


def test_selection_prompt_compact_but_agent_restores_binding_protocol():
    def finish(messages,tools):
        assert 'bound_response' in messages[0]['content']
        assert 'count_and_present' not in names(tools)
        return call('query_and_present',{'entity':'accounts','fields':['alias','balance_toman']})
    def start(messages,tools):
        assert 'bound_response' not in messages[0]['content']
        assert 'accounts.status=ACTIVE' in next(t for t in tools if t['function']['name']=='query_and_present')['function']['description']
        return call('discover_capabilities',{'names':['describe_banking_catalog']})
    r,e=asyncio.run(run(Scenario(start,finish)))
    assert r.terminal_workflow=='query_and_present'
