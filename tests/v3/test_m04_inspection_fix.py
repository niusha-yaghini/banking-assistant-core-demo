"""M04 follow-up: unit-aware numeric safety, sanitized LLM capture and scoped export."""
import asyncio
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
import httpx
import pytest
from pydantic import ValidationError
from app.v3.infrastructure.settings import V3Settings
from app.v3.application.agent.loop import execute
from app.v3.application.agent.registry import banking_registry
from app.v3.application.banking.fixtures import MockBankingReader
from app.v3.infrastructure.llm.provider import OllamaProvider, ProviderError, Reply
from app.v3.application.observability.llm_capture import CAPTURE_EVENTS, bounded, input_capture
from app.v3.domain.security.synthetic_text import response_error, safe_text, safe_stored_assistant
from app.v3.composition import agent_runtime
from test_m03_agent import Scripted, agent_repo
from test_m04_tools_graph import SETTINGS, DAY, banking_context, native, perform, project
from test_m02_conversations import app_for, client, create, establish, ENV


@pytest.fixture
def observations():
    async def get():
        _,context=banking_context()
        return [SimpleNamespace(data=await MockBankingReader(DAY).read(context,'accounts'))]
    return asyncio.run(get())


@pytest.mark.parametrize('answer',[
    'موجودی حساب اصلی ۲۵٬۰۰۰٬۰۰۰ تومان است.',
    'موجودی حساب اصلی 25,000,000 تومان است.',
    'موجودی حساب اصلی ۲۵.۰۰۰.۰۰۰ تومان است.',
    'موجودی حساب اصلی ۲۵ ۰۰۰ ۰۰۰ تومان است.',
    'موجودی حساب اصلی ۲۵،۰۰۰،۰۰۰ تومان است.',
    'موجودی حساب اصلی **۲۵٬۰۰۰٬۰۰۰** تومان است.',
    'موجودی حساب اصلی ۲۵ میلیون تومان است.',
    'موجودی حساب اصلی ۲۵۰ میلیون ریال است.',
    'مجموع حساب‌ها ۱۱۷ میلیون تومان است.',
    'مجموع حساب‌ها ۱٫۱۷ میلیارد ریال است.',
    'مجموع حساب‌ها 1.17 میلیارد ریال است.',
    'مجموع حساب‌ها ۱ میلیارد و ۱۷۰ میلیون ریال است.',
    'موجودی حساب اصلی ۲۵ میلیون تومان و حساب حقوق ۱۲ میلیون تومان است.',
    '۱.۱۷ میلیارد ریال (۱۱۷٬۰۰۰٬۰۰۰ تومان).',
    'تاریخ نمونه 2026-12-08 است.',
])
def test_observed_formats_and_units(answer,observations):
    assert response_error(answer,observations) is None
    assert safe_stored_assistant(answer)


@pytest.mark.parametrize('answer,code',[
    ('', 'EMPTY_RESPONSE'),('   ', 'EMPTY_RESPONSE'),
    ('x'*16001,'RESPONSE_LENGTH_EXCEEDED'),('سلام\x00','INVALID_RESPONSE_FORMAT'),
    ('<think>private scratch text</think>سلام','INVALID_RESPONSE_FORMAT'),
    ('۲۵ میلیون ریال','UNVERIFIED_NUMERIC_VALUE'),
    ('**۲۵٬۰۰۰٬۰۰۰** ریال','UNVERIFIED_NUMERIC_VALUE'),
    ('۲۵۰ میلیون تومان','UNVERIFIED_NUMERIC_VALUE'),
    ('۹۹ میلیون تومان','UNVERIFIED_NUMERIC_VALUE'),
    ('۲۵٬۰۰٬۰۰۰ تومان','UNVERIFIED_NUMERIC_VALUE'),
    ('۱٫۱۷۰۰۰۰۰۰۰۰۰۱ میلیارد ریال','UNVERIFIED_NUMERIC_VALUE'),
    ('OTP: ۲۵٬۰۰۰٬۰۰۰','SENSITIVE_CONTENT_DETECTED'),
    ('**OTP**: ۲۵٬۰۰۰٬۰۰۰','SENSITIVE_CONTENT_DETECTED'),
    ('شماره کارت ۲۵٬۰۰۰٬۰۰۰','SENSITIVE_CONTENT_DETECTED'),
    ('کد تأیید: ۲۵۰۰۰۰۰۰','SENSITIVE_CONTENT_DETECTED'),
    ('postgresql://demo:synthetic@127.0.0.1/db','SENSITIVE_CONTENT_DETECTED'),
    ('1234 5678 9012 3456','UNVERIFIED_NUMERIC_VALUE'),
    ('تاریخ 2025-01-01','UNVERIFIED_NUMERIC_VALUE'),
])
def test_unverified_and_sensitive_outputs_fail_closed(answer,code,observations):
    assert response_error(answer,observations)==code


def test_current_observation_required_and_input_policy_unchanged():
    assert response_error('۱۱۷ میلیون تومان')=='UNVERIFIED_NUMERIC_VALUE'
    assert not safe_text('۲۵٬۰۰۰٬۰۰۰')
    assert not safe_text('**OTP**: ۱۲۳۴')
    assert not safe_text('کد تأیید: ۱۲۳۴')
    assert safe_text('سلام، حالت چطوره؟')


def test_capture_default_off_and_configuration_isolated():
    assert V3Settings().capture is False
    assert V3Settings.from_environment({**ENV,'NIUSHA_V2_CAPTURE':'true'}).capture is False
    assert V3Settings.from_environment({**ENV,'NIUSHA_V3_CAPTURE':'true'}).capture is True
    with pytest.raises(ValidationError):V3Settings.from_environment({**ENV,'NIUSHA_V3_CAPTURE':'yes'})
    _,events=asyncio.run(perform(Scripted(Reply('سلام'))))
    assert not any(k in CAPTURE_EVENTS for k,_ in events)


def test_real_ollama_request_shape_and_scoped_observation_capture_with_mock_transport():
    requests=[]
    settings=SETTINGS.model_copy(update={'capture':True,'intelligence_provider':'ollama'})
    def transport(request):
        if request.url.path=='/api/show':return httpx.Response(200,json={'capabilities':['tools']})
        body=json.loads(request.content);requests.append(body)
        content=''
        if len(requests)>1:
            from test_m04_response_binding import bound,ref,text
            obs=json.loads(body['messages'][-1]['content'])
            content=bound(text('مجموع موجودی شما '),ref(obs['observation_id'],'summary','total_balance_toman'),text(' است.'))
        return httpx.Response(200,json={'done':True,'done_reason':'stop','message':{
            'role':'assistant','content':content,'thinking':'PRIVATE-REASONING-NOT-FOR-TRACE',
            'tool_calls':[native('list_accounts')] if len(requests)==1 else []},'prompt_eval_count':100,'eval_count':50})
    provider=OllamaProvider(settings,httpx.MockTransport(transport))
    answer,events=asyncio.run(perform(provider,settings,banking_registry(MockBankingReader(DAY))))
    assert answer=='مجموع موجودی شما ۱۱۷٬۰۰۰٬۰۰۰ تومان است.'
    inputs=[p for k,p in events if k=='LLM_INPUT_CAPTURED'];outputs=[p for k,p in events if k=='LLM_OUTPUT_CAPTURED']
    assert [p['iteration'] for p in inputs]==[1,2]==[p['iteration'] for p in outputs]
    assert [p['capture']['request'] for p in inputs]==requests
    assert outputs[0]['capture']['message']['tool_calls']==[native('list_accounts')]
    assert outputs[1]['capture']['response_binding']['rendered_content']==answer
    assert outputs[1]['capture']['reasoning_present'] is True
    assert outputs[1]['capture']['finish_reason']=='stop'
    assert 'PRIVATE-REASONING-NOT-FOR-TRACE' not in json.dumps(events,ensure_ascii=False)
    assert 'thinking' not in outputs[1]['capture']['message']
    assert project(events)['nodes'][-1]['status']=='SUCCESS'
    assert len(requests)==2 # No extra inference for capture or validation.


@pytest.mark.parametrize('reply,code,forbidden',[
    (Reply('',(),100,309,finish_reason='stop',reasoning_present=True),'EMPTY_RESPONSE',None),
    (Reply('OTP: ۱۲۳۴'),'SENSITIVE_CONTENT_DETECTED','۱۲۳۴'),
    (Reply('موجودی ۹۹٬۹۹۹٬۹۹۹ تومان است.'),'UNVERIFIED_NUMERIC_VALUE','99٬999٬999'),
    (Reply('<think>PRIVATE-REASONING</think>سلام'),'INVALID_RESPONSE_FORMAT','PRIVATE-REASONING'),
    (Reply('untrusted mixed text',({'function':{'name':'list_accounts','arguments':{'password':'FAKE-SECRET'}}},)),'INVALID_TOOL_CALL','FAKE-SECRET'),
])
def test_failed_inference_capture_is_sanitized_and_precise(reply,code,forbidden):
    async def scenario():
        run,ctx=banking_context();events=[]
        async def record(kind,payload):events.append((kind,payload))
        provider=Scripted(Reply('',(native('list_accounts'),)),reply)
        with pytest.raises(ProviderError,match='^'+code+'$'):
            await execute(provider,SETTINGS.model_copy(update={'capture':True}),run,[],record,ctx,banking_registry(MockBankingReader(DAY)))
        captures=[p['capture'] for k,p in events if k=='LLM_OUTPUT_CAPTURED']
        assert captures[-1]['validation']=={'status':'REJECTED','error_code':code}
        if forbidden:assert forbidden not in json.dumps(events,ensure_ascii=False)
        if code=='EMPTY_RESPONSE':
            assert captures[-1]['visible_content_present'] is False
            assert captures[-1]['reasoning_present'] is True and captures[-1]['output_tokens']==309
        if code=='UNVERIFIED_NUMERIC_VALUE':
            assert captures[-1]['content_status']=='REDACTED_NUMERIC'
            assert '[NUMBER]' in captures[-1]['message']['content']
        if code=='INVALID_TOOL_CALL':assert captures[-1]['message']['tool_calls']==[]
    asyncio.run(scenario())


def test_capture_bounds_and_history_redaction():
    assert bounded({'x':'x'*100001})=={'capture_status':'OMITTED_SIZE_LIMIT'}
    capture=input_capture(SETTINGS,[{'role':'assistant','content':'**OTP**: ۱۲۳۴'},
        {'role':'assistant','content':'مبلغ ۲۵٬۰۰۰٬۰۰۰ تومان'},
        {'role':'user','content':'سلام'}],[])
    text=json.dumps(capture,ensure_ascii=False)
    assert '۱۲۳۴' not in text and '25000000' not in text and '25٬000٬000' not in text
    assert '[REDACTED]' in text and '[REDACTED_NUMBER]' in text and 'سلام' in text


def test_capture_scoped_exports_sse_and_history(monkeypatch,agent_repo):
    monkeypatch.setattr(agent_runtime, 'build_banking_provider', lambda repo: agent_runtime.BankingProvider(MockBankingReader(DAY)))
    env={**ENV,'NIUSHA_V3_AGENT_ENABLED':'true','NIUSHA_V3_INTELLIGENCE_PROVIDER':'mock',
         'NIUSHA_V3_MOCK_BANKING_ENABLED':'true','NIUSHA_V3_CAPTURE':'true'}
    with client(app_for(monkeypatch,env=env)) as c:
        establish(c);a,b=create(c),create(c);path='/api/v3/conversations/'+a['conversation_id'];other='/api/v3/conversations/'+b['conversation_id']
        token=c.cookies.get('niusha_v3_demo')
        r=c.post(path+'/messages',json={'client_message_id':'capture-a','content':'آزمایش ثبت ورودی مدل','expected_version':0});assert r.status_code==202,r.text
        run_id=r.json()['run_id'];run_path=path+'/runs/'+run_id
        sse=c.get(run_path+'/events');assert 'LLM_INPUT_CAPTURED' in sse.text and 'LLM_OUTPUT_CAPTURED' in sse.text and 'RUN_COMPLETED' in sse.text
        trace=c.get(run_path+'/trace');assert trace.status_code==200 and trace.headers['cache-control']=='no-store'
        data=trace.json();assert data['run']['status']=='COMPLETED' and data['capture_enabled']
        assert len([e for e in data['events'] if e['type']=='LLM_INPUT_CAPTURED'])==3
        assert c.get(run_path+'/graph').json()['nodes'][-1]['status']=='SUCCESS'
        conv=c.get(path+'/trace');assert conv.status_code==200 and conv.json()['events']==data['events']
        assert c.get(other+'/runs/'+run_id+'/trace').status_code==404
        assert c.get(other+'/trace').json()['events']==[]
        assert token not in trace.text and 'customer_id' not in trace.text and 'session_id' not in trace.text and 'postgresql://' not in trace.text
        c.cookies.clear();assert c.get(run_path+'/trace').status_code==401;establish(c)
        assert c.get(run_path+'/trace').status_code==404 and c.get(path+'/trace').status_code==404
    # Disabling capture does not erase historical records, but suppresses their payloads from UI/export.
    with client(app_for(monkeypatch,env={**env,'NIUSHA_V3_CAPTURE':'false'})) as c:
        c.cookies.set('niusha_v3_demo',token,path='/api/v3')
        trace=c.get(run_path+'/trace');assert trace.status_code==200 and trace.json()['capture_enabled'] is False
        captures=[e['payload']['capture'] for e in trace.json()['events'] if e['type'] in CAPTURE_EVENTS]
        assert captures and all(x=={'capture_status':'DISABLED'} for x in captures)
        assert 'آزمایش ثبت ورودی مدل' not in trace.text
        assert 'آزمایش ثبت ورودی مدل' not in c.get(run_path+'/events').text


def test_ui_has_merged_tools_and_llm_export_controls():
    root=Path(__file__).resolve().parents[2]
    html=(root/'app/v3/api/playground.html').read_text('utf-8');js=(root/'static/v3/execution-graph.js').read_text('utf-8');play=(root/'static/v3/playground.js').read_text('utf-8')
    assert 'data-inspector-tab="observations"' not in html and 'data-inspector-tab="llm"' in html
    for id in ('v3-llm-inference','v3-llm-json','v3-llm-copy','v3-export-run','v3-export-conversation'):
        assert f'id="{id}"' in html
    assert 'Output / Observation' in js and 'OBSERVATION' in js and 'LLM_INPUT_CAPTURED' in js
    assert "'/trace'" in play and 'innerHTML' not in js and 'innerHTML' not in play
