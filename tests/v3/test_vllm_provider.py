"""Transport contract tests; no company network or real banking data."""
import asyncio
import json
import httpx
import pytest
from pydantic import ValidationError
from app.v3.infrastructure.settings import V3Settings
from app.v3.infrastructure.llm.vllm import VLLMProvider, vllm_chat_body, wire_messages
from app.v3.infrastructure.llm.provider import ProviderError
from app.v3.application.observability.llm_capture import input_capture
from app.v3.api.contracts import AgentHealth
from app.v3.application.agent.capabilities import initial_capabilities
from test_m03_agent import perform

CFG = V3Settings(intelligence_provider='vllm', vllm_url='http://10.0.0.42:8000/v1', model='glm-5.3-flash',vllm_api_key='fake-test-key')
TOOLS=[c.native_schema() for c in initial_capabilities().values()]

def answer(content=None, calls=None, reason='stop'):
    return {'model':CFG.model,'choices':[{'finish_reason':reason,'message':{'role':'assistant','content':content,'tool_calls':calls,'reasoning_content':'do not retain this'}}], 'usage':{'prompt_tokens':10,'completion_tokens':3}}

def models():
    return httpx.Response(200,json={'data':[{'id':CFG.model,'max_model_len':262144}]})

def test_vllm_roundtrip_agent_native_calls_and_capture():
    bodies=[]
    def handler(req):
        assert req.headers['Authorization']=='Bearer fake-test-key'
        if req.method=='GET':
            assert req.url.path=='/v1/models'
            return models()
        assert req.url.path=='/v1/chat/completions'
        body=json.loads(req.content); bodies.append(body)
        assert body['model']==CFG.model and body['max_tokens']==2048
        assert 'options' not in body and 'keep_alive' not in body
        if len(bodies)==1:
            assert body['tool_choice']=='auto'
            return httpx.Response(200,json=answer(calls=[{'id':'server-generated','type':'function','function':{'name':'available_capabilities','arguments':'{}'}}],reason='tool_calls'))
        assistant,tool=body['messages'][-2:]
        assert assistant['tool_calls'][0]['id']==tool['tool_call_id']
        assert assistant['tool_calls'][0]['function']['arguments']=='{}'
        assert 'tool_name' not in tool
        return httpx.Response(200,json=answer('سلام، خوش آمدید.'))
    config=CFG.model_copy(update={'capture':True})
    result,events=asyncio.run(perform(VLLMProvider(config,httpx.MockTransport(handler)),config))
    assert result=='سلام، خوش آمدید.' and len(bodies)==2
    assert 'do not retain this' not in str(events) and 'fake-test-key' not in str(events)
    assert any(p.get('model_tag')==CFG.model for k,p in events if k=='INFERENCE_STARTED')

@pytest.mark.parametrize('url',['https://example.com/v1','http://8.8.8.8/v1','http://10.0.0.42/v1/chat/completions','http://user:pass@10.0.0.42/v1',None])
def test_private_url_required(url):
    with pytest.raises(ValidationError): V3Settings(intelligence_provider='vllm',vllm_url=url,model=CFG.model)

@pytest.mark.parametrize('suffix',['','/v1','/v1/'])
def test_url_and_structured_response(suffix):
    def handler(req):
        if req.method=='GET': return models()
        assert req.url.path=='/v1/chat/completions'
        b=json.loads(req.content)
        assert b['response_format']['json_schema']['schema']=={'type':'object'}
        assert 'tools' not in b and b['temperature']==0
        return httpx.Response(200,json=answer('{}'))
    cfg=CFG.model_copy(update={'vllm_url':'http://10.0.0.42:8000'+suffix})
    p=VLLMProvider(cfg,httpx.MockTransport(handler))
    assert asyncio.run(p.finalize([{'role':'user','content':'سلام'}],{'type':'object'})).content=='{}'

@pytest.mark.parametrize('data,reason',[(answer('unfinished',reason='length'),'INCOMPLETE_RESPONSE'),(answer('<think>secret</think>'),'INVALID_RESPONSE'),(answer(calls=[],reason='tool_calls'),'INVALID_TOOL_CALL')])
def test_bad_reply_is_rejected(data,reason):
    def handler(req): return models() if req.method=='GET' else httpx.Response(200,json=data)
    p=VLLMProvider(CFG,httpx.MockTransport(handler))
    with pytest.raises(ProviderError,match=reason): asyncio.run(p.infer([{'role':'user','content':'سلام'}],TOOLS))


def test_multiple_tool_calls_are_paired_in_order():
    messages=[{'role':'assistant','tool_calls':[{'function':{'name':'a','arguments':{'x':1}}},{'function':{'name':'a','arguments':{'x':2}}}]},{'role':'tool','tool_name':'a','content':'one'},{'role':'tool','tool_name':'a','content':'two'}]
    a,b,c=wire_messages(messages)
    assert b['tool_call_id']==a['tool_calls'][0]['id'] and c['tool_call_id']==a['tool_calls'][1]['id']
    assert b['tool_call_id']!=c['tool_call_id']
    with pytest.raises(ProviderError): wire_messages(messages[:-1])


def test_capture_has_vllm_shape_no_credentials():
    capture=input_capture(CFG,[{'role':'user','content':'سلام'}],TOOLS)
    assert capture['request']['tool_choice']=='auto' and capture['request']['model']==CFG.model
    assert 'fake-test-key' not in str(capture)
    assert 'vllm' in AgentHealth.model_fields['provider'].annotation.__args__
