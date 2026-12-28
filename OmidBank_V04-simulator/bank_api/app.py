from __future__ import annotations
import hmac
import json
from .strict_json import loads as strict_loads
import logging
import ssl
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .config import Settings
from .contracts import CATALOG, OPERATIONS, ENCRYPTED_SCHEMA, ContractError, routes, validate
from .crypto import CryptoError, encode_response, private_key, unseal
from .errors import BankError, denied
from .simulator import Simulator
from .store import StateStore, digest
from .operation_tracking import parse_headers as tracking_headers, validate_query
from .installment_schedule import parse_header as installment_guard_header, validate_query as validate_schedule_query

log=logging.getLogger('bank_api.audit')

async def read_json(request:Request,maximum:int):
    body=bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body)>maximum:raise BankError('حجم درخواست بیش از حد مجاز است',413,413)
    request.state.json_body_present=bool(body)
    if not body:return None
    if request.headers.get('content-type','').split(';')[0].strip().lower()!='application/json':
        raise BankError('Content-Type باید application/json باشد',415,415)
    try:
        return strict_loads(body)
    except (ValueError,UnicodeDecodeError):raise BankError('JSON نامعتبر است') from None


def create_app(settings:Settings|None=None,upstream_transport=None):
    cfg=(settings or Settings.from_env()).check()
    @asynccontextmanager
    async def lifespan(app):
        if cfg.mode=='simulator':
            app.state.private_key=private_key(cfg.private_key_file)
            store=await run_in_threadpool(StateStore,cfg.database,cfg.fixture_file,cfg.demo_seed_profile)
            app.state.simulator=Simulator(cfg,store)
        else:
            verify=ssl.create_default_context(cafile=cfg.ca_file or None)
            app.state.upstream=httpx.AsyncClient(timeout=httpx.Timeout(cfg.timeout),
                limits=httpx.Limits(max_connections=200,max_keepalive_connections=50),
                verify=verify,follow_redirects=False,trust_env=False,transport=upstream_transport)
        if cfg.legacy_enabled:
            app.state.legacy=json.loads(Path(cfg.legacy_responses_file).read_text(encoding='utf-8'))
            for key in ('DEPOSITS_RESPONSE','CARDS_RESPONSE'):
                if key not in app.state.legacy:raise ValueError('Missing legacy response fixture')
        app.state.started=True
        yield
        app.state.started=False
        if cfg.mode=='forward':await app.state.upstream.aclose()

    app=FastAPI(title='Omid Bank API - standalone',version='2.2.0',redirect_slashes=False,lifespan=lifespan,
                docs_url='/docs' if cfg.expose_docs else None,redoc_url=None,
                openapi_url='/openapi.json' if cfg.expose_docs else None)
    app.state.settings=cfg;app.state.started=False
    counters=OrderedDict()

    @app.middleware('http')
    async def guards(request,call_next):
        # All application-level responses, including early 403/429/500, must
        # identify their true configured mode. A missing header makes the
        # coordinator conservatively hold a financial operation as UNKNOWN.
        # Never claim 'simulator' on a forward-mode process.
        def mark(response):
            response.headers['Cache-Control']='no-store'
            response.headers['X-Bank-Mode']=cfg.mode
            response.headers['X-Content-Type-Options']='nosniff'
            return response
        origin=request.headers.get('origin')
        if origin is not None and origin not in cfg.allowed_origins:
            return mark(JSONResponse(denied().payload(),status_code=403))
        if not request.url.path.startswith('/health/'):
            key=digest(request.headers.get('x-api-key','')+'|'+request.headers.get('authorization',''))
            stamp=time.monotonic();bucket=counters.get(key,[stamp,0])
            if stamp-bucket[0]>=60:bucket=[stamp,0]
            bucket[1]+=1;counters[key]=bucket;counters.move_to_end(key)
            if len(counters)>10000:counters.popitem(last=False)
            if bucket[1]>600:return mark(JSONResponse(BankError('تعداد درخواست بیش از حد مجاز است',429,429).payload(),status_code=429,headers={'Retry-After':'60'}))
        try:
            response=await call_next(request)
        except Exception:
            # Do not expose exception details or request bodies (may contain
            # financial data). Keep an explicit 500 and a mode marker so the
            # client reports an uncertain bank response, never a receipt.
            log.exception('Unhandled simulator bank request error',extra={'route':request.url.path})
            response=JSONResponse(BankError('خطای داخلی شبیه‌ساز؛ نتیجه عملیات باید بررسی شود',500,500).payload(),status_code=500)
        return mark(response)

    # Browser clients send a preflight before JSON/Authorization/API-key calls.
    # Only explicit configured origins receive CORS permission. Place CORS
    # outside the bank guards so their 401/400/429 responses remain readable by
    # an allowed client, and TrustedHost outside CORS so OPTIONS cannot bypass
    # the host allowlist. Neither layer changes a bank request/response body.
    if cfg.allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(cfg.allowed_origins),
            allow_methods=['GET', 'POST', 'PUT', 'DELETE'],
            allow_headers=[
                'Content-Type', 'Authorization', 'X-Api-Key', 'X-Bank-National-Code',
                'X-Sophia-Operation-Ref', 'X-Sophia-Phase-Ref', 'X-Sophia-Payload-Digest',
                'X-Sophia-Installment-Guard',
            ],
            expose_headers=['X-Bank-Mode', 'Retry-After'],
            allow_credentials=False,  # The bank authenticates explicit Bearer headers, not cookies.
            max_age=600,
        )
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=list(cfg.allowed_hosts))

    @app.exception_handler(BankError)
    async def bank_error(request,exc):return JSONResponse(exc.payload(),status_code=exc.http_status)
    @app.exception_handler(ContractError)
    async def contract_error(request,exc):return JSONResponse(BankError(str(exc)).payload(),status_code=400)
    @app.exception_handler(CryptoError)
    async def crypto_error(request,exc):return JSONResponse(BankError('داده رمز‌شده معتبر نیست').payload(),status_code=400)

    @app.get('/health/live',include_in_schema=False)
    async def live():return {'status':'ok','mode':cfg.mode}
    @app.get('/health/ready',include_in_schema=False)
    async def ready(auth_timing: bool = False):
        good=app.state.started
        if good and cfg.mode=='simulator':good=await run_in_threadpool(app.state.simulator.store.ready)
        result = {'status': 'ready' if good else 'not_ready', 'mode': cfg.mode, 'upstreamVerified': False}
        if good and cfg.mode == 'simulator':
            result['transferProfile'] = cfg.transfer_profile
            if auth_timing:
                result['auth_timing'] = app.state.simulator.store.auth_timing()
        return JSONResponse(result, status_code=200 if good else 503)

    def extension_bearer(request):
        # This namespace is deliberately absent from forwarded bank contracts.
        if cfg.mode!='simulator':raise BankError('افزونهٔ محلی شبیه‌ساز در این محیط موجود نیست',404,404)
        if request.headers.get('x-sophia-installment-guard') is not None:
            raise BankError('محافظ پرداخت قسط برای استعلام افزونه مجاز نیست',400,400)
        if not hmac.compare_digest(request.headers.get('x-api-key','').encode(),cfg.api_key.encode()):raise denied()
        parts=request.headers.get('authorization','').split(' ',1)
        if len(parts)!=2 or parts[0].lower()!='bearer' or not parts[1].strip():raise denied()
        return parts[1]

    @app.post('/__simulator/v1/operations/status',include_in_schema=False)
    async def simulator_operation_status(request:Request):
        bearer=extension_bearer(request)
        if request.url.query:raise BankError('استعلام پیگیری Query ندارد',400,400)
        raw=await read_json(request,cfg.max_body_bytes)
        validate(ENCRYPTED_SCHEMA,raw)
        query,key=await run_in_threadpool(unseal,raw,app.state.private_key,cfg.crypto_layout)
        validate_query(query)
        answer=await run_in_threadpool(app.state.simulator.lookup_operation,query,bearer,request.headers.get('x-bank-national-code',''))
        # Unlike configurable legacy response wrappers, this extension requires
        # an authenticated encrypted response bound to a fresh query nonce.
        return JSONResponse(encode_response(answer,key,cfg.crypto_layout,'encryptedData'))

    @app.get('/__simulator/v1/capabilities',include_in_schema=False)
    async def simulator_capabilities(request:Request):
        bearer=extension_bearer(request)
        return await run_in_threadpool(app.state.simulator.reconciliation_capabilities,bearer,request.headers.get('x-bank-national-code',''))

    @app.post('/__simulator/v1/installments/schedule',include_in_schema=False)
    async def simulator_installment_schedule(request:Request):
        bearer=extension_bearer(request)
        if request.url.query or request.headers.get('x-sophia-installment-guard') is not None:
            raise BankError('استعلام برنامهٔ اقساط Query یا محافظ پرداخت ندارد',400,400)
        raw=await read_json(request,min(cfg.max_body_bytes,8192))
        validate(ENCRYPTED_SCHEMA,raw)
        query,key=await run_in_threadpool(unseal,raw,app.state.private_key,cfg.crypto_layout)
        validate_schedule_query(query)
        answer=await run_in_threadpool(app.state.simulator.installment_schedule,query,bearer,request.headers.get('x-bank-national-code',''))
        return JSONResponse(encode_response(answer,key,cfg.crypto_layout,'encryptedData'))

    @app.post('/__simulator/v1/installments/rows',include_in_schema=False)
    async def simulator_installment_rows(request:Request):
        bearer=extension_bearer(request)
        if request.url.query:raise BankError('استعلام ردیف اقساط Query ندارد',400,400)
        raw=await read_json(request,min(cfg.max_body_bytes,8192))
        validate(ENCRYPTED_SCHEMA,raw)
        query,key=await run_in_threadpool(unseal,raw,app.state.private_key,cfg.crypto_layout)
        validate_schedule_query(query)
        answer=await run_in_threadpool(app.state.simulator.installment_rows,query,bearer,request.headers.get('x-bank-national-code',''))
        return JSONResponse(encode_response(answer,key,cfg.crypto_layout,'encryptedData'))

    async def forward(request,payload,empty,query=None):
        base=cfg.upstream_base_url
        if request.url.path.startswith(('/Identity/','/thirdpartybank/','/thirdparty/')) and cfg.upstream_identity_url:base=cfg.upstream_identity_url
        elif request.url.path.startswith('/Transaction/') and cfg.upstream_transaction_url:base=cfg.upstream_transaction_url
        elif request.url.path.startswith('/vas/') and cfg.upstream_vas_url:base=cfg.upstream_vas_url
        elif request.url.path.startswith(('/Payment/','/payment/')) and cfg.upstream_payment_url:base=cfg.upstream_payment_url
        elif request.url.path.startswith('/extradata/') and cfg.upstream_extradata_url:base=cfg.upstream_extradata_url
        # Base URLs can include an explicitly configured deployment prefix. No user-controlled URL.
        url=base.rstrip('/')+request.url.path
        headers={'X-Api-Key':cfg.upstream_api_key,'Authorization':request.headers.get('authorization',''),
                 'Accept':'application/json','User-Agent':'omid-bank-api/2.2.0'}
        if not headers['Authorization']:headers.pop('Authorization')
        kwargs={} if empty else {'json':payload}
        if query is not None:kwargs['params']=query
        try:
            async with app.state.upstream.stream(request.method,url,headers=headers,**kwargs) as r:
                output=bytearray()
                async for chunk in r.aiter_bytes():
                    output.extend(chunk)
                    if len(output)>cfg.max_response_bytes:raise BankError('پاسخ سرویس بالادستی بیش از حد مجاز است',502,502)
                passed={key:r.headers[key] for key in ('content-type','retry-after','www-authenticate') if key in r.headers}
                # Preserve upstream status + body, including uncertain results and non-JSON errors.
                return Response(content=bytes(output),status_code=r.status_code,headers=passed)
        except httpx.TimeoutException:
            raise BankError('مهلت ارتباط با بانک پایان یافت؛ نتیجه عملیات نامعلوم است. درخواست مالی را خودکار تکرار نکنید.',504,504) from None
        except httpx.RequestError:
            raise BankError('ارتباط با سرویس بانک برقرار نشد؛ درخواست مالی را خودکار تکرار نکنید.',502,502) from None

    def make_handler(operations,method,path):
        encrypted=operations[0]['encrypted']
        async def endpoint(request:Request):
            if request.headers.get('x-sophia-installment-guard') is not None and cfg.mode!='simulator':
                raise BankError('محافظ قسط شبیه‌ساز برای بانک واقعی قابل استفاده نیست',409,409)
            installment_guard=installment_guard_header(request.headers)
            tracking=tracking_headers(request.headers)
            if tracking is not None and cfg.mode!='simulator':
                raise BankError('قرارداد پیگیری شبیه‌ساز برای بانک واقعی قابل استفاده نیست',409,409)
            if not hmac.compare_digest(request.headers.get('x-api-key','').encode(),cfg.api_key.encode()):raise denied()
            auth=request.headers.get('authorization','');bearer=''
            if auth:
                parts=auth.split(' ',1)
                if len(parts)!=2 or parts[0].lower()!='bearer' or not parts[1].strip():raise denied()
                bearer=parts[1]
            if operations[0]['id']!='get_token' and not bearer:raise denied()
            query_operation = method == 'GET' and operations[0].get('request_location') == 'query'
            if request.url.query and not query_operation:
                raise BankError('پارامتر Query در این قرارداد تعریف نشده است')
            if len(request.scope.get('query_string',b''))>cfg.max_body_bytes:
                raise BankError('حجم Query بیش از حد مجاز است',413,413)
            pairs = list(request.query_params.multi_items())
            if query_operation and len(pairs) != len({k for k, _ in pairs}):
                raise BankError('پارامتر Query تکراری مجاز نیست')
            raw=await read_json(request,cfg.max_body_bytes)
            key=None
            if method=='GET':
                if request.state.json_body_present:raise BankError('این سرویس GET بدنه ندارد')
                payload=dict(pairs) if query_operation else {}
            elif encrypted:
                validate(ENCRYPTED_SCHEMA,raw)
                if cfg.mode=='forward':return await forward(request,raw,False)
                payload,key=await run_in_threadpool(unseal,raw,app.state.private_key,cfg.crypto_layout)
            else:payload={} if raw is None else raw
            selected=[]
            for op in operations:
                for candidate in [op['request_schema'], *op.get('request_schema_alternatives', [])]:
                    try:
                        validate(candidate,payload)
                        selected.append(op)
                        break
                    except ContractError:pass
            if len(selected)!=1:raise ContractError('Invalid or ambiguous documented request schema')
            op=selected[0]
            if installment_guard is not None and (op['id']!='pay_installment' or tracking is None or tracking['phase_ref']!='FINAL:0'):
                raise BankError('محافظ قسط فقط برای پرداخت نهایی پیگیری‌شده مجاز است',400,400)
            if query_operation and 'nationalCode' in payload:
                claimed=request.headers.get('x-bank-national-code','')
                if claimed and not hmac.compare_digest(claimed.encode(),payload['nationalCode'].encode()):raise denied()
            if cfg.mode=='forward':return await forward(request,payload,method=='GET' or raw is None, pairs if query_operation else None)
            # Only the explicitly documented casing alias is normalized locally.
            # Forward mode preserves the incoming body exactly (no renaming/coercion).
            if op.get('request_field_aliases'):
                payload={op['request_field_aliases'].get(k,k):v for k,v in payload.items()}
            start=time.monotonic()
            try:
                answer=await run_in_threadpool(app.state.simulator.invoke,op['id'],payload,bearer,request.headers.get('x-bank-national-code',''),tracking,installment_guard)
                validate(op['response_schema'],answer)
                encoded=encode_response(answer,key,cfg.crypto_layout,cfg.response_wrapper)
                return JSONResponse(encoded)
            except BankError as exc:
                return JSONResponse(encode_response(exc.payload(),key,cfg.crypto_layout,cfg.response_wrapper),status_code=exc.http_status)
            finally:
                # Do not log arguments, tokens, identity, encrypted envelopes or response data.
                log.info('bank_operation operation=%s mode=simulator elapsed_ms=%.1f',op['id'],(time.monotonic()-start)*1000)
        return endpoint

    for (method,path),operations in routes().items():
        encrypted=operations[0]['encrypted']
        variants=[variant for o in operations for variant in [o['request_schema'], *o.get('request_schema_alternatives',[])]]
        plain=variants[0] if len(variants)==1 else {'oneOf':variants}
        response=operations[0]['response_schema'] if len(operations)==1 else {'anyOf':[o['response_schema'] for o in operations]}
        wire_response = {'anyOf': [response, {'type':'object', 'properties':{'encryptedData':{'type':'string'}},
                         'required':['encryptedData'], 'additionalProperties':False}, {'type':'string'}]} if encrypted else response
        extra = {
            'x-plaintext-request-schema': plain,
            'x-decrypted-response-schema': response,
            'x-document-sources': [source for o in operations for source in o['sources']],
            'x-document-issues': list(dict.fromkeys(i for o in operations for i in o['issues'])),
            'security': [{'ApiKey':[]} if operations[0]['id']=='get_token' else {'ApiKey':[],'Bearer':[]}],
            'responses': {'200': {'description':'Bank response; encryption wrapper requires a confirmed profile',
                                 'content':{'application/json':{'schema':wire_response}}}}
        }
        if method=='GET' and operations[0].get('request_location')=='query':
            extra['parameters']=[{'name':name,'in':'query','required':name in plain.get('required',[]),'schema':schema}
                for name,schema in plain['properties'].items()]
        if method!='GET':
            extra['requestBody']={'required':bool(encrypted or plain.get('required')),
                                  'content':{'application/json':{'schema':ENCRYPTED_SCHEMA if encrypted else plain}}}
        app.add_api_route(path,make_handler(operations,method,path),methods=[method],
            name=operations[0]['id'],operation_id=operations[0]['id']+'_'+method.lower()+'_'+digest(path)[:6],
            summary=' / '.join(o['title'] for o in operations),tags=[path.split('/')[1]],openapi_extra=extra)

    if cfg.legacy_enabled:
        def legacy_handler(operation):
            async def endpoint(request:Request):
                auth=request.headers.get('authorization','')
                if not hmac.compare_digest(auth.encode(),('Bearer '+cfg.legacy_token).encode()):raise denied()
                p=await read_json(request,cfg.max_body_bytes)
                validate({'type':'object','properties':{'nationalCode':{'type':'string'}},'required':['nationalCode'],'additionalProperties':False},p)
                if p['nationalCode'] not in cfg.legacy_allowed_codes:raise denied()
                return app.state.legacy['DEPOSITS_RESPONSE' if operation=='get_customer_deposits' else 'CARDS_RESPONSE']
            return endpoint
        for route in CATALOG['legacy_routes']:
            app.add_api_route(route['path'],legacy_handler(route['operation']),methods=[route['method']],tags=['Legacy simulator only'])

    original_openapi=app.openapi
    def openapi():
        schema=original_openapi()
        schema.setdefault('components',{})['securitySchemes']={'ApiKey':{'type':'apiKey','in':'header','name':'X-Api-Key'},
                                                           'Bearer':{'type':'http','scheme':'bearer'}}
        return schema
    app.openapi=openapi
    return app
