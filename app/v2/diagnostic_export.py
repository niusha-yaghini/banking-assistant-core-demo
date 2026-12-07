"""Export recorded V2 diagnostics through a stricter, download-only privacy boundary."""

import json
import re

from .destination_collection import contains_private_destination_number


PRIVATE_FIELDS = frozenset({
    "action", "action_token", "interaction_token", "reuse_token", "token", "secret", "api_key", "apikey",
    "access_token", "refresh_token", "password", "credentials", "auth", "authorization", "bearer", "headers",
    "cookie", "cookies", "set_cookie", "environment", "env", "execution_grant", "authorized_execution",
    "idempotency_key", "approval_reference", "reconciliation_id", "confirmation_id", "reply_to_confirmation_id",
    "confirmation_code", "account_number", "card_number", "iban", "pan", "cvv", "cvv2", "expiry_date", "pin",
})
_CREDENTIAL = re.compile(
    r"\b(?:sk-[\w-]{8,}|Bearer\s+[\w.+/=-]{6,}|(?:api[_ -]?key|password|secret|cookie)[\"']?\s*[:=]\s*\S+)",
    re.I,
)
_CONFIRMATION = re.compile(r"\b[a-p]{32}\b", re.I)
_PRIVATE_NUMBER = re.compile(r"(?<![\w-])\d(?:[ \t.\-/\u200c]*\d){11,}(?![\w-])")
_REFERENCE_NUMBER = re.compile(r"\s*\d(?:[ \t.\-/\u200c]*\d){7,}\s*")
_REFERENCE_FIELDS = frozenset({
    "recipient", "source", "source_reference", "loan_reference", "installment_reference",
    "destination", "destination_reference", "destination_reference_id", "account_id", "card_id",
    "reference", "resource_id", "resolved_source_account_id", "resolved_source_card_id",
})


def _unique_json_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON key.")
    return result


class ExportPrivacy:
    def __init__(self, sensitive, private_values):
        self.sensitive = sensitive
        self.private_values = {value for value in private_values if value}
        self.redactions = 0

    def _private_text(self, value):
        return (self.sensitive(value) or _CREDENTIAL.search(value) or _CONFIRMATION.search(value)
                or _PRIVATE_NUMBER.search(value) or contains_private_destination_number(value, require_label=True)
                or any(secret in value for secret in self.private_values))

    def register_correlations(self, value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {"idempotency_key", "approval_reference", "reconciliation_id", "confirmation_id",
                           "reply_to_confirmation_id"} and isinstance(item, str):
                    self.private_values.add(item)
                elif isinstance(item, (list, dict)):
                    self.register_correlations(item)
        elif isinstance(value, list):
            for item in value:
                self.register_correlations(item)

    def scrub(self, value, *, field=None):
        if isinstance(value, dict):
            allowed = {}
            for key, item in value.items():
                if key.lower().replace("-", "_") in PRIVATE_FIELDS or self._private_text(key):
                    self.redactions += 1
                else:
                    allowed[key] = self.scrub(item, field=key)
            return allowed
        if isinstance(value, list):
            return [self.scrub(item) for item in value]
        if (isinstance(value, str) and self._private_text(value)) or (
            field in _REFERENCE_FIELDS and (
                (type(value) is int and abs(value) >= 10**7)
                or (isinstance(value, str) and _REFERENCE_NUMBER.fullmatch(value))
            )
        ):
            self.redactions += 1
            return "[redacted]"
        return value

    def transport(self, entry):
        if entry["status"] != "exact":
            return entry
        text = entry["text"]
        count = self.redactions
        try:
            decoded = json.loads(text, object_pairs_hook=_unique_json_object)
            if self.scrub(decoded) != decoded:
                return {"status": "withheld_export_privacy", "text": None}
        except (ValueError, RecursionError):
            return {"status": "withheld_uninspectable", "text": None}
        finally:
            self.redactions = count
        return entry


def export_attempt(record, trace, transport, *, submitted):
    stages = trace["stages"]
    selected = (stages.get("logical_context", {}).get("state", {}).get("selected_interaction") or None)
    if "reconciliation" in stages:
        interaction = "reconciliation"
    elif selected and selected.get("interaction_type") == "cancellation":
        interaction = "cancellation"
    elif ((selected and (selected.get("interaction_type") == "confirmation" or selected.get("field") == "confirm"))
          or stages.get("logical_context", {}).get("state", {}).get("confirmation_target")):
        interaction = "confirmation"
    elif selected or (submitted and submitted.action):
        interaction = "trusted_selection"
    elif submitted or "agent_request" in stages:
        interaction = "typed_text"
    else:
        interaction = None
    result_statuses = {(entry["result"] or {}).get("status") for entry in trace["tool_records"]}
    if trace["error"]:
        status = "failed"
    elif "RECONCILIATION_REQUIRED" in result_statuses:
        status = "reconciliation_required"
    elif "FAILED" in result_statuses:
        status = "failed"
    elif ("REJECTED" in result_statuses or (trace["response"] or {}).get("error") or
          any(item["call_status"] == "REJECTED" for item in trace["tool_records"])):
        status = "rejected"
    else:
        status = "recorded"
    return {
        "attempt_id": record.request_id, "request_id": record.request_id, "session_id": record.session_id,
        "committed": record.committed_state is not None,
        "status": status,
        "user_message": stages.get("agent_request", {}).get("message") or (submitted.message if submitted else None),
        "interaction_type": interaction, "selected_interaction": selected,
        "trace": trace, "transport": transport,
    }
