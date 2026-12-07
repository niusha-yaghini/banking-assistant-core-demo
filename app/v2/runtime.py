"""Provider-independent single-inference session orchestration."""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import perf_counter
from typing import Callable, Protocol
from uuid import uuid4

from pydantic import ValidationError

from .amount_normalization import normalize_amount
from .banking import AuthorizedExecution, BankingError, BankingService, ExecutionOutcome, ExecutionStatus, transfer_source_type
from .banking_models import Card
from .conditions import BALANCE_OPERATOR_LABELS, BalanceConditionEvaluation, BalancePredicate, PendingBalanceCondition
from .context import AgentContext, InputProfile, project_chat, project_history, project_state, project_tool_catalog, project_user_text
from .contracts import AgentRequest, Contract, ErrorCategory, PresentedConfirmation, RequestContext, StructuredError
from .destination_collection import REGISTRATION_CHOICES, contains_private_destination_number, offers_registration_consent
from .financial_diagnostics import FinancialDiagnostics, active_confirmation
from .intelligence import GenerationConfig, LLMMessage, LLMProvider, LLMRequest, LLMResponse, LLMToolCall, ProviderError
from .memory_stores import MemoryStores
from .response_generator import render_response, render_reconciliation_response
from .recent_references import HISTORY_LIMIT, ResourceOrigin, active_references, ground_related_source, recent_references
from .reference_resolution import recipient_candidates, reference_options, source_candidates
from .state import EDITABLE_PARAMETERS, BalanceTaskData, ConfirmationState, FieldEvidence, PendingInput, TaskState, TaskStatus as Status
from .storage import ChatRecord, ToolCallStatus, ToolHistoryRecord, TraceRecord
from .system_prompt import PROMPT_VERSION, SYSTEM_PROMPT
from .task_alternatives import RECOVERABLE_FIELDS, active_pending_choices, correction_input, pending_choice_index
from .task_manager import apply_transition, error, preflight, replace_task, with_task
from .tool_composition import build_tool_registry
from .tools import BalanceResultData, ConversationType, MoneyTransferInput, TaskActionResultData, ToolResult, ToolResultData, ToolResultStatus
from .workflows import VerifiedApproval, WorkflowResult


class ApprovalVerifier(Protocol):
    def __call__(self, request: AgentRequest, presentation: ConfirmationState) -> bool:
        """Verify explicit approval from independent trusted interaction evidence."""
        ...


class SemanticValidator(Protocol):
    def __call__(self, request: AgentRequest, tool: str, arguments: Contract,
                 task: TaskState | None) -> StructuredError | None:
        """Independently check intent evidence, including prepared terms on confirm."""
        ...


@dataclass(frozen=True)
class StagedArguments:
    arguments: Contract
    grounded: tuple[str, ...]
    missing: tuple[str, ...]
    unresolved: tuple[str, ...]
    observations: dict[str, dict[str, str | int]] = field(default_factory=dict)
    error: StructuredError | None = None
    argument_policy: dict[str, dict[str, str]] = field(default_factory=dict)
    # Trusted evidence for values canonicalized during preflight, scoped to this call.
    canonical_evidence: dict[str, FieldEvidence] = field(default_factory=dict)


class AgentRuntime:
    def __init__(self, provider: LLMProvider, bank: BankingService, registry, stores: MemoryStores, *,
                 model: str, generation: GenerationConfig | None = None, input_profile: InputProfile = InputProfile.COMPACT,
                 verify_approval: ApprovalVerifier | None = None, validate_semantics: SemanticValidator | None = None,
                 respond=render_response, clock=lambda: datetime.now(UTC), record_evidence=None,
                 interaction_context=None,
                 stage_arguments: Callable[[AgentRequest, Contract, TaskState | None], StagedArguments | None] | None = None,
                 validate_preparation: Callable[[TaskState | None], StructuredError | None] | None = None):
        self.provider = provider
        self.bank = bank
        self.registry = registry
        self.stores = stores
        self.model = model
        self.input_profile = InputProfile(input_profile)
        self.generation = generation or GenerationConfig()
        self.verify_approval = verify_approval
        self.validate_semantics = validate_semantics
        self.respond = respond
        self.clock = clock
        self.record_evidence = record_evidence
        self.interaction_context = interaction_context
        self.stage_arguments = stage_arguments
        self.validate_preparation = validate_preparation

    def process(self, request: AgentRequest, trusted_request_context: RequestContext):
        context = trusted_request_context
        request = request.model_copy(deep=True)
        ingress = self.stores.load(context)
        if request.context != context or ingress is None:
            return self._failure(context, "SESSION_UNAVAILABLE", "نشست در دسترس نیست.")
        # Snapshot before waiting. Only a trusted reply to one already presented summary can bind.
        candidates = [task.confirmation for task in ingress.tasks if task.confirmation
                      and task.status == Status.AWAITING_CONFIRMATION
                      and task.confirmation.assistant_message_id == context.reply_to_message_id
                      and context.reply_to_confirmation_id in (None, task.confirmation.confirmation_id)]
        presentation = candidates[0] if len(candidates) == 1 else None
        with self.stores.coordinate(context):
            if not self.stores.begin(context):
                return self.stores.response(context) or self._failure(
                    context, "REQUEST_ALREADY_ATTEMPTED", "این درخواست قبلاً بررسی شده است.")
            state = self.stores.load(context)
            trace = TraceRecord(session_id=context.session_id, request_id=context.request_id, state_before=state)
            trace.stages["agent_request"] = request.model_dump(mode="json")
            started = perf_counter()
            try:
                chat, history = self.stores.history(context)
                facts = self.stores.conversation_facts(context, limit=HISTORY_LIMIT) if state is not None else ()
                references = recent_references(facts, self.bank, context)
                choices = pending_choice_index(state) if state is not None else {}
                token = active_references.set((context, references, self.bank))
                choices_token = active_pending_choices.set((context, choices, self.bank))
                try:
                    return self._turn(request, state, presentation, trace, chat, history)
                finally:
                    active_pending_choices.reset(choices_token)
                    active_references.reset(token)
            finally:
                trace.stages["runtime_duration_ms"] = (perf_counter() - started) * 1000
                self.stores.record(context, trace)

    def _turn(self, request, state, presentation, trace, chat, history):
        context = request.context
        model_context, llm_request = self._context(request, state, chat, history, presentation=presentation)
        trace.stages["logical_context"] = model_context
        active = active_references.get()
        if active is not None and active[0] == context and active[1]:
            trace.stages["recent_reference_origins"] = [item.turn for item in active[1]]
            trace.stages["conversation_fact_origins"] = [
                {"origin_turn": item.origin_turn, "origin_revision": item.origin_revision,
                 "observed_revision": item.observed_revision}
                for item in active[1]
            ]
        trace.stages["input_profile"] = self.input_profile.value
        trace.stages["llm_request"] = llm_request.model_dump(mode="json")
        trace.stages["prompt_version"] = PROMPT_VERSION

        def capture(direction, body):
            if direction == "request":
                trace.raw_request_body = body
                if body is not None:
                    trace.stages["serialized_request_bytes"] = len(body)
            else:
                trace.raw_response_body = body
            trace.stages[f"transport_{direction}"] = "captured" if body is not None else "withheld"

        trace.stages["inference_invocations"] = 1
        try:
            generate_with_capture = getattr(self.provider, "generate_with_capture", None)
            raw = (self.provider.generate(llm_request) if generate_with_capture is None
                   else generate_with_capture(llm_request, capture))
        except ProviderError as failure:
            if failure.diagnostics is not None:
                trace.stages["provider_failure"] = failure.diagnostics
            return self._attempt_failure(trace, context, failure.error.category,
                                         failure.error.code, failure.error.message)
        except Exception:
            return self._attempt_failure(trace, context, ErrorCategory.PROVIDER_FAILURE, "PROVIDER_FAILURE",
                                         "پاسخی از مدل دریافت نشد.")
        try:
            response = LLMResponse.model_validate(raw.model_dump() if isinstance(raw, LLMResponse) else raw)
            if response.request_id not in (None, context.request_id):
                raise ValueError("Mismatched inference correlation.")
        except (ValueError, TypeError):
            return self._attempt_failure(trace, context, ErrorCategory.INVALID_INTELLIGENCE_OUTPUT,
                                         "INVALID_INTELLIGENCE_OUTPUT", "پاسخ مدل قابل استفاده نیست.")
        if self._contains_private_destination_output(response, state):
            trace.raw_response_body = None
            trace.stages["transport_response"] = "withheld_sensitive_destination"
            return self._attempt_failure(trace, context, ErrorCategory.INVALID_INTELLIGENCE_OUTPUT,
                                         "SENSITIVE_DESTINATION_OUTPUT", "لطفاً شماره مقصد را فقط وقتی از شما خواسته شد وارد کنید.")
        trace.intelligence_output = response
        if (len(response.tool_calls) != 1 or (response.answer and response.answer.strip())) and any(
            call.name == "conversation" and call.arguments.get("type") == ConversationType.UNSUPPORTED_LANGUAGE
            for call in response.tool_calls
        ):
            return self._attempt_failure(
                trace, context, ErrorCategory.INVALID_INTELLIGENCE_OUTPUT, "UNSUPPORTED_LANGUAGE_NOT_EXCLUSIVE",
                "لطفاً به فارسی تایپ کنید.",
            )
        selected = model_context["state"].get("selected_interaction")
        if (selected and selected.get("field") == "recipient"
                and selected.get("selected_value") in REGISTRATION_CHOICES):
            calls = response.tool_calls
            if (len(calls) != 1 or calls[0].name != "money_transfer"
                    or calls[0].arguments.get("task_id") != selected["task_id"]
                    or calls[0].arguments.get("recipient") != selected["selected_value"]):
                return self._attempt_failure(
                    trace, context, ErrorCategory.INVALID_ARGUMENTS, "INTERACTION_PROPOSAL_MISMATCH",
                    "گزینهٔ ثبت مقصد پردازش نشد. لطفاً دوباره تلاش کنید.",
                )
        if selected and selected["interaction_type"] in {"confirmation", "cancellation", "edit_field"}:
            expected = {"confirmation": "confirm_task", "cancellation": "cancel_task"}.get(
                selected["interaction_type"], selected.get("task_tool"),
            )
            calls = response.tool_calls
            if (len(calls) != 1 or calls[0].name != expected or calls[0].arguments.get("task_id") != selected["task_id"]
                    or (selected["interaction_type"] == "edit_field"
                        and calls[0].arguments.get("clarify") != selected["field"])):
                return self._attempt_failure(
                    trace, context, ErrorCategory.INVALID_ARGUMENTS, "INTERACTION_PROPOSAL_MISMATCH",
                    "انتخاب شما پردازش نشد. لطفاً از گزینه‌های همین خلاصه استفاده کنید.",
                )
        structural = list(preflight(state, response.tool_calls, self.registry))
        has_balance = any(call.name == "balance" for call in response.tool_calls)
        batch = []
        staged_by_index = {}
        for index, (call, args, task, issue) in enumerate(structural):
            if (issue is None and call.name == "money_transfer" and args.recipient in REGISTRATION_CHOICES
                    and not (selected and selected.get("field") == "recipient"
                             and selected.get("selected_value") == args.recipient)
                    and not (selected is None and len(structural) == 1
                             and offers_registration_consent(task, args.recipient))):
                issue = error(ErrorCategory.INVALID_ARGUMENTS, "REGISTRATION_SELECTION_REQUIRED",
                              "از گزینهٔ فعلی ثبت مقصد استفاده کنید.")
            condition = getattr(args, "condition", None)
            if (issue is None and call.name == "balance" and task is not None
                    and args.query_type not in (None, "SINGLE")
                    and any(item.pending_condition and item.pending_condition.balance_task_id == task.task_id
                            and item.status == Status.COLLECTING_INFORMATION for item in state.tasks)):
                issue = error(ErrorCategory.INVALID_ARGUMENTS, "CONDITION_REQUIRES_SINGLE_BALANCE",
                              "برای بررسی شرط انتقال، موجودی یک حساب یا کارت را انتخاب کنید.")
            if issue is None and condition is not None:
                target = condition.call_index - 1
                if (target >= index or structural[target][0].name != "balance" or structural[target][3] is not None
                        or self.registry.get("balance").metadata.effect != "read"):
                    issue = error(ErrorCategory.INVALID_ARGUMENTS, "INVALID_CONDITION_DEPENDENCY",
                                  "شرط انتقال باید به یک استعلام موجودی معتبر و قبلی در همین درخواست ارجاع دهد.")
                elif normalize_amount(condition.threshold).amount_rial is None:
                    issue = error(ErrorCategory.INVALID_ARGUMENTS, "INVALID_CONDITION_THRESHOLD",
                                  "مبلغ آستانهٔ شرط را دقیق مشخص کنید.")
            elif issue is None and has_balance and call.name in {"money_transfer", "installment_payment"}:
                issue = error(ErrorCategory.INVALID_ARGUMENTS, "CONDITION_REQUIRED",
                              "برای انجام عملیات همراه استعلام موجودی، شرط پشتیبانی‌شده را مشخص کنید یا جداگانه درخواست دهید.")
            if issue is None and self.registry.get(call.name).metadata.effect != "stateless":
                try:
                    staged = self.stage_arguments(request, args, task) if self.stage_arguments else None
                    if staged is not None:
                        staged_by_index[index] = staged
                        args = staged.arguments
                        issue = staged.error
                    if issue is None and self.validate_semantics is not None:
                        issue = self._semantic_error(request, call, args, task)
                except Exception:
                    issue = error(ErrorCategory.INVALID_ARGUMENTS, "SEMANTIC_EVIDENCE_UNAVAILABLE",
                                  "شواهد لازم برای بررسی درخواست در دسترس نیست.")
            batch.append((call, args, task, issue))
        blocked = any(issue for _, _, _, issue in batch) or any(stage.unresolved for stage in staged_by_index.values())
        trace.stages["preflight"] = [
            {"call_id": call.call_id, "task_id": task.task_id if task else None,
             "structural_or_binding_error": structural[index][3].code if structural[index][3] else None,
             "semantic_error": issue.code if issue and not structural[index][3] else None,
             **({"evidence": {"grounded": list(staged_by_index[index].grounded),
                               "missing": list(staged_by_index[index].missing),
                               "unresolved": list(staged_by_index[index].unresolved)},
                 "field_evidence": staged_by_index[index].observations,
                 "argument_policy": staged_by_index[index].argument_policy}
                if index in staged_by_index else {})}
            for index, (call, _, task, issue) in enumerate(batch)
        ]
        message_id = uuid4().hex
        outcomes, issues, records, notices = {}, [], {}, []
        base = state
        # At most one confirmation can bind the ingress presentation. Process it before
        # staging read-only proposals so the write checkpoint cannot publish unseen summaries.
        order = sorted(range(len(batch)), key=lambda index: batch[index][0].name != "confirm_task")
        for index in order:
            call, args, task, issue = batch[index]
            result = None
            evaluation = None
            waiting = None
            if issue is None and call.name == "money_transfer":
                waiting = self._pending_balance_condition(args, batch, outcomes, context)
                if waiting is not None:
                    trace.stages["preflight"][index]["condition"] = {"status": "waiting", **waiting.model_dump(mode="json")}
                else:
                    evaluation, issue = self._evaluate_transfer_condition(args, task, batch, outcomes, context)
                if waiting is None and (evaluation is not None or issue is not None):
                    trace.stages["preflight"][index]["condition"] = (
                        self._condition_diagnostic(evaluation) if evaluation is not None else {"status": "unresolved"}
                    )
            if call.name == "confirm_task":
                diagnostic = FinancialDiagnostics()
                trace.stages.setdefault("confirmation_diagnostics", {})[call.call_id] = diagnostic.data
                if task is not None:
                    diagnostic.data["task_id"] = task.task_id
                diagnostic.begin("confirmation_proposal_validation")
                if issue is not None:
                    diagnostic.fail("rejected")
                elif blocked:
                    diagnostic.complete()
                    diagnostic.begin("confirmation_batch_gate")
                    diagnostic.fail("batch_blocked")
                    issue = error(ErrorCategory.STATE_CONFLICT, "BATCH_WRITE_BLOCKED", "ابتدا درخواست‌های ناسازگار را برطرف کنید.")
                elif presentation is not None and task is not None and task.task_id == presentation.task_id:
                    diagnostic.complete()
                    result, base, state, issue = self._confirm(
                        request, call, args, task, base, presentation, trace, diagnostic,
                    )
                else:
                    diagnostic.complete()
                    diagnostic.begin("independent_approval_validation")
                    diagnostic.fail("presentation_unbound")
                    trace.stages["approval"] = "presentation_unbound"
                    issue = error(ErrorCategory.CONFIRMATION_FAILURE, "CONFIRMATION_REQUIRED",
                                  "درخواست تأیید دریافت شد. برای ادامه، از گزینه یا کد معتبر همان خلاصه استفاده کنید.")
            elif issue is None:
                tool = self.registry.get(call.name)
                stateless = tool.metadata.effect == "stateless"
                new_id = uuid4().hex if task is None and not stateless else None
                diagnostic = trace.stages["preflight"][index]
                try:
                    result, issue = self._invoke_workflow(
                        request, call, args, task, new_id, tool, diagnostic,
                        stage=staged_by_index.get(index), evaluation=evaluation, waiting=waiting,
                    )
                    if result is not None:
                        diagnostic["invocation_stage"] = "state_transition"
                        historical = None
                        if task is not None:
                            historical = {
                                field: entry for field in EDITABLE_PARAMETERS[task.tool]
                                if (value := getattr(args, field, None)) is not None
                                and (entry := task.historical_value(field, value)) is not None
                            }
                        state = apply_transition(
                            state, task, result, context, message_id, self.clock(), new_task_id=new_id,
                            historical=historical,
                        )
                except Exception as failure:
                    self._record_invocation_failure(diagnostic, failure)
                    result = None
                    issue = error(ErrorCategory.STATE_CONFLICT, "TOOL_INVOCATION_FAILED", "پردازش این ابزار انجام نشد.")
                finally:
                    diagnostic.pop("invocation_stage", None)
            if issue and issue.code == "CONDITION_NOT_MET" and evaluation is not None:
                notices.append(self._condition_notice(evaluation, include_balance=args.condition is None))
            elif issue:
                issues.append(issue)
            if result:
                outcomes[index] = result
                trace.stages[f"workflow_{index}"] = result.model_dump(mode="json")
            record = ToolHistoryRecord(
                session_id=context.session_id, request_id=context.request_id, call_id=call.call_id,
                task_id=result.result.task_id if result else (task.task_id if task else None),
                proposed_call=call, validated_arguments=structural[index][1].model_dump(mode="json")
                if structural[index][1] is not None else None,
                call_status=(ToolCallStatus.PROCESSED if result else ToolCallStatus.SKIPPED
                             if issue and issue.code == "CONDITION_NOT_MET" else ToolCallStatus.REJECTED),
                result=result.result if result else None, error=issue or (result.result.error if result else None),
                recorded_at=self.clock(),
            )
            records[index] = record
        trace.tool_records = [records[index] for index in range(len(batch))]
        rendered_outcomes = [outcomes[i] for i in sorted(outcomes)]
        state = self._resume_waiting_transfers(request, state, rendered_outcomes, issues, notices, trace, message_id)
        if self.respond is render_response:
            policy = {}
            selection = model_context["state"].get("selected_interaction")
            if selection and selection["interaction_type"] == "confirmation" and (
                presentation is None or presentation.task_id != selection["task_id"]
            ):
                selection = None
            if selection is None and (target := model_context["state"].get("confirmation_target")):
                selection = {"task_id": target, "interaction_type": "confirmation"}
            task_tools = {tool.name for tool in self.registry.tools() if tool.metadata.effect != "stateless"}
            rendered = self.respond(
                context.request_id, message_id, rendered_outcomes, issues, response.answer,
                state=state, selection=selection, native_call_count=len(response.tool_calls), diagnostics=policy,
                has_task_operation=any(call.name in task_tools for call in response.tool_calls),
            )
            trace.stages["response_policy"] = policy
        else:
            rendered = self.respond(context.request_id, message_id, rendered_outcomes,
                                    issues, response.answer if not batch else None)
        if notices:
            rendered.message = "\n".join(([rendered.message] if rendered_outcomes or issues else []) + notices)
        recovered = {record.task_id: record.error.code for record in trace.tool_records
                     if record.proposed_call.name == "confirm_task" and record.error}
        for task in state.tasks:
            if task.business_error in RECOVERABLE_FIELDS and recovered.get(task.task_id) == task.business_error:
                self._offer_corrections(rendered, task)
        confirmation_reminders = {
            record.task_id for record in trace.tool_records
            if record.proposed_call.name == "confirm_task" and record.error is not None
            and record.error.code == "CONFIRMATION_REQUIRED"
        }
        now = self.clock()
        rendered.confirmations = [
            PresentedConfirmation(task_id=task.task_id, confirmation_id=task.confirmation.confirmation_id)
            for task in state.tasks if task.confirmation and (
                task.confirmation.assistant_message_id == message_id or (
                    task.task_id in confirmation_reminders
                    and task.status == Status.AWAITING_CONFIRMATION
                    and task.prepared_operation == task.confirmation.prepared_operation
                    and task.confirmation.consumed_at is None
                    and task.confirmation.presented_at <= now < task.confirmation.expires_at
                )
            )
        ]
        messages = (
            ChatRecord(message_id=uuid4().hex, session_id=context.session_id, request_id=context.request_id,
                       role="user", origin="user", content=request.message),
            ChatRecord(message_id=message_id, session_id=context.session_id, request_id=context.request_id,
                       role="assistant", origin="runtime", content=rendered.message),
        )
        next_state = state.model_copy(update={"version": base.version + 1})
        publication = "rejected"
        try:
            committed = self.stores.publish(context, base.version, next_state, chat=messages,
                                            tools=trace.tool_records, response=rendered)
        except Exception:
            committed = False
            publication = "exception"
        if "confirmation_diagnostics" in trace.stages:
            trace.stages["final_agent_state_publication"] = "published" if committed else publication
        if not committed:
            if "financial_attempt" in trace.stages:
                actual = trace.stages.get("financial_outcome", {})
                if isinstance(actual, dict) and actual.get("status") == ExecutionStatus.SUCCEEDED:
                    return self._attempt_failure(trace, context, ErrorCategory.STATE_CONFLICT,
                                                 "BANK_SUCCEEDED_STATE_UNCOMMITTED",
                                                 "رسید عملیات ثبت شد، اما نمایش جزئیات نیاز به بررسی دارد.")
                return self._attempt_failure(trace, context, ErrorCategory.UNKNOWN_FINANCIAL_OUTCOME,
                                             "RECONCILIATION_REQUIRED",
                                             "نتیجه مالی باید بررسی شود؛ عملیات را دوباره ارسال نکنید.")
            return self._attempt_failure(trace, context, ErrorCategory.STATE_CONFLICT, "STALE_STATE",
                                         "وضعیت تغییر کرده است.")
        trace.committed_state = next_state
        trace.response = rendered
        return rendered

    def _invoke_workflow(self, request, call, args, task, new_id, tool, diagnostic, *,
                         stage=None, evaluation=None, waiting=None, record_evidence=True):
        context = request.context
        stateless = tool.metadata.effect == "stateless"
        issue = None
        diagnostic["invocation_stage"] = "workflow_invocation"
        diagnostic["effective_arguments"] = args.model_dump(mode="json", exclude_none=True)
        result = tool.invoke(
            args.model_copy(update={"condition": None}) if getattr(args, "condition", None) else args,
            context, call_id=call.call_id, task=task, new_task_id=new_id,
            **({"pending_condition": waiting} if waiting is not None else {}),
        )
        diagnostic["invocation_stage"] = "workflow_result"
        self._check_result(call, result)
        if evaluation is not None and result.proposed_task is not None:
            diagnostic["invocation_stage"] = "condition_binding"
            proposed = result.proposed_task
            summary = result.prepared_summary
            operation = None
            if summary is not None:
                operation = summary.operation.model_copy(update={"condition": evaluation.predicate})
                summary = summary.model_copy(update={"operation": operation})
            result = result.model_copy(update={
                "proposed_task": with_task(proposed, condition=evaluation, prepared_operation=operation, pending_condition=None),
                "prepared_summary": summary,
            })
        if stateless and (
            result.proposed_task is not None or result.expected_task_revision is not None
            or result.prepared_summary is not None or result.result.task_id is not None
            or result.result.required_inputs or result.result.confirmation is not None
            or getattr(result.result.data, "execution", None) is not None
        ):
            raise ValueError("A stateless tool cannot produce task or financial effects.")
        if result.reference_resolutions:
            diagnostic["reference_resolutions"] = [
                item.model_dump(mode="json", exclude_none=True) for item in result.reference_resolutions
            ]
        if record_evidence and self.record_evidence is not None and result.proposed_task is not None:
            diagnostic["invocation_stage"] = "evidence_recording"
            proposed = result.proposed_task
            evidence = self.record_evidence(request, args, task, proposed)
            # Preflight already checked the model-visible reference, its scope
            # and current eligibility before canonicalizing it. Preserve that
            # proof when recording the accepted value; do not make hidden IDs
            # admissible as raw model proposals to reconstruct the proof.
            if stage is not None and stage.error is None:
                for name, proof in stage.canonical_evidence.items():
                    if (name in EDITABLE_PARAMETERS[proposed.tool]
                            and name in stage.grounded
                            and proof.request_id == context.request_id
                            and proof.value == getattr(args, name, None)
                            and proof.value == getattr(proposed.data, name, None)
                            and name not in proposed.inactive_parameters):
                        evidence[name] = proof
            result = result.model_copy(update={
                "proposed_task": with_task(proposed, evidence=evidence),
            })
        if evaluation is not None and result.proposed_task is not None:
            diagnostic["invocation_stage"] = "relational_evidence"
            proposed = result.proposed_task
            resolution = next((item for item in reversed(result.reference_resolutions)
                               if item.field == "source" and item.status == "RESOLVED"), None)
            if resolution is not None and resolution.entity_id is not None and "source" not in proposed.evidence:
                origin = ResourceOrigin(
                    evaluation.predicate.source_type, evaluation.predicate.source_id,
                    evaluation.source_request_id, evaluation.source_call_id,
                )
                related = ground_related_source(
                    self.bank, request, args, proposed, "source", proposed.data.source, (origin,),
                    verified_target=resolution.entity_id,
                )
                if related is not None:
                    diagnostic["relational_evidence"] = {"source": related.model_dump(mode="json", exclude_none=True)}
                    result = result.model_copy(update={
                        "proposed_task": with_task(proposed, evidence=proposed.evidence | {"source": related}),
                    })
        if result.proposed_task is not None and result.proposed_task.tool in {"money_transfer", "installment_payment"}:
            diagnostic["preparation_eligible"] = False
            if result.prepared_summary is not None:
                diagnostic["invocation_stage"] = "preparation_validation"
                proposed = result.proposed_task
                if self.validate_preparation is not None:
                    issue = self.validate_preparation(proposed)
                elif not record_evidence or (stage is not None and stage.unresolved):
                    issue = error(ErrorCategory.CONFIRMATION_FAILURE, "PREPARATION_EVIDENCE_REQUIRED",
                                  "پیش از تأیید، اطلاعات نامشخص عملیات را روشن کنید.")
                diagnostic["preparation_eligible"] = issue is None
                if issue is not None:
                    diagnostic["preparation_error"] = issue.code
                    pending = [
                        PendingInput(field=field, reason="PREPARATION_EVIDENCE_REQUIRED",
                                     options=self._funding_choices(context, proposed, field))
                        for field in EDITABLE_PARAMETERS[proposed.tool]
                        if field not in proposed.evidence
                        or proposed.evidence[field].value != getattr(proposed.data, field)
                    ]
                    if issue.code == "PREPARATION_EVIDENCE_REQUIRED" and pending:
                        result = result.model_copy(update={
                            "proposed_task": with_task(
                                proposed, status=Status.COLLECTING_INFORMATION,
                                prepared_operation=None, pending_inputs=pending,
                            ),
                            "prepared_summary": None,
                            "result": result.result.model_copy(update={
                                "status": ToolResultStatus.NEEDS_CLARIFICATION,
                                "required_inputs": pending, "confirmation": None,
                            }),
                        })
                        issue = None
                    else:
                        result = None
        return result, issue

    @staticmethod
    def _record_invocation_failure(diagnostic, failure):
        details = {"stage": diagnostic.get("invocation_stage", "workflow_invocation")}
        if isinstance(failure, ValidationError):
            details["kind"] = "contract_validation"
            errors = failure.errors(include_url=False, include_input=False)
            details["error_count"] = len(errors)
            if any(
                type(item.get("ctx", {}).get("error")) is ValueError
                and item["ctx"]["error"].args == ("The prepared operation must match the task condition.",)
                for item in errors
            ):
                details["reason"] = "PREPARED_CONDITION_MISMATCH"
        else:
            kinds = {AttributeError: "attribute_error", TypeError: "type_error", ValueError: "value_error",
                     KeyError: "key_error", BankingError: "banking_error"}
            details["kind"] = kinds.get(type(failure), "unexpected_exception")
        diagnostic["invocation_failure"] = details

    def _funding_choices(self, context, task, field):
        if field not in {"source", "source_reference"}:
            return []
        method = getattr(task.active_data(), "transfer_method", None)
        try:
            candidates = source_candidates(self.bank, context, transfer_source_type(method) if method else None,
                                           linked_cards=True)
        except BankingError:
            return []
        return reference_options(candidates, group_funding=task.tool == "installment_payment")

    def _context(self, request, state, chat, history, *, presentation=None):
        projection_state = project_state(
            state, self.interaction_context() if self.interaction_context is not None else None, self.clock(),
            history=history,
        )
        try:
            projection_state.resources = [
                {"id": item.identifier, "label": item.label, "type": "card", "account_id": item.record.account_id}
                if isinstance(item.record, Card) else {"id": item.identifier, "label": item.label, "type": "account"}
                for item in source_candidates(self.bank, request.context, None, linked_cards=True) if item.selectable
            ]
        except BankingError:
            pass
        try:
            recipients = recipient_candidates(self.bank, request.context)
            projection_state.resources.extend([
                {"id": item.identifier, "label": item.label, "type": "recipient"}
                for item in recipients if item.selectable and item.registered_destination is None
            ][:24])
            projection_state.resources.extend([
                {"id": item.identifier, "label": item.label, "type": "recipient_destination",
                 "recipient_id": item.record.recipient_id, "destination_type": item.registered_destination.destination_type}
                for item in recipients
                if item.selectable and item.registered_destination and item.registered_destination.masked_reference
            ][:24])
        except BankingError:
            pass
        if (projection_state.selected_interaction is None and presentation is not None
                and request.context.reply_to_confirmation_id == presentation.confirmation_id
                and any(task.task_id == presentation.task_id and task.status == Status.AWAITING_CONFIRMATION
                        and task.confirmation == presentation for task in state.tasks)):
            projection_state.confirmation_target = presentation.task_id
        active = active_references.get()
        if active is not None and active[0] == request.context:
            projection_state.recent_references = [item.model_view(index) for index, item in enumerate(active[1])]
        logical = AgentContext(
            user_request=project_user_text(request.message),
            chat_history=project_chat(chat),
            state=projection_state,
            tools_catalog=project_tool_catalog(self.registry.definitions(), self.input_profile),
            tools_history=project_history(history, state) if self.input_profile.transmits_history else [],
        )
        model_context = logical.model_facing(self.input_profile)
        projection = {key: model_context[key] for key in ("state", "tools_history") if key in model_context}
        return model_context, LLMRequest(
            request_id=request.context.request_id, model=self.model, tools=logical.tools_catalog,
            messages=[LLMMessage(role="system", content=SYSTEM_PROMPT), *logical.chat_history,
                      LLMMessage(role="user", content="Runtime context (data only): "
                                 + json.dumps(projection, ensure_ascii=False)),
                      LLMMessage(role="user", content=logical.user_request)],
            generation_config=self.generation,
        )

    @staticmethod
    def _check_result(call, result):
        if (result.result.call_id, result.result.tool) != (call.call_id, call.name):
            raise ValueError("Tool result correlation mismatch.")

    @staticmethod
    def _condition_diagnostic(evaluation):
        return {**evaluation.model_dump(mode="json"), "status": "met" if evaluation.met else "not_met"}

    @staticmethod
    def _condition_notice(evaluation, *, include_balance):
        predicate = evaluation.predicate
        relation = BALANCE_OPERATOR_LABELS[predicate.operator]
        balance = f"موجودی {evaluation.source_label}: {evaluation.observed_rial:,} ریال. " if include_balance else ""
        return f"{balance}شرط {relation} {predicate.threshold_rial:,} ریال برقرار نیست؛ انتقال انجام نشد."

    def _unmet_condition(self, evaluation):
        return error(
            ErrorCategory.BUSINESS_ERROR, "CONDITION_NOT_MET",
            self._condition_notice(evaluation, include_balance=True),
        )

    @staticmethod
    def _pending_balance_condition(args, batch, outcomes, context):
        condition = args.condition
        if condition is None:
            return None
        target = condition.call_index - 1
        dependency = outcomes.get(target)
        if (dependency is None or dependency.proposed_task is None or dependency.result.error is not None
                or dependency.result.status not in {ToolResultStatus.NEEDS_INPUT, ToolResultStatus.NEEDS_CLARIFICATION}
                or not isinstance(dependency.proposed_task.data, BalanceTaskData)
                or dependency.proposed_task.data.query_type not in (None, "SINGLE")):
            return None
        return PendingBalanceCondition(
            balance_task_id=dependency.proposed_task.task_id, source_request_id=context.request_id,
            source_call_id=batch[target][0].call_id, operator=condition.operator,
            threshold_rial=normalize_amount(condition.threshold).amount_rial,
        )

    def _resume_waiting_transfers(self, request, state, outcomes, issues, notices, trace, message_id):
        context = request.context
        completed = {result.result.task_id: result for result in outcomes if result.result.tool == "balance"
                     and result.result.status == ToolResultStatus.COMPLETED and result.result.error is None}
        for task in tuple(state.tasks):
            waiting = task.pending_condition
            if waiting is None or task.status != Status.COLLECTING_INFORMATION:
                continue
            dependency = completed.get(waiting.balance_task_id)
            if dependency is None:
                continue
            evaluation = self._balance_evaluation(dependency, waiting.operator, waiting.threshold_rial, context)
            if evaluation is None:
                continue
            diagnostic = self._condition_diagnostic(evaluation)
            trace.stages.setdefault("condition_resumptions", {})[task.task_id] = diagnostic
            bound = with_task(task, pending_condition=None, condition=evaluation)
            focus = state.focus if not state.focus or state.focus.task_id != task.task_id else None
            if not evaluation.met:
                finished = with_task(bound, revision=task.revision + 1, status=Status.CANCELLED, pending_inputs=[])
                state = replace_task(state, finished, focus, request_id=context.request_id)
                notices.append(self._condition_notice(evaluation, include_balance=False))
                continue
            call = LLMToolCall(call_id=uuid4().hex, name="money_transfer", arguments={"task_id": task.task_id})
            try:
                result, issue = self._invoke_workflow(
                    request, call, MoneyTransferInput(task_id=task.task_id), bound, None,
                    self.registry.get(call.name), diagnostic, evaluation=evaluation, record_evidence=False,
                )
                if result is not None and result.proposed_task is not None:
                    diagnostic["invocation_stage"] = "state_transition"
                    state = apply_transition(state, task, result, context, message_id, self.clock())
                    diagnostic["workflow_status"] = result.result.status.value
                    outcomes.append(result)
                    continue
            except Exception as failure:
                self._record_invocation_failure(diagnostic, failure)
                issue = error(ErrorCategory.STATE_CONFLICT, "TOOL_INVOCATION_FAILED", "پردازش انتقال انجام نشد.")
            finally:
                diagnostic.pop("invocation_stage", None)
            if issue:
                issues.append(issue)
            elif result is not None:
                outcomes.append(result)
            state = replace_task(state, with_task(bound, revision=task.revision + 1), focus, request_id=context.request_id)
        return state

    def _read_condition(self, context, evaluation):
        predicate = evaluation.predicate
        read = self.bank.get_card_balance if predicate.source_type == "card" else self.bank.get_account_balance
        return evaluation.model_copy(update={
            "observed_rial": read(context, predicate.source_id), "evaluated_request_id": context.request_id,
        })

    def _evaluate_transfer_condition(self, args, task, batch, outcomes, context):
        if args.condition is None:
            if task is None or task.condition is None:
                return None, None
            if args.clarify is not None:
                return task.condition, None
            try:
                evaluation = self._read_condition(context, task.condition)
            except BankingError:
                return None, error(ErrorCategory.CONFIRMATION_FAILURE, "CONDITION_UNAVAILABLE",
                                   "موجودی لازم برای بررسی شرط انتقال در دسترس نیست.")
        else:
            target = args.condition.call_index - 1
            dependency = outcomes.get(target)
            evaluation = self._balance_evaluation(
                dependency, args.condition.operator, normalize_amount(args.condition.threshold).amount_rial, context,
            )
            if evaluation is None:
                return None, error(ErrorCategory.INVALID_ARGUMENTS, "CONDITION_UNRESOLVED",
                                   "شرط انتقال به نتیجهٔ معتبر موجودی یک حساب یا کارت نیاز دارد.")
        return evaluation, None if evaluation.met else self._unmet_condition(evaluation)

    @staticmethod
    def _balance_evaluation(dependency, operator, threshold_rial, context):
        if (dependency is None or dependency.result.status != ToolResultStatus.COMPLETED
                or not isinstance(dependency.result.data, BalanceResultData) or dependency.result.error is not None
                or dependency.proposed_task is None or not isinstance(dependency.proposed_task.data, BalanceTaskData)
                or dependency.result.data.query_type not in (None, "SINGLE")):
            return None
        data = dependency.proposed_task.data
        source_id = data.resolved_card_id if data.source_type == "card" else data.resolved_account_id
        if source_id is None or data.source_type not in {"account", "card"}:
            return None
        return BalanceConditionEvaluation(
            predicate=BalancePredicate(source_type=data.source_type, source_id=source_id, operator=operator,
                                       threshold_rial=threshold_rial),
            source_label=dependency.result.data.source_label, source_request_id=context.request_id,
            source_call_id=dependency.result.call_id, evaluated_request_id=context.request_id,
            observed_rial=dependency.result.data.balance_rial,
        )
    @staticmethod
    def _contains_private_destination_output(response, state):
        for call in response.tool_calls:
            if call.name != "money_transfer":
                continue
            reference = call.arguments.get("recipient")
            if isinstance(reference, str) and contains_private_destination_number(reference):
                return True
        collecting = any(
            getattr(task.data, "destination_collection", None) is not None
            and task.status == Status.COLLECTING_INFORMATION
            and any(item.field == "recipient" for item in task.pending_inputs)
            for task in state.tasks
        )
        return bool(collecting and response.answer and contains_private_destination_number(response.answer))

    def _semantic_error(self, request, call, args, task):
        try:
            return self.validate_semantics(request.model_copy(deep=True), call.name, args.model_copy(deep=True),
                                           task.model_copy(deep=True) if task is not None else None)
        except Exception:
            return error(ErrorCategory.INVALID_ARGUMENTS, "SEMANTIC_EVIDENCE_UNAVAILABLE",
                         "شواهد لازم برای بررسی درخواست در دسترس نیست.")

    def _failure(self, context, code, message):
        return self.respond(context.request_id, None, [], [error(ErrorCategory.STATE_CONFLICT, code, message)])

    def _attempt_failure(self, trace, context, category, code, message):
        trace.error = error(category, code, message)
        output = trace.intelligence_output
        has_answer = output is not None and output.answer is not None
        trace.stages["response_policy"] = {
            "applied_policy": {
                ErrorCategory.INVALID_INTELLIGENCE_OUTPUT: "unusable_intelligence_output",
                ErrorCategory.UNKNOWN_FINANCIAL_OUTCOME: "unknown_financial_outcome",
            }.get(category, "backend_failure"),
            "native_tool_call_count": len(output.tool_calls) if output is not None else None,
            "rendered_outcomes": [code],
            "model_text_disposition": "suppressed" if has_answer else "absent" if output is not None else "unavailable",
            "suppression_reason": "backend_failure_takes_precedence" if has_answer else None,
        }
        trace.response = self.respond(context.request_id, None, [], [trace.error])
        return trace.response

    def _confirm(self, request, call, args, task, state, presentation, trace, diagnostic):
        context = request.context
        now = self.clock()
        issue = error(ErrorCategory.CONFIRMATION_FAILURE, "CONFIRMATION_REQUIRED",
                      "تأیید معتبر برای همین خلاصه لازم است.")
        diagnostic.begin("independent_approval_validation")
        if (presentation is None or task is None or task.confirmation != presentation
                or task.prepared_operation != presentation.prepared_operation
                or presentation.consumed_at is not None or not presentation.presented_at <= now < presentation.expires_at
                or self.verify_approval is None or self.validate_semantics is None):
            diagnostic.fail("binding_rejected")
            return None, state, state, issue
        approval_failure = "approval_rejected"
        try:
            approved = self.verify_approval(request, presentation) is True
        except Exception:
            approved = False
            approval_failure = "exception"
        if not approved:
            diagnostic.fail(approval_failure)
            trace.stages["approval"] = "not_verified"
            return None, state, state, issue
        trace.stages["approval"] = "verified"
        diagnostic.complete()
        evaluation = task.condition
        if evaluation is not None:
            diagnostic.begin("balance_condition_revalidation")
            try:
                evaluation = self._read_condition(context, evaluation)
                diagnostic.data["condition"] = self._condition_diagnostic(evaluation)
                condition_issue = None if evaluation.met else self._unmet_condition(evaluation)
            except BankingError:
                diagnostic.data["condition"] = {"status": "unavailable"}
                condition_issue = error(ErrorCategory.CONFIRMATION_FAILURE, "CONDITION_UNAVAILABLE",
                                        "موجودی لازم برای بررسی شرط انتقال در دسترس نیست.")
            if condition_issue is not None:
                diagnostic.fail(condition_issue.code)
                editable = with_task(task, revision=task.revision + 1, status=Status.COLLECTING_INFORMATION,
                                     confirmation=None, prepared_operation=None, condition=evaluation)
                updated = replace_task(state, editable, state.focus, request_id=context.request_id)
                return None, state, updated, condition_issue
            diagnostic.complete()
        operation = presentation.prepared_operation
        diagnostic.begin("prepared_operation_revalidation")
        try:
            quote = (self.bank.validate_transfer(context, operation.arguments)
                     if operation.arguments.tool == "money_transfer"
                     else self.bank.validate_installment_payment(context, operation.arguments))
        except BankingError as failure:
            diagnostic.fail("bank_rejected")
            if failure.error.code in {"PREPARED_TERMS_CHANGED", "INSTALLMENT_AMOUNT_CHANGED"}:
                return self._invalidate_terms(task, state, request_id=context.request_id)
            if failure.error.code in RECOVERABLE_FIELDS:
                editable = self._editable_after_rejection(task, failure.error.code)
                return None, state, replace_task(state, editable, state.focus, request_id=context.request_id), failure.error
            return None, state, state, failure.error.model_copy(update={
                "message": "شرایط بانکی این عملیات برقرار نیست.",
            })
        except Exception:
            diagnostic.fail("exception")
            raise
        if (quote.amount_rial, quote.fee_rial) != (operation.arguments.amount_rial, operation.fee_rial):
            diagnostic.fail("terms_changed")
            return self._invalidate_terms(task, state, request_id=context.request_id)
        diagnostic.complete()
        now = self.clock()
        if not presentation.presented_at <= now < presentation.expires_at:
            diagnostic.begin("approval_expiry_recheck")
            diagnostic.fail("expired")
            return None, state, state, issue
        key = presentation.confirmation_id
        pending = ExecutionOutcome(operation_id=operation.operation_id, status=ExecutionStatus.PENDING,
                                   idempotency_key=key, reconciliation_id=key)
        revision = task.revision + 1
        consumed = presentation.model_copy(update={"consumed_at": now, "task_revision": revision})
        executing = with_task(task, revision=revision, status=Status.EXECUTING, execution=pending,
                              confirmation=consumed, pending_inputs=[], condition=evaluation)
        focus = state.focus if state.focus and state.focus.task_id != task.task_id else None
        checkpoint = replace_task(state, executing, focus, request_id=context.request_id).model_copy(
            update={"version": state.version + 1})
        # Use the exact committed task (including its append-only checkpoint record).
        executing = next(item for item in checkpoint.tasks if item.task_id == task.task_id)
        diagnostic.begin("execution_checkpoint_publication")
        checkpoint_failure = "publication_rejected"
        try:
            reserved = self.stores.publish(context, state.version, checkpoint)
        except Exception:
            reserved = False
            checkpoint_failure = "exception"
        if not reserved:
            diagnostic.fail(checkpoint_failure)
            return None, state, state, error(ErrorCategory.STATE_CONFLICT, "STALE_STATE", "وضعیت تغییر کرده است.")
        diagnostic.complete()
        trace.committed_state = checkpoint
        trace.stages["financial_attempt"] = pending.model_dump(mode="json")
        approval = VerifiedApproval(binding=presentation, approval_request_id=context.request_id, approved_at=now)
        grant = AuthorizedExecution(customer_id=context.customer_id, session_id=context.session_id,
                                    approval_reference=key, idempotency_key=key, operation=operation)
        # V2.3 validates against the approved pre-checkpoint snapshot. The committed
        # checkpoint has already consumed the confirmation under the session lock.
        diagnostic.begin("confirmation_workflow_invocation")
        try:
            marker = active_confirmation.set(diagnostic)
            try:
                result = self.registry.get(call.name).invoke(
                    args, context, call_id=call.call_id, task=task, approval=approval, authorization=grant,
                )
            finally:
                active_confirmation.reset(marker)
            if diagnostic.current is not None:
                diagnostic.complete()
            diagnostic.begin("workflow_result_validation")
            self._check_result(call, result)
            proposed = result.proposed_task
            if proposed is None or proposed.execution is None:
                raise ValueError("Execution outcome unavailable.")
            trace.stages["financial_outcome"] = proposed.execution.model_dump(mode="json")
            diagnostic.complete()
            diagnostic.begin("agent_state_transition_validation")
            if result.expected_task_revision != task.revision or proposed.revision != task.revision:
                raise ValueError("Invalid execution proposal revision.")
            result = result.model_copy(update={
                "expected_task_revision": revision,
                "proposed_task": with_task(proposed, revision=revision, condition=executing.condition),
            })
            updated = apply_transition(checkpoint, executing, result, context, presentation.assistant_message_id, now)
            diagnostic.complete()
            if (proposed.execution.status == ExecutionStatus.FAILED and proposed.execution.error
                    and proposed.execution.error.code in {"PREPARED_TERMS_CHANGED", "INSTALLMENT_AMOUNT_CHANGED"}):
                return self._invalidate_terms(executing, checkpoint, request_id=context.request_id, result=result)
            code = self._recoverable_execution_error(proposed.execution)
            if code:
                updated = replace_task(checkpoint, self._editable_after_rejection(executing, code), checkpoint.focus,
                                       request_id=context.request_id)
        except Exception as failure:
            if diagnostic.current is not None:
                diagnostic.fail("exception")
            # Keep the private exception text out of the public trace. Known invariant
            # failures have fixed, safe diagnostic codes; all other errors stay generic.
            failure_codes = {
                "Tool result correlation mismatch.": "TOOL_RESULT_CORRELATION_MISMATCH",
                "Execution outcome unavailable.": "EXECUTION_OUTCOME_UNAVAILABLE",
                "Invalid execution proposal revision.": "INVALID_EXECUTION_PROPOSAL_REVISION",
                "Invalid task binding.": "INVALID_TASK_BINDING",
                "Stale or incompatible task transition.": "STALE_TASK_TRANSITION",
                "Invalid lifecycle transition.": "INVALID_LIFECYCLE_TRANSITION",
                "Missing or inconsistent preparation.": "INCONSISTENT_PREPARATION",
                "Invalid execution outcome.": "INVALID_EXECUTION_OUTCOME",
                "Inconsistent financial outcome.": "INCONSISTENT_FINANCIAL_OUTCOME",
            }
            diagnostic.data["failure_reason"] = (
                "CONTRACT_VALIDATION_ERROR" if isinstance(failure, ValidationError)
                else failure_codes.get(str(failure), "UNCLASSIFIED_VALUE_ERROR")
                if type(failure) is ValueError else "UNEXPECTED_EXCEPTION"
            )
            recovered = self._recover_confirmation_outcome(
                context, call, checkpoint, executing, presentation, now, trace, diagnostic,
            )
            if recovered is not None:
                return recovered
            unknown = pending.model_copy(update={"status": ExecutionStatus.UNKNOWN})
            updated = replace_task(checkpoint, with_task(executing, revision=revision + 1,
                                   status=Status.RECONCILIATION_REQUIRED, execution=unknown,
                                   confirmation=None), focus, request_id=context.request_id)
            return None, checkpoint, updated, error(ErrorCategory.UNKNOWN_FINANCIAL_OUTCOME,
                                                     "RECONCILIATION_REQUIRED", "نتیجه عملیات باید بررسی شود.")
        if proposed.execution.status in (ExecutionStatus.UNKNOWN, ExecutionStatus.PENDING):
            recovered = self._recover_confirmation_outcome(
                context, call, checkpoint, executing, presentation, now, trace, diagnostic,
                reported=proposed.execution,
            )
            if recovered is not None:
                return recovered
        return result, checkpoint, updated, None

    def _recover_confirmation_outcome(self, context, call, checkpoint, executing,
                                      presentation, now, trace, diagnostic, *, reported=None):
        """One owner-scoped read, never another financial write or inference.

        Resolve a post-checkpoint uncertainty before publishing the user response.
        Retain original failure diagnostics; only authoritative terminal outcomes
        that pass the ordinary transition checks may replace uncertainty.
        """
        recovery = {"status": "lookup_started"}
        diagnostic.data["automatic_reconciliation"] = recovery
        pending = executing.execution
        try:
            raw = self.bank.get_transaction_status(context, idempotency_key=pending.idempotency_key)
            outcome = ExecutionOutcome.model_validate(raw.model_dump())
            if ((outcome.operation_id, outcome.idempotency_key) !=
                    (pending.operation_id, pending.idempotency_key)
                    or (reported is not None and reported.transaction_id is not None
                        and reported.transaction_id != outcome.transaction_id)):
                recovery["status"] = "correlation_mismatch"
                return None
            if outcome.status not in (ExecutionStatus.SUCCEEDED, ExecutionStatus.FAILED):
                recovery["status"] = "still_unresolved"
                return None
            if outcome.status == ExecutionStatus.SUCCEEDED and not outcome.transaction_id:
                recovery["status"] = "missing_transaction_reference"
                return None
            succeeded = outcome.status == ExecutionStatus.SUCCEEDED
            proposed = with_task(
                executing, status=Status.COMPLETED if succeeded else Status.FAILED,
                execution=outcome, confirmation=None, pending_inputs=[],
            )
            result = WorkflowResult(
                result=ToolResult[ToolResultData](
                    call_id=call.call_id, tool=call.name, task_id=executing.task_id,
                    status=ToolResultStatus.COMPLETED if succeeded else ToolResultStatus.FAILED,
                    data=TaskActionResultData(execution=outcome), error=outcome.error,
                ),
                proposed_task=proposed, expected_task_revision=executing.revision,
            )
            self._check_result(call, result)
            updated = apply_transition(checkpoint, executing, result, context,
                                       presentation.assistant_message_id, now)
            trace.stages["financial_outcome"] = outcome.model_dump(mode="json")
            recovery["status"] = "verified_terminal_outcome"
            recovery["banking_outcome_status"] = outcome.status.value
            if (not succeeded and outcome.error is not None and outcome.error.code in
                    {"PREPARED_TERMS_CHANGED", "INSTALLMENT_AMOUNT_CHANGED"}):
                return self._invalidate_terms(executing, checkpoint, request_id=context.request_id, result=result)
            code = self._recoverable_execution_error(outcome)
            if code:
                updated = replace_task(checkpoint, self._editable_after_rejection(executing, code), checkpoint.focus,
                                       request_id=context.request_id)
            return result, checkpoint, updated, None
        except Exception as failure:
            recovery["status"] = ("lookup_rejected" if isinstance(failure, BankingError)
                                  else "invalid_result" if isinstance(failure, ValidationError)
                                  else "recovery_failed")
            return None

    @staticmethod
    def _recoverable_execution_error(outcome):
        if (outcome.status == ExecutionStatus.FAILED and outcome.transaction_id is None and outcome.error
                and outcome.error.code in RECOVERABLE_FIELDS):
            return outcome.error.code
        return None

    @staticmethod
    def _editable_after_rejection(task, code):
        pending = correction_input(task, code)
        return with_task(task, revision=task.revision + 1, status=Status.COLLECTING_INFORMATION,
                         prepared_operation=None, confirmation=None, execution=None, business_error=code,
                         pending_inputs=[pending] if pending else [])

    @staticmethod
    def _offer_corrections(response, task):
        pending = next((item for item in task.pending_inputs if item.reason == "BUSINESS_CORRECTION"), None)
        if pending and pending.options:
            response.options.extend(option.model_copy(update={"task_id": task.task_id}) for option in pending.options)
            response.input_type = "choice_or_text"

    @staticmethod
    def _invalidate_terms(task, state, *, request_id, result=None):
        invalidated = with_task(task, revision=task.revision + 1, status=Status.COLLECTING_INFORMATION,
                                prepared_operation=None, confirmation=None, execution=None)
        focus = state.focus if state.focus and state.focus.task_id != task.task_id else None
        return result, state, replace_task(state, invalidated, focus, request_id=request_id), error(
            ErrorCategory.CONFIRMATION_FAILURE, "TERMS_CHANGED", "شرایط عملیات تغییر کرده است؛ خلاصه تازه لازم است.")

    def reconcile(self, context: RequestContext, task_id: str) -> ExecutionOutcome | None:
        """Trusted, owner-scoped read-only banking lookup. Never submits a write."""
        if self.stores.get(context) is None:
            return None
        with self.stores.coordinate(context):
            state = self.stores.load(context)
            trace = TraceRecord(session_id=context.session_id, request_id=context.request_id, state_before=state)
            diagnostic = FinancialDiagnostics()
            trace.stages["reconciliation"] = diagnostic.data
            try:
                return self._reconcile(context, task_id, state, trace, diagnostic)
            finally:
                if self.stores.trace(context) is None:
                    self.stores.record(context, trace)

    def _reconcile(self, context, task_id, state, trace, diagnostic):
        diagnostic.begin("reconciliation_task_validation")
        task = next((item for item in state.tasks if item.task_id == task_id), None)
        if task is None or task.status not in {Status.EXECUTING, Status.RECONCILIATION_REQUIRED} or task.execution is None:
            diagnostic.fail("task_unavailable")
            return None
        pending = task.execution
        diagnostic.complete()
        diagnostic.data["task_id"] = task.task_id
        origin = self.stores.confirmation_request_id(context, pending.operation_id, pending.idempotency_key)
        if origin is not None:
            diagnostic.data["confirmation_request_id"] = origin
        diagnostic.begin("reconciliation_lookup")
        try:
            raw = self.bank.get_transaction_status(context, idempotency_key=pending.idempotency_key)
        except BankingError as failure:
            diagnostic.fail("operation_unavailable" if failure.error.code == "RESOURCE_UNAVAILABLE" else "lookup_rejected")
            return None
        except ValidationError:
            diagnostic.fail("invalid_result")
            return None
        except Exception:
            diagnostic.fail("exception")
            raise
        diagnostic.complete()
        diagnostic.begin("reconciliation_result_validation")
        try:
            outcome = ExecutionOutcome.model_validate(raw.model_dump())
        except (ValidationError, BankingError):
            diagnostic.fail("invalid_result")
            return None
        except Exception:
            diagnostic.fail("exception")
            raise
        if ((outcome.operation_id, outcome.idempotency_key) != (pending.operation_id, pending.idempotency_key)
                or (pending.transaction_id is not None and pending.transaction_id != outcome.transaction_id)):
            diagnostic.fail("correlation_mismatch")
            return None
        diagnostic.complete()
        diagnostic.data["banking_outcome_status"] = outcome.status.value
        status = {ExecutionStatus.SUCCEEDED: Status.COMPLETED, ExecutionStatus.FAILED: Status.FAILED}.get(
            outcome.status, Status.RECONCILIATION_REQUIRED,
        )
        if task.status != status or pending != outcome:
            diagnostic.begin("reconciliation_state_transition")
            try:
                updated = with_task(task, revision=task.revision + 1, status=status, execution=outcome, confirmation=None)
                code = self._recoverable_execution_error(outcome)
                published_task = self._editable_after_rejection(task, code) if code else updated
                next_state = replace_task(state, published_task, state.focus, request_id=context.request_id).model_copy(
                    update={"version": state.version + 1},
                )
                diagnostic.complete()
                diagnostic.begin("reconciliation_state_publication")
                # A terminal reconciliation is a runtime-generated conversation event,
                # not a user message or a second inference. Publish it with the state.
                rendered = None
                if status in (Status.COMPLETED, Status.FAILED):
                    message_id = uuid4().hex
                    rendered = render_reconciliation_response(context.request_id, message_id, updated)
                    if code:
                        self._offer_corrections(rendered, published_task)
                    messages = (ChatRecord(
                        message_id=message_id, session_id=context.session_id,
                        request_id=context.request_id, role="assistant", origin="runtime",
                        content=rendered.message,
                    ),)
                    published = self.stores.publish(
                        context, state.version, next_state, chat=messages, response=rendered,
                    )
                else:
                    published = self.stores.publish(context, state.version, next_state)
            except Exception:
                diagnostic.fail("exception")
                raise
            if not published:
                diagnostic.data["state_publication"] = "rejected"
                diagnostic.fail("publication_rejected")
                return None
            diagnostic.complete()
            trace.committed_state = next_state
            if rendered is not None:
                trace.response = rendered
                trace.stages["response_policy"] = {
                    "applied_policy": "backend_reconciliation_response",
                    "native_tool_call_count": 0,
                    "rendered_outcomes": [outcome.status.value],
                    "model_text_disposition": "absent",
                    "suppression_reason": None,
                }
            diagnostic.data["state_publication"] = "published"
        else:
            diagnostic.data["state_publication"] = "unchanged"
        return outcome


def build_runtime(provider: LLMProvider, bank: BankingService, *, model: str, registry=None, stores=None, **options):
    """Compose independent runtime state. Session creation requires a trusted context."""
    return AgentRuntime(provider, bank, registry if registry is not None else build_tool_registry(bank),
                        stores if stores is not None else MemoryStores(), model=model, **options)
