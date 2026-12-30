"""Bounded model-driven loop using an independent capability registry and DAG."""
import asyncio
import json
from dataclasses import replace
from copy import deepcopy
from time import monotonic
from uuid import uuid4
from app.v3.application.ports.llm import ProviderError
from ..context.initial import context_messages, context_bytes, PROMPT_VERSION, SYSTEM, SYSTEM_WORKFLOW, banking_system
from app.v3.domain.security.context import AccessDenied
from ..responses.binding import render_response
from app.v3.domain.queries.catalog import BANK_DATA_SOURCES
from ..context.semantic import model_data
from ..context.adaptive import fit_context, memory_hint
from ..context.discovery import DiscoverySession, DISCOVERY_NAME, DISCOVERY_VERSION
from ..responses.finalization import can_repair, repair, diagnostics, partial_reads
from ..observability.llm_capture import input_capture, output_capture
from .capabilities import initial_capabilities
from .registry import CapabilityRegistry, banking_registry
from .catalog import build_catalog, TITLES
from ..preferences import PreferenceSnapshot
from .executor import ReadExecutor
from .tool_validation import repair_feedback, CallEnvelopeError
from .graph import ExecutionTrace
from . import read_coverage
from .routing_review import review_request, review_proposal, routing_guidance


ROUTING_FEEDBACK = ('\nRouting correction. No tools ran. Do not request information: the form is the only way to ask. '
                    'Return one native call, using exactly the available details. For actions choose a prepare function '
                    '({} is valid for missing slots). Preserve every condition, dependency and named participant. '
                    'For bank data call a read tool. Only if no customer-specific banking task was requested, '
                    'answer directly without a tool.')


async def execute(provider, settings, run, history, record, context, capabilities=None, memory=None, *, return_rendered=False, allow_interactions=False, allow_financial=False, active_transfer=None, snapshot=PreferenceSnapshot()):
    run_started=monotonic()
    context.require_access(run.scope, permissions=frozenset({'conversation.read'}))
    if context.environment != 'MOCK':
        raise ProviderError('CONTEXT_SCOPE_MISMATCH')
    available=capabilities if capabilities is not None else (banking_registry(settings=settings) if settings.mock_banking_enabled else initial_capabilities())
    from ..workflows.informational import SPECS, PROMPT as WORKFLOW_PROMPT
    from app.v3.domain.financial.rules import PERMISSION as FINANCIAL_PERMISSION
    from ..workflows import routing as financial_routing
    from ..workflows import read_plan, presented_row
    prefs = snapshot.preferences
    if prefs.context_profile != "default":
        settings = settings.model_copy(update={"context_profile": prefs.context_profile})
    selection = build_catalog(settings, available, context.permissions, allow_financial, prefs,
                              extra=memory.capabilities() if memory is not None else (), active=active_transfer,
                              presented=tuple(p.entity for p in memory.base.presentations) if memory is not None else ())
    approved, workflow_names, workflow_first = selection.entries, selection.workflows, selection.workflow_first
    hint = memory_hint(memory, context, run) if 'recall_conversation' not in prefs.disabled else ''
    financial_allowed = bool(allow_financial and settings.financial_workflows_enabled
                             and settings.mock_banking_enabled and FINANCIAL_PERMISSION.issubset(context.permissions)
                             and (not workflow_first or selection.preparations))
    # Free-form legacy proposals cannot bypass a disabled native preparation.
    legacy_proposals = financial_allowed and not any(n.startswith("prepare_") for n in prefs.disabled)
    review_feedback=ROUTING_FEEDBACK if financial_allowed else (
        '\nUse fresh tools for customer data. Financial preparation is unavailable. '
        'No numeric claims without evidence. Answer general questions directly.')
    discovery = DiscoverySession(approved, context, run, settings.tool_catalog_mode, preferences=prefs, titles=TITLES)
    hybrid = discovery.mode == 'hybrid'
    catalog = CapabilityRegistry([*approved.values(), *([discovery.capability()] if hybrid else [])])

    correcting_read = False
    include_fields = workflow_first and prefs.retrieval_mode != 'default' and settings.num_ctx >= 32768

    def advertised_tools(**kwargs):
        tools = discovery.tools(**kwargs)
        if correcting_read:
            tools = read_coverage.repair_tools(tools, contract)
        if include_fields:
            from ..workflows.informational import with_field_hint
            return with_field_hint(tools)
        return tools

    tools=advertised_tools()
    system_extra=WORKFLOW_PROMPT if workflow_first else ''
    if workflow_first and 'execute_read_plan' not in approved:
        system_extra = system_extra.replace('Compound reads: execute_read_plan. ', '')
    if getattr(settings,'banking_provider',None)=='omidbank':
        system_extra += '\nOmidBank simulator. '
        if 'account_overview' in approved:
            system_extra += 'account_overview: unfiltered balances and total. Metric only for total-only requests. '
        if 'card_details' in approved:
            system_extra += 'card_details: single card metadata. '
        system_extra += 'Reuse verified summaries. '
        if 'bank_details' in approved:
            system_extra += 'Use bank_details for transfer limits, account and loan details and receipts. '
        system_extra += 'Undated installments have unknown maturity. Never infer a due date. Never request credentials in chat. '
        if financial_allowed:
            system_extra += 'Prepare only. UI collects destination identifiers and any bank OTP. No destination registration. '
            if 'prepare_installment_payment' in approved:
                system_extra += 'Use prepare_installment_payment with require_sufficient_funds=true for conditional affordability. '
            if 'prepare_sequence' in approved:
                system_extra += 'Use prepare_sequence for dependencies, with source_from_previous=DESTINATION when requested.'
        else:
            system_extra += 'Read only. No financial preparation.'
    if settings.mock_banking_enabled:
        system_extra += '\nRuntime Context: MOCK, model_execution=false; financial_preparation=' + str(financial_allowed).lower() + '; banking_available=' + str('list_accounts' in approved).lower()
    if memory is not None and 'recall_conversation' not in prefs.disabled:
        if presented_row.NAME in approved:
            system_extra += '\nUse refresh_presented_row for one row of a previous table. Use recall_conversation for tasks.'
        else:
            system_extra += '\nUse recall_conversation for ordinal references or tasks.'
        system_extra += ' Refresh banking facts. Stage tasks/notes only on explicit request, preserving omitted fields.'
        if hybrid or settings.context_profile != 'chronological_adaptive' or presented_row.NAME in approved:
            system_extra += hint
    if memory is not None and 'prepare_installment_payment' in approved and 'recall_conversation' not in prefs.disabled and memory.base.presentations:
        latest=memory.base.presentations[-1]
        if latest.entity=='installments':
            ordinal_hint='\nLatest installment list: '+str(len(latest.rows))+' numbered rows. Pay row N: prepare_installment_payment(row_number=N).'
            system_extra=system_extra.removesuffix(hint)+ordinal_hint+hint if hint and system_extra.endswith(hint) else system_extra+ordinal_hint
    financial_prompt=(financial_routing.POLICY if workflow_first else financial_routing.LEGACY_POLICY) if financial_allowed else ''
    if financial_allowed and workflow_first and not legacy_proposals:
        financial_prompt = financial_prompt.replace(
            'Preserve conditions and order: prepare_conditional_transfer, prepare_sequence, prepare_batch.',
            'Preserve all conditions and order using only the available workflows.')
    financial_detail=''
    if financial_allowed:
        from ..workflows.proposals import PROMPT
        financial_detail='' if workflow_first else PROMPT
        system_extra=system_extra.removesuffix(hint)+financial_prompt+financial_detail+hint if hint and system_extra.endswith(hint) else system_extra+financial_prompt+financial_detail
    interaction_prompt=''
    if allow_interactions and not workflow_first:
        from ..interactions.service import PROMPT
        interaction_prompt=PROMPT
        # Insert before optional memory hint so fallback still removes only the hint.
        system_extra=system_extra.removesuffix(hint)+PROMPT+hint if hint and system_extra.endswith(hint) else system_extra+PROMPT
    guidance = routing_guidance(approved, prefs, workflow_first, financial_allowed, settings.num_ctx)
    if guidance:
        system_extra = system_extra.removesuffix(hint) + guidance + hint if hint and system_extra.endswith(hint) else system_extra + guidance
    directory=discovery.directory(compact=workflow_first)
    initial_evicted=[]
    history=list(history)
    # Full catalog remains the approved comparison baseline. The optional
    # memory index must never crowd out the original request or safety policy.
    while True:
        try:
            messages=context_messages(history,run,settings,tools,system_extra=system_extra+directory,workflow_selection=workflow_first,financial_preparation=financial_allowed,
                history_reserve_bytes=1024 if workflow_first and hybrid else 0)
            break
        except ProviderError as exc:
            if str(exc)!='CONTEXT_BUDGET': raise
            if hint and system_extra.endswith(hint):
                system_extra=system_extra.removesuffix(hint)
            elif include_fields:
                include_fields = False
                tools = advertised_tools()
            elif interaction_prompt and interaction_prompt in system_extra:
                system_extra=system_extra.replace(interaction_prompt,'',1)
            elif financial_detail and financial_detail in system_extra:
                system_extra=system_extra.replace(financial_detail,'',1)
            elif any(name in discovery.selected for name in discovery.candidates):
                optional = next(n for n in reversed(discovery.candidates) if n in discovery.selected)
                discovery.selected.remove(optional)
                initial_evicted.append(optional)
                directory = discovery.directory(compact=workflow_first)
                tools = advertised_tools()
            elif workflow_first and hybrid and (optional:=next(
                    (name for name in ('count_and_present','installment_affordability','compare_spending','aggregate_and_present')
                     if name in discovery.selected and name not in discovery.pinned), None)):
                # Defer lower-priority schemas to discovery by budget alone.
                # Keep core preparation and active draft tools in scope.
                discovery.selected.remove(optional)
                initial_evicted.append(optional)
                directory=discovery.directory(compact=True)
                tools=advertised_tools()
            else:
                await record('CONTEXT_BUDGET_REJECTED',{'phase':'WORKFLOW_SELECTION' if workflow_first else 'LEGACY_AGENT',
                    'context_bytes':context_bytes([{'role':'system','content':(SYSTEM_WORKFLOW if workflow_first else banking_system(financial_allowed) if settings.mock_banking_enabled else SYSTEM)+system_extra+directory},{'role':'user','content':run.original_request}],tools),
                    'native_tool_schema_bytes':context_bytes([],tools)-context_bytes([],[]),
                    'context_budget_bytes_proxy':settings.num_ctx-settings.max_output_tokens,
                    'budget_evicted_workflows':initial_evicted,'error_code':'CONTEXT_BUDGET'})
                raise
    original_system=messages[0]['content'].removesuffix(directory) if directory else messages[0]['content']
    trace=ExecutionTrace(record)
    executor=ReadExecutor(context,run,settings,trace)
    await trace.emit('GRAPH_STARTED',{'node_id':'request','node_type':'USER_INTERACTION','name':'user_request','status':'SUCCESS','parents':[]})
    dependencies=['request']; data_parents=[]; count=0; optional_history=len(messages)-2
    max_iterations=min(settings.max_iterations,run.budget.max_iterations)
    tool_repair_used=False; tool_repairs=0; max_repairs=2 if workflow_first else 1; pending_repair=None; pending_feedback=''; schema_recovery=False
    from .repair_constraints import constraints, enforce
    rejected_read_constraints=[]
    conditional_repair=False
    repair_targets=frozenset()
    reuse_count=0; previous_batch_reused=False
    workflow_selection=workflow_first; routing_retry_used=False; compact_continuation=False
    response_replan_used=False; response_replan=False; goal_review_used=False
    reviewed_text=None
    semantic_recovery_used=False
    semantic_fallback=None
    semantic_target=None
    async def partial_or_none(code):
        # No partial success for authorization failures, cancellation, or writes.
        if not (workflow_first and allow_interactions and code in ('INVALID_TOOL_CALL','INCOMPLETE_RESPONSE','CONTEXT_BUDGET','ITERATION_BUDGET','REPEATED_TOOL_CALL')): return None
        rendered=semantic_fallback or partial_reads(executor.observations,context,run)
        if rendered is None: return None
        await trace.emit('RESPONSE_VALIDATED',{'node_id':'response','node_type':'RESPONSE','name':'response','parents':list(rendered.observation_nodes),'data_parents':list(rendered.observation_nodes),'status':'PENDING','stop_reason':'VERIFIED_EVIDENCE_FALLBACK','fallback_reason':code,'component_count':len(rendered.blocks),'binding_count':rendered.binding_count,'response_mode':rendered.mode})
        return rendered if return_rendered else rendered.content
    history_available=sum(m.message_id!=run.message_id for m in history)
    contract = None
    reviewing = None
    preserved_scopes = ()
    for iteration in range(1, max_iterations + 1):
        context.require_access(run.scope, permissions=frozenset({'conversation.read'}))
        # Capability metadata is already known; do not advertise it again once
        # bank evidence is available. The approved catalog remains the authority.
        bank_evidence = settings.mock_banking_enabled and any(o.source in BANK_DATA_SOURCES for o in executor.observations.values())
        if bank_evidence and interaction_prompt and interaction_prompt in original_system:
            original_system=original_system.replace(interaction_prompt,'',1)
            system_extra=system_extra.replace(interaction_prompt,'',1)
        omit=('available_capabilities',) if bank_evidence else ()
        # A discovered primitive replaces its duplicate wrapper schema for this
        # run. Keep one representation of the same data contract in the budget.
        if workflow_first:
            if not workflow_selection and 'count_and_present' not in discovery.discovered | discovery.pinned:
                # Preserve explicitly requested schemas, even after a discovery turn.
                omit+=('count_and_present',)
            if prefs.retrieval_mode == 'default':
                omit+=tuple(spec.name for spec in SPECS if spec.name in workflow_names and spec.primitive in discovery.selected)
                if 'list_accounts' in discovery.selected: omit+=('account_overview',)
        # Repair is scoped to the original, advertised batch. The full catalog
        # remains authoritative; no rejected/hidden tool acquires permission.
        # Restore normal exposure automatically on the next inference.
        repair_omit=tuple(n for n in (*discovery.selected,DISCOVERY_NAME) if n not in repair_targets) if pending_repair and repair_targets else ()
        if correcting_read:
            scope = read_coverage.compatible_tools(contract) | {DISCOVERY_NAME}
            repair_omit = tuple(set(repair_omit) | (discovery.selected - scope))
            pending_feedback += read_coverage.feedback(contract, approved)
        tools=advertised_tools(omit=(*omit,*repair_omit))
        exposed={tool['function']['name'] for tool in tools}
        reuse_hint=('\nThe previous tool batch reused an unchanged observation. Use existing evidence; call a different tool only for missing evidence, otherwise finalize.'
                    if previous_batch_reused and hybrid else '')
        messages[0]['content']=original_system+('' if repair_omit else discovery.directory(compact=workflow_selection or compact_continuation))+reuse_hint+pending_feedback
        budget_evicted=list(initial_evicted) if iteration==1 else []
        while reviewing is None:
            # Keep full previews available for a second fit after shrinking
            # the optional schema catalog; a failed fit must not erase data.
            adaptive_workflow = bool(workflow_first and hybrid)
            candidate=deepcopy(messages) if adaptive_workflow else messages
            try:
                optional_history, metrics=fit_context(candidate,tools,settings,optional_history,iteration)
                messages=candidate
                if budget_evicted: metrics['budget_evicted_workflows']=budget_evicted
                metrics['context_headroom_bytes_proxy']=settings.num_ctx-settings.max_output_tokens-metrics['context_bytes']
                if repair_targets and pending_repair: metrics['repair_schema_scope']=sorted(repair_targets)
                if active_transfer is not None: metrics['pending_financial_draft']=True
                break
            except ProviderError as exc:
                # Remove optional hints and, on hybrid continuation only,
                # unneeded eager schemas; preserve policy and role groups.
                if str(exc)!='CONTEXT_BUDGET': raise
                if hint and original_system.endswith(hint):
                    original_system=original_system.removesuffix(hint)
                    system_extra=system_extra.removesuffix(hint)
                elif include_fields:
                    include_fields = False
                    tools = advertised_tools(omit=(*omit, *repair_omit))
                elif interaction_prompt and interaction_prompt in original_system:
                    original_system=original_system.replace(interaction_prompt,'',1)
                    system_extra=system_extra.replace(interaction_prompt,'',1)
                elif financial_detail and financial_detail in original_system:
                    original_system=original_system.replace(financial_detail,'',1)
                    system_extra=system_extra.replace(financial_detail,'',1)
                elif adaptive_workflow and not workflow_selection and not pending_repair:
                    # Dormant terminal wrappers are optional in a complex turn.
                    # Retain all explicitly discovered capabilities and tools used
                    # in this run; the evicted wrapper stays
                    # authorized and can be explicitly rediscovered.
                    used={o.tool_name for o in executor.observations.values()}
                    evictable=[name for name in ('aggregate_and_present','account_overview','query_and_present','compare_spending','installment_affordability')
                               if name in exposed and name not in discovery.discovered and name not in discovery.pinned and name not in used]
                    if not evictable:
                        # Dormant financial and other eager schemas are optional too.
                        # Keep explicit discoveries, pending draft continuation and used tools.
                        evictable=[name for name in sorted(discovery.selected)
                                   if name in exposed and name not in discovery.discovered and name not in discovery.pinned and name not in used
                                   and not (active_transfer is not None and name.startswith(('continue_','revise_','resume_')))]
                    if not evictable:
                        await record('CONTEXT_BUDGET_REJECTED',{'phase':'AGENT_CONTINUATION','iteration':iteration,
                            'context_bytes':context_bytes(candidate,tools),'native_tool_schema_bytes':context_bytes([],tools)-context_bytes([],[]),
                            'context_budget_bytes_proxy':settings.num_ctx-settings.max_output_tokens,
                            'budget_evicted_workflows':budget_evicted,'error_code':'CONTEXT_BUDGET'})
                        partial=await partial_or_none('CONTEXT_BUDGET')
                        if partial is not None: return partial
                        raise
                    name=evictable[0]
                    discovery.selected.remove(name)
                    budget_evicted.append(name)
                    compact_continuation=True
                    tools=advertised_tools(omit=(*omit,*repair_omit))
                    exposed={tool['function']['name'] for tool in tools}
                else:
                    await record('CONTEXT_BUDGET_REJECTED',{'phase':'TOOL_CALL_REPAIR' if pending_repair else 'WORKFLOW_SELECTION' if workflow_selection else 'AGENT_CONTINUATION',
                        'iteration':iteration,'context_bytes':context_bytes(candidate,tools),
                        'native_tool_schema_bytes':context_bytes([],tools)-context_bytes([],[]),
                        'context_budget_bytes_proxy':settings.num_ctx-settings.max_output_tokens,
                        'budget_evicted_workflows':budget_evicted,'error_code':'CONTEXT_BUDGET'})
                    partial=await partial_or_none('CONTEXT_BUDGET')
                    if partial is not None: return partial
                    raise
                messages[0]['content']=original_system+('' if repair_omit else discovery.directory(compact=workflow_selection or compact_continuation))+reuse_hint+pending_feedback
                current_index=next(i for i in range(len(messages)-1,-1,-1) if messages[i]['role']=='user')
                optional_history=current_index-1
        inference=f'inference-{iteration}'
        repair_metadata={'phase':'TOOL_CALL_REPAIR','repair_attempt':tool_repairs, 'repair_of':pending_repair} if pending_repair else {}
        if response_replan:
            repair_metadata={'phase':'WORKFLOW_RESPONSE_RECOVERY','repair_attempt':1}
        if schema_recovery:
            repair_metadata={'phase':'WORKFLOW_ROUTING_REPAIR' if workflow_selection else 'SCHEMA_DISCOVERY_RECOVERY'}
        structured=None
        selected_history = optional_history
        if correcting_read and not pending_repair:
            repair_metadata = {'phase': 'READ_COVERAGE_REPAIR', 'repair_attempt': 1}
        if reviewing is not None:
            budget = settings.num_ctx - settings.max_output_tokens
            structured = read_coverage.review_request(messages, budget)
            review_messages, review_schema, size, selected_history = structured
            metrics = dict(context_bytes=size, context_budget_bytes_proxy=budget,
                           context_headroom_bytes_proxy=budget-size, selection_protocol='READ_COVERAGE')
            repair_metadata = {'phase': 'READ_COVERAGE'}
        elif (workflow_selection
                and all(o.tool_name == DISCOVERY_NAME for o in executor.observations.values())
                and ((response_replan and not pending_repair)
                     or (exposed == {DISCOVERY_NAME} and (pending_repair or schema_recovery or correcting_read)))
                and callable(getattr(provider,'review_workflow',None))):
            budget=settings.num_ctx-settings.max_output_tokens
            structured=review_request(messages,tools,budget)
            if structured:
                review_messages,review_schema,size=structured
                metrics.update(context_bytes=size,context_headroom_bytes_proxy=budget-size,
                               selection_protocol='STRUCTURED_REVIEW',review_tool_names=sorted(exposed))
        native_tools=[] if structured else tools
        await trace.emit('INFERENCE_STARTED',{'node_id':inference,'node_type':'INFERENCE','parents':dependencies,
            'data_parents':data_parents,'name':inference,'status':'RUNNING','iteration':iteration,
            **metrics,'prompt_version':'m17-v19-workflow-routing' if workflow_first else 'm12-v1-batch-workflows' if allow_financial else PROMPT_VERSION,'workflow_first':workflow_first,'financial_preparation':financial_allowed,'execution_phase':'WORKFLOW_SELECTION' if workflow_selection else 'AGENT_CONTINUATION' if workflow_first else 'LEGACY_AGENT','tool_catalog_mode':discovery.strategy,
            'settings_revision':snapshot.revision, 'pinned_tool_names':sorted(discovery.pinned),
            'retrieved_tool_names':discovery.candidates,
            'discovery_version':DISCOVERY_VERSION,'authorized_tool_count':len(approved),
            'native_tool_schema_count':len(native_tools),'native_tool_names':[] if structured else sorted(exposed),
            'native_tool_versions':{} if structured else {name:catalog[name].version for name in sorted(exposed)},
            'provider':settings.intelligence_provider,'model_tag':settings.model if settings.intelligence_provider!='mock' else 'mock',
            'native_tool_schema_bytes':context_bytes([],native_tools)-context_bytes([],[]),
            'full_tool_schema_bytes':context_bytes([],list(discovery.schemas.values()))-context_bytes([],[]),
            'discovered_tool_names':sorted(discovery.discovered),'discovery_fallback_used':discovery.fallback_used,
            'history_available':history_available,'history_selected':selected_history,
            'memory_index_included':reviewing is None and bool(hint and system_extra.endswith(hint)),
            'interaction_prompt_included':bool(interaction_prompt and interaction_prompt in original_system),
            'observation_count':len(executor.observations),'reuse_count':reuse_count,'tool_proposals_consumed':count,
            'agent_elapsed_ms':int((monotonic()-run_started)*1000),
            **repair_metadata})
        if settings.capture:
            capture=input_capture(settings,review_messages,[],response_schema=review_schema) if structured else input_capture(settings,messages,tools)
            await record("LLM_INPUT_CAPTURED", {"iteration":iteration,"capture":capture})
        active_semantic_target=semantic_target
        semantic_target=None
        started=monotonic()
        try:
            if reviewing is not None:
                reply = await asyncio.wait_for(provider.review_read(review_messages, review_schema),
                                               settings.inference_timeout_seconds)
                contract = read_coverage.parse(reply, messages)
            elif structured:
                raw=await asyncio.wait_for(provider.review_workflow(review_messages,review_schema),settings.inference_timeout_seconds)
                reply=review_proposal(raw,exposed,reviewed_text)
            else:
                method=provider.repair_tools if pending_repair else provider.infer
                reply=await asyncio.wait_for(method(messages,tools),settings.inference_timeout_seconds)
            reviewed_text=None
            messages[0]['content']=original_system+discovery.directory(compact=workflow_selection or compact_continuation)
            pending_repair=None; repair_targets=frozenset(); pending_feedback=''; schema_recovery=False; response_replan=False
        except (Exception,asyncio.CancelledError) as exc:
            cancelled=isinstance(exc,asyncio.CancelledError)
            error_code=('INFERENCE_CANCELLED' if cancelled else 'INFERENCE_OR_RUN_TIMEOUT' if isinstance(exc,TimeoutError) else
                str(exc) if isinstance(exc,ProviderError) and str(exc) in {'REMOTE_MODEL_DENIED','NATIVE_TOOLS_UNAVAILABLE','INCOMPLETE_RESPONSE','INVALID_RESPONSE','INVALID_TOOL_CALL','INVALID_METRICS','PROVIDER_UNAVAILABLE_OR_INVALID'} else 'INFERENCE_FAILED')
            await trace.emit('INFERENCE_FAILED',{'node_id':inference,'status':'CANCELLED' if cancelled else 'FAILED',
                'iteration':iteration,'duration_ms':int((monotonic()-started)*1000),'error_code':error_code,
                **(getattr(exc,'provider_metrics',{}) if isinstance(exc,ProviderError) else {})})
            if settings.capture:
                await record("LLM_OUTPUT_CAPTURED", {"iteration":iteration,"capture":{"validation":{"status":"REJECTED","error_code":error_code}}})
            partial=await partial_or_none(error_code)
            if partial is not None: return partial
            raise
        await trace.emit('INFERENCE_COMPLETED',{'node_id':inference,'status':'SUCCESS','iteration':iteration,
            'duration_ms':int((monotonic()-started)*1000),'input_tokens':reply.input_tokens,
            'output_tokens':reply.output_tokens,'tool_calls':len(reply.calls),**reply.provider_metrics})
        audited = reviewing is not None
        if audited:
            if settings.capture:
                sanitized = replace(reply, content=contract.model_dump_json())
                await record('LLM_OUTPUT_CAPTURED', {'iteration': iteration, 'capture': output_capture(sanitized)})
            reply, reviewing = reviewing, None
        if correcting_read and (not reply.calls or not read_coverage.within_scope(reply.calls, exposed)):
            if settings.capture:
                await record('LLM_OUTPUT_CAPTURED', {'iteration': iteration, 'capture': output_capture(reply, error='INVALID_TOOL_CALL')})
            raise ProviderError('INVALID_TOOL_CALL')
        if not reply.calls:
            if active_semantic_target:
                if settings.capture:
                    await record('LLM_OUTPUT_CAPTURED',{'iteration':iteration,'capture':output_capture(reply,error='INCOMPLETE_RESPONSE')})
                partial=await partial_or_none('INCOMPLETE_RESPONSE')
                if partial is not None: return partial
                raise ProviderError('INCOMPLETE_RESPONSE')
            try:
                from ..interactions.service import proposal, NOTICE, historical_text
                from ..workflows.proposals import parse_proposal
                from ..workflows.routing import NOTICE as FINANCIAL_NOTICE
                financial=parse_proposal(reply.content,allowed=legacy_proposals,context=context,run=run,observations=executor.observations)
                interaction=proposal(reply.content, allowed=allow_interactions, observations=executor.observations, context=context,run=run) if financial is None else None
                if conditional_repair and financial is not None:
                    raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
                if financial is not None:
                    from ..responses.binding import RenderedResponse
                    from ..contracts import TextBlock
                    rendered=RenderedResponse(FINANCIAL_NOTICE,blocks=(TextBlock(content=FINANCIAL_NOTICE),),financial_plan=financial)
                elif interaction is not None:
                    from ..responses.binding import RenderedResponse
                    from ..contracts import TextBlock
                    rendered=RenderedResponse(historical_text(interaction),blocks=(TextBlock(content=NOTICE),interaction))
                else:
                    rendered=render_response(reply.content,executor.observations,context,run,
                                             banking_enabled=settings.mock_banking_enabled)
            except (ProviderError,AccessDenied) as exc:
                error=str(exc) if isinstance(exc,ProviderError) else 'ACCESS_DENIED'
                if settings.capture:
                    await record('LLM_OUTPUT_CAPTURED',{'iteration':iteration,'capture':output_capture(reply,error=error,diagnostics=diagnostics(reply.content,error))})
                # Binding repair needs evidence. During selection there is none.
                # Give unsupported factual text one bounded routing review.
                review=(workflow_selection and allow_interactions and not response_replan_used
                        and iteration<max_iterations and error=='UNVERIFIED_NUMERIC_VALUE')
                retry=review or can_repair(provider,settings,executor.observations,iteration,run,error)
                # A read-only binding repair cannot produce a financial proposal.
                # Give one bounded tool-enabled recovery opportunity when a
                # workflow continuation has produced an invalid answer. Do not
                # classify user text or automatically prepare a financial action.
                partial_catalog = prefs.retrieval_mode in ('pre_retrieval', 'on_demand_retrieval')
                replan=(retry and (financial_allowed or partial_catalog) and workflow_first and not response_replan_used
                        and not workflow_selection and iteration<max_iterations)
                rejected_id=f'response-attempt-{iteration}' if retry else 'response'
                await trace.emit('RESPONSE_REJECTED',{'node_id':rejected_id,'node_type':'RESPONSE','name':rejected_id,
                    'parents':[inference],'status':'FAILED','error_code':error,'repair_scheduled':retry})
                if review:
                    response_replan_used=True; response_replan=True
                    pending_feedback=review_feedback
                    dependencies=[inference]; data_parents=[]
                    continue
                if replan:
                    response_replan_used=True; response_replan=True
                    pending_feedback = '\nThe previous final response was invalid. Re-evaluate the original goal.'
                    if financial_allowed:
                        pending_feedback += (' Financial preparation is available, not execution: if the user explicitly requested '
                                             'a transaction, use the appropriate prepare workflow, preserving all constraints.')
                    pending_feedback += (' Bind only verified results. Do not repeat satisfied reads. '
                                         'A list is not evidence of a computed result. Obtain missing calculations from tools.')
                    if partial_catalog:
                        pending_feedback += routing_guidance(approved, prefs, False, financial_allowed, settings.num_ctx)
                    dependencies=[inference]; data_parents=[]
                    continue
                if retry:
                    messages[0]['content']=original_system
                    return await repair(provider,settings,run,messages,executor.observations,context,trace,record,
                                        iteration+1,inference,error,memory=memory,return_rendered=return_rendered)
                raise ProviderError(error) from None
            if workflow_selection and allow_interactions and rendered.mode=='TEXT' and not response_replan_used and iteration<max_iterations:
                response_replan_used=True; response_replan=True
                reviewed_text=reply.content
                if settings.capture:
                    await record('LLM_OUTPUT_CAPTURED',{'iteration':iteration,'capture':output_capture(reply,error='WORKFLOW_ROUTING_REVIEW')})
                await trace.emit('RESPONSE_REJECTED',{'node_id':f'response-attempt-{iteration}','node_type':'RESPONSE','name':'routing_review','parents':[inference],'status':'FAILED','error_code':'WORKFLOW_ROUTING_REVIEW','repair_scheduled':True})
                pending_feedback=review_feedback
                dependencies=[inference]; data_parents=[]
                continue
            if settings.capture:
                await record('LLM_OUTPUT_CAPTURED',{'iteration':iteration,'capture':output_capture(reply,rendered=rendered,diagnostics=diagnostics(reply.content))})
            payload={'node_id':'response','node_type':'RESPONSE','name':'response',
                'parents':[inference,*rendered.observation_nodes],'status':'PENDING',
                'stop_reason':'FINANCIAL_PREPARATION' if rendered.financial_plan is not None else 'PENDING_INTERACTION' if rendered.interaction_refs else 'FINAL_RESPONSE_ACCEPTED','tool_proposals_consumed':count,'reuse_count':reuse_count,
                'agent_elapsed_ms':int((monotonic()-run_started)*1000)}
            if rendered.proposal is not None:
                payload.update(data_parents=list(rendered.observation_nodes),response_mode=rendered.mode,
                               binding_count=rendered.binding_count,component_count=len(rendered.blocks),component_version=1)
            if rendered.interaction_refs: payload.update(interaction_count=len(rendered.interaction_refs),response_mode='INTERACTION',component_count=len(rendered.blocks),component_version=1)
            if rendered.financial_plan is not None: payload.update(response_mode="FINANCIAL_PROPOSAL")
            await trace.emit('RESPONSE_VALIDATED',payload)
            if memory is not None and rendered.financial_plan is None: memory.accept(rendered,executor.observations,commit_proposals=not rendered.interaction_refs)
            return rendered if return_rendered else rendered.content
        if count+len(reply.calls)>min(settings.max_tool_calls,run.budget.max_tool_calls):
            if settings.capture:
                await record('LLM_OUTPUT_CAPTURED',{'iteration':iteration,'capture':output_capture(reply,error='TOOL_BUDGET')})
            raise ProviderError('TOOL_BUDGET')
        # Validate/authorize every proposed call before executing any sibling.
        if workflow_first and not conditional_repair and not active_semantic_target and not rejected_read_constraints:
            combined=read_plan.combine_terminal_reads(reply.calls,exposed,initial=workflow_selection)
            if combined:
                # ReadPlan charges the wrapper and every step. A coalesced
                # analysis must still consume the original proposal budget.
                if combined['name']!='execute_read_plan':
                    count+=len(reply.calls)-1
                reply=replace(reply,calls=({'function':combined},))
        validated=[]; fingerprints=set(); repeated=[]; redundant=[]; rejected=None
        for call in reply.calls:
            name='unrecognized_capability'
            try:
                function=call.get('function') if isinstance(call,dict) else None
                if not isinstance(function,dict) or not isinstance(function.get('name'),str):
                    raise CallEnvelopeError('MALFORMED_FUNCTION')
                capability=catalog.get(function['name'])
                if capability is None or (function['name']==DISCOVERY_NAME and DISCOVERY_NAME not in exposed): raise CallEnvelopeError('UNAVAILABLE_CAPABILITY')
                name=capability.name
                if active_semantic_target and name!=active_semantic_target:
                    raise CallEnvelopeError('SEMANTIC_REPAIR_SCOPE')
                if conditional_repair and name!='prepare_conditional_transfer':
                    raise CallEnvelopeError('CONDITION_REQUIRED')
                enforce(rejected_read_constraints,reply.calls)
                capability.authorize(context,run.scope)
                if name in ('propose_task_change','propose_memory_note') and (len(reply.calls)!=1 or memory is None or memory.proposal is not None or memory.note_proposal):
                    raise CallEnvelopeError('MEMORY_PROPOSAL_CONFLICT')
                try:
                    item=executor.validate(capability,function.get('arguments'))
                except ProviderError as exc:
                    if str(exc) != 'REPEATED_TOOL_CALL': raise
                    repeated.append(name)
                    continue
                if correcting_read and name == DISCOVERY_NAME and not set(item.arguments.names) <= read_coverage.compatible_tools(contract):
                    raise CallEnvelopeError('UNAVAILABLE_CAPABILITY')
                if workflow_first and allow_interactions and "list_accounts" in prefs.disabled:
                    from ..workflows.read_contracts import query_of
                    if (query_of(name, item.normalized) is not None or
                            (capability.source == read_plan.SOURCE and
                             any(query_of(s.tool, s.arguments) is not None for s in item.arguments.steps))):
                        raise CallEnvelopeError("UNAVAILABLE_CAPABILITY")
                if (name in workflow_names and item.normalized['completion']=='final' or capability.source in (financial_routing.SOURCE,read_plan.SOURCE)) and (len(reply.calls)!=1 or (memory is not None and (memory.proposal is not None or memory.note_proposal))):
                    raise CallEnvelopeError('TERMINAL_REQUIRES_SOLE_CALL' if len(reply.calls)!=1 else 'STAGED_MEMORY_PROPOSAL')
                if isinstance(item.arguments,financial_routing.ConditionalTransferRequest):
                    from ..workflows.conditional_transfer import grounded_terms
                    try:
                        grounded_terms(item.arguments, run.original_request)
                    except ProviderError:
                        raise CallEnvelopeError('UNBOUND_CONDITIONAL_TERMS') from None
                if name == presented_row.NAME and count + 2 > min(settings.max_tool_calls, run.budget.max_tool_calls):
                    raise ProviderError('TOOL_BUDGET')
                if capability.source==read_plan.SOURCE and count+1+len(item.arguments.steps)>min(settings.max_tool_calls,run.budget.max_tool_calls):
                    raise ProviderError('TOOL_BUDGET')
                if item.fingerprint in fingerprints: raise ProviderError('REPEATED_TOOL_CALL')
                fingerprints.add(item.fingerprint)
                if settings.capture and context.environment=='MOCK' and capability.source==financial_routing.SOURCE:
                    from ..observability.argument_stages import model_stages
                    await record('FINANCIAL_ARGUMENT_STAGES',{'iteration':iteration,'name':name,
                        **model_stages(function.get('arguments'),item.proposed,item.normalized)})
                if (bank_evidence and len(reply.calls)==1 and name=='available_capabilities'
                        and capability.source=='capability-metadata' and callable(getattr(provider,'finalize',None))):
                    redundant.append(name)
                else:
                    validated.append(item)
            except (ProviderError,AccessDenied) as exc:
                code=str(exc) if isinstance(exc,ProviderError) else 'ACCESS_DENIED'
                details=getattr(exc,'details',{'stage':'CALL_ENVELOPE','issues':[]})
                retry=(code=='INVALID_TOOL_CALL' and name!='unrecognized_capability' and not tool_repair_used and tool_repairs<max_repairs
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
                    partial=await partial_or_none(code)
                    if partial is not None: return partial
                    raise ProviderError(code) from None
                rejected_read_constraints=constraints(reply.calls) if details.get('stage')!='CALL_ENVELOPE' else []
                rejected=node
                tool_repair_used=True; tool_repairs+=1
                count+=len(reply.calls)  # rejected proposals consume budget too
                pending_feedback='\n'+repair_feedback(name,details)
                if workflow_first:
                    original_names={c.get('function',{}).get('name') for c in reply.calls
                        if isinstance(c,dict) and isinstance(c.get('function'),dict) and isinstance(c['function'].get('name'),str)}
                    if original_names and original_names<=exposed:
                        # A structural batch rejection can change the plan, using
                        # originally advertised tools or explicit discovery. No
                        # hidden capability is executed by the repair itself.
                        if details.get('stage')=='CALL_ENVELOPE':
                            original_names.update(exposed & {DISCOVERY_NAME,'execute_read_plan'})
                        if name == 'compare_financial_totals':
                            original_names.update(exposed & {DISCOVERY_NAME, 'aggregate_and_present'})
                        if 'execute_read_plan' in original_names:
                            original_names.update(exposed & set(read_plan.ALLOWED))
                        repair_targets=frozenset(original_names)
                        pending_feedback+=' Replan using advertised schemas; no rejected calls ran.'
                        if 'aggregate_and_present' in repair_targets and 'query_and_present' not in repair_targets:
                            from ..workflows.informational import field_hint
                            pending_feedback+=field_hint()
                if rejected_read_constraints:
                    from .repair_constraints import repair_scope
                    pending_feedback += repair_scope(rejected_read_constraints)
                if name=='prepare_conditional_transfer' and name in exposed:
                    # A correction cannot replace a conditional action with an
                    # unconditional one, even if a provider ignores tool exposure.
                    conditional_repair=True
                    repair_targets=frozenset({name})
                    pending_feedback=('\nThe conditional terms were invalid. Copy the exact original comparison words, '
                        'threshold and transfer amount phrases including currency. Keep original digits, aliases, '
                        'wording and roles. No conversion. If ambiguous, ask for clarification without preparing anything.')
                dependencies=list(dict.fromkeys([inference,*data_parents])); pending_repair=node
                break
        if rejected:
            continue
        rejected_read_constraints=[]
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
            if active_semantic_target and semantic_fallback is not None:
                partial=await partial_or_none(code)
                if partial is not None: return partial
            if retry:
                await trace.emit('RESPONSE_REJECTED',{'node_id':f'response-attempt-{iteration}','node_type':'RESPONSE',
                    'name':f'response-attempt-{iteration}','parents':[inference],'status':'FAILED','error_code':code,'repair_scheduled':True})
                messages[0]['content']=original_system
                return await repair(provider,settings,run,messages,executor.observations,context,trace,record,
                                    iteration+1,inference,code,memory=memory,return_rendered=return_rendered)
            raise ProviderError(code)
        # A hidden known tool is not executable until its native schema has
        # been exposed. All calls above were validated; no sibling is dispatched.
        hidden=sorted({v.capability.name for v in validated if v.capability.name not in exposed})
        if hidden and (hybrid or repair_omit):
            within_budget=(DISCOVERY_NAME not in hidden and not (set(hidden)&set(omit)) and iteration<max_iterations
                           and count+len(reply.calls)<min(settings.max_tool_calls,run.budget.max_tool_calls))
            if workflow_selection:
                # A hallucinated low-level call is not a request for agent mode.
                # Retry the routing decision at most once without exposing or
                # executing any hidden primitive. Explicit discovery is required.
                allowed=within_budget and not routing_retry_used
                routing_retry_used=True
            else:
                allowed=within_budget and discovery.expand_once(hidden)
            for name in hidden:
                await trace.emit('TOOL_REJECTED',{'node_id':uuid4().hex,'node_type':catalog[name].node_type,
                    'parents':[inference],'name':name,'status':'FAILED','error_code':'TOOL_SCHEMA_REQUIRED','repair_scheduled':allowed})
            if settings.capture:
                await record('LLM_OUTPUT_CAPTURED',{'iteration':iteration,'capture':output_capture(reply,error='TOOL_SCHEMA_REQUIRED')})
            if not allowed:
                raise ProviderError('INVALID_TOOL_CALL')
            count+=len(reply.calls)
            pending_feedback=('\nRouting decision rejected: hidden tools were NOT executed or exposed. Choose an advertised terminal workflow for the complete goal, or explicitly discover missing capabilities for a complex goal.' if workflow_selection else '\nPreviously proposed calls were not executed. Newly exposed schemas are available; replan and call only needed tools.')
            schema_recovery=True; dependencies=[inference]; data_parents=[]
            continue
        if financial_allowed and workflow_first and len(validated)==1:
            from ..workflows.goal_tracking import lost_condition
            if lost_condition(validated[0],run.original_request):
                item=validated[0]
                retry=not goal_review_used and iteration<max_iterations and count+len(reply.calls)<min(settings.max_tool_calls,run.budget.max_tool_calls)
                await trace.emit('TOOL_REJECTED',{'node_id':uuid4().hex,'node_type':item.capability.node_type,'parents':[inference],'name':item.capability.name,'status':'FAILED','error_code':'INVALID_TOOL_CALL','tool_diagnostics':{'stage':'GOAL_COVERAGE','issues':[{'reason':'EXPLICIT_CONDITION_UNBOUND'}]},'repair_scheduled':retry})
                if settings.capture: await record('LLM_OUTPUT_CAPTURED',{'iteration':iteration,'capture':output_capture(reply,error='INVALID_TOOL_CALL')})
                if not retry:
                    partial=await partial_or_none('INVALID_TOOL_CALL')
                    if partial is not None: return partial
                    raise ProviderError('INVALID_TOOL_CALL')
                count+=len(reply.calls); goal_review_used=True; schema_recovery=True; response_replan=True
                pending_feedback='\nThe explicit comparison and second monetary amount were not preserved. Replan the complete original request with an advertised condition-aware workflow (discover if necessary), or clarify. No rejected calls ran.'
                dependencies=[inference]; data_parents=[]
                continue
        # An independent, tool-free pass checks the first ordinary read before
        # dispatch. Neither discovery nor schema repair resets its constraints.
        if (contract is None and workflow_first and not bank_evidence and not active_semantic_target
                and all(o.tool_name == DISCOVERY_NAME for o in executor.observations.values())
                and read_coverage.eligible(validated) and callable(getattr(provider, 'review_read', None))):
            if iteration >= max_iterations:
                raise ProviderError('ITERATION_BUDGET')
            if settings.capture:
                await record('LLM_OUTPUT_CAPTURED', {'iteration': iteration, 'capture': output_capture(reply,
                    validated_calls=[{'function': {'name': c.capability.name, 'arguments':
                        c.proposed if c.capability.trace_arguments else {}}} for c in validated])})
            reviewing = reply
            dependencies = [inference]
            data_parents = []
            continue
        if contract is not None and not all(c.capability.name == DISCOVERY_NAME for c in validated):
            if not read_coverage.covers(contract, validated, preserved_scopes):
                count += len(validated)
                retry = (not correcting_read and iteration < max_iterations
                         and count < min(settings.max_tool_calls, run.budget.max_tool_calls))
                for item in validated:
                    await trace.emit('TOOL_REJECTED', {'node_id': uuid4().hex, 'node_type': item.capability.node_type,
                        'parents': [inference], 'name': item.capability.name, 'status': 'FAILED',
                        'error_code': 'INVALID_TOOL_CALL', 'repair_scheduled': retry,
                        'tool_diagnostics': {'stage': 'GOAL_COVERAGE', 'issues': [{'reason': 'READ_OUTPUT_MISMATCH'}]}})
                if settings.capture and not audited:
                    await record('LLM_OUTPUT_CAPTURED', {'iteration': iteration, 'capture': output_capture(reply, error='INVALID_TOOL_CALL')})
                if not retry:
                    raise ProviderError('INVALID_TOOL_CALL')
                preserved_scopes = tuple(read_coverage.preserved_scopes(validated))
                # An independently revised workflow may itself need schema
                # repair. The original run-wide repair ceiling still applies.
                tool_repair_used = False
                correcting_read = True
                dependencies = [inference]
                data_parents = []
                continue
            contract = None
            preserved_scopes = ()
            correcting_read = False
        if workflow_first and allow_interactions and 'list_accounts' in catalog:
            from ..workflows.transaction_scope import before_dispatch
            validated,scope_response,scope_mode=await before_dispatch(validated,executor,catalog,settings,context,run)
            if scope_mode:
                await record('TRANSACTION_SCOPE_RESOLVED',{'mode':scope_mode,'inference_id':inference})
            if scope_response is not None:
                if settings.capture and not audited:
                    await record('LLM_OUTPUT_CAPTURED',{'iteration':iteration,'capture':output_capture(reply,validated_calls=[{'function':{'name':item.capability.name,'arguments':item.proposed if item.capability.trace_arguments else {}}} for item in validated])})
                await trace.emit('RESPONSE_VALIDATED',{'node_id':'response','node_type':'RESPONSE','name':'response','parents':[inference],
                    'status':'PENDING','stop_reason':'PENDING_INTERACTION','workflow_name':'transaction_scope','response_mode':'INTERACTION','component_count':1})
                return scope_response if return_rendered else scope_response.content
        if settings.capture and not audited:
            await record('LLM_OUTPUT_CAPTURED', {'iteration':iteration,'capture':output_capture(reply,validated_calls=[{'function':{'name':item.capability.name,'arguments':item.proposed if item.capability.trace_arguments else {}}} for item in validated])})
        count+=len(validated)
        messages.append({'role':'assistant','content':'','tool_calls':[
            {'function':{'name':item.capability.name,'arguments':item.proposed}} for item in validated]})
        prior_ids=set(executor.observations)
        results=await executor.batch(validated,inference)
        reused=sum(obs.observation_id in prior_ids for obs,_ in results)
        reuse_count+=reused; previous_batch_reused=bool(reused)
        discovery.accept(results)
        # Only actual new, validated banking evidence opens a new repair stage.
        # Reused reads or schema discovery alone cannot replenish the allowance.
        if workflow_first and any(obs.observation_id not in prior_ids and obs.source in BANK_DATA_SOURCES for obs,_ in results):
            tool_repair_used=False
        if len(validated)==1 and validated[0].capability.source==read_plan.SOURCE:
            plan=validated[0].arguments
            rendered=await read_plan.execute_plan(plan,executor,catalog,inference,context,run)
            count+=len(plan.steps)
            await trace.emit('RESPONSE_VALIDATED',{'node_id':'response','node_type':'RESPONSE','name':'response',
                'parents':[inference,*rendered.observation_nodes],'data_parents':list(rendered.observation_nodes),
                'status':'PENDING','stop_reason':'WORKFLOW_FINAL_RESPONSE','workflow_name':'execute_read_plan',
                'response_mode':rendered.mode,'binding_count':rendered.binding_count,'component_count':len(rendered.blocks),
                'component_version':1,'tool_proposals_consumed':count,'reuse_count':reuse_count,
                'agent_elapsed_ms':int((monotonic()-run_started)*1000)})
            if memory is not None: memory.accept(rendered,executor.observations)
            return rendered if return_rendered else rendered.content
        if len(validated)==1 and validated[0].capability.source==financial_routing.SOURCE:
            if not financial_allowed: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
            rendered=financial_routing.render(validated[0],results[0][0],context,run)
            await trace.emit('RESPONSE_VALIDATED',{'node_id':'response','node_type':'RESPONSE','name':'response',
                'parents':[inference,*rendered.observation_nodes],'data_parents':list(rendered.observation_nodes),
                'status':'PENDING','stop_reason':'FINANCIAL_PREPARATION','workflow_name':rendered.terminal_workflow,
                'workflow_outcome':'WAITING_USER','response_mode':rendered.mode,'component_count':len(rendered.blocks),
                'component_version':1,'tool_proposals_consumed':count,'reuse_count':reuse_count,
                'agent_elapsed_ms':int((monotonic()-run_started)*1000)})
            return rendered if return_rendered else rendered.content
        if len(validated)==1 and validated[0].capability.name in workflow_names and validated[0].normalized['completion']=='final':
            from ..workflows.informational import render_terminal
            observation,_=results[0]
            try:
                if validated[0].capability.name == presented_row.NAME:
                    rendered = await presented_row.refresh(observation, executor, catalog, inference)
                    count += int(observation.data['status'] == 'SUCCESS')
                else:
                    rendered=render_terminal(validated[0],observation,executor.observations,context,run)
            except ProviderError as exc:
                if str(exc)!='INVALID_RESPONSE_BINDING': raise
                await trace.emit('RESPONSE_REJECTED',{'node_id':f'response-attempt-{iteration}','node_type':'RESPONSE',
                    'name':f'response-attempt-{iteration}','parents':[inference,observation.producer_node_id],
                    'data_parents':[observation.producer_node_id],'status':'FAILED','error_code':'INVALID_RESPONSE_BINDING',
                    'workflow_name':validated[0].capability.name,'workflow_outcome':'CONTINUE_AGENT'})
                pending_feedback='\nTerminal presentation was invalid. Use scoped evidence and finalize with a valid bound response or continue only for missing evidence.'
            else:
                capability=validated[0].capability
                status=observation.data.get('status')
                if (status in capability.recoverable_statuses and not semantic_recovery_used
                        and callable(getattr(provider,'repair_tools',None))
                        and iteration<max_iterations and count<min(settings.max_tool_calls,run.budget.max_tool_calls)
                        and tool_repairs<max_repairs):
                    semantic_recovery_used=True; tool_repairs+=1; tool_repair_used=True
                    semantic_fallback=rendered
                    semantic_target=capability.name
                    pending_repair=observation.producer_node_id
                    repair_targets=frozenset({capability.name})
                    pending_feedback=('\nThe previous read ran but did not satisfy the requested scope. '
                        'Backend result status: '+status+'. Re-extract the original request, preserving every '
                        'explicit entity, selector and evaluation. Do not substitute another entity or widen scope. '
                        'Retry the same read with corrected arguments; if uncertain ask for clarification.')
                    messages.append({'role':'tool','tool_name':capability.name,'content':json.dumps({
                        'observation_id':observation.observation_id,'data':model_data(observation.data,settings)},ensure_ascii=False)})
                    dependencies=[observation.producer_node_id]; data_parents=dependencies.copy()
                    await trace.emit('RESPONSE_REJECTED',{'node_id':f'response-attempt-{iteration}','node_type':'RESPONSE',
                        'name':f'response-attempt-{iteration}','parents':[inference,*dependencies],
                        'status':'FAILED','error_code':status,'workflow_outcome':'CONTINUE_AGENT','repair_scheduled':True})
                    continue
                await trace.emit('RESPONSE_VALIDATED',{'node_id':'response','node_type':'RESPONSE','name':'response',
                    'parents':[inference,*rendered.observation_nodes], 'data_parents':list(rendered.observation_nodes),
                    'status':'PENDING','stop_reason':'PENDING_INTERACTION' if rendered.interaction_refs else 'WORKFLOW_FINAL_RESPONSE','workflow_name':rendered.terminal_workflow,
                    'response_mode':rendered.mode,'binding_count':rendered.binding_count,'component_count':len(rendered.blocks),
                    'component_version':1,'tool_proposals_consumed':count,'reuse_count':reuse_count,
                    'agent_elapsed_ms':int((monotonic()-run_started)*1000)})
                if memory is not None: memory.accept(rendered,executor.observations,commit_proposals=not rendered.interaction_refs)
                return rendered if return_rendered else rendered.content
        # Explicit continuation/discovery or a failed terminal presentation
        # is the only handoff to iterative reasoning. Valid terminal calls return above.
        # Discovery provides no banking evidence. In retrieval modes keep
        # the selection contract until the first actual tool has run.
        keep_selecting = (workflow_selection and prefs.retrieval_mode in ('on_demand_retrieval', 'pre_retrieval')
                          and all(item.capability.name == DISCOVERY_NAME for item in validated))
        if workflow_selection and not keep_selecting:
            original_system=original_system.replace(SYSTEM_WORKFLOW,banking_system(financial_allowed).replace(
                'Use list_accounts for account summary; cards are not extra assets. query_banking for filters/sort/relations; discover fields if needed.',
                'Prefer terminal workflows when sufficient. Cards are not extra assets. Discover fields or primitive tools only when needed.'),1)
            if legacy_proposals:
                financial_detail=financial_routing.LEGACY_DETAIL
                original_system=original_system.removesuffix(hint)+financial_detail+hint if hint and original_system.endswith(hint) else original_system+financial_detail
                system_extra=system_extra.removesuffix(hint)+financial_detail+hint if hint and system_extra.endswith(hint) else system_extra+financial_detail
        workflow_selection=keep_selecting
        # Keep native tool results in the exact original call order, even when
        # their completion order differs. No partial tool role groups.
        for item,(observation,_) in zip(validated,results):
            messages.append({'role':'tool','tool_name':item.capability.name,'content':json.dumps({
                'observation_id':observation.observation_id,'data':model_data(observation.data,settings)},ensure_ascii=False,separators=(',',':'))})
        dependencies=[node for _,node in results]; data_parents=dependencies.copy()
        if (workflow_first and not allow_financial and reused==len(results) and reused
                and all(item.capability.source in BANK_DATA_SOURCES for item in validated)
                and (memory is None or (memory.proposal is None and not memory.note_proposal))
                and can_repair(provider,settings,executor.observations,iteration,run,'REPEATED_TOOL_CALL')):
            # All calls were reused, so no new evidence was gained. Do not give
            # the model another unconstrained tool turn. It may explicitly
            # return insufficient_data if the goal still cannot be completed.
            code='REPEATED_TOOL_CALL'
            await trace.emit('RESPONSE_REJECTED',{'node_id':f'response-attempt-{iteration}','node_type':'RESPONSE',
                'name':f'response-attempt-{iteration}','parents':[inference],'status':'FAILED','error_code':code,
                'repair_scheduled':True,'progress':'NO_NEW_EVIDENCE'})
            messages[0]['content']=original_system
            return await repair(provider,settings,run,messages,executor.observations,context,trace,record,
                                iteration+1,inference,code,memory=memory,return_rendered=return_rendered)
    partial=await partial_or_none('ITERATION_BUDGET')
    if partial is not None: return partial
    raise ProviderError('ITERATION_BUDGET')
