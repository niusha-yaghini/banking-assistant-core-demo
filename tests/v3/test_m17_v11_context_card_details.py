"""Budget recovery and display-only synthetic card details (no live model)."""
import asyncio
import json
from pathlib import Path
import shutil
import pytest
from app.v3.application.banking.fixtures import MockBankingReader, PERMISSION
from app.v3.application.banking.mock_card_details import card_details
from app.v3.application.contracts import CardDetailsBlock, ResponseBlock
from app.v3.infrastructure.llm.provider import Reply
from app.v3.domain.security.context import AccessDenied
from pydantic import TypeAdapter
from test_m16_financial_routing import CONFIG, run
from test_m16_workflow_first import call
from test_m08_hybrid_context import Scenario, names, last_result
from test_m04_tools_graph import native
from test_m04_response_binding import bound, ref
from test_m11_financial_workflows import fixture, DAY

QUESTION='مجموع بدهی وام ها چند برابر موجودی حسابامه'


def test_original_division_can_finalize_with_16k_budget():
    first=Reply('',(native('account_overview',{'presentation':'metric','include_total':True,'completion':'continue'}),
                    native('aggregate_and_present',{'query':{'entity':'loans','include':[],'sort':[]},'operation':'SUM','field':'remaining_debt_rial','group_by':[],'completion':'continue','presentation':'auto'})))
    def compute(messages,tools):
        evidence=[json.loads(m['content']) for m in messages if m['role']=='tool']
        a=next(o for o in evidence if o.get('data',{}).get('entity')=='accounts')
        b=next(o for o in evidence if o.get('data',{}).get('entity')=='loans')
        return call('compute_values',{'operation':'DIVIDE','left':{'observation_id':b['observation_id'],'path':['items',0,'result_rial']},'right':{'observation_id':a['observation_id'],'path':['summary','total_balance_rial']}})
    def finish(messages,tools):
        o=last_result(messages)
        assert o['data']['items'][0]['result_ratio']
        return Reply(bound({'text':'نسبت بدهی به موجودی '},ref(o['observation_id'],'items',0,'result_ratio'),{'text':' برابر است.'}))
    p=Scenario(first,call('discover_capabilities',{'names':['compute_values']}),compute,finish)
    result,events=asyncio.run(run(p,question=QUESTION))
    assert 'برابر' in result.content and len(p.requests)==4
    assert not any(k=='CONTEXT_BUDGET_REJECTED' for k,_ in events)
    assert all(v['context_bytes']<=14336 for k,v in events if k=='INFERENCE_STARTED')
    # Context compaction may now avoid eviction entirely. The invariant is
    # successful completion under the same 16k limit, not a particular tool eviction.
    assert all(v.get('context_headroom_bytes_proxy',0)>=0 for k,v in events if k=='INFERENCE_STARTED')


def test_direct_totals_one_call_and_no_double_counting_cards():
    config=CONFIG.model_copy(update={'num_ctx':32768})
    p=Scenario(call('compare_financial_totals',{'left':'LOAN_DEBT','right':'ACCOUNT_BALANCE'}))
    result,events=asyncio.run(run(p,config=config,question=QUESTION))
    assert 'compare_financial_totals' in names(p.requests[0][1])
    assert result.terminal_workflow=='compare_financial_totals' and len(p.requests)==1
    table=result.blocks[0]; assert table.rows[0][1]=='۵٬۷۰۰٬۰۰۰٬۰۰۰ ریال' and table.rows[1][1]=='۱٬۱۷۰٬۰۰۰٬۰۰۰ ریال'
    assert '۴٫۸۷ برابر' in result.content


@pytest.mark.parametrize('args,expected',[({},3),({'card_alias':'کارت حقوقم'},1),({'card_alias':'کارت شخص دیگر'},0)])
def test_card_selection_has_no_display_credentials_in_model_or_history(args,expected):
    config=CONFIG.model_copy(update={'num_ctx':32768})
    p=Scenario(call('card_details',args))
    result,events=asyncio.run(run(p,config=config,question='جزئیات کارتم رو بگو'))
    assert 'card_details' in names(p.requests[0][1]) and len(p.requests)==1
    blocks=[b for b in result.blocks if b.type=='card_details']
    assert (len(blocks[0].card_aliases) if blocks else 0)==expected
    if blocks:
        assert TypeAdapter(ResponseBlock).validate_python(blocks[0].model_dump())==blocks[0]
    captured=json.dumps(events,ensure_ascii=False)
    assert '"card_number":' not in captured and '"cvv2":' not in captured
    assert 'TEST-' not in captured and 'TEST-' not in result.content


def test_details_stable_and_only_owned_mock_cards():
    _,ctx,_=fixture(); reader=MockBankingReader(DAY,version=4)
    main=asyncio.run(card_details(reader,ctx,'کارت اصلی'))
    salary=asyncio.run(card_details(reader,ctx,'کارت حقوق'))
    assert main==asyncio.run(card_details(reader,ctx,'کارت اصلی'))
    assert main['card_number'].replace('-','').startswith('00000000')
    assert main['card_number'].endswith('01') and salary['card_number'].endswith('02')
    assert main['account_alias']=='حساب اصلی' and main['account_number']!=salary['account_number']
    assert main['iban'].startswith('IR00') and len(main['iban'])==26
    assert main['cvv2'].startswith('TEST-') and main['synthetic'] is True
    with pytest.raises(AccessDenied): asyncio.run(card_details(reader,ctx,'کارت علی'))
    with pytest.raises(AccessDenied): asyncio.run(card_details(reader,ctx.model_copy(update={'permissions':ctx.permissions-PERMISSION}),'کارت اصلی'))
    snapshot=asyncio.run(reader.snapshot(ctx))
    assert 'card_number' not in str(snapshot) and 'cvv2' not in str(snapshot)


def test_browser_select_and_hide_card_details():
    pw=pytest.importorskip('playwright.sync_api'); chromium=shutil.which('chromium') or shutil.which('chromium-browser')
    if not chromium: pytest.skip('System chromium unavailable')
    _,ctx,_=fixture(); data=asyncio.run(card_details(MockBankingReader(DAY),ctx,'کارت حقوق'))
    source=Path('static/v3/playground.js').read_text(encoding='utf-8'); js=source[source.index('function renderMockCardDetails('):source.index('// M09: render only versioned')]
    with pw.sync_playwright() as driver:
        browser=driver.chromium.launch(executable_path=chromium,args=['--no-sandbox'])
        try:
            page=browser.new_page();page.set_content('<div id="root"></div>')
            page.add_script_tag(content='let active={conversation_id:"demo"},generation=1,requests=[];const data='+json.dumps(data,ensure_ascii=False)+';async function api(path){requests.push(path);return data;}'+js+'document.getElementById("root").append(renderMockCardDetails(["کارت اصلی","کارت حقوق"]));')
            assert page.evaluate('requests.length')==0
            page.get_by_role('button',name='کارت حقوق',exact=True).click()
            assert page.get_by_text(data['card_number'],exact=True).is_visible()
            assert page.evaluate('requests.length')==1
            page.get_by_role('button',name='پنهان کردن جزئیات').click()
            assert page.get_by_text(data['card_number'],exact=True).count()==0
        finally: browser.close()


def test_card_details_http_route_no_store_and_scope():
    from fastapi import FastAPI, APIRouter, HTTPException
    from fastapi.testclient import TestClient
    from types import SimpleNamespace
    from app.v3.api.banking_routes import install_banking_routes
    run_obj,ctx,_=fixture()
    reader=MockBankingReader(DAY)
    runtime=SimpleNamespace(agent=SimpleNamespace(bank=reader,ready=True))
    class Service:
        async def bind(self,session,conversation_id):
            if conversation_id!=ctx.conversation_id: raise AccessDenied('ACCESS_DENIED')
            return None,ctx
    async def principal(request,response): return object()
    async def safe(awaitable):
        try: return await awaitable
        except AccessDenied: raise HTTPException(404,'Not Found')
    router=APIRouter();install_banking_routes(router,runtime,Service(),principal,safe)
    app=FastAPI();app.include_router(router)
    with TestClient(app) as client:
        url=f'/conversations/{ctx.conversation_id}/mock-banking/card-details'
        response=client.get(url,params={'alias':'کارت اصلی'})
        assert response.status_code==200 and response.headers['cache-control']=='no-store'
        assert response.json()['synthetic'] is True
        assert client.get(url,params={'alias':'کارت علی'}).status_code==404
        assert client.get(url,params={'alias':'کارت اصلی','customer_id':'other'}).status_code==422
        assert client.get('/conversations/'+'f'*32+'/mock-banking/card-details',params={'alias':'کارت اصلی'}).status_code==404
