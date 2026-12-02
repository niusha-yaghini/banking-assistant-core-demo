"""Isolated OpenRouter transport and adapters for synthetic Planner smoke tests."""

import json
import math
import os
import re
from contextvars import ContextVar
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from pathlib import Path
from threading import Lock
from time import monotonic, perf_counter

import httpx
from dotenv import dotenv_values
from openai import APIConnectionError, APIError, APIStatusError, APITimeoutError, OpenAI
from pydantic import TypeAdapter, ValidationError

from .amount_policy import interpret_amount
from .attempt_inspection import SENSITIVE, capture_attempt
from .compact_planner import current_evidence, derive_output
from .model_context import project_model_data
from .structured_proposal import P23Slots, SemanticSlots, validate_semantic_proposal
from .contracts import CreateTask, PlannerInput, PlannerOutput, TASK_SLOT_MODELS, TaskSlotsProposal
from .profiling import elapsed_ms, measure
from .task_policy import TRANSFER_METHOD_LABELS, TaskProposalError, next_task_decision, validate_transfer_method


BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "google/gemma-4-26b-a4b-it:free"
_REQUIRED_PARAMETERS = {"tools", "tool_choice", "temperature", "max_tokens"}
_STALE_METADATA_STATUSES = {400, 402, 404, 422, 503}
_OUTPUT = TypeAdapter(PlannerOutput)
_SECRET_PATTERN = re.compile(r"(?i)\bBearer +[a-z0-9._~-]+|\bsk-or-v1-[a-z0-9_-]+")
INTERNAL_MARKUP = re.compile(r"</?(?:think|thinking|reasoning|tool_call)\b", re.IGNORECASE)
_RATE_HEADERS = ("Retry-After", "X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset")
_UNSAFE_ERROR_TEXT = re.compile(
    r"[{}<>\r\n]|\b(?:authorization|cookie|password|credentials?|secret|"
    r"api[ _-]?key|access[ _-]?token|reasoning|chain[ _-]of[ _-]thought|"
    r"request[ _-](?:body|data|payload)|raw[ _-](?:request|response)|prompt|messages)\b\s*[:=]",
    re.IGNORECASE,
)
PLANNER_INSTRUCTIONS = (
    "Interpret only the final user message. Earlier chat and State are context. Selected tools were never executed. "
    "Return one semantic JSON object. Use START with tool for an explicitly new banking request. "
    "Use CONTINUE for a clarification reply, CORRECT for an amendment, and CANCEL for explicit cancellation. "
    "Include tool when it helps identify the task and task_id only if needed to disambiguate. "
    "Use RESPOND with greeting, thanks, goodbye, or unsupported for other messages. "
    "Supply only changed slots. Keep amounts and references verbatim. For an account or card destination "
    "use destination_reference. For a named recipient use recipient_name. "
    "Supply transfer_method only with transfer_method_evidence copied from the current message: "
    "a destination phrase such as به کارت or به حساب, or the verbatim named recipient for recipient. "
    "An amount alone does not specify a transfer method. Without an open transfer, an isolated amount is unsupported. "
    "Omit unknown values. "
    "The backend calculates amounts, completeness, and next steps. Never claim a banking result."
)
SYSTEM_PROMPT = PLANNER_INSTRUCTIONS + (
    " One native function call may propose slots for an explicitly new task only. "
    "Use semantic JSON for follow-ups, corrections, cancellation and non-banking replies."
)


class SmokeError(Exception):
    """A diagnostic safe to display without the provider error body."""


def parse_semantic(
    data, context, failure, report, api_key="", *, digit_equivalence=False, confirmation_enabled=False,
    simplified_transfer=False,
    robust_interaction=False,
    raw_methods=False,
    amount_scale_binding: tuple[str, int] | None = None,
) -> PlannerOutput:
    def protected(text):
        return redact_diagnostic(text, api_key) != text or bool(INTERNAL_MARKUP.search(text))

    attempt = report.get("attempted_decision")
    if attempt is not None:
        capture_attempt(attempt, data, context, protected)
    validation = report.get("semantic_validation") if raw_methods else None
    trace = report.get("_development_trace")
    if trace is not None and trace.sections["parsed_proposal"].get("reason") == "not_reached":
        trace.capture_parsed(data)
    if validation is not None and attempt is not None and isinstance(data, dict) and "actual_ollama_request" in report:
        screened_slots = dict(attempt["slot_values"])
        slots = data.get("slots")
        if isinstance(slots, dict) and slots.get("transfer_method") in TRANSFER_METHOD_LABELS.values():
            screened_slots["transfer_method"] = slots["transfer_method"]
        response_id = data.get("response")
        report["raw_semantic_proposal"] = {
            "kind": attempt["kind"], "tool": attempt["tool"], "task_id": attempt["task_reference"],
            "response": response_id if response_id in ("greeting", "thanks", "goodbye", "unsupported") else None,
            "slot_names": attempt["slot_names"], "slots": screened_slots,
        }
    try:
        proposal = validate_semantic_proposal(data, simplified_transfer=simplified_transfer, raw_methods=raw_methods)
        if trace is not None:
            trace.record("structural_validation", {"result": "passed"})
        if redact_diagnostic(proposal, api_key) != proposal or INTERNAL_MARKUP.search(json.dumps(proposal, ensure_ascii=False)):
            raise TaskProposalError("The semantic proposal contained protected text.", "protected_text")
        if raw_methods and any(SENSITIVE.search(value) for value in proposal.get("slots", {}).values()):
            raise TaskProposalError("The semantic proposal contained protected text.", "protected_text")
        output = derive_output(
            proposal, context, attempt, report,
            digit_equivalence=digit_equivalence, confirmation_enabled=confirmation_enabled,
            simplified_transfer=simplified_transfer,
            robust_interaction=robust_interaction, raw_methods=raw_methods,
            amount_scale_binding=amount_scale_binding,
        )
    except ValidationError as error:
        issue = error.errors(include_input=False, include_context=False, include_url=False)[0]
        if trace is not None and "structural_validation" not in trace.sections:
            trace.record("structural_validation", {"result": "failed", "category": issue["type"]})
        allowed = ({"kind", "tool", "task_id", "response", "slots", "action", "target", "question"}
                   | SemanticSlots.__annotations__.keys() | P23Slots.__annotations__.keys())
        failure.update(stage="output_validation", category=issue["type"],
                       field_path=[part if part in allowed else "[redacted]" for part in issue["loc"]])
        if validation is not None:
            validation["category"] = issue["type"]
        raise SmokeError("The semantic proposal failed schema validation.") from None
    except TaskProposalError as error:
        if robust_interaction and attempt is not None and error.path == ("slots", "amount"):
            attempt["slot_values"].pop("amount", None)
        failure.update(stage="proposal_validation", category=error.category, field_path=list(error.path))
        if validation is not None:
            validation.update(outcome="rejection", category=error.category, accepted_slots=[])
            if len(error.path) == 2 and error.path[0] == "slots" and error.path[1] in P23Slots.__annotations__:
                validation["rejected_slots"][error.path[1]] = error.category
        raise SmokeError(str(error)) from None
    if raw_methods and output.state_update.operation == "NO_CHANGE":
        # Task-binding clarifications may skip slot validation entirely.
        report.setdefault("semantic_proposal", {key: value for key, value in proposal.items() if key != "slots"})
    else:
        report.setdefault("semantic_proposal", proposal)
    if validation is not None and validation["outcome"] == "rejection":
        clarification = output.state_update.operation == "NO_CHANGE" and output.decision.type.startswith("ASK_")
        validation.update(
            outcome="clarification_without_update" if clarification else "full_acceptance",
            accepted_slots=list(proposal.get("slots", {})) if output.state_update.operation != "NO_CHANGE" else [],
            confirmation_or_execution_prevented=clarification,
        )
    if attempt is not None:
        attempt.update(status="validated", proposal_validated=True)
    return output


def redact_diagnostic(value, api_key: str):
    if isinstance(value, dict):
        return {redact_diagnostic(key, api_key): redact_diagnostic(item, api_key) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_diagnostic(item, api_key) for item in value]
    if isinstance(value, str):
        if not api_key:
            return _SECRET_PATTERN.sub("[REDACTED]", value)
        escaped_key = json.dumps(api_key, ensure_ascii=False)[1:-1]
        return _SECRET_PATTERN.sub("[REDACTED]", value.replace(api_key, "[REDACTED]").replace(
            escaped_key, "[REDACTED]"
        ))
    return value


@dataclass(frozen=True)
class OpenRouterConfig:
    api_key: str = field(repr=False)
    base_url: str = BASE_URL
    model: str = DEFAULT_MODEL
    temperature: float = 0
    timeout: float = 30
    max_tokens: int = 1024
    data_collection: str = "deny"
    synthetic_development_mode: bool = False
    reasoning_enabled: bool | None = None
    provider_metadata_ttl_seconds: float = 300
    context_mode: str = "full"

    def __post_init__(self):
        if self.context_mode not in ("full", "compact"):
            raise SmokeError("LLM_CONTEXT_MODE must be full or compact.")
        if not math.isfinite(self.provider_metadata_ttl_seconds) or self.provider_metadata_ttl_seconds < 0:
            raise SmokeError("LLM_PROVIDER_METADATA_TTL_SECONDS must be non-negative and finite.")
        if self.reasoning_enabled is not None and type(self.reasoning_enabled) is not bool:
            raise SmokeError("LLM_REASONING_ENABLED must be true or false.")
        if type(self.synthetic_development_mode) is not bool:
            raise SmokeError("LLM_SYNTHETIC_DEVELOPMENT_MODE must be true or false.")
        if self.data_collection not in ("deny", "allow"):
            raise SmokeError("LLM_DATA_COLLECTION must be deny or allow.")
        if not self.api_key or not self.api_key.isascii() or any(
            not character.isprintable() or character.isspace() for character in self.api_key
        ):
            raise SmokeError("Set OPENROUTER_API_KEY in the environment or local .env.")
        if self.base_url != BASE_URL:
            raise SmokeError("LLM_BASE_URL must be the official HTTPS OpenRouter API URL.")
        if not re.fullmatch(r"[a-zA-Z0-9._-]+/[a-zA-Z0-9._-]+:free", self.model):
            raise SmokeError("LLM_MODEL must be an explicit model ID ending in :free.")
        if not math.isfinite(self.temperature) or not 0 <= self.temperature <= 2:
            raise SmokeError("LLM_TEMPERATURE must be between 0 and 2.")
        if not math.isfinite(self.timeout) or self.timeout <= 0:
            raise SmokeError("LLM_TIMEOUT_SECONDS must be positive and finite.")
        if self.max_tokens <= 0:
            raise SmokeError("LLM_MAX_TOKENS must be a positive integer.")


@dataclass(frozen=True)
class EligibleEndpoint:
    tag: str
    supported_parameters: frozenset[str]
    data_collection: str
    max_completion_tokens: int | None
    prompt_price: str | int | float
    completion_price: str | int | float


def read_environment(env_file: Path | None = None) -> dict[str, str | None]:
    if env_file is None:
        env_file = Path(__file__).resolve().parent.parent / ".env"
    try:
        return {**dotenv_values(env_file, interpolate=False), **os.environ}
    except (OSError, UnicodeError):
        raise SmokeError("Could not read local environment configuration.") from None


def load_config(
    env_file: Path | None = None, *, values: dict[str, str | None] | None = None,
) -> OpenRouterConfig:
    if values is None:
        values = read_environment(env_file)

    def get(name: str, default: str = "") -> str:
        return (values.get(name, default) or "").strip()

    try:
        metadata_ttl = float(get("LLM_PROVIDER_METADATA_TTL_SECONDS", "300"))
    except ValueError:
        raise SmokeError("LLM_PROVIDER_METADATA_TTL_SECONDS must be numeric.") from None
    try:
        reasoning = get("LLM_REASONING_ENABLED") if "LLM_REASONING_ENABLED" in values else None
        if reasoning not in (None, "true", "false"):
            raise SmokeError("LLM_REASONING_ENABLED must be true or false.")
        synthetic_mode = get("LLM_SYNTHETIC_DEVELOPMENT_MODE", "false")
        if synthetic_mode not in ("true", "false"):
            raise SmokeError("LLM_SYNTHETIC_DEVELOPMENT_MODE must be true or false.")
        return OpenRouterConfig(
            api_key=get("OPENROUTER_API_KEY"),
            base_url=get("LLM_BASE_URL", BASE_URL).rstrip("/"),
            model=get("LLM_MODEL", DEFAULT_MODEL),
            temperature=float(get("LLM_TEMPERATURE", "0")),
            timeout=float(get("LLM_TIMEOUT_SECONDS", "30")),
            max_tokens=int(get("LLM_MAX_TOKENS", "1024")),
            data_collection=get("LLM_DATA_COLLECTION", "deny"),
            synthetic_development_mode=synthetic_mode == "true",
            reasoning_enabled=None if reasoning is None else reasoning == "true",
            provider_metadata_ttl_seconds=metadata_ttl,
            context_mode=get("LLM_CONTEXT_MODE", "full"),
        )
    except ValueError:
        raise SmokeError("LLM temperature, timeout, and max token settings must be numeric.") from None


def planner_messages(
    context: PlannerInput, api_key: str = "", *, context_mode: str = "full", report: dict | None = None,
    semantic_catalog: bool = False,
    simplified_transfer: bool = False,
) -> list[dict]:
    if context.user_request is None:
        raise SmokeError("A current synthetic user request is required.")
    history = context.model_dump(mode="json")
    if redact_diagnostic(history, api_key) != history:
        raise SmokeError("The synthetic context contains credential-like text.")
    data = project_model_data(
        history, context_mode, semantic_catalog=semantic_catalog, simplified_transfer=simplified_transfer,
    )
    if report is not None:
        report["model_context"] = {"mode": context_mode, "context": data, "chat_history": history["chat_history"],
                                   "user_message": context.user_request.message}
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "Context data (JSON): " + json.dumps(data, ensure_ascii=False)},
        *history["chat_history"],
        {"role": "user", "content": context.user_request.message},
    ]


def native_tools(context: PlannerInput) -> list[dict]:
    tools = [{"type": "function", "function": tool.model_dump(mode="json")} for tool in context.tools_catalog]
    for item in tools:
        function = item["function"]
        if function["name"] == "money_transfer":
            function["parameters"]["properties"]["amount"] = {
                "type": ["string", "null"], "description": "Verbatim amount phrase or null.",
            }
            function["parameters"]["properties"]["transfer_method_evidence"] = {
                "type": ["string", "null"], "description": "Verbatim destination phrase proving the transfer method.",
            }
    return tools


def build_request(
    context: PlannerInput, config: OpenRouterConfig, endpoint: EligibleEndpoint, *, report: dict | None = None,
) -> dict:
    if endpoint.data_collection != config.data_collection:
        raise SmokeError("The request data policy must match the preflight policy.")
    request = {
        "model": config.model,
        "messages": planner_messages(context, config.api_key, context_mode=config.context_mode, report=report),
        "tools": native_tools(context),
        "tool_choice": "auto",
        "stream": False,
        "temperature": config.temperature,
        "max_tokens": config.max_tokens,
        "provider": {
            "only": [endpoint.tag],
            "require_parameters": True,
            "allow_fallbacks": False,
            "data_collection": endpoint.data_collection,
            "max_price": {"prompt": 0, "completion": 0, "request": 0},
        },
    }
    if report is not None:
        report["model_context"]["native_tools"] = request["tools"]
    if "parallel_tool_calls" in endpoint.supported_parameters:
        request["parallel_tool_calls"] = False
    if config.reasoning_enabled is not None:
        if "reasoning" not in endpoint.supported_parameters:
            raise SmokeError("The selected endpoint does not advertise reasoning configuration support.")
        request["reasoning"] = {"enabled": config.reasoning_enabled}
    return request


def _zero_pricing(pricing: object) -> bool:
    if not isinstance(pricing, dict) or not {"prompt", "completion"} <= pricing.keys():
        return False
    # Parse price strings exactly. Missing optional prices are covered by the routing cap.
    try:
        return all(
            isinstance(value, (str, int, float)) and not isinstance(value, bool)
            and Decimal(str(value)) == 0
            for key, value in pricing.items() if key != "discount"
        )
    except InvalidOperation:
        return False


def select_endpoint(payload: object, config: OpenRouterConfig) -> EligibleEndpoint:
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or data.get("id") != config.model:
        raise SmokeError("The exact configured free model could not be verified in the OpenRouter catalog.")
    endpoints = data.get("endpoints")
    if not isinstance(endpoints, list) or not endpoints:
        raise SmokeError("The configured free model has no listed endpoints.")
    free = [
        endpoint for endpoint in endpoints
        if isinstance(endpoint, dict) and endpoint.get("model_id") == config.model
        and _zero_pricing(endpoint.get("pricing"))
    ]
    if not free:
        raise SmokeError("No endpoint with verified zero inference pricing exists for the configured model.")
    reasoning = data.get("reasoning")
    if config.reasoning_enabled is False and isinstance(reasoning, dict) and reasoning.get("mandatory") is True:
        raise SmokeError("The configured model requires reasoning and cannot disable it.")
    required = _REQUIRED_PARAMETERS | ({"reasoning"} if config.reasoning_enabled is not None else set())
    missing = set()
    for endpoint in free:
        parameters = endpoint.get("supported_parameters")
        supported = {value for value in parameters if isinstance(value, str)} if isinstance(parameters, list) else set()
        missing.update(required - supported)
        tag = endpoint.get("tag")
        choice = endpoint.get("supports_tool_choice")
        limit = endpoint.get("max_completion_tokens")
        if (
            required <= supported
            and isinstance(choice, dict) and choice.get("auto") is True
            and isinstance(tag, str) and re.fullmatch(r"[a-zA-Z0-9._/-]+", tag)
            and (limit is None or type(limit) is int and limit >= config.max_tokens)
        ):
            # The public catalog verifies capabilities and pricing. OpenRouter
            # applies the bound data policy and account restrictions at routing.
            return EligibleEndpoint(
                tag, frozenset(supported), config.data_collection, limit,
                endpoint["pricing"]["prompt"], endpoint["pricing"]["completion"],
            )
    detail = ", ".join(sorted(missing))
    suffix = f" Missing advertised parameters: {detail}." if detail else ""
    raise SmokeError("No verified free endpoint meets the required tool-calling settings." + suffix)


def _unique_keys(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _diagnostic_name(value: object) -> str:
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,47}", value):
        if not re.search(r"(?i)^sk-|\d{8,}", value):
            return value
    return "[redacted]"


class DecisionFailure(SmokeError):
    def __init__(self, message: str, category: str):
        super().__init__(message)
        self.category = category


def native_slot_evidence(arguments: object, message: str) -> list[dict]:
    """Native calls supply slots directly, so only attach evidence that can be located."""
    evidence = []
    if not isinstance(arguments, dict):
        return evidence
    for slot in ("source_reference", "loan_reference", "installment_reference", "recipient_name",
                 "destination_reference", "amount"):
        value = arguments.get(slot)
        if slot == "amount":
            value = value.get("raw_text") if isinstance(value, dict) else None
        if isinstance(value, str) and value and value in message:
            start = message.find(value) if message.count(value) == 1 else None
            evidence.append({"slot": slot, "source": "CURRENT_MESSAGE", "text": value,
                             "start": start, "end": start + len(value) if start is not None else None})
    return evidence


def _parse_output(response: dict, context: PlannerInput, details: dict, attempt: dict | None = None) -> object:
    choices = response.get("choices")
    if choices is None or choices == []:
        raise DecisionFailure("Expected exactly one completion choice, but the response was empty.", "empty_response")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        raise DecisionFailure("Expected exactly one completion choice.", "other_schema_validation_error")
    choice = choices[0]
    finish = choice.get("finish_reason")
    message = choice.get("message")
    calls = message.get("tool_calls") if isinstance(message, dict) else None
    if isinstance(calls, list):
        details["native_tool_call_count"] = len(calls)
    if finish == "length":
        raise DecisionFailure("The completion was truncated.", "truncated_response")
    if not isinstance(message, dict) or message.get("role") != "assistant" or message.get("refusal"):
        raise DecisionFailure("Expected an unrefused assistant message.", "other_schema_validation_error")
    content = message.get("content")
    if message.get("function_call") is not None or (calls is not None and not isinstance(calls, list)):
        raise DecisionFailure("Unsupported tool response structure.", "other_schema_validation_error")
    details["native_tool_call_count"] = len(calls or [])
    if calls:
        if len(calls) != 1:
            raise DecisionFailure("Multiple tool calls are unsupported.", "multiple_tool_calls")
        if finish != "tool_calls" or (content is not None and (not isinstance(content, str) or content.strip())):
            raise DecisionFailure("Conflicting or incomplete tool response.", "other_schema_validation_error")
        call = calls[0]
        function = call.get("function") if isinstance(call, dict) and call.get("type") == "function" else None
        if not isinstance(function, dict) or not isinstance(function.get("arguments"), str):
            raise DecisionFailure("Invalid native function call.", "other_schema_validation_error")
        name = function.get("name")
        details["native_tool_name"] = _diagnostic_name(name)
        if not isinstance(name, str) or name not in {tool.name for tool in context.tools_catalog}:
            raise DecisionFailure("The model selected an unknown tool.", "unknown_tool")
        if attempt is not None:
            attempt["tool"] = name
        details["argument_json_parsed"] = False
        try:
            arguments = json.loads(function["arguments"], object_pairs_hook=_unique_keys)
        except (ValueError, RecursionError):
            raise DecisionFailure("The model returned malformed tool argument JSON.", "malformed_arguments_json") from None
        details["argument_json_parsed"] = True
        if attempt is not None:
            capture_attempt(attempt, {"tool": name, "slots": arguments}, context,
                            lambda text: redact_diagnostic(text, "") != text or bool(INTERNAL_MARKUP.search(text)))
        method_evidence = arguments.pop("transfer_method_evidence", None) if (
            name == "money_transfer" and isinstance(arguments, dict)
        ) else None
        if method_evidence is not None and (
            not isinstance(method_evidence, str) or not method_evidence.strip() or arguments.get("transfer_method") is None
        ):
            raise DecisionFailure("Expected verbatim evidence for a supplied transfer method.", "invalid_argument_type")
        if isinstance(arguments, dict) and name in TASK_SLOT_MODELS:
            fields = TASK_SLOT_MODELS[name].model_fields
            details["argument_names"] = [_diagnostic_name(key) for key in sorted(arguments)[:30]]
            details["missing_required_arguments"] = [
                key for key, field in fields.items() if field.is_required() and key not in arguments
            ]
            details["unexpected_arguments"] = [
                _diagnostic_name(key) for key in sorted(arguments.keys() - fields.keys())[:30]
            ]
        if name == "money_transfer" and isinstance(arguments, dict) and arguments.get("amount") is not None:
            raw = arguments["amount"]
            if not isinstance(raw, str) or not raw.strip():
                raise DecisionFailure("Expected a verbatim native amount.", "invalid_argument_type")
            arguments["amount"] = interpret_amount(raw).model_dump()
        text = context.user_request.message if context.user_request else ""
        entities = native_slot_evidence(arguments, text)
        if method_evidence is not None:
            entities.append(current_evidence("transfer_method", method_evidence, text))
        decision = {
            "understanding": {"classification": "BANKING", "banking_intent": name},
            "entities": entities,
            "state_update": {"operation": "CREATE_TASK", "expected_version": context.state.version,
                             "tool": name, "slots": arguments},
            "decision": {"type": "TOOL_REQUEST", "tool": name},
        }
    else:
        if finish != "stop":
            raise DecisionFailure("The completion did not finish with a supported outcome.", "other_schema_validation_error")
        if not isinstance(content, str) or not content.strip():
            raise DecisionFailure("Expected a Planner envelope.", "empty_response")
        try:
            decision = json.loads(content, object_pairs_hook=_unique_keys)
        except (ValueError, RecursionError):
            raise DecisionFailure("Expected a JSON Planner envelope.", "other_schema_validation_error") from None
    return decision


def parse_decision(
    response: dict, context: PlannerInput, *, timings: dict[str, float] | None = None,
    failure: dict | None = None, report: dict | None = None, api_key: str = "",
) -> PlannerOutput:
    if timings is None:
        timings = {}
    details: dict = {}
    try:
        with measure(timings, "output_parsing"):
            attempt = report.get("attempted_decision") if report is not None else None
            decision = _parse_output(response, context, details, attempt)
    except DecisionFailure as error:
        if failure is not None:
            failure.update(details, stage="output_parsing", category=error.category)
        raise
    try:
        with measure(timings, "output_validation"):
            if not details.get("native_tool_call_count"):
                return parse_semantic(decision, context, failure if failure is not None else {},
                                      report if report is not None else {}, api_key)
            output = _OUTPUT.validate_python(decision)
            if INTERNAL_MARKUP.search(output.model_dump_json()):
                if failure is not None:
                    failure.update(stage="output_validation", category="internal_markup")
                raise SmokeError("The model response contained internal markup.")
            update = output.state_update
            if isinstance(update, TaskSlotsProposal) and update.tool not in {tool.name for tool in context.tools_catalog}:
                if failure is not None:
                    failure.update(stage="output_validation", category="unknown_tool")
                raise SmokeError("The model selected a tool outside the supplied catalog.")
            if details.get("native_tool_call_count") and isinstance(update, CreateTask):
                text = context.user_request.message if context.user_request else ""
                validate_transfer_method(update.slots, None, [
                    entity.text for entity in output.entities
                    if entity.slot == "transfer_method" and entity.text is not None
                ], text)
                derived = next_task_decision(update.tool, update.slots, attempt)
                if attempt is not None:
                    attempt.update(status="validated", proposal_validated=True)
                if report is not None:
                    report.update(task_resolution={"outcome": "native_new_task", "task_id": None},
                                  normalized_slot_updates=update.slots.model_dump(exclude_none=True),
                                  derived_decision=derived)
                output = PlannerOutput.model_validate({**output.model_dump(), "decision": derived})
            return output
    except TaskProposalError as error:
        if failure is not None:
            failure.update(stage="proposal_validation", category=error.category, field_path=list(error.path))
        raise SmokeError(str(error)) from None
    except ValidationError as error:
        if failure is not None:
            errors = error.errors(include_input=False, include_context=False, include_url=False)[:30]
            invalid = [
                {
                    "argument": _diagnostic_name(item["loc"][-1]),
                    "expected_type": "object" if item["type"] == "model_type" else "string_or_null",
                }
                for item in errors if item["loc"] and "slots" in item["loc"]
                and item["type"] in {"model_type", "string_type", "string_sub_type"}
            ]
            category = "other_schema_validation_error"
            if details.get("missing_required_arguments"):
                category = "missing_required_argument"
            elif details.get("unexpected_arguments"):
                category = "unexpected_argument"
            elif invalid:
                category = "invalid_argument_type"
            failure.update(
                details, stage="output_validation", category=category, invalid_argument_types=invalid,
                pydantic_locations=[[_diagnostic_name(part) for part in item["loc"]] for item in errors],
            )
        raise SmokeError("The model decision failed schema validation.") from None


def _status_failure(status: int) -> SmokeError:
    if status in {401, 403}:
        return SmokeError(f"OpenRouter rejected authentication or access (HTTP {status}).")
    if status == 429:
        return SmokeError("OpenRouter rate limited the free request (HTTP 429).")
    if status in {400, 404, 422, 503}:
        return SmokeError(f"OpenRouter reported unavailable or incompatible routing (HTTP {status}).")
    return SmokeError(f"OpenRouter request failed (HTTP {status}).")


def _error_details(response: httpx.Response, api_key: str, payload: object = None) -> dict:
    if payload is None:
        try:
            payload = response.json()
        except (ValueError, RecursionError):
            pass
    body = payload if isinstance(payload, dict) else {}
    error = body.get("error")
    error = error if isinstance(error, dict) else {}
    metadata = error.get("metadata")
    metadata = metadata if isinstance(metadata, dict) else {}
    embedded_headers = metadata.get("headers")
    embedded_headers = {
        key.lower(): value for key, value in embedded_headers.items()
        if isinstance(key, str)
    } if isinstance(embedded_headers, dict) else {}
    details = {"http_status": response.status_code}

    def safe_identifier(value: object, pattern: str) -> str | None:
        if isinstance(value, str) and re.fullmatch(pattern, value):
            if redact_diagnostic(value, api_key) == value:
                return value
        return None

    code = error.get("code")
    if type(code) is int and 0 <= code <= 999999:
        details["error_code"] = code
    elif code := safe_identifier(code, r"[A-Za-z0-9_.-]{1,80}"):
        details["error_code"] = code
    if source := safe_identifier(metadata.get("limit_source"), r"[A-Za-z0-9_.-]{1,100}"):
        details["limit_source"] = source
    for value in (metadata.get("provider_name"), metadata.get("provider"), error.get("provider"), body.get("provider")):
        if provider := safe_identifier(value, r"[A-Za-z0-9][A-Za-z0-9 ._()/-]{0,79}"):
            details["provider"] = provider
            break
    for value in (
        response.headers.get("x-request-id"), response.headers.get("x-openrouter-request-id"),
        response.headers.get("request-id"), metadata.get("request_id"), error.get("request_id"),
        body.get("request_id"),
    ):
        if request_id := safe_identifier(value, r"[A-Za-z0-9_.:-]{1,160}"):
            details["request_id"] = request_id
            break

    headers = {}
    for name in _RATE_HEADERS:
        value = response.headers.get(name, embedded_headers.get(name.lower()))
        if type(value) is int and 0 <= value < 10**20:
            value = str(value)
        if number := safe_identifier(value, r"[0-9]{1,20}"):
            headers[name] = number
        elif name == "Retry-After" and isinstance(value, str) and len(value) <= 40:
            try:
                date = parsedate_to_datetime(value)
            except (ValueError, TypeError, OverflowError):
                continue
            if date.tzinfo is not None and redact_diagnostic(value, api_key) == value:
                headers[name] = date.isoformat()
    if headers:
        details["rate_limit_headers"] = headers

    message = error.get("message")
    if isinstance(message, str) and message.strip():
        message = re.sub(r"https?://\S+", "[URL REDACTED]", message, flags=re.IGNORECASE)
        message = redact_diagnostic(message, api_key)
        if _UNSAFE_ERROR_TEXT.search(message) or any(not char.isprintable() for char in message):
            message = "[REDACTED]"
        details["provider_message"] = message.strip()[:500]
    return details


def _response_fragment(response: dict) -> dict:
    choices = []
    raw_choices = response.get("choices")
    for choice in raw_choices if isinstance(raw_choices, list) else []:
        if not isinstance(choice, dict):
            continue
        message = choice.get("message")
        fragment = {}
        if isinstance(message, dict):
            fragment = {"role": _diagnostic_name(message.get("role"))}
            calls = message.get("tool_calls")
            if isinstance(calls, list):
                fragment["tool_calls"] = []
                for call in calls:
                    if not isinstance(call, dict):
                        continue
                    entry = {key: _diagnostic_name(call[key]) for key in ("id", "type") if isinstance(call.get(key), str)}
                    function = call.get("function")
                    if isinstance(function, dict):
                        entry["function"] = {"name": _diagnostic_name(function.get("name"))}
                    fragment["tool_calls"].append(entry)
        finish = choice.get("finish_reason")
        choices.append({"finish_reason": _diagnostic_name(finish) if isinstance(finish, str) else None, "message": fragment})
    usage = response.get("usage")
    token_details = usage.get("completion_tokens_details") if isinstance(usage, dict) else None
    reasoning = token_details.get("reasoning_tokens") if isinstance(token_details, dict) else None
    cost = usage.get("cost") if isinstance(usage, dict) else None
    return {
        "model": response.get("model") if isinstance(response.get("model"), str) else None,
        "provider": response.get("provider") if isinstance(response.get("provider"), str) else None,
        "cost_usd": cost if type(cost) in (int, float) and math.isfinite(cost) else None,
        "choices": choices,
        "usage": {
            **{
                key: usage.get(key) if isinstance(usage, dict) and type(usage.get(key)) is int else None
                for key in ("prompt_tokens", "completion_tokens", "total_tokens")
            },
            "reasoning_tokens": reasoning if type(reasoning) is int and reasoning >= 0 else None,
        },
    }


class OpenRouterRuntime:
    """One immutable configuration, connection pool, and bounded catalog entry."""

    def __init__(
        self, config: OpenRouterConfig, transport: httpx.BaseTransport | None = None,
        timings: dict | None = None,
    ):
        self.config = config
        self._cache_lock = Lock()
        self._cached_metadata: tuple[float, dict] | None = None
        self._diagnostics: ContextVar[dict] = ContextVar("openrouter_request_diagnostics")
        if timings is None:
            timings = {}
        with measure(timings, "http_client_setup"):
            self.http = httpx.Client(
                timeout=config.timeout, transport=transport, trust_env=False, follow_redirects=False,
                event_hooks={"request": [self._prepare_request]},
            )
        try:
            with measure(timings, "sdk_client_setup"):
                self.sdk = OpenAI(
                    api_key=config.api_key, base_url=config.base_url, timeout=config.timeout,
                    max_retries=0, http_client=self.http, organization="", project="",
                )
        except BaseException:
            self.http.close()
            raise

    def close(self) -> None:
        self.sdk.close()

    def _prepare_request(self, request: httpx.Request) -> None:
        report = self._diagnostics.get()
        stage = "completion_request" if request.method == "POST" else "endpoint_catalog_request"
        report["external_http"][stage]["count"] += 1
        report["external_http_request_count"] += 1
        # Discard OpenAI-specific header overrides inherited from the process.
        request.headers = httpx.Headers({"Host": request.url.host, "Accept": "application/json"})
        if request.method == "POST":
            report["reasoning_configuration_sent"] = self.config.reasoning_enabled is not None
            request.headers.update({
                "Authorization": f"Bearer {self.config.api_key}",
                "Content-Type": "application/json",
                "Content-Length": str(len(request.content)),
                "X-Stainless-Raw-Response": "true",
            })

    def _fetch_endpoint(self, report: dict) -> EligibleEndpoint:
        timings = report["timings_ms"]
        request = report["external_http"]["endpoint_catalog_request"]
        try:
            with measure(timings, "endpoint_catalog_request"):
                response = self.http.get(f"{self.config.base_url}/models/{self.config.model}/endpoints")
        finally:
            if request["count"]:
                request["duration_ms"] = timings["endpoint_catalog_request"]
        with measure(timings, "provider_validation"):
            response.raise_for_status()
            return select_endpoint(response.json(), self.config)

    def endpoint(self, report: dict) -> tuple[EligibleEndpoint, dict | None]:
        cache = report["provider_metadata_cache"]
        ttl = self.config.provider_metadata_ttl_seconds
        if ttl == 0:
            cache["status"] = "disabled"
            return self._fetch_endpoint(report), None

        with measure(report["timings_ms"], "metadata_cache_lock_wait"):
            self._cache_lock.acquire()
        try:
            if self._cached_metadata:
                checked_at, metadata = self._cached_metadata
                age = monotonic() - checked_at
                cache["age_seconds"] = round(age, 3)
                if age < ttl:
                    cache["status"] = "hit"
                    report["timings_ms"]["endpoint_catalog_request"] = None
                    with measure(report["timings_ms"], "provider_validation"):
                        return select_endpoint(metadata, self.config), metadata
                cache["status"] = "expired"
                self._cached_metadata = None
            else:
                cache["status"] = "miss"

            endpoint = self._fetch_endpoint(report)
            # Keep only the technical fields needed to re-check this pinned route.
            metadata = {"data": {"id": self.config.model, "endpoints": [{
                "tag": endpoint.tag,
                "model_id": self.config.model,
                "pricing": {"prompt": endpoint.prompt_price, "completion": endpoint.completion_price},
                "supported_parameters": sorted(endpoint.supported_parameters),
                "supports_tool_choice": {"auto": True},
                "max_completion_tokens": endpoint.max_completion_tokens,
            }]}}
            self._cached_metadata = (monotonic(), metadata)
            return endpoint, metadata
        finally:
            self._cache_lock.release()

    def invalidate(self, metadata: dict | None) -> None:
        with self._cache_lock:
            if self._cached_metadata and self._cached_metadata[1] is metadata:
                self._cached_metadata = None


def run_smoke(
    context: PlannerInput, config: OpenRouterConfig, diagnostics: dict,
    *, transport: httpx.BaseTransport | None = None, runtime: OpenRouterRuntime | None = None,
) -> PlannerOutput:
    owned = runtime is None
    if owned:
        runtime = OpenRouterRuntime(config, transport, diagnostics.setdefault("timings_ms", {}))
    elif runtime.config != config or transport is not None:
        raise SmokeError("OpenRouter runtime configuration does not match this request.")
    diagnostics["http_client_reused"] = not owned
    token = runtime._diagnostics.set(diagnostics)
    try:
        return _run_smoke(context, config, diagnostics, runtime)
    finally:
        runtime._diagnostics.reset(token)
        if owned:
            runtime.close()


def _run_smoke(
    context: PlannerInput, config: OpenRouterConfig, diagnostics: dict, runtime: OpenRouterRuntime,
) -> PlannerOutput:
    timings = diagnostics.setdefault("timings_ms", {})
    external = {
        stage: {"count": 0, "duration_ms": None}
        for stage in ("model_catalog_request", "endpoint_catalog_request", "completion_request")
    }
    diagnostics.update(
        configured_model=config.model,
        data_collection=config.data_collection,
        planner_input=redact_diagnostic(context.model_dump(mode="json"), config.api_key),
        schema_validation="not run",
        reasoning_requested=(
            "provider_default" if config.reasoning_enabled is None else
            "enabled" if config.reasoning_enabled else "disabled"
        ),
        reasoning_configuration_sent=False,
        reasoning_warning=None,
        completion_token_budget_reached=None,
        validation_failure=None,
        external_http=external,
        external_http_request_count=0,
        provider_metadata_cache={
            "status": None, "age_seconds": None, "ttl_seconds": config.provider_metadata_ttl_seconds,
        },
    )

    try:
        endpoint, metadata = runtime.endpoint(diagnostics)
    except httpx.HTTPStatusError as error:
        diagnostics["provider_error"] = _error_details(error.response, config.api_key)
        raise _status_failure(error.response.status_code) from None
    except httpx.TimeoutException:
        raise SmokeError("OpenRouter catalog verification timed out.") from None
    except httpx.RequestError:
        raise SmokeError("OpenRouter catalog verification failed because of a network error.") from None
    except ValueError:
        raise SmokeError("OpenRouter returned an invalid catalog response.") from None

    with measure(timings, "input_adapter"):
        request = build_request(context, config, endpoint, report=diagnostics)
    diagnostics["endpoint"] = endpoint.tag
    diagnostics["supported_parameters"] = sorted(endpoint.supported_parameters)
    diagnostics["parallel_tool_calls"] = "included as false" if "parallel_tool_calls" in request else "omitted"
    diagnostics["native_request"] = request
    extra_body = {key: request[key] for key in ("provider", "reasoning") if key in request}
    sdk_body = {key: value for key, value in request.items() if key not in extra_body}
    started = perf_counter()
    try:
        with measure(timings, "completion_request"):
            raw = runtime.sdk.chat.completions.with_raw_response.create(
                **sdk_body, extra_body=extra_body,
            )
        with measure(timings, "completion_json_decode"):
            payload = raw.http_response.json()
    except APITimeoutError:
        raise SmokeError("OpenRouter inference timed out.") from None
    except APIConnectionError:
        raise SmokeError("OpenRouter inference failed because of a network error.") from None
    except APIStatusError as error:
        if error.status_code in _STALE_METADATA_STATUSES:
            runtime.invalidate(metadata)
        diagnostics["provider_error"] = _error_details(error.response, config.api_key)
        message = diagnostics["provider_error"].get("provider_message", "")
        if config.reasoning_enabled is not None and error.status_code in {400, 422} and "reasoning" in message.casefold():
            raise SmokeError("OpenRouter rejected the requested reasoning configuration.") from None
        raise _status_failure(error.status_code) from None
    except (APIError, ValueError):
        diagnostics["validation_failure"] = {
            "stage": "completion_json_decode", "category": "other_schema_validation_error",
        }
        raise SmokeError("OpenRouter returned a malformed completion.") from None
    finally:
        diagnostics["latency_ms"] = elapsed_ms(started)
        if external["completion_request"]["count"]:
            external["completion_request"]["duration_ms"] = timings["completion_request"]
    if isinstance(payload, dict) and payload.get("error"):
        diagnostics["provider_error"] = _error_details(raw.http_response, config.api_key, payload)
        code = diagnostics["provider_error"].get("error_code")
        if isinstance(code, str) and code.isdecimal():
            code = int(code)
        if code in _STALE_METADATA_STATUSES:
            runtime.invalidate(metadata)
        raise SmokeError("OpenRouter returned an embedded provider error.")
    if not isinstance(payload, dict):
        diagnostics["validation_failure"] = {
            "stage": "output_parsing", "category": "other_schema_validation_error",
        }
        raise SmokeError("OpenRouter returned an invalid completion or an embedded provider error.")
    native = redact_diagnostic(_response_fragment(payload), config.api_key)
    diagnostics["native_response"] = native
    usage = native["usage"]
    tokens = usage["completion_tokens"]
    budget_reached = None if tokens is None else tokens >= config.max_tokens
    diagnostics["completion_token_budget_reached"] = budget_reached
    if config.reasoning_enabled is False and (usage["reasoning_tokens"] or 0) > 0:
        diagnostics["reasoning_warning"] = "reasoning_tokens_reported_when_disabled"
    choices = native["choices"]
    failure = {
        "finish_reason": choices[0]["finish_reason"] if choices else None,
        "completion_token_budget_reached": budget_reached,
    }
    try:
        decision = parse_decision(payload, context, timings=timings, failure=failure,
                                  report=diagnostics, api_key=config.api_key)
        values = decision.model_dump()
        if redact_diagnostic(values, config.api_key) != values:
            failure.update(stage="output_validation", category="other_schema_validation_error")
            raise SmokeError("The model response contained credential-like text.")
    except SmokeError:
        diagnostics["schema_validation"] = "failed"
        diagnostics["validation_failure"] = redact_diagnostic(failure, config.api_key)
        raise
    diagnostics["schema_validation"] = "passed"
    return decision
