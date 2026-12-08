"""Development-only, owner-scoped mock REST endpoints using the agent's adapter.

No network round-trip to the same FastAPI process, no V2 dependency, no writes.
"""
from fastapi import APIRouter, HTTPException, Request, Response, Query
from pydantic import ValidationError
from ..banking.fixtures import ENTITIES
from ..data_access.contracts import DescribeArguments, DescribeResult, QueryArguments, QueryResult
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

    @router.get('/conversations/{conversation_id}/semantic-banking/catalog', response_model=DescribeResult, response_model_exclude_none=True)
    async def semantic_catalog(request:Request,response:Response,conversation_id:RouteID,
                               entity:str|None=Query(None,max_length=64)):
        context,_=await bound(request,response,conversation_id)
        if set(request.query_params)-{'entity'} or len(request.query_params.getlist('entity'))>1:
            raise HTTPException(422,'Invalid catalog query',headers=NO_STORE)
        try:
            args=DescribeArguments(entity=entity)
            return await safe(runtime.agent.semantic.catalog(context,args))
        except (ValueError,ValidationError):
            raise HTTPException(422,'Invalid catalog query',headers=NO_STORE) from None

    @router.post('/conversations/{conversation_id}/semantic-banking/query', response_model=QueryResult,
                 response_model_exclude_none=True, summary='Read-only semantic banking query')
    async def semantic_query(request:Request,response:Response,conversation_id:RouteID,body:QueryArguments):
        context,_=await bound(request,response,conversation_id)
        if request.query_params:
            raise HTTPException(422,'Invalid semantic query',headers=NO_STORE)
        try:
            return await safe(runtime.agent.semantic.query(context,body))
        except (ValueError,ValidationError):
            raise HTTPException(422,'Invalid semantic query',headers=NO_STORE) from None
