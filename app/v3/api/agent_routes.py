"""Scoped message admission, run status, and resumable durable event stream."""
import asyncio
import json
from time import monotonic
from typing import Annotated
from fastapi import APIRouter, HTTPException, Request, Response, Query, Path
from fastapi.responses import StreamingResponse
from pydantic import Field, ValidationError, TypeAdapter
from app.v3.application.contracts import Contract, Identifier, NonNegativeInt, RunStatus
from app.v3.domain.security.context import AccessDenied
from app.v3.application.ports.storage import NotFound, StorageUnavailable
from app.v3.application.agent.catalog import SettingsChange, SettingsView
from app.v3.application.agent.scheduler import TERMINAL
from app.v3.application.agent.graph import project_graph, GraphIntegrityError
from app.v3.domain.security.synthetic_text import safe_text
from app.v3.application.observability.llm_capture import CAPTURE_EVENTS
from app.v3.application.interactions.service import _strict_json
from app.v3.application.observability.evaluation import redact, summarize, project_timeline


class MessageBody(Contract):
    client_message_id: Identifier
    content: Annotated[str, Field(strict=True, min_length=1, max_length=16000)]
    expected_version: NonNegativeInt
    selection_token: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None


RouteID = Annotated[str, Path(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]*$', max_length=128)]
NO_STORE = {'Cache-Control': 'no-store'}


def public_run(run):
    # No original prompt, customer identity, raw provider output or thinking.
    return {'run_id': run.run_id, 'message_id': run.message_id, 'status': run.status.value,
            'version': run.version, 'termination_reason': run.termination_reason, 'checkpoint_ref':run.checkpoint_ref,
            'execution_owner':run.execution_owner.value,'interaction_ref':run.interaction_ref,
            'created_at': run.created_at.isoformat()}


def install_agent_routes(router: APIRouter, runtime, service, principal, safe):
    @router.get('/agent-settings', response_model=SettingsView)
    async def agent_settings(request: Request, response: Response):
        session = await principal(request, response)
        return await safe(runtime.agent.studio.view(session))

    @router.put('/agent-settings', response_model=SettingsView)
    async def update_agent_settings(request: Request, response: Response, body: SettingsChange):
        session = await principal(request, response)
        try:
            return await safe(runtime.agent.studio.view(session, body))
        except ValueError:
            raise HTTPException(422, 'Invalid catalog selection', headers=NO_STORE) from None

    @router.post('/conversations/{conversation_id}/messages', status_code=202)
    async def submit(request: Request, response: Response, conversation_id: RouteID):
        session = await principal(request, response)
        _, context = await safe(service.bind(session, conversation_id))
        # Avoid FastAPI's default validation response containing rejected raw text.
        try:
            if request.headers.get('content-type', '').split(';')[0].strip().lower() != 'application/json':
                raise ValueError()
            raw = bytearray()
            async for chunk in request.stream():
                raw.extend(chunk)
                if len(raw) > 100000:
                    raise ValueError()
            body = MessageBody.model_validate(_strict_json(raw))
            if not safe_text(body.content):
                raise ValueError()
        except (ValueError, ValidationError, UnicodeError, RecursionError):
            raise HTTPException(422, 'Invalid or sensitive synthetic message', headers=NO_STORE) from None
        run = await safe(runtime.agent.submit(context, body.client_message_id, body.content, body.expected_version, **({"selection_token":body.selection_token} if body.selection_token else {})))
        return public_run(run)

    @router.post('/conversations/{conversation_id}/interactions/{interaction_id}/events')
    async def interaction_event(request: Request, response: Response, conversation_id: RouteID, interaction_id: RouteID):
        from app.v3.application.interactions.service import EventBody, InvalidInteraction, _strict_json
        session=await principal(request,response)
        _,context=await safe(service.bind(session,conversation_id))
        try:
            if request.headers.get('content-type','').split(';')[0].strip().lower()!='application/json':
                raise ValueError()
            raw=bytearray()
            async for chunk in request.stream():
                raw.extend(chunk)
                if len(raw)>16000: raise ValueError()
            body=EventBody.model_validate(_strict_json(raw))
            run=await safe(runtime.agent.submit_interaction(context,interaction_id,body))
        except (ValueError,ValidationError,UnicodeError,RecursionError,InvalidInteraction):
            raise HTTPException(422,'Invalid structured event',headers=NO_STORE) from None
        response.status_code=202 if run.execution_owner.value=='AGENT' else 200
        return public_run(run)

    @router.get('/conversations/{conversation_id}/runs/{run_id}')
    async def get_run(request: Request, response: Response, conversation_id: RouteID, run_id: RouteID):
        session = await principal(request, response)
        _, context = await safe(service.bind(session, conversation_id))
        return public_run(await safe(service.repo.get_run(context, run_id)))

    @router.post('/conversations/{conversation_id}/runs/{run_id}/cancel')
    async def cancel_run(request: Request, response: Response, conversation_id: RouteID, run_id: RouteID):
        session=await principal(request,response)
        _,context=await safe(service.bind(session,conversation_id))
        # No model input or financial operation endpoint here. A scoped cancel is idempotent.
        if request.query_params or request.headers.get('content-type','').split(';')[0].strip().lower()!='application/json':
            raise HTTPException(422,'Invalid cancellation',headers=NO_STORE)
        try:
            raw=bytearray()
            async for chunk in request.stream():
                raw.extend(chunk)
                if len(raw)>128: raise ValueError()
            if _strict_json(raw)!={'action':'CANCEL_RUN'}: raise ValueError()
        except (ValueError, UnicodeError, RecursionError):
            raise HTTPException(422,'Invalid cancellation',headers=NO_STORE) from None
        return public_run(await safe(runtime.agent.cancel(context,run_id)))

    @router.get('/conversations/{conversation_id}/runs/{run_id}/graph')
    async def graph(request: Request, response: Response, conversation_id: RouteID, run_id: RouteID):
        session=await principal(request,response)
        _,context=await safe(service.bind(session,conversation_id))
        await safe(service.repo.get_run(context,run_id))
        # A run has bounded iterations/tool calls. Page the immutable event log;
        # never reconstruct a fake legacy graph or retrieve a foreign run.
        all_events=[]; cursor=0
        for _ in range(10):
            batch=await safe(service.repo.events(context,after=cursor,limit=100,run_id=run_id))
            all_events.extend(batch)
            if len(batch)<100: break
            cursor=batch[-1].sequence
        else:
            raise HTTPException(503,'Graph event budget exceeded',headers=NO_STORE)
        try:
            graph_data=project_graph(all_events)
        except (GraphIntegrityError,ValueError,KeyError):
            raise HTTPException(503,'Graph unavailable',headers=NO_STORE) from None
        return {'run_id':run_id,**redact(graph_data),'last_sequence':all_events[-1].sequence if all_events else 0}

    def event_view(event, *, progress_only=False):
        payload=event.payload
        if event.type=='INTERACTION_ACCEPTED':
            payload={k:v for k,v in payload.items() if k not in ('event_fingerprint','client_event_id')}
        if event.type=='RUN_COMPLETED' and 'response' in payload:
            payload={k:v for k,v in payload.items() if k!='response'}
            if not progress_only:
                snapshot={k:v for k,v in event.payload['response'].items() if k not in ('customer_id','conversation_id')}
                snapshot['blocks']=[{k:v for k,v in block.items() if k!='draft_values'} for block in snapshot.get('blocks',[])]
                payload['response']=snapshot
        if event.type in CAPTURE_EVENTS and not runtime.settings.capture:
            payload={'iteration':payload.get('iteration'),'capture':{'capture_status':'DISABLED'}}
        return {'sequence':event.sequence,'type':event.type,'timestamp':event.timestamp.isoformat(),
                'run_id':event.run_id,'payload':redact(payload)}

    async def trace_events(context,run_id=None):
        # Bounded export; never silently truncate a trace. Use existing scoped
        # repository event reads, including its active conversation checks.
        rows=[];cursor=0;size=0
        for _ in range(50 if run_id is None else 10):
            batch=await safe(service.repo.events(context,after=cursor,limit=100,run_id=run_id))
            for event in batch:
                view=event_view(event)
                size+=len(json.dumps(view,ensure_ascii=False).encode())
                if size>16_000_000:
                    raise HTTPException(413,'Trace export exceeds size limit; export an individual run',headers=NO_STORE)
                rows.append(view)
            if len(batch)<100:return rows
            cursor=batch[-1].sequence
        if await safe(service.repo.events(context,after=cursor,limit=1,run_id=run_id)):
            raise HTTPException(413,'Trace export exceeds event limit; export an individual run',headers=NO_STORE)
        return rows

    @router.get('/conversations/{conversation_id}/runs/{run_id}/trace')
    async def export_run(request: Request,response: Response,conversation_id: RouteID,run_id: RouteID):
        session=await principal(request,response)
        _,context=await safe(service.bind(session,conversation_id))
        run=await safe(service.repo.get_run(context,run_id))
        events=await trace_events(context,run_id)
        return {'schema_version':1,'scope':'run','conversation_id':conversation_id,'run':public_run(run),
                'capture_enabled':runtime.settings.capture,'events':events,'metrics':summarize(events)}

    @router.get('/conversations/{conversation_id}/runs/{run_id}/evaluation')
    async def evaluation(request: Request,response: Response,conversation_id: RouteID,run_id: RouteID):
        session=await principal(request,response)
        _,context=await safe(service.bind(session,conversation_id))
        run=await safe(service.repo.get_run(context,run_id))
        events=await trace_events(context,run_id)
        return {'schema_version':1,'run':public_run(run),'metrics':summarize(events),
                'replay_mode':'RECORDED_EVENTS_ONLY','timeline':project_timeline(events)}

    @router.get('/conversations/{conversation_id}/trace')
    async def export_conversation(request: Request,response: Response,conversation_id: RouteID):
        session=await principal(request,response)
        _,context=await safe(service.bind(session,conversation_id))
        events=await trace_events(context)
        return {'schema_version':1,'scope':'conversation','conversation_id':conversation_id,
                'capture_enabled':runtime.settings.capture,'events':events}

    @router.get('/conversations/{conversation_id}/runs/{run_id}/events')
    async def events(request: Request, response: Response, conversation_id: RouteID, run_id: RouteID,
                     after: int = Query(0, ge=0, le=2**63-1)):
        session = await principal(request, response)
        _, context = await safe(service.bind(session, conversation_id))
        await safe(service.repo.get_run(context, run_id))
        last_id = request.headers.get('last-event-id')
        if last_id is not None:
            if not last_id.isascii() or not last_id.isdecimal() or len(last_id) > 19 or int(last_id) > 2**63-1:
                raise HTTPException(422, 'Invalid event cursor', headers=NO_STORE)
            after = max(after, int(last_id))

        async def stream():
            cursor = after
            deadline = monotonic() + 20
            try:
                while monotonic() < deadline:
                    if await request.is_disconnected():
                        return
                    # Check run authorization/state before reading events; repository checks scope again.
                    run = await service.repo.get_run(context, run_id)
                    batch = await service.repo.events(context, after=cursor, limit=100, run_id=run_id)
                    for event in batch:
                        cursor = event.sequence
                        # Capture events are opt-in, scoped and sanitized before persistence.
                        payload = event_view(event, progress_only=True)
                        yield f'id: {cursor}\nevent: progress\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n'
                    if run.status in TERMINAL and len(batch) < 100:
                        yield 'event: end\ndata: ' + json.dumps(public_run(run)) + '\n\n'
                        return
                    if len(batch) == 100:
                        continue
                    yield ': heartbeat\n\n'
                    await asyncio.sleep(.5)
            except (NotFound, AccessDenied, StorageUnavailable):
                yield 'event: unavailable\ndata: {}\n\n'
        return StreamingResponse(stream(), media_type='text/event-stream',
                                 headers={**NO_STORE, 'X-Accel-Buffering': 'no'})
