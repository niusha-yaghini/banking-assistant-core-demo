"""Trusted simulator financial ingress; never an LLM tool. JSON only, bounded input."""
from fastapi import HTTPException, Request, Response
from pydantic import ValidationError
from app.v3.application.interactions.service import _strict_json
from app.v3.domain.financial.contracts import Prepare, Revision, Confirm, RemoteConfirm, Cancel, OtpRequest
from app.v3.application.contracts import Contract, NonNegativeInt
from app.v3.application.ports.storage import VersionConflict
from typing import Literal

class ResetBody(Contract):
    expected_version: NonNegativeInt
    action: Literal['RESET_MOCK_DATA']
from .agent_routes import RouteID, NO_STORE


def install_financial_routes(router,runtime,service,principal,safe):
    remote=runtime.settings.banking_provider=='omidbank'
    base='/conversations/{conversation_id}/financial-operations'
    async def bound(request,response,conversation_id):
        session=await principal(request,response)
        _,context=await safe(service.bind(session,conversation_id))
        if not runtime.agent.ready or runtime.agent.financial is None:
            raise HTTPException(503,'Financial workflow unavailable',headers=NO_STORE)
        if request.query_params: raise HTTPException(422,'Invalid workflow request',headers=NO_STORE)
        response.headers.update(NO_STORE)
        return context,runtime.agent.financial

    async def financial_result(awaitable):
        async def checked():
            try:
                return await awaitable
            except VersionConflict as exc:
                # Expose only fixed, non-sensitive recovery codes.
                code = str(exc)
                if remote and code in {'RECONCILIATION_REQUIRED', 'OTP_SESSION_EXPIRED',
                                       'OTP_ALREADY_ISSUED', 'OTP_UNAVAILABLE', 'REQUOTE_REQUIRED'}:
                    raise HTTPException(409, code, headers=NO_STORE) from None
                raise
        return await safe(checked())

    async def parse(request,schema):
        try:
            if request.headers.get('content-type','').split(';')[0].strip().lower()!='application/json': raise ValueError()
            # Same-origin browser actions only. Explicit non-browser clients
            # still require the existing authenticated strict demo cookie.
            origin=request.headers.get('origin')
            if origin is not None and origin!=f'{request.url.scheme}://{request.url.netloc}': raise ValueError()
            if request.headers.get('sec-fetch-site') not in (None,'same-origin','none'): raise ValueError()
            data=bytearray()
            async for part in request.stream():
                data.extend(part)
                if len(data)>16000: raise ValueError()
            return schema.model_validate(_strict_json(data))
        except (ValueError,ValidationError,RecursionError,UnicodeError):
            raise HTTPException(422,'Invalid financial workflow request',headers=NO_STORE) from None

    @router.post('/conversations/{conversation_id}/mock-reset')
    async def reset(request:Request,response:Response,conversation_id:RouteID):
        ctx,workflow=await bound(request,response,conversation_id)
        if remote: raise HTTPException(404,'Not Found')
        body=await parse(request,ResetBody)
        return await safe(workflow.reset_mock(ctx,body.expected_version))

    @router.get(base)
    async def list_operations(request:Request,response:Response,conversation_id:RouteID):
        ctx,workflow=await bound(request,response,conversation_id)
        return await safe(workflow.list(ctx))

    @router.get(base+'/options')
    async def options(request:Request,response:Response,conversation_id:RouteID):
        ctx,workflow=await bound(request,response,conversation_id)
        return await safe(workflow.options(ctx))

    @router.get(base+'/{operation_id}')
    async def reconcile(request:Request,response:Response,conversation_id:RouteID,operation_id:RouteID):
        ctx,workflow=await bound(request,response,conversation_id)
        return await safe(workflow.get(ctx,operation_id))

    @router.post(base)
    async def prepare(request:Request,response:Response,conversation_id:RouteID):
        ctx,workflow=await bound(request,response,conversation_id)
        body=await parse(request,Prepare)
        try: return await safe(workflow.prepare(ctx,body))
        except (ValueError,ValidationError): raise HTTPException(422,'Invalid financial operation',headers=NO_STORE) from None

    @router.post(base+'/{operation_id}/{action}')
    async def change(request:Request,response:Response,conversation_id:RouteID,operation_id:RouteID,action:str):
        ctx,workflow=await bound(request,response,conversation_id)
        if action=='issue-otp':
            body=await parse(request,OtpRequest)
            response.headers['Cache-Control']='no-store'
            return await financial_result(workflow.issue_otp(ctx,operation_id,body))
        schemas={'revise':Revision,'confirm':RemoteConfirm if remote else Confirm,'cancel':Cancel}
        if action not in schemas: raise HTTPException(404,'Not Found',headers=NO_STORE)
        body=await parse(request,schemas[action])
        try: return await financial_result(workflow.change(ctx,operation_id,body,action.upper()))
        except (ValueError,ValidationError): raise HTTPException(422,'Invalid financial operation',headers=NO_STORE) from None
