"""Development-only, owner-scoped mock REST endpoints using the agent's adapter.

No network round-trip to the same FastAPI process, no V2 dependency, no writes.
"""
from fastapi import APIRouter, HTTPException, Request, Response, Query
from pydantic import ValidationError
from ..banking.fixtures import ENTITIES
from .agent_routes import RouteID, NO_STORE


def install_banking_routes(router: APIRouter, runtime, service, principal, safe):
    async def bound(request,response,conversation_id):
        session=await principal(request,response)
        _,context=await safe(service.bind(session,conversation_id))
        if runtime.agent is None or runtime.agent.bank is None or not runtime.agent.ready:
            raise HTTPException(503,'Mock banking unavailable',headers=NO_STORE)
        return context,runtime.agent.bank

    @router.get('/conversations/{conversation_id}/mock-banking')
    async def snapshot(request:Request,response:Response,conversation_id:RouteID):
        context,bank=await bound(request,response,conversation_id)
        if request.query_params:
            raise HTTPException(422,'Invalid mock query',headers=NO_STORE)
        return {'source':'mock-banking-v1','synthetic':True,'entities':await safe(bank.snapshot(context))}

    @router.get('/conversations/{conversation_id}/mock-banking/{entity}')
    async def read(request:Request,response:Response,conversation_id:RouteID,entity:str,
                   account_id:str|None=Query(None,max_length=128),loan_id:str|None=Query(None,max_length=128)):
        context,bank=await bound(request,response,conversation_id)
        # Unknown keys cannot be used to pass identity or additional filters.
        if entity not in ENTITIES:
            raise HTTPException(404,'Not Found',headers=NO_STORE)
        if set(request.query_params)-{'account_id','loan_id'} or any(len(request.query_params.getlist(k))!=1 for k in request.query_params):
            raise HTTPException(422,'Invalid mock query',headers=NO_STORE)
        try:
            return await safe(bank.read(context,entity,account_id=account_id,loan_id=loan_id))
        except (ValueError,ValidationError):
            raise HTTPException(422,'Invalid mock query',headers=NO_STORE) from None
