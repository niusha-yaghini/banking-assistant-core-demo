"""M16 routing regression: real application boundary, controlled model, mock data."""
import asyncio
import pytest
from app.v3.infrastructure.settings import V3Settings
from app.v3.infrastructure.llm.provider import MockProvider, ProviderError
from app.v3.composition import agent_runtime
from scripts.run_v3 import launch_settings
from test_m16_workflow_first import run, call
from test_m16_playground_activation import ENV_M16
from test_m08_hybrid_context import Scenario, names
from test_m02_conversations import app_for, client, establish, create
from test_m03_agent import agent_repo
from test_m04_tools_graph import DAY
from app.v3.application.banking.fixtures import MockBankingReader

HYBRID_ENV={k:v for k,v in ENV_M16.items() if k!='NIUSHA_V3_WORKFLOW_FIRST_ENABLED'}
FIRST_TOOLS={'installment_affordability','compare_spending','account_overview','query_and_present','aggregate_and_present','count_and_present','discover_capabilities'}
QUERY={'entity':'accounts','fields':['alias','balance_toman']}
FILTER={'field':'balance_toman','op':'GT','value':50_000_000}


def test_hybrid_environment_defaults_to_workflow_first():
    assert V3Settings.from_environment(HYBRID_ENV).workflow_first_enabled
    assert not V3Settings.from_environment({**HYBRID_ENV,'NIUSHA_V3_WORKFLOW_FIRST_ENABLED':'false'}).workflow_first_enabled
    assert not V3Settings.from_environment({**HYBRID_ENV,'NIUSHA_V3_TOOL_CATALOG_MODE':'full'}).workflow_first_enabled


def test_launcher_never_silently_selects_legacy():
    config,overrides=launch_settings(HYBRID_ENV,{})
    assert config.workflow_first_enabled and overrides=={}
    config,overrides=launch_settings({k:v for k,v in HYBRID_ENV.items() if k!='NIUSHA_V3_TOOL_CATALOG_MODE'}, {})
    assert config.workflow_first_enabled and overrides['NIUSHA_V3_TOOL_CATALOG_MODE']=='hybrid'
    with pytest.raises(ValueError,match='process environment'):
        launch_settings(ENV_M16,{'NIUSHA_V3_WORKFLOW_FIRST_ENABLED':'false'})
    with pytest.raises(ValueError,match=r'\.env'):
        launch_settings({**HYBRID_ENV,'NIUSHA_V3_WORKFLOW_FIRST_ENABLED':'false'}, {})
    with pytest.raises(ValueError,match='requires NIUSHA_V3_TOOL_CATALOG_MODE=hybrid'):
        launch_settings({**HYBRID_ENV,'NIUSHA_V3_TOOL_CATALOG_MODE':'full'}, {})
    config,overrides=launch_settings(ENV_M16,{},legacy_agent=True)
    assert not config.workflow_first_enabled and overrides['NIUSHA_V3_WORKFLOW_FIRST_ENABLED']=='false'


def test_routing_never_exposes_unrequested_primitive_on_hidden_call():
    def retry(messages,tools):
        assert names(tools)==FIRST_TOOLS
        assert 'NOT executed or exposed' in messages[0]['content']
        return call('query_and_present',QUERY)
    result,events=asyncio.run(run(Scenario(call('list_accounts'),retry)))
    assert result.terminal_workflow=='query_and_present'
    assert [p['name'] for k,p in events if k=='TOOL_STARTED']==['query_and_present']
    started=[p for k,p in events if k=='INFERENCE_STARTED']
    assert len(started)==2 and all(p['execution_phase']=='WORKFLOW_SELECTION' for p in started)
    assert not any(p['discovery_fallback_used'] for p in started)


def test_repeated_hidden_route_fails_without_executing():
    events=[]
    with pytest.raises(ProviderError,match='INVALID_TOOL_CALL'):
        asyncio.run(run(Scenario(call('list_accounts'),call('list_accounts')),events=events))
    assert sum(k=='INFERENCE_STARTED' for k,_ in events)==2
    assert not any(k=='TOOL_STARTED' for k,_ in events)


def test_explicit_discovery_is_the_complex_path():
    def next_step(messages,tools):
        assert 'query_banking' in names(tools)
        return call('aggregate_and_present',{'query':{'entity':'accounts'},'operation':'SUM','field':'balance_toman'})
    result,events=asyncio.run(run(Scenario(call('discover_capabilities',{'names':['query_banking']}),next_step)))
    assert result.terminal_workflow=='aggregate_and_present'
    assert [p['execution_phase'] for k,p in events if k=='INFERENCE_STARTED']==['WORKFLOW_SELECTION','AGENT_CONTINUATION']


def test_mock_provider_still_exercises_fixed_terminal_workflow():
    result,events=asyncio.run(run(MockProvider()))
    assert result.terminal_workflow=='query_and_present'
    assert sum(k=='INFERENCE_STARTED' for k,_ in events)==1


def test_same_chat_list_filter_empty_and_sum_all_one_call(monkeypatch,agent_repo):
    plans=[('چه حساب‌های بانکی دارم؟','query_and_present',QUERY,'۲۵٬۰۰۰٬۰۰۰'),
           ('حسابی دارم که بیشتر از پنجاه میلیون تومان توش باشه؟','query_and_present',{**QUERY,'filter':FILTER},'۸۰٬۰۰۰٬۰۰۰'),
           ('حسابی دارم که بیشتر از نود میلیون تومان توش باشه؟','query_and_present',{**QUERY,'filter':{**FILTER,'value':90_000_000}},'رکوردی مطابق شرایط'),
           ('مجموع موجودی حساب‌هایم چقدر است؟','aggregate_and_present',{'query':{'entity':'accounts'},'operation':'SUM','field':'balance_toman'},'۱۱۷٬۰۰۰٬۰۰۰')]
    def step(name,args):
        def choose(messages,tools):
            assert names(tools)==FIRST_TOOLS
            assert 'WORKFLOW-FIRST ROUTING' in messages[0]['content']
            query=next(t for t in tools if t['function']['name']=='query_and_present')
            assert 'accounts:alias,balance_rial,status' in query['function']['description']
            return call(name,args)
        return choose
    provider=Scenario(*(step(name,args) for _,name,args,_ in plans))
    monkeypatch.setattr(agent_runtime, 'build_banking_provider', lambda repo: agent_runtime.BankingProvider(MockBankingReader(DAY)))
    monkeypatch.setattr(agent_runtime,'MockProvider',lambda:provider)
    with client(app_for(monkeypatch,env=HYBRID_ENV)) as c:
        health=c.get('/api/v3/health').json()
        assert health['milestone']=='M17' and health['workflow_first_available']
        establish(c)
        path='/api/v3/conversations/'+create(c)['conversation_id']
        for i,(question,name,args,expected) in enumerate(plans):
            version=c.get(path+'/state').json()['version']
            submitted=c.post(path+'/messages',json={'client_message_id':f'strict-{i}','content':question,'expected_version':version})
            assert submitted.status_code==202,submitted.text
            run_path=path+'/runs/'+submitted.json()['run_id']
            assert 'RUN_COMPLETED' in c.get(run_path+'/events').text
            export=c.get(run_path+'/trace').json()
            assert export['run']['termination_reason']=='WORKFLOW_FINAL_RESPONSE'
            assert export['metrics']['inference_count']==1 and export['metrics']['tool_dispatches']==1
            assert export['metrics']['tool_rejections']==0
            completed=next(e['payload'] for e in export['events'] if e['type']=='RUN_COMPLETED')
            assert completed['response']['origin']=='BACKEND'
            # Inspect the complete stored response, not the model output.
            assert expected in str(completed['response']['blocks'])
            if i==1:
                assert '۲۵٬۰۰۰٬۰۰۰' not in str(completed['response']['blocks'])
            assert len(provider.requests)==i+1
