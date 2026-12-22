"""Single-process bounded scheduler. Durable state is owned by repositories."""
import asyncio
import logging
import time
from contextlib import AsyncExitStack
from datetime import datetime, timezone
from uuid import uuid4
from ..contracts import ExecutionEvent, RunStatus, Response, ResponseOrigin
from app.v3.application.ports.storage import VersionConflict, StorageUnavailable
from ..intelligence.provider import OllamaProvider, MockProvider, ProviderError
from ..intelligence.vllm import VLLMProvider
from ..agent.loop import execute
from ..agent.registry import banking_registry, CapabilityRegistry
from ..agent.capabilities import initial_capabilities
from ..banking.provider import build_banking_provider, BankingProvider
from ..data_access.service import SemanticBankingService
from ..computation.engine import ComputationService
from app.v3.domain.security.synthetic_text import safe_text
from ..state.memory import MemorySession

TERMINAL = {RunStatus.COMPLETED, RunStatus.FAILED, RunStatus.CANCELLED}


class AgentRuntime:
    def __init__(self, settings, repository, provider=None, bank=None):
        self.settings = settings
        self.repo = repository
        self.provider = provider if provider is not None else (MockProvider() if settings.intelligence_provider == 'mock' else VLLMProvider(settings) if settings.intelligence_provider == 'vllm' else OllamaProvider(settings))
        if settings.banking_provider == 'omidbank' and bank is not None:
            raise StorageUnavailable('BANKING_PROVIDER_MISMATCH')
        banking = (BankingProvider(bank) if bank is not None else build_banking_provider(repository)) if settings.mock_banking_enabled else None
        self.bank = banking.reader if banking is not None else None
        self.semantic = SemanticBankingService(self.bank, settings=settings) if self.bank is not None else None
        self.computation = ComputationService(self.semantic) if self.semantic is not None else None
        from ..banking.provider import financial_service
        self.financial = financial_service(repository, banking) if settings.financial_workflows_enabled and banking is not None and (banking.remote or banking.local_transactions is not None) else None
        self.capabilities = banking_registry(self.bank, service=self.semantic,computation=self.computation,settings=settings) if self.bank else initial_capabilities()
        if self.financial is not None:
            self.capabilities=CapabilityRegistry([*self.capabilities.values(),self.financial.directory_capability()])
        self.slots = asyncio.Semaphore(settings.max_concurrent_inferences)
        self.admission = asyncio.Lock()
        self.tasks = {}
        self.ready = False
        self.ownership = AsyncExitStack()

    async def start(self):
        # Single worker deployment only. No replay of interrupted requests.
        try:
            await self.ownership.enter_async_context(self.repo.agent_ownership())
            await self.repo.recover_interrupted_runs()
        except StorageUnavailable:
            await self.ownership.aclose()
            logging.getLogger("niusha.v3.agent").warning("AGENT_STARTUP_UNAVAILABLE")
            return
        self.ready = True

    async def close(self):
        self.ready = False
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        try:
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            await self.ownership.aclose()

    async def submit(self, context, client_id, content, version, *, selection_token=None):
        if not safe_text(content):
            raise ValueError("Invalid synthetic message")
        async with self.admission:
            if not self.ready or len(self.tasks) >= 32:
                raise StorageUnavailable('AGENT_UNAVAILABLE_OR_QUEUE_FULL')
            run = await self.repo.accept_message(context, client_id, content, version, **({"selection_token": selection_token} if selection_token and self.settings.interaction_fast_path_enabled else {}))
            if run.status == RunStatus.QUEUED and run.run_id not in self.tasks:
                task = asyncio.create_task(self._run(context, run))
                self.tasks[run.run_id] = task
                task.add_done_callback(lambda t: self._done(run.run_id, t))
            return run

    async def submit_interaction(self, context, interaction_id, body):
        async with self.admission:
            if not self.ready or len(self.tasks) >= 32:
                raise StorageUnavailable('AGENT_UNAVAILABLE_OR_QUEUE_FULL')
            run = await self.repo.accept_interaction(context,interaction_id,body)
            if run.status == RunStatus.QUEUED and run.run_id not in self.tasks:
                task=asyncio.create_task(self._run(context,run))
                self.tasks[run.run_id]=task
                task.add_done_callback(lambda t: self._done(run.run_id,t))
            return run

    async def cancel(self, context, run_id):
        """Durable cancellation wins by optimistic version, not task timing.

        If completion already committed, return that actual outcome. Financial
        execution is independent and is never reversed by cancelling a Run.
        """
        context.require_access(context.scope,permissions=frozenset({'conversation.write'}))
        async with self.admission:
            for _ in range(4):
                run=await self.repo.get_run(context,run_id)
                if run.status in TERMINAL: return run
                if run.status not in (RunStatus.QUEUED,RunStatus.RUNNING):
                    raise VersionConflict('RUN_NOT_CANCELLABLE')
                try:
                    result=await self._transition(context,run,RunStatus.CANCELLED,termination_reason='USER_CANCELLED')
                except VersionConflict:
                    continue
                task=self.tasks.get(run_id)
                if task is not None and not task.done(): task.cancel()
                return result
            raise VersionConflict('RUN_CANCELLATION_CONFLICT')

    def _done(self, run_id, task):
        self.tasks.pop(run_id, None)
        if not task.cancelled() and task.exception() is not None:
            self.ready = False
            logging.getLogger('niusha.v3.agent').error('RUN_PERSISTENCE_FAILED: restart required')

    async def _transition(self, context, run, status, **kwargs):
        for _ in range(3):
            state = await self.repo.state(context)
            try:
                return await self.repo.transition_run(context, run.run_id, expected_run_version=run.version,
                    expected_state_version=state.version, status=status, **kwargs)
            except VersionConflict:
                fresh = await self.repo.get_run(context, run.run_id)
                if fresh.version != run.version or state.active_run_ref != run.run_id:
                    raise
        raise VersionConflict('RUN_TRANSITION_CONFLICT')

    async def _record(self, context, run, kind, payload):
        # Keep the actual token window with the run, even when capture is off.
        # A later configuration change must not change historical percentages.
        if kind in ('INFERENCE_STARTED', 'NARRATION_COMPLETED'):
            payload = {**payload, 'context_limit_tokens': self.settings.num_ctx}
        for _ in range(3):
            state = await self.repo.state(context)
            if state.active_run_ref != run.run_id:
                raise VersionConflict('RUN_NOT_ACTIVE')
            proposed = state.model_copy(update={'version': state.version+1, 'last_event_sequence': state.last_event_sequence+1})
            event = ExecutionEvent(**context.scope.model_dump(), event_id=uuid4().hex,
                sequence=proposed.last_event_sequence, type=kind, run_id=run.run_id,
                trace_id=run.run_id, node_id=payload.get('node_id'), payload=payload, timestamp=datetime.now(timezone.utc))
            try:
                await self.repo.update_state(context, state.version, proposed, event)
                return
            except VersionConflict:
                continue
        raise VersionConflict('EVENT_CONFLICT')

    async def _run(self, context, run):
        acquired = False
        stage = 'QUEUE'
        try:
            await asyncio.wait_for(self.slots.acquire(), self.settings.queue_timeout_seconds)
            acquired = True
            run = await self._transition(context, run, RunStatus.RUNNING)
            stage = 'AGENT_EXECUTION'
            memory = MemorySession(context,run,await self.repo.state(context))
            fast_path = False
            async def process():
                nonlocal fast_path
                if self.settings.interaction_fast_path_enabled and run.selection_token and self.financial is not None:
                    started=time.monotonic()
                    status, choice=await self.financial.resolve_text_choice(context,run)
                    if status != "NO_MATCH":
                        from ..responses.binding import RenderedResponse
                        from ..contracts import TextBlock
                        fast_path=True
                        await self._record(context,run,"GRAPH_STARTED",{"node_id":"request","node_type":"USER_INTERACTION","name":"user_request","status":"SUCCESS","parents":[]})
                        await self._record(context,run,"DETERMINISTIC_SELECTION",{"node_id":"fast-path","node_type":"WORKFLOW","name":"deterministic_selection","status":"SUCCESS","parents":["request"],"resolution":status,"rule":choice.rule if choice else "none","llm_bypassed":True,"duration_ms":int((time.monotonic()-started)*1000)})
                        text={"STALE":"گزینه‌ها تغییر کرده‌اند. لطفاً گزینه موردنظر را دوباره بررسی و انتخاب کنید.","AMBIGUOUS":"انتخاب مبهم است؛ لطفاً گزینه دقیق را مشخص کنید.","INVALID_SELECTION":"این گزینه قابل انتخاب نیست؛ لطفاً گزینه دیگری انتخاب کنید."}.get(status,"انتخاب شما ثبت شد؛ عملیات هنوز انجام نشده است.")
                        await self._record(context,run,"RESPONSE_VALIDATED",{"node_id":"response","node_type":"RESPONSE","name":"response","status":"PENDING","parents":["fast-path"]})
                        return RenderedResponse(text,blocks=(TextBlock(type="text",content=text),),financial_plan=choice,terminal_workflow="deterministic_selection")
                history = await self.repo.messages(context, 100)
                # The agent has no execution/confirmation permission, even when
                # a trusted HTTP principal can confirm a synthetic operation.
                agent_context=context.model_copy(update={'permissions':context.permissions-{'mock_banking.confirm','mock_banking.reset','omidbank.confirm'}})
                from app.v3.domain.financial.domain import PERMISSION as FINANCIAL_PERMISSION
                active_transfer=await self.financial.active_transfer(context,run) if self.financial is not None and self.settings.workflow_first_enabled and FINANCIAL_PERMISSION.issubset(context.permissions) else None
                return await execute(self.provider, self.settings, run, history,
                    lambda kind, payload: self._record(context, run, kind, payload), agent_context, self.capabilities, memory=memory, return_rendered=True, allow_interactions=True, allow_financial=self.financial is not None, active_transfer=active_transfer)
            deadline=time.monotonic()+self.settings.run_timeout_seconds
            rendered = await asyncio.wait_for(process(), self.settings.run_timeout_seconds)
            stage = 'RESPONSE_COMPOSITION'
            response = Response(**run.scope.model_dump(), response_id=uuid4().hex, run_id=run.run_id,
                created_at=datetime.now(timezone.utc), origin=ResponseOrigin.BACKEND if rendered.fallback or rendered.terminal_workflow else ResponseOrigin.HYBRID if rendered.proposal or rendered.interaction_refs else ResponseOrigin.AGENT, blocks=rendered.blocks,binding_refs=rendered.binding_refs,interaction_refs=rendered.interaction_refs)
            content=rendered.content
            narration=None
            try:
                from ..responses.narration import enabled, generate, financial_facts, fingerprint, informational_facts, Narration, attach
                if not fast_path and enabled(self.settings) and hasattr(self.provider,'narrate'):
                    facts=None; signature=None
                    try:
                        if rendered.financial_plan is not None and self.financial is not None:
                            async def preview():
                                state=await self.repo.state(context)
                                async with self.repo.connection() as conn:
                                    return await self.financial.prepare_for_run(conn,context,state,run,rendered.financial_plan,preview=True)
                            remaining=deadline-time.monotonic()
                            if remaining>0:
                                row=await asyncio.wait_for(preview(),min(remaining,self.settings.storage_timeout_seconds))
                                facts=financial_facts(row,rendered.financial_plan)
                                signature=fingerprint(row,rendered.financial_plan)
                        else:
                            facts=informational_facts(rendered,self.settings)
                    except Exception:
                        facts=None
                    if facts is not None:
                        started=time.monotonic()
                        text,meta=await generate(self.provider,self.settings,run.original_request,facts,
                            timeout=min(self.settings.narration_timeout_seconds,deadline-time.monotonic()))
                        await self._record(context,run,'NARRATION_COMPLETED',{'name':'response_narration',
                            'duration_ms':int((time.monotonic()-started)*1000),**meta})
                        if text:
                            if rendered.financial_plan is not None:
                                narration=Narration(text,signature)
                            else:
                                response,content=attach(response,content,text)
            except Exception as exc:
                narration=None
                logging.getLogger('niusha.v3.agent').warning('NARRATION_FALLBACK: %s',type(exc).__name__)
            stage = 'RESPONSE_PERSISTENCE'
            changes = {'memory':memory.accepted} if memory.accepted is not None else {}
            if rendered.financial_plan is not None:
                if self.financial is None: raise ProviderError('INVALID_FINANCIAL_PROPOSAL')
                await self._transition(context, run, RunStatus.COMPLETED, assistant_content=content,
                    assistant_response=response, termination_reason='FINANCIAL_PREPARATION', financial_plan=rendered.financial_plan,
                    **({'narration':narration} if narration is not None else {}))
                return
            await self._transition(context, run, RunStatus.COMPLETED, assistant_content=content, assistant_response=response, termination_reason="VERIFIED_EVIDENCE_FALLBACK" if rendered.fallback else "PENDING_INTERACTION" if rendered.interaction_refs else "WORKFLOW_FINAL_RESPONSE" if rendered.terminal_workflow else "FINAL_RESPONSE_ACCEPTED", **changes)
        except asyncio.CancelledError:
            fresh=await self.repo.get_run(context,run.run_id)
            if fresh.status not in TERMINAL:
                try: await self._transition(context, fresh, RunStatus.CANCELLED, termination_reason='SERVER_SHUTDOWN')
                except VersionConflict:
                    if (await self.repo.get_run(context,run.run_id)).status not in TERMINAL: raise
            raise
        except Exception as exc:
            reason = ('INFERENCE_OR_RUN_TIMEOUT' if acquired else 'QUEUE_TIMEOUT') if isinstance(exc, TimeoutError) else (
                str(exc) if isinstance(exc, ProviderError) and str(exc) in {
                    'INCOMPLETE_RESPONSE','INVALID_RESPONSE','INVALID_TOOL_CALL','INVALID_METRICS',
                    'PROVIDER_UNAVAILABLE_OR_INVALID','CONTEXT_BUDGET','UNSAFE_OR_EMPTY_RESPONSE','EMPTY_RESPONSE','SENSITIVE_CONTENT_DETECTED','UNVERIFIED_NUMERIC_VALUE','RESPONSE_LENGTH_EXCEEDED','INVALID_RESPONSE_FORMAT','INVALID_RESPONSE_BINDING','RESPONSE_REPAIR_FAILED',
                    'COMPUTATION_OVERFLOW','COMPUTATION_INPUT_BUDGET','COMPUTATION_RESULT_BUDGET','INVALID_COMPUTATION_UNIT','INVALID_COMPUTATION_VALUE','TOOL_BUDGET','REPEATED_TOOL_CALL','REDUNDANT_CAPABILITY_CALL','INVALID_REFERENCE','ACCESS_DENIED','TOOL_TIMEOUT','INVALID_TOOL_RESULT','TOOL_RESULT_BUDGET','TOOL_FAILED','STORAGE_UNAVAILABLE','ITERATION_BUDGET','REMOTE_MODEL_DENIED','NATIVE_TOOLS_UNAVAILABLE','UNSAFE_INPUT','CONTEXT_SCOPE_MISMATCH','INVALID_FINANCIAL_PROPOSAL'} else 'RUN_FAILED')
            if isinstance(exc,(ProviderError,StorageUnavailable)) and str(exc) in {
                    'OMIDBANK_READ_FAILED','OMIDBANK_EXTENSION_FAILED','OMIDBANK_INCOMPLETE_SCHEDULE',
                    'OMIDBANK_MAPPING_FAILED','OMIDBANK_ENTITY_UNAVAILABLE','OMIDBANK_RECEIPT_MISMATCH'}:
                reason=str(exc)
                stage='BANKING_PROVIDER'
            # Never log exception values, locals or chained provider payloads.
            import traceback
            frames=traceback.extract_tb(exc.__traceback__)
            logger=logging.getLogger('niusha.v3.agent')
            logger.error('Run failed at %s (%s): %s',stage,type(exc).__name__,
                ' -> '.join(f'{frame.name}:{frame.lineno}' for frame in frames))
            diagnostics={'error_type':type(exc).__name__,'error_stage':stage,
                'error_component':'StorageAdapter' if stage=='RESPONSE_PERSISTENCE' else 'AgentRuntime',
                'error_message':reason,'recoverable':False,'fallback_applied':False}
            # A durable cancellation/completion may have won the race.
            fresh=await self.repo.get_run(context,run.run_id)
            if fresh.status not in TERMINAL:
                try: await self._transition(context, fresh, RunStatus.FAILED, termination_reason=reason, failure_diagnostics=diagnostics)
                except VersionConflict:
                    if (await self.repo.get_run(context,run.run_id)).status not in TERMINAL: raise
        finally:
            if acquired:
                self.slots.release()
