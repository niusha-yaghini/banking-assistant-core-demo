"""Bounded model-driven loop using an independent capability registry and DAG."""
import asyncio
import json
from time import monotonic
from uuid import uuid4
from ..intelligence.provider import ProviderError
from ..context.initial import context_messages, context_bytes, PROMPT_VERSION
from ..security.context import AccessDenied
from ..responses.binding import render_response
from ..data_access.catalog import BANK_DATA_SOURCES
from ..context.semantic import model_data, fit_previews
from ..responses.finalization import can_repair, repair, diagnostics
from ..observability.llm_capture import input_capture, output_capture
from .capabilities import initial_capabilities
from .registry import CapabilityRegistry, banking_registry
from .executor import ReadExecutor
from .tool_validation import repair_feedback
from .graph import ExecutionTrace


async def execute(provider, settings, run, history, record, context, capabilities=None, memory=None):
    context.require_access(run.scope, permissions=frozenset({'conversation.read'}))
    if context.environment != 'MOCK':
        raise ProviderError('CONTEXT_SCOPE_MISMATCH')
    available=capabilities if capabilities is not None else (banking_registry(settings=settings) if settings.mock_banking_enabled else initial_capabilities())
    extra=memory.capabilities() if memory is not None else []
    catalog=CapabilityRegistry(cap for cap in [*available.values(), *extra] if cap.permissions.issubset(context.permissions))
    tools=[cap.native_schema() for cap in catalog.values()]
    messages=context_messages(history,run,settings,tools)
    if settings.mock_banking_enabled:
        messages[0]['content'] += '\nRuntime Context: MOCK, read_only=true, financial_execution=false; banking_available=' + str('list_accounts' in catalog).lower()
    if memory is not None:
        messages[0]['content'] += '\nHistorical memory is not live evidence. Use recall_conversation for ordinal/relative references to displayed rows or explicit task retrieval. Use fresh authorized reads. Stage task changes only for explicit persistent multi-turn goals, never for ordinary one-shot inquiries; preserve omitted fields. Notes only when explicitly requested.'
    trace=ExecutionTrace(record)
    executor=ReadExecutor(context,run,settings,trace)
    await trace.emit('GRAPH_STARTED',{'node_id':'request','node_type':'USER_INTERACTION','name':'user_request','status':'SUCCESS','parents':[]})
    dependencies=['request']; data_parents=[]; count=0; optional_history=len(messages)-2
    max_iterations=min(settings.max_iterations,run.budget.max_iterations)
    tool_repair_used=False; pending_repair=None; original_system=messages[0]['content']
    for iteration in range(1,max_iterations+1):
        context.require_access(run.scope, permissions=frozenset({'conversation.read'}))
        # Capability metadata is already known; do not advertise it again once
        # bank evidence is available. The approved catalog remains the authority.
        bank_evidence = settings.mock_banking_enabled and any(o.source in BANK_DATA_SOURCES for o in executor.observations.values())
        if bank_evidence and callable(getattr(provider,'finalize',None)):
            tools=[t for t in tools if t['function']['name']!='available_capabilities']
        # Trim only optional history; never cut current request or tool messages.
        dropped=0
        while optional_history and context_bytes(messages,tools)>settings.num_ctx-settings.max_output_tokens:
            messages.pop(1); optional_history-=1; dropped+=1
        preview_trimmed=fit_previews(messages,tools,settings.num_ctx-settings.max_output_tokens)
        size=context_bytes(messages,tools)
        if size>settings.num_ctx-settings.max_output_tokens:
            raise ProviderError('CONTEXT_BUDGET')
        inference=f'inference-{iteration}'
        repair_metadata={'phase':'TOOL_CALL_REPAIR','repair_attempt':1, 'repair_of':pending_repair} if pending_repair else {}
        await trace.emit('INFERENCE_STARTED',{'node_id':inference,'node_type':'INFERENCE','parents':dependencies,
            'data_parents':data_parents,'name':inference,'status':'RUNNING','iteration':iteration,'context_bytes':size,
            'context_messages':len(messages),'history_trimmed':dropped,'preview_rows_trimmed':preview_trimmed,'prompt_version':PROMPT_VERSION,**repair_metadata})
        if settings.capture:
            await record("LLM_INPUT_CAPTURED", {"iteration":iteration,"capture":input_capture(settings,messages,tools)})
        started=monotonic()
        try:
            method=provider.repair_tools if pending_repair else provider.infer
            reply=await asyncio.wait_for(method(messages,tools),settings.inference_timeout_seconds)
            if pending_repair:
                messages[0]['content']=original_system
            pending_repair=None
        except (Exception,asyncio.CancelledError) as exc:
            cancelled=isinstance(exc,asyncio.CancelledError)
            error_code=('INFERENCE_CANCELLED' if cancelled else 'INFERENCE_OR_RUN_TIMEOUT' if isinstance(exc,TimeoutError) else
                str(exc) if isinstance(exc,ProviderError) and str(exc) in {'REMOTE_MODEL_DENIED','NATIVE_TOOLS_UNAVAILABLE','INCOMPLETE_RESPONSE','INVALID_RESPONSE','INVALID_TOOL_CALL','INVALID_METRICS','PROVIDER_UNAVAILABLE_OR_INVALID'} else 'INFERENCE_FAILED')
            await trace.emit('INFERENCE_FAILED',{'node_id':inference,'status':'CANCELLED' if cancelled else 'FAILED',
                'iteration':iteration,'duration_ms':int((monotonic()-started)*1000),'error_code':error_code})
            if settings.capture:
                await record("LLM_OUTPUT_CAPTURED", {"iteration":iteration,"capture":{"validation":{"status":"REJECTED","error_code":error_code}}})
            raise
        await trace.emit('INFERENCE_COMPLETED',{'node_id':inference,'status':'SUCCESS','iteration':iteration,
            'duration_ms':int((monotonic()-started)*1000),'input_tokens':reply.input_tokens,
            'output_tokens':reply.output_tokens,'tool_calls':len(reply.calls)})
        if not reply.calls:
            try:
                rendered=render_response(reply.content,executor.observations,context,run,
                                         banking_enabled=settings.mock_banking_enabled)
            except (ProviderError,AccessDenied) as exc:
                error=str(exc) if isinstance(exc,ProviderError) else 'ACCESS_DENIED'
                if settings.capture:
                    await record('LLM_OUTPUT_CAPTURED',{'iteration':iteration,'capture':output_capture(reply,error=error,diagnostics=diagnostics(reply.content,error))})
                retry=can_repair(provider,settings,executor.observations,iteration,run,error)
                rejected_id=f'response-attempt-{iteration}' if retry else 'response'
                await trace.emit('RESPONSE_REJECTED',{'node_id':rejected_id,'node_type':'RESPONSE','name':rejected_id,
                    'parents':[inference],'status':'FAILED','error_code':error,'repair_scheduled':retry})
                if retry:
                    return await repair(provider,settings,run,messages,executor.observations,context,trace,record,
                                        iteration+1,inference,error,memory=memory)
                raise ProviderError(error) from None
            if settings.capture:
                await record('LLM_OUTPUT_CAPTURED',{'iteration':iteration,'capture':output_capture(reply,rendered=rendered,diagnostics=diagnostics(reply.content))})
            payload={'node_id':'response','node_type':'RESPONSE','name':'response',
                'parents':[inference,*rendered.observation_nodes],'status':'PENDING'}
            if rendered.proposal is not None:
                payload.update(data_parents=list(rendered.observation_nodes),response_mode=rendered.mode,
                               binding_count=rendered.binding_count)
            await trace.emit('RESPONSE_VALIDATED',payload)
            if memory is not None: memory.accept(rendered,executor.observations)
            return rendered.content
        if count+len(reply.calls)>min(settings.max_tool_calls,run.budget.max_tool_calls):
            if settings.capture:
                await record('LLM_OUTPUT_CAPTURED',{'iteration':iteration,'capture':output_capture(reply,error='TOOL_BUDGET')})
            raise ProviderError('TOOL_BUDGET')
        # Validate/authorize every proposed call before executing any sibling.
        validated=[]; fingerprints=set(); repeated=[]; redundant=[]; rejected=None
        for call in reply.calls:
            name='unrecognized_capability'
            try:
                function=call.get('function') if isinstance(call,dict) else None
                if not isinstance(function,dict) or not isinstance(function.get('name'),str):
                    raise ProviderError('INVALID_TOOL_CALL')
                capability=catalog.get(function['name'])
                if capability is None: raise ProviderError('INVALID_TOOL_CALL')
                name=capability.name
                capability.authorize(context,run.scope)
                if name in ('propose_task_change','propose_memory_note') and (len(reply.calls)!=1 or memory is None or memory.proposal is not None or memory.note_proposal):
                    raise ProviderError('INVALID_TOOL_CALL')
                try:
                    item=executor.validate(capability,function.get('arguments'))
                except ProviderError as exc:
                    if str(exc) != 'REPEATED_TOOL_CALL': raise
                    repeated.append(name)
                    continue
                if item.fingerprint in fingerprints: raise ProviderError('REPEATED_TOOL_CALL')
                fingerprints.add(item.fingerprint)
                if (bank_evidence and len(reply.calls)==1 and name=='available_capabilities'
                        and capability.source=='capability-metadata' and callable(getattr(provider,'finalize',None))):
                    redundant.append(name)
                else:
                    validated.append(item)
            except (ProviderError,AccessDenied) as exc:
                code=str(exc) if isinstance(exc,ProviderError) else 'ACCESS_DENIED'
                details=getattr(exc,'details',{'stage':'CALL_ENVELOPE','issues':[]})
                retry=(code=='INVALID_TOOL_CALL' and name!='unrecognized_capability' and not tool_repair_used
                       and iteration<max_iterations and count+len(reply.calls)<min(settings.max_tool_calls,run.budget.max_tool_calls)
                       and callable(getattr(provider,'repair_tools',None)))
                node=uuid4().hex
                await trace.emit('TOOL_REJECTED',{'node_id':node,'node_type':catalog[name].node_type if name in catalog else 'DATA_QUERY','parents':[inference],
                    'name':name,'status':'FAILED','error_code':code,'tool_diagnostics':details,'repair_scheduled':retry})
                if settings.capture:
                    capture=output_capture(reply,error=code)
                    capture['tool_diagnostics']={'tool':name,**details,'repair_scheduled':retry}
                    await record('LLM_OUTPUT_CAPTURED',{'iteration':iteration,'capture':capture})
                if not retry:
                    raise ProviderError(code) from None
                rejected=node
                tool_repair_used=True
                count+=len(reply.calls)  # rejected proposals consume budget too
                messages[0]['content']+='\n'+repair_feedback(name,details)
                dependencies=[inference]; data_parents=[]; pending_repair=node
                break
        if rejected:
            continue
        if repeated or redundant:
            # Never dispatch any siblings of a rejected batch. Recover only
            # if every proposed call was already blocked and scoped evidence exists.
            code='REPEATED_TOOL_CALL' if repeated else 'REDUNDANT_CAPABILITY_CALL'
            retry=not validated and can_repair(provider,settings,executor.observations,iteration,run,code)
            for name in repeated+redundant:
                await trace.emit('TOOL_REJECTED',{'node_id':uuid4().hex,'node_type':catalog[name].node_type if name in catalog else 'DATA_QUERY','parents':[inference],
                    'name':name,'status':'FAILED','error_code':code})
            if settings.capture:
                await record('LLM_OUTPUT_CAPTURED',{'iteration':iteration,'capture':output_capture(reply,error=code)})
            if retry:
                await trace.emit('RESPONSE_REJECTED',{'node_id':f'response-attempt-{iteration}','node_type':'RESPONSE',
                    'name':f'response-attempt-{iteration}','parents':[inference],'status':'FAILED','error_code':code,'repair_scheduled':True})
                return await repair(provider,settings,run,messages,executor.observations,context,trace,record,
                                    iteration+1,inference,code,memory=memory)
            raise ProviderError(code)
        if settings.capture:
            await record('LLM_OUTPUT_CAPTURED', {'iteration':iteration,'capture':output_capture(reply,validated_calls=[{'function':{'name':item.capability.name,'arguments':item.proposed if item.capability.trace_arguments else {}}} for item in validated])})
        count+=len(validated)
        messages.append({'role':'assistant','content':'','tool_calls':[
            {'function':{'name':item.capability.name,'arguments':item.proposed}} for item in validated]})
        results=await executor.batch(validated,inference)
        # Keep native tool results in the exact original call order, even when
        # their completion order differs. No partial tool role groups.
        for item,(observation,_) in zip(validated,results):
            messages.append({'role':'tool','tool_name':item.capability.name,'content':json.dumps({
                'observation_id':observation.observation_id,'data':model_data(observation.data,settings)},ensure_ascii=False,separators=(',',':'))})
        dependencies=[node for _,node in results]; data_parents=dependencies.copy()
    raise ProviderError('ITERATION_BUDGET')
