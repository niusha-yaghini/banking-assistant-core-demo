"""Bounded, session-local observations that never drive Planner decisions."""

import json
import re
from copy import deepcopy
from dataclasses import dataclass, field
from typing import get_args

from .amount_policy import LITERAL
from .attempt_inspection import PRIVATE_MENTION, SENSITIVE
from .contracts import ToolName, TransferMethod
from .structured_proposal import P23Slots, SemanticSlots
from .task_policy import TRANSFER_METHOD_LABELS


TRACE_LIMIT = 12
SECTION_BYTES = 32 * 1024
_ID = re.compile(r"(?:TASK|REQ|CALL)_[a-f0-9]{32}")
_CREDENTIAL = re.compile(r"(?i)\bBearer\s+|\bsk-[a-z0-9_-]+|</?(?:think|analysis|reasoning|tool_call)\b")
_TOKENS = re.compile(r'"([^"\\]*)("|\Z)|([{}\[\],:])|([^\s"\\{}\[\],:]+)')
_SAFE_WORDS = {
    "kind", "tool", "task_id", "response", "slots", "START", "CONTINUE", "CORRECT", "CANCEL",
    "CONFIRM", "RESPOND", "greeting", "thanks", "goodbye", "unsupported", "true", "false", "null",
    "account", "card", "recipient", *get_args(ToolName), *get_args(TransferMethod),
    *TRANSFER_METHOD_LABELS.values(), *SemanticSlots.__annotations__, *P23Slots.__annotations__,
}
_PRIVATE_SECTIONS = (
    "user_message", "actual_input", "raw_output", "parsed_proposal", "validated_proposal",
    "state_before", "state_after", "planner_output",
)


def _protected(text: str) -> bool:
    return not _ID.fullmatch(text) and bool(SENSITIVE.search(text) or PRIVATE_MENTION.search(text) or _CREDENTIAL.search(text))


def _safe_value(value) -> bool:
    if isinstance(value, str):
        return not _protected(value)
    if isinstance(value, dict):
        return all(_safe_value(key) and _safe_value(item) for key, item in value.items())
    if isinstance(value, list):
        return all(_safe_value(item) for item in value)
    return True


@dataclass
class TurnTrace:
    request_id: str
    number: int
    sections: dict = field(default_factory=dict)
    exact_io: dict[str, str] = field(default_factory=dict)
    local_io_enabled: bool = False
    response_received: bool = False
    private_allowed: bool = False
    status: str = "rejected"
    stage: str | None = None
    category: str | None = None

    def __post_init__(self):
        self.block_private("synthetic_capture_not_available")

    def block_private(self, reason: str) -> None:
        for name in _PRIVATE_SECTIONS:
            self.unavailable(name, reason)

    def unavailable(self, name: str, reason: str) -> None:
        self.sections[name] = {"status": "unavailable", "reason": reason}

    def record(self, name: str, value, *, screen: bool = True) -> None:
        try:
            if screen and not _safe_value(value):
                self.unavailable(name, "privacy_screen")
            elif len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")) > SECTION_BYTES:
                self.unavailable(name, "size_limit")
            else:
                self.sections[name] = {"status": "available", "value": deepcopy(value)}
        except (TypeError, ValueError, RecursionError):
            self.unavailable(name, "unsupported_data")

    def request_screened(self, request_body: str, user_message: str) -> None:
        self.private_allowed = True
        for name in _PRIVATE_SECTIONS:
            self.unavailable(name, "not_reached")
        self.record("actual_input", request_body, screen=False)
        self.record("user_message", user_message)

    def capture_response(self, content, context) -> None:
        self.response_received = True
        if self.local_io_enabled and isinstance(content, str):
            self.exact_io["raw_output"] = content
        if not self.private_allowed:
            return
        if not isinstance(content, str):
            self.unavailable("raw_output", "no_assistant_content")
            return
        # A lexical screen also works on malformed JSON. Unknown generated strings,
        # escapes and free-form text are withheld rather than guessed to be synthetic.
        source = context.user_request.message
        task_ids = {task.task_id for task in context.state.tasks}
        safe = not _protected(content) and "\\" not in content
        for token in _TOKENS.finditer(content):
            word = token[1] if token[1] is not None else token[4]
            if word and word not in _SAFE_WORDS and word not in task_ids and word not in source and not LITERAL.fullmatch(word):
                safe = False
                break
        if safe:
            self.record("raw_output", content, screen=False)
        else:
            self.unavailable("raw_output", "privacy_screen")
            self.unavailable("parsed_proposal", "privacy_screen")

    def capture_parsed(self, proposal) -> None:
        if self.sections["raw_output"]["status"] == "available":
            self.record("parsed_proposal", proposal)

    def latest_io(self) -> dict:
        failure = self.sections.get("validation", {}).get("value", {}).get("failure")
        diagnostics = self.sections.get("inference_diagnostics", {}).get("value", {})
        http_status = (diagnostics.get("provider_error") or {}).get("http_status")
        return {
            "request_id": self.request_id,
            "status": self.status,
            "failure": {**failure, "http_status": http_status} if failure and http_status else failure,
            **{name: {"status": "available", "value": self.exact_io[name]} if name in self.exact_io else {
                "status": "unavailable",
                "reason": ("local_capture_unavailable" if not self.local_io_enabled else
                           "no_assistant_content" if name == "raw_output" and self.response_received else "not_reached"),
            } for name in ("actual_input", "raw_output")},
        }

    def finish(self, before, after, *, inference=None, validated=None, reply=None, diagnostics=None, timings=None) -> None:
        diagnostics = diagnostics or {}
        validation = diagnostics.get("semantic_validation")
        failure = diagnostics.get("validation_failure")
        attempt = diagnostics.get("attempted_decision") or {}
        if failure is None and attempt.get("stage"):
            failure = {key: attempt.get(key) for key in ("stage", "category", "field_path")}
        if inference is None and self.stage is not None and (
            failure is None or failure.get("stage") in ("provider_request", "session_staging")
        ):
            failure = {"stage": self.stage, "category": self.category or (failure or {}).get("category")}
        if inference is not None:
            if validation and (validation.get("outcome") == "partial_acceptance" or validation.get("reconciliation_applied")):
                self.status = "recovered"
            elif inference.output.decision.type.startswith("ASK_"):
                self.status = "clarified"
            else:
                self.status = "accepted"
        if self.private_allowed:
            self.record("state_before", before.model_dump(mode="json"))
            self.record("state_after", after.model_dump(mode="json"))
            result = inference if inference is not None else validated
            if result is not None:
                if result.semantic_proposal is not None:
                    self.record("validated_proposal", result.semantic_proposal)
                self.record("planner_output", result.output.model_dump(mode="json"))
        if reply is not None and (inference is None or self.private_allowed):
            self.record("assistant_response", reply)
        else:
            self.unavailable("assistant_response", "synthetic_capture_not_available")
        if "structural_validation" not in self.sections:
            self.unavailable("structural_validation", "not_reached")
        self.record("validation", {"failure": failure, "semantic": validation})
        if diagnostics.get("task_resolution") is not None:
            self.record("task_resolution", diagnostics["task_resolution"])
        else:
            self.unavailable("task_resolution", "not_available")
        metrics = {key: value for key, value in diagnostics.items() if key in {
            "provider", "configured_model", "model", "context_mode", "ollama_prompt_profile",
            "ollama_generation", "ollama", "ollama_timeout", "ollama_timeout_seconds", "schema_validation",
            "latency_ms", "prompt_tokens", "completion_tokens", "total_tokens", "finish_reason",
            "external_http_request_count", "external_http", "ollama_request_size", "decision_type",
            "mock_executor_status", "confirmation_binding", "execution_duplicate_prevention",
            "reasoning_tokens", "reasoning_requested", "reasoning_configuration_sent", "reasoning_warning",
            "completion_token_budget_reached", "argument_quality_warnings", "provider_metadata_cache",
            "http_client_reused", "cost_usd", "data_collection", "provider_error", "ollama_execution",
            "digit_equivalence", "amount_evidence_match", "derived_decision", "selected_tool",
            "task_complete", "confirmation_status", "final_task_status",
        }}
        if timings or diagnostics.get("timings_ms"):
            metrics["timings_ms"] = {**diagnostics.get("timings_ms", {}), **(timings or {})}
        self.record("inference_diagnostics", metrics)

    def summary(self) -> dict:
        user = self.sections["user_message"].get("value")
        return {"request_id": self.request_id, "number": self.number, "status": self.status,
                "preview": user[:72] if user is not None else None}
