"""Run-local observation index, typed references and bounded read execution."""
import asyncio
import inspect
import json
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from time import monotonic
from uuid import uuid4
from pydantic import ValidationError, TypeAdapter
from ..contracts import Contract, JsonObject, Observation, ToolCall, ToolCallStatus, ValueReference
from app.v3.domain.security.context import AccessDenied
from app.v3.application.ports.storage import StorageUnavailable, NotFound
from app.v3.application.ports.llm import ProviderError
from .capabilities import Capability
from .tool_validation import ToolArgumentError
from .argument_normalization import normalize_envelope, check_budget, ArgumentNormalizationError


def resolve(value, observations, context, run_id, parents):
    """Resolve only explicit observation paths; never evaluate expressions."""
    if isinstance(value, dict):
        if 'observation_id' in value:
            try:
                ref=ValueReference.model_validate(value)
                if len(ref.path)>16:
                    raise ValueError()
                obs=observations[ref.observation_id]
                context.require_access(obs.scope)
                if obs.run_id!=run_id or not obs.valid_until or obs.valid_until<=datetime.now(timezone.utc):
                    raise ValueError()
                if obs.source == 'conversation-memory-v1':
                    from app.v3.domain.banking.access import PERMISSION
                    context.require_access(obs.scope, permissions=PERMISSION)
                    if (len(ref.path)!=3 or ref.path[0]!='entities' or type(ref.path[1]) is not int
                            or ref.path[2] not in ('entity_id','alias')):
                        raise ValueError()
                if obs.source in ('conversation-task-proposal-v1','conversation-note-proposal-v1'):
                    raise ValueError()
                data=obs.data
                for part in ref.path:
                    if isinstance(part,int) and isinstance(data,list): data=data[part]
                    elif isinstance(part,str) and isinstance(data,dict): data=data[part]
                    else: raise ValueError()
                parents.add(obs.observation_id)
                return deepcopy(data)
            except (ValidationError,KeyError,IndexError,ValueError,AccessDenied):
                raise ProviderError('INVALID_REFERENCE') from None
        return {k:resolve(v,observations,context,run_id,parents) for k,v in value.items()}
    if isinstance(value,list): return [resolve(v,observations,context,run_id,parents) for v in value]
    return value


def contains_reference(value):
    if isinstance(value,dict):
        return 'observation_id' in value or any(contains_reference(v) for v in value.values())
    if isinstance(value,list): return any(contains_reference(v) for v in value)
    return False


@dataclass(frozen=True)
class ValidatedCall:
    capability: Capability
    arguments: Contract
    proposed: JsonObject
    normalized: JsonObject
    parents: frozenset[str]
    fingerprint: tuple
    normalization: tuple = ()


class ReadExecutor:
    def __init__(self,context,run,settings,trace):
        self.context=context; self.run=run; self.trace=trace
        self.observations: dict[str,Observation]={}
        self.cache={}; self.reused=set(); self.seen=set()
        self.slots=asyncio.Semaphore(settings.max_parallel_read_tools)
        self.timeout=settings.read_tool_timeout_seconds
        self.compute_timeout=settings.compute_timeout_seconds

    def validate(self,cap,raw):
        if cap.effect!='READ_ONLY':
            raise ProviderError('INVALID_TOOL_CALL')
        cap.authorize(self.context,self.run.scope)
        parents=set()
        changes=[]
        try:
            raw,changes=normalize_envelope(raw)
            if cap.argument_normalizer is not None:
                raw=cap.argument_normalizer(raw,changes)
            check_budget(raw)
        except ArgumentNormalizationError as exc:
            if changes:
                exc.details['argument_normalization']=changes[:24]
            raise
        try:
            proposed=cap.arguments.model_validate(raw).model_dump(mode='json',by_alias=True,exclude_none=True)
        except ValidationError as exc:
            raise ToolArgumentError(cap.arguments.model_json_schema(),exc,'PROPOSED_ARGUMENTS',changes) from None
        resolved=(cap.reference_adapter(proposed,self.observations,self.context,self.run,parents)
                  if cap.reference_adapter else resolve(proposed,self.observations,self.context,self.run.run_id,parents))
        resolved_model=cap.resolved_arguments or cap.arguments
        try:
            args=resolved_model.model_validate(resolved)
        except ValidationError as exc:
            raise ToolArgumentError(resolved_model.model_json_schema(),exc,'RESOLVED_ARGUMENTS',changes) from None
        normalized=args.model_dump(mode='json',by_alias=True,exclude_none=True)
        if contains_reference(normalized):
            raise ProviderError('INVALID_REFERENCE')
        identity=cap.fingerprint_adapter(deepcopy(normalized)) if cap.fingerprint_adapter else normalized
        fingerprint=(self.context.customer_id,self.context.conversation_id,cap.name,cap.version,cap.source,
                     json.dumps(identity,sort_keys=True),tuple(sorted(parents)))
        if fingerprint in self.seen:
            previous=self.cache.get(fingerprint)
            if not cap.reuse_seconds or (fingerprint in self.reused and previous and
                    previous.valid_until and previous.valid_until>datetime.now(timezone.utc)):
                raise ProviderError('REPEATED_TOOL_CALL')
        return ValidatedCall(cap,args,proposed,normalized,frozenset(parents),fingerprint,tuple(changes[:24]))

    def public_call(self,call,node,inference_node,status,created_at,observation=None):
        cap=call.capability
        # Only approved schemas can opt into argument tracing, after successful
        # access and result validation. No raw rejected model arguments are logged.
        arguments=call.proposed if cap.trace_arguments else {}
        normalized=call.normalized if cap.trace_arguments else {}
        model=ToolCall(**self.run.scope.model_dump(),call_id=node,node_id=node,
            run_id=self.run.run_id,inference_id=inference_node,tool_name=cap.name,tool_version=cap.version,
            status=status,proposed_arguments=arguments,validated_arguments=arguments,resolved_arguments=normalized,
            observation_refs=(observation.observation_id,) if observation else (),created_at=created_at)
        return model.model_dump(mode='json',exclude={'customer_id','conversation_id'})

    async def invoke(self,call,inference_node):
        cap,args,key=call.capability,call.arguments,call.fingerprint
        node=uuid4().hex; obs_node=uuid4().hex
        data_parents=[self.observations[p].producer_node_id for p in sorted(call.parents)]
        dependencies=list(dict.fromkeys([inference_node]+data_parents))
        previous=self.cache.get(key)
        if previous and (previous.scope!=self.run.scope or previous.run_id!=self.run.run_id):
            raise ProviderError('INVALID_REFERENCE')
        async with self.slots:
            cap.authorize(self.context,self.run.scope)
            self.seen.add(key)
            created=datetime.now(timezone.utc)
            if previous and cap.reuse_seconds and previous.valid_until and previous.valid_until>created:
                if key in self.reused: raise ProviderError('REPEATED_TOOL_CALL')
                self.reused.add(key)
                deps=list(dict.fromkeys(dependencies+[previous.producer_node_id]))
                await self.trace.emit('TOOL_REUSED',{'node_id':node,'node_type':cap.node_type,'parents':deps,
                    'data_parents':list(dict.fromkeys(data_parents+[previous.producer_node_id])),
                    'name':cap.name,'status':'REUSED','observation_id':previous.observation_id,
                    'fingerprint_policy':'CANONICAL' if cap.fingerprint_adapter else 'EXACT',
                    'tool_call':self.public_call(call,node,inference_node,ToolCallStatus.REUSED,created,previous),
                    **({'argument_normalization':list(call.normalization)} if call.normalization else {})})
                return previous,node
            await self.trace.emit('TOOL_STARTED',{'node_id':node,'node_type':cap.node_type,'parents':dependencies,
                'data_parents':data_parents,'name':cap.name,'tool_version':cap.version,
                'argument_fields':sorted(call.normalized),'argument_validation':'ACCEPTED',
                'argument_values_redacted':not cap.trace_arguments,'status':'RUNNING',
                **({'argument_normalization':list(call.normalization)} if call.normalization else {})})
            started=monotonic()
            try:
                async def invoke_handler():
                    # Synchronous registered handlers must be bounded pure code;
                    # external I/O adapters are asynchronous. Never model code.
                    result=cap.execute(self.context,args)
                    return await result if inspect.isawaitable(result) else result
                result=await asyncio.wait_for(invoke_handler(),self.compute_timeout if cap.node_type=='COMPUTATION' else self.timeout)
                if cap.result_schema is not None:
                    result=cap.result_schema.model_validate(result).model_dump(mode='json',by_alias=True,exclude_none=True)
                result=TypeAdapter(JsonObject).validate_python(result)
                if len(json.dumps(result,ensure_ascii=False).encode())>24000:
                    raise ProviderError('TOOL_RESULT_BUDGET')
                cap.authorize(self.context,self.run.scope)
            except (Exception,asyncio.CancelledError) as exc:
                cancelled=isinstance(exc,asyncio.CancelledError)
                code=(str(exc) if isinstance(exc,StorageUnavailable) and str(exc) in {
                    'OMIDBANK_READ_FAILED','OMIDBANK_EXTENSION_FAILED','OMIDBANK_INCOMPLETE_SCHEDULE',
                    'OMIDBANK_MAPPING_FAILED','OMIDBANK_ENTITY_UNAVAILABLE','OMIDBANK_RECEIPT_MISMATCH'}
                    else 'ACCESS_DENIED' if isinstance(exc,(AccessDenied,NotFound)) else 'STORAGE_UNAVAILABLE' if isinstance(exc,StorageUnavailable) else 'TOOL_TIMEOUT' if isinstance(exc,TimeoutError)
                      else 'TOOL_CANCELLED' if cancelled else 'INVALID_TOOL_RESULT' if isinstance(exc,ValidationError)
                      else str(exc) if isinstance(exc,ProviderError) and str(exc) in {'TOOL_RESULT_BUDGET','COMPUTATION_OVERFLOW','COMPUTATION_INPUT_BUDGET','COMPUTATION_RESULT_BUDGET','INVALID_COMPUTATION_UNIT','INVALID_COMPUTATION_VALUE'}
                      else 'TOOL_FAILED')
                await self.trace.emit('TOOL_CANCELLED' if cancelled else 'TOOL_FAILED',{'node_id':node,
                    'status':'CANCELLED' if cancelled else 'FAILED','error_code':code,
                    'duration_ms':int((monotonic()-started)*1000)})
                if cancelled: raise
                raise ProviderError(code) from None
            now=datetime.now(timezone.utc)
            obs=Observation(**self.run.scope.model_dump(),observation_id=uuid4().hex,run_id=self.run.run_id,
                producer_node_id=obs_node,source=cap.source,tool_name=cap.name,tool_version=cap.version,
                parent_observations=tuple(sorted(call.parents)),data=result,
                created_at=now,valid_until=now+timedelta(seconds=cap.reuse_seconds or 30))
            await self.trace.emit('TOOL_COMPLETED',{'node_id':node,'status':'SUCCESS',
                'result_status':result.get('status','SUCCESS'),'duration_ms':int((monotonic()-started)*1000),
                'tool_call':self.public_call(call,node,inference_node,ToolCallStatus.SUCCESS,created,obs)})
            await self.trace.emit('OBSERVATION_CREATED',{'node_id':obs_node,'node_type':'OBSERVATION','parents':[node],
                'data_parents':[node],'name':cap.name,'status':'SUCCESS',
                'observation':obs.model_dump(mode='json',exclude={'customer_id','conversation_id'})})
            # Index only after the immutable observation has been persisted.
            self.observations[obs.observation_id]=obs; self.cache[key]=obs
            self.reused.discard(key)
            return obs,obs_node

    async def batch(self,validated,inference_node):
        tasks=[asyncio.create_task(self.invoke(v,inference_node)) for v in validated]
        try: return await asyncio.gather(*tasks)
        except BaseException:
            for task in tasks:
                if not task.done(): task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            raise
