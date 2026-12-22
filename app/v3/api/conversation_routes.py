"""Scoped conversation navigation, agent and optional synthetic read API."""
import hmac
from typing import Annotated
from fastapi import APIRouter, FastAPI, HTTPException, Request, Response, Query, Path
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from ..contracts import Identifier, Conversation, ConversationState, MemorySnapshot, Message
from ..conversations.service import ConversationService, COOKIE
from app.v3.domain.security.context import AccessDenied
from app.v3.application.ports.storage import Cursor, NotFound, StorageUnavailable, VersionConflict

NO_STORE={'Cache-Control':'no-store'}

class EmptyBody(BaseModel):
    model_config=ConfigDict(extra='forbid')

class SwitchBody(EmptyBody):
    username: str = Field(min_length=1,max_length=100)

class RenameBody(EmptyBody):
    title: Annotated[str, Field(strict=True,min_length=1,max_length=160)]
    expected_version: Annotated[int, Field(strict=True,ge=0)]

class ConversationPage(BaseModel):
    items: list[Conversation]
    next_cursor: str | None = None

class MessagePage(BaseModel):
    items: list[Message]
    next_cursor: str | None = None


def parse_cursor(value):
    if not value:
        return None
    try:
        timestamp,identifier=value.split('|',1)
        return Cursor(TypeAdapter(AwareDatetime).validate_python(timestamp),TypeAdapter(Identifier).validate_python(identifier))
    except (ValueError,ValidationError):
        raise HTTPException(422,'Invalid cursor',headers=NO_STORE) from None


def page(items, limit, timestamp_field, id_field):
    more=len(items)>limit
    items=items[:limit]
    cursor=f'{getattr(items[-1],timestamp_field).isoformat()}|{getattr(items[-1],id_field)}' if more else None
    return {'items':items,'next_cursor':cursor}


def install_conversation_routes(app: FastAPI,runtime,require_local):
    router=APIRouter(prefix='/api/v3',tags=['V3 Conversations'])
    service=ConversationService(runtime)

    def guard(request,response):
        require_local(request)
        response.headers.update(NO_STORE)
        if not runtime.settings.enabled or runtime.status.value!='foundation_ready':
            raise HTTPException(503,'V3 unavailable',headers=NO_STORE)

    def browser_token(request):
        cookie = request.cookies.get(COOKIE)
        if not cookie or runtime.settings.banking_provider != 'omidbank':
            return cookie
        token, _, signature = cookie.partition('.')
        if (len(token) != 64 or len(signature) != 64 or not cookie.isascii()
                or runtime.demo_cookie_key is None):
            return None
        expected = hmac.digest(runtime.demo_cookie_key, token.encode(), 'sha256').hex()
        return token if hmac.compare_digest(signature, expected) else None

    def set_session(request, response, token):
        # The database and financial confirmation still use the original opaque token.
        if runtime.settings.banking_provider == 'omidbank':
            signature = hmac.digest(runtime.demo_cookie_key, token.encode(), 'sha256').hex()
            token = f'{token}.{signature}'
        response.set_cookie(COOKIE, token, max_age=runtime.settings.demo_identity_days * 86400,
                            httponly=True, samesite='strict', secure=request.url.scheme == 'https',
                            path='/api/v3')

    async def principal(request,response):
        guard(request,response)
        try:
            session=await service.identify(browser_token(request))
        except StorageUnavailable:
            raise HTTPException(503,'Storage unavailable',headers=NO_STORE) from None
        if session is None:
            raise HTTPException(401,'Demo session required',headers=NO_STORE)
        return session

    async def safe(awaitable):
        try:
            return await awaitable
        except (NotFound,AccessDenied):
            raise HTTPException(404,'Not Found',headers=NO_STORE) from None
        except VersionConflict:
            raise HTTPException(409,'State version conflict',headers=NO_STORE) from None
        except StorageUnavailable:
            raise HTTPException(503,'Storage unavailable',headers=NO_STORE) from None

    @router.post('/demo-session')
    async def demo_session(request:Request,response:Response,body:EmptyBody):
        guard(request,response)
        existing=await safe(service.identify(browser_token(request)))
        if existing is None:
            token=await safe(service.issue_bank() if runtime.settings.banking_provider=="omidbank" else service.issue())
            # HTTP is allowed for synthetic LAN development only. No real data.
            set_session(request, response, token)
        return {'mode':'MOCK_BROWSER','ready':True,'new_identity':existing is None}

    @router.get('/demo-session')
    async def demo_status(request: Request, response: Response):
        """Inspect the session without opening a new simulator login or reading a bank account."""
        guard(request, response)
        if runtime.settings.banking_provider != 'omidbank':
            raise HTTPException(404, 'Not Found', headers=NO_STORE)
        from ..banking.omidbank.identity import identities, owner
        session = await safe(service.identify(browser_token(request)))
        users = identities(runtime.settings)
        active = next((k for k, v in users.items() if session and owner(v) == session.customer_id), None)
        def suffix(value):
            return value[-2:] if len(value) >= 10 and value.isdecimal() else '••'

        return {
            'active': active,
            'default': runtime.settings.default_demo_user,
            'users': [{'username': k, 'display_name': v['display_name'],
                       'masked_mobile': '09•• ••• ••' + suffix(v['mobile_number']),
                       'masked_national_code': '••••••••' + suffix(v['national_code'])}
                      for k, v in users.items()],
        }

    @router.post('/demo-login')
    async def demo_login(request: Request, response: Response, body: SwitchBody):
        guard(request, response)
        if runtime.settings.banking_provider != 'omidbank':
            raise HTTPException(404, 'Not Found', headers=NO_STORE)
        token = await safe(service.issue_bank(body.username, browser_token(request)))
        set_session(request, response, token)
        return {'ready': True}

    @router.post('/demo-logout')
    async def demo_logout(request: Request, response: Response, body: EmptyBody):
        guard(request, response)
        if runtime.settings.banking_provider != 'omidbank':
            raise HTTPException(404, 'Not Found', headers=NO_STORE)
        token = browser_token(request)
        if token:
            await safe(service.repo.revoke_bank_identity(token))
        response.delete_cookie(COOKIE, path='/api/v3', httponly=True, samesite='strict',
                               secure=request.url.scheme == 'https')
        return {'ready': False}

    @router.get('/demo-users')
    async def demo_users(request:Request,response:Response):
        session=await principal(request,response)
        if runtime.settings.banking_provider!='omidbank': return {'users':[], 'active':None}
        from ..banking.omidbank.identity import identities,owner
        users=identities(runtime.settings)
        return {'users':[{'username':k,'display_name':v['display_name']} for k,v in users.items()],
                'active':next(k for k,v in users.items() if owner(v)==session.customer_id)}

    @router.post('/demo-users/switch')
    async def switch_user(request:Request,response:Response,body:SwitchBody):
        await principal(request,response)
        return await demo_login(request, response, body)

    @router.post('/conversations',response_model=Conversation,status_code=201)
    async def create(request:Request,response:Response,body:EmptyBody):
        session=await principal(request,response)
        conv=await safe(service.repo.create(session))
        await runtime.storage.cache.signal_version(conv.scope, conv.state_version)
        return conv

    @router.get('/conversations',response_model=ConversationPage)
    async def list_conversations(request:Request,response:Response,limit:int=Query(20,ge=1,le=100),cursor:str|None=Query(None,max_length=256)):
        session=await principal(request,response)
        items=await safe(service.repo.list(session,limit+1,parse_cursor(cursor)))
        return page(items,limit,'updated_at','conversation_id')

    @router.get('/conversations/{conversation_id}',response_model=Conversation)
    async def get_conversation(request:Request,response:Response,conversation_id:Annotated[str,Path(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$',max_length=128)]):
        session=await principal(request,response)
        conv,_=await safe(service.bind(session,conversation_id))
        return conv

    @router.get('/conversations/{conversation_id}/state',response_model=ConversationState,response_model_exclude={'memory'})
    async def state(request:Request,response:Response,conversation_id:Annotated[str,Path(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$',max_length=128)]):
        session=await principal(request,response)
        _,context=await safe(service.bind(session,conversation_id))
        return await safe(service.repo.state(context))

    @router.get('/conversations/{conversation_id}/memory', response_model=MemorySnapshot)
    async def memory(request:Request,response:Response,conversation_id:Annotated[str,Path(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$',max_length=128)]):
        session=await principal(request,response)
        _,context=await safe(service.bind(session,conversation_id))
        snapshot=(await safe(service.repo.state(context))).memory
        from app.v3.domain.banking.access import PERMISSION
        if not PERMISSION.issubset(context.permissions):
            snapshot=MemorySnapshot.model_validate({**snapshot.model_dump(),'facts':[],'presentations':[],'selection':None})
        return snapshot

    @router.get('/conversations/{conversation_id}/messages',response_model=MessagePage)
    async def messages(request:Request,response:Response,conversation_id:Annotated[str,Path(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$',max_length=128)],limit:int=Query(30,ge=1,le=100),cursor:str|None=Query(None,max_length=256)):
        session=await principal(request,response)
        _,context=await safe(service.bind(session,conversation_id))
        items=await safe(service.repo.messages(context,limit+1,parse_cursor(cursor)))
        result=page(items,limit,'created_at','message_id')
        result['items']=list(reversed(result['items']))
        return result

    @router.get('/conversations/{conversation_id}/history-export')
    async def history_export(request:Request,response:Response,conversation_id:Annotated[str,Path(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$',max_length=128)]):
        from ..observability.evaluation import redact
        import json
        session=await principal(request,response)
        chat,context=await safe(service.bind(session,conversation_id))
        rows=[]; cursor=None; size=0
        for _ in range(10):
            batch=await safe(service.repo.messages(context,100,cursor))
            for row in batch:
                item=redact(row.model_dump(mode='json'))
                size+=len(json.dumps(item,ensure_ascii=False).encode())
                if size>8_000_000: raise HTTPException(413,'History export too large',headers=NO_STORE)
                rows.append(item)
            if len(batch)<100: break
            cursor=Cursor(batch[-1].created_at,batch[-1].message_id)
        else:
            if await safe(service.repo.messages(context,1,cursor)):
                raise HTTPException(413,'History export exceeds message limit',headers=NO_STORE)
        return {'schema_version':1,'synthetic':True,'title':chat.title,'messages':list(reversed(rows))}

    @router.patch('/conversations/{conversation_id}',response_model=Conversation)
    async def rename(request:Request,response:Response,conversation_id:Annotated[str,Path(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$',max_length=128)]):
        session=await principal(request,response)
        _,context=await safe(service.bind(session,conversation_id))
        from ..interactions.service import _strict_json
        from app.v3.domain.security.synthetic_text import safe_text
        import re
        try:
            if request.headers.get('content-type','').split(';')[0].strip().lower()!='application/json': raise ValueError()
            raw=bytearray()
            async for chunk in request.stream():
                raw.extend(chunk)
                if len(raw)>4096: raise ValueError()
            body=RenameBody.model_validate(_strict_json(raw))
            title=body.title.strip()
            if not safe_text(title) or any(ord(c)<32 for c in title) or re.search(r'\d(?:[\s-]*\d){5,}',title): raise ValueError()
        except (ValueError,ValidationError,UnicodeError,RecursionError):
            raise HTTPException(422,'Invalid synthetic title',headers=NO_STORE) from None
        conv=await safe(service.repo.rename(context,title,body.expected_version))
        await runtime.storage.cache.signal_version(conv.scope, conv.state_version)
        return conv

    @router.delete('/conversations/{conversation_id}',response_model=Conversation)
    async def delete(request:Request,response:Response,conversation_id:Annotated[str,Path(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$',max_length=128)],expected_version:int=Query(...,ge=0)):
        session=await principal(request,response)
        _,context=await safe(service.bind(session,conversation_id))
        conv=await safe(service.repo.delete(context,expected_version))
        await runtime.storage.cache.signal_version(conv.scope,conv.state_version)
        return conv

    if runtime.agent:
        from .agent_routes import install_agent_routes
        install_agent_routes(router, runtime, service, principal, safe)
        if runtime.agent.bank is not None:
            from .banking_routes import install_banking_routes
            install_banking_routes(router, runtime, service, principal, safe)
            if runtime.agent.financial is not None:
                from .financial_routes import install_financial_routes
                install_financial_routes(router,runtime,service,principal,safe)
    app.include_router(router)
