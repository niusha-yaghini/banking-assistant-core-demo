"""Development-only, owner-scoped mock REST endpoints using the agent's adapter.

No network round-trip to the same FastAPI process, no V2 dependency, no writes.
"""
import asyncio
import re
from fastapi import APIRouter, HTTPException, Request, Response, Query
from pydantic import ValidationError
from app.v3.domain.banking.access import ENTITIES, authorize
from app.v3.domain.queries.fixture_view import semantic_view
from app.v3.application.ports.storage import StorageUnavailable
from app.v3.domain.queries.contracts import DescribeArguments, DescribeResult, QueryArguments, QueryResult
from .agent_routes import RouteID, NO_STORE
from ..computation.contracts import AnalysisArguments, ComputationResult
from app.v3.application.ports.llm import ProviderError



async def inspect_snapshot(bank, context):
    """Return the legacy snapshot plus a masked directory from the same scoped read.

    The persisted bank contract stays unchanged. Registered destinations live in
    workflow metadata, not the six base entities. Do not expose opaque tokens or
    full numbers in the development inspector, and never call the model.
    """
    authorize(context)
    read_with_metadata = getattr(bank, 'snapshot_with_metadata', None)
    if callable(read_with_metadata):
        snapshot, metadata = await read_with_metadata(context)
    else:
        snapshot, metadata = await bank.snapshot(context), {}
    authorize(context)
    day, rows = semantic_view(snapshot, context.customer_id, metadata=metadata)
    names = {r['recipient_id']: r['alias'] for r in rows['recipients']}
    items = []
    for destination in rows['destinations']:
        masked = destination['masked_reference']
        if not re.fullmatch(r'SYN-\*{4}-[0-9]{2}', masked):
            raise StorageUnavailable('MOCK_BANK_SNAPSHOT_INVALID')
        items.append({'recipient': names[destination['recipient_id']],
                      'alias': destination['alias'], 'kind': destination['kind'],
                      'masked_reference': masked})
    return {'source': snapshot['customer']['source'], 'synthetic': True, 'entities': {k:v for k,v in snapshot.items() if k not in metadata.get('unavailable',[])}, 'unavailable_entities':sorted(set(metadata.get('unavailable',[]))), 'loan_summaries':metadata.get('loan_summaries',[]),
            'saved_destinations': {'as_of': day.isoformat(), 'count': len(items), 'items': items,
                                   **({'availability': 'UNAVAILABLE'} if metadata.get('remote') else {})}}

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
        return await safe(inspect_snapshot(bank,context))

    @router.get('/conversations/{conversation_id}/mock-banking/card-details')
    async def card_details(request:Request,response:Response,conversation_id:RouteID,
                           alias:str=Query(...,min_length=1,max_length=160)):
        context,bank=await bound(request,response,conversation_id)
        if set(request.query_params)!={'alias'} or len(request.query_params.getlist('alias'))!=1:
            raise HTTPException(422,'Invalid mock query',headers=NO_STORE)
        response.headers.update(NO_STORE)
        if getattr(getattr(runtime,'settings',None),'banking_provider',None)=='omidbank':
            return await safe(bank.card_details(context,alias))
        from ..banking.mock_card_details import card_details as read_details
        return await safe(read_details(bank,context,alias))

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

    @router.post('/conversations/{conversation_id}/semantic-banking/compute', response_model=ComputationResult,
                 response_model_exclude_none=True, summary='Read-only deterministic computation over authorized rows')
    async def compute(request:Request,response:Response,conversation_id:RouteID,body:AnalysisArguments):
        context,_=await bound(request,response,conversation_id)
        if request.query_params or runtime.agent.computation is None:
            raise HTTPException(422,'Invalid computation request',headers=NO_STORE)
        try:
            return await safe(asyncio.wait_for(runtime.agent.computation.compute(context,body),runtime.settings.compute_timeout_seconds))
        except (ValueError,ValidationError):
            raise HTTPException(422,'Invalid computation plan',headers=NO_STORE) from None
        except TimeoutError:
            raise HTTPException(503,'Computation unavailable',headers=NO_STORE) from None
        except ProviderError as exc:
            code=str(exc)
            if code not in {'COMPUTATION_OVERFLOW','COMPUTATION_INPUT_BUDGET','COMPUTATION_RESULT_BUDGET','INVALID_COMPUTATION_UNIT','INVALID_COMPUTATION_VALUE'}:
                code='COMPUTATION_REJECTED'
            raise HTTPException(422,code,headers=NO_STORE) from None
