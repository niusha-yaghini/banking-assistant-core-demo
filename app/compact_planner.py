"""Resolve a semantic proposal and derive the internal Planner transaction."""

import re

from .amount_policy import UNITS, interpret_amount, whole_amount_mention
from .contracts import PlannerInput, PlannerOutput, SimplifiedTransferSlots, TASK_SLOT_MODELS, Task
from .structured_proposal import SemanticProposal, validate_semantic_proposal
from .task_policy import (
    AMOUNT_TARGETS, OPEN_STATUSES, TRANSACTIONAL_TOOLS, TaskProposalError, amount_scale_choices,
    clarification_reply, explicit_confirmation,
    matches_confirmation, method_recovery_message_is_safe, next_task_decision, normalize_selected_method,
    transfer_method_evidence, validate_new_task, validate_transfer_method,
)

_ASCII_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def ground_amount(value: str, message: str, report: dict | None) -> str:
    if value in message:
        return value
    normalized = value.translate(_ASCII_DIGITS)
    matches = list(re.finditer(f"(?={re.escape(normalized)})", message.translate(_ASCII_DIGITS)))
    if len(matches) != 1:
        if report is not None:
            report["digit_equivalence"] = "ambiguous" if matches else "no_match"
        raise TaskProposalError("Use an unambiguous amount from the current message.",
                                "ungrounded_slot", ("slots", "amount"))
    start = matches[0].start()
    grounded = message[start:start + len(value)]
    if not whole_amount_mention(grounded, message):
        if report is not None:
            report["digit_equivalence"] = "invalid_span"
        raise TaskProposalError("Use the complete amount expression.", "ungrounded_slot", ("slots", "amount"))
    if report is not None:
        report["digit_equivalence"] = "recovered"
    return grounded


def ground_amount_equivalent(value: str, message: str, report: dict | None) -> tuple[str, int]:
    """Recover a unique original span using only monetary token equivalences."""
    exact = [match.start() for match in re.finditer(r"(?<!\w)(?=" + re.escape(value) + r"(?!\w))", message)]
    if exact:
        candidates = [(message[start:start + len(value)], start) for start in exact]
    else:
        tokens = re.split(r"(\s+)", value.translate(_ASCII_DIGITS))
        pattern = "".join(
            r"\s+" if token.isspace() else r"(?:تومن|تومان)" if token in {"تومن", "تومان"}
            else re.escape(token) for token in tokens
        )
        candidates = [(message[match.start(1):match.end(1)], match.start(1))
                      for match in re.finditer(r"(?<!\w)(?=(" + pattern + r")(?!\w))",
                                               message.translate(_ASCII_DIGITS))]
    if len(candidates) != 1 or not whole_amount_mention(candidates[0][0], message):
        if report is not None:
            report["amount_evidence_match"] = "ambiguous" if len(candidates) > 1 else "no_match"
        raise TaskProposalError("Use one complete amount from the current message.",
                                "ungrounded_slot", ("slots", "amount"))
    grounded, start = candidates[0]
    if report is not None:
        differences = [
            name for name, normalize in (
                ("digit_equivalent", lambda text: text.translate(_ASCII_DIGITS)),
                ("currency_alias_equivalent", lambda text: re.sub(r"(?<!\S)تومن(?!\S)", "تومان", text)),
                ("whitespace_equivalent", lambda text: re.sub(r"\s+", " ", text)),
            ) if normalize(value) == normalize(grounded)
        ]
        report["amount_evidence_match"] = "exact" if exact else differences[0] if differences else "combined_equivalent"
    return grounded, start


def current_evidence(slot: str, text: str, message: str) -> dict:
    start = message.find(text) if message.count(text) == 1 else None
    return {"slot": slot, "source": "CURRENT_MESSAGE", "text": text, "start": start,
            "end": start + len(text) if start is not None else None}


def matches_offered_scale(
    task: Task, binding: tuple[str, int] | None, latest_reply: str | None, message: str, grounded: str,
) -> bool:
    if (binding != (task.task_id, task.state_version) or task.status != "COLLECTING_SLOTS"
            or task.awaiting_clarification_slot != "amount.scale" or not isinstance(task.slots, SimplifiedTransferSlots)):
        return False
    amount = task.slots.amount
    if (amount is None or amount.status != "AMBIGUOUS_SCALE" or amount.digit is None
            or latest_reply != clarification_reply("amount.scale", task.slots) or grounded.strip() != message.strip()):
        return False
    selection = interpret_amount(grounded)
    if selection.status != "RESOLVED" or selection.digit != amount.digit or selection.unit != amount.unit:
        return False
    for label in amount_scale_choices(amount.digit).values():
        offered = interpret_amount(label)
        if selection.scale == offered.scale and selection.amount_rial == offered.amount_rial:
            try:
                match, _ = ground_amount_equivalent(label, message, None)
            except TaskProposalError:
                return False
            return match.strip() == message.strip()
    return False


def derive_output(
    proposal: SemanticProposal, context: PlannerInput, attempt: dict | None = None, report: dict | None = None,
    *, digit_equivalence: bool = False, confirmation_enabled: bool = False, simplified_transfer: bool = False,
    robust_interaction: bool = False, raw_methods: bool = False, amount_scale_binding: tuple[str, int] | None = None,
) -> PlannerOutput:
    kind = proposal["kind"]
    request = context.user_request
    message = request.message if request else ""
    update = {"expected_version": context.state.version, "operation": "NO_CHANGE"}
    entities = []
    intent = None
    previous = None
    tool = proposal.get("tool")
    reference = proposal.get("task_id")
    if tool is not None and tool not in {entry.name for entry in context.tools_catalog}:
        raise TaskProposalError("The capability is unavailable.", "invalid_capability", ("tool",))

    resolution = "new_task" if kind == "START" else "not_applicable"
    if kind == "CONFIRM":
        if not confirmation_enabled:
            raise TaskProposalError("Confirmation is unavailable in this profile.", "confirmation_disabled", ("kind",))
        awaiting = [task for task in context.state.tasks if task.status == "AWAITING_CONFIRMATION"]
        latest_reply = next((item.content for item in reversed(context.chat_history) if item.role == "assistant"), None)
        eligible = [task for task in awaiting
                    if matches_confirmation(task, message, latest_reply, multiple=len(awaiting) > 1,
                                            colloquial=robust_interaction)]
        if not eligible and any(explicit_confirmation(message, task.tool, colloquial=robust_interaction)
                                for task in awaiting):
            resolution = "ambiguous" if len(awaiting) > 1 else "no_current_summary"
        elif not awaiting:
            resolution = "no_open_task"
        elif not eligible and robust_interaction:
            resolution = "explicit_approval_required"
        elif not eligible:
            if report is not None:
                report["confirmation_binding"] = "rejected"
            raise TaskProposalError("Approval must be explicit and match the pending operation.",
                                    "invalid_confirmation", ("kind",))
        else:
            matches = [task for task in eligible if (tool is None or task.tool == tool)
                       and (reference is None or task.task_id == reference)]
            if not matches:
                if report is not None:
                    report["confirmation_binding"] = "invalid_reference"
                raise TaskProposalError("The confirmation reference conflicts with the approved operation.",
                                        "invalid_task_reference", ("task_id",))
            if len(matches) == 1:
                previous = matches[0]
                resolution = "explicit_reference" if reference else "unique_open_task"
            else:
                resolution = "ambiguous"
        if report is not None and previous is None:
            report["confirmation_binding"] = resolution
            report["execution_duplicate_prevention"] = "no_eligible_pending_task"
    elif kind in ("CONTINUE", "CORRECT", "CANCEL"):
        candidates = [task for task in context.state.tasks if task.status in OPEN_STATUSES
                      and (tool is None or task.tool == tool)]
        if reference is not None:
            previous = next((task for task in candidates if task.task_id == reference), None)
            if previous is None:
                if report is not None:
                    report["task_resolution"] = {"outcome": "invalid_reference", "task_id": None}
                raise TaskProposalError("The referenced task is unavailable or conflicts with the intent.",
                                        "invalid_task_reference", ("task_id",))
            resolution = "explicit_reference"
        elif len(candidates) == 1:
            previous = candidates[0]
            resolution = "unique_open_task"
        else:
            resolution = "ambiguous" if candidates else "no_open_task"
    if report is not None:
        report["task_resolution"] = {"outcome": resolution, "task_id": previous.task_id if previous else None}

    if kind == "RESPOND":
        response = proposal["response"]
        classification = "UNSUPPORTED" if response == "unsupported" else "SOCIAL"
        decision = ({"type": "UNSUPPORTED_REQUEST"} if response == "unsupported"
                    else {"type": "SOCIAL_RESPONSE", "response_id": response})
    elif (robust_interaction and kind == "CONFIRM"
          and resolution in ("ambiguous", "no_current_summary", "explicit_approval_required")):
        classification = "BANKING"
        decision = {"type": "ASK_EXPLICIT_CONFIRMATION"}
    elif resolution in ("ambiguous", "no_open_task", "no_current_summary"):
        classification = "CANCELLATION" if kind == "CANCEL" else "BANKING"
        decision = {"type": "ASK_TASK_REFERENCE"}
    elif kind == "CANCEL":
        classification = "CANCELLATION"
        update.update(operation="CANCEL_TASK", task_id=previous.task_id)
        decision = {"type": "CANCEL_TASK"}
    elif kind == "CONFIRM":
        classification = "BANKING"
        intent = previous.tool
        update.update(operation="CONFIRM_TASK", task_id=previous.task_id, task_revision=previous.state_version)
        decision = {"type": "EXECUTE_SIMULATION"}
    else:
        intent = previous.tool if previous else tool
        slot_model = SimplifiedTransferSlots if simplified_transfer and intent == "money_transfer" else TASK_SLOT_MODELS[intent]
        if previous is not None and not isinstance(previous.slots, slot_model):
            raise TaskProposalError("This task uses a different transfer contract.", "incompatible_task_slots", ("slots",))
        fields = slot_model.model_fields
        slots = previous.slots.model_dump() if previous else dict.fromkeys(fields)
        changes = dict(proposal.get("slots", {}))
        method_evidence = changes.pop("transfer_method_evidence", None)
        if method_evidence is not None and "transfer_method" not in changes:
            raise TaskProposalError("Method evidence requires a method.", "unbound_evidence",
                                    ("slots", "transfer_method_evidence"))
        if extra := changes.keys() - fields.keys():
            raise TaskProposalError("The slot does not belong to this capability.", "invalid_slot", ("slots", min(extra)))
        rejected_method = None
        if raw_methods and "transfer_method" in changes:
            raw_method = changes["transfer_method"]
            try:
                changes["transfer_method"], method_evidence = normalize_selected_method(
                    raw_method, message, correction=kind == "CORRECT",
                )
            except TaskProposalError as error:
                recoverable = (
                    error.category in {"unsupported_transfer_method", "ungrounded_transfer_method"}
                    and kind in ("START", "CONTINUE")
                    and (previous is None or previous.status == "COLLECTING_SLOTS"
                         and previous.slots.transfer_method is None)
                    and method_recovery_message_is_safe(
                        message, new_task=previous is None, recipient=changes.get("recipient"),
                    )
                    and not any(value in raw_method or raw_method in value
                                for name, value in changes.items() if name != "transfer_method")
                )
                if not recoverable:
                    raise
                rejected_method = error
                del changes["transfer_method"]
                filtered = validate_semantic_proposal({**proposal, "slots": changes}, raw_methods=True)
                if report is not None:
                    report["semantic_proposal"] = filtered
                    report["semantic_validation"]["rejected_slots"]["transfer_method"] = error.category
        amount_start = None
        if "amount" in changes:
            if robust_interaction:
                changes["amount"], amount_start = ground_amount_equivalent(changes["amount"], message, report)
            elif digit_equivalence:
                changes["amount"] = ground_amount(changes["amount"], message, report)
        if (raw_methods and confirmation_enabled and kind == "CORRECT" and intent == "money_transfer" and previous is not None
                and changes.keys() == {"amount"} and matches_offered_scale(
                    previous, amount_scale_binding,
                    context.chat_history[-1].content if context.chat_history and context.chat_history[-1].role == "assistant" else None,
                    message, changes["amount"],
                )):
            candidate = validate_semantic_proposal({**proposal, "kind": "CONTINUE"}, raw_methods=True)
            kind = candidate["kind"]
            if report is not None:
                report["semantic_proposal"] = candidate
                report["semantic_validation"].update(
                    original_kind="CORRECT", validated_kind=kind,
                    reconciliation_applied=True, reconciliation_reason="amount_scale_clarification_reconciliation",
                    execution_prevented=True,
                )
        isolated = message.strip().strip("؟?!،.").strip()
        if previous is None:
            validate_new_task(context.state, intent, message, changes.get("amount"))
            if raw_methods and method_evidence and "transfer_method" in changes and re.fullmatch(
                r"(?:(?:با|از طریق)\s+)?" + re.escape(method_evidence), isolated,
            ):
                raise TaskProposalError("An isolated method needs an existing transfer task.",
                                        "isolated_method_without_task", ("kind",))
        for name, value in changes.items():
            if value is None:
                continue
            if name == "transfer_method":
                if slot_model is SimplifiedTransferSlots and not raw_methods:
                    method_evidence = transfer_method_evidence(value, message)
                slots[name] = value
                if method_evidence is not None:
                    entities.append(current_evidence(name, method_evidence, message))
                continue
            if name == "source_type":
                slots[name] = value
                entities.append({"slot": name, "source": "INFERRED", "text": None, "start": None, "end": None})
                continue
            if value not in message:
                raise TaskProposalError("Use text from the current message.", "ungrounded_slot", ("slots", name))
            target = name
            if name == "amount":
                if not whole_amount_mention(value, message):
                    raise TaskProposalError("Use the complete amount expression.", "ungrounded_slot", ("slots", name))
                old = previous.slots.amount if previous else None
                amount = interpret_amount(value)
                if old is not None and value == isolated and (prior_target := AMOUNT_TARGETS.get(old.status)):
                    clarified = interpret_amount(old.raw_text, previous=old, qualifier=value)
                    if clarified != old:
                        amount, target = clarified, prior_target
                    elif amount.status != "RESOLVED":
                        if old.status == "AMBIGUOUS_SCALE" and value in UNITS and UNITS[value] == old.unit:
                            amount, target = old, "amount.unit"
                        else:
                            raise TaskProposalError("The fragment does not resolve this component.",
                                                    "invalid_amount_clarification", ("slots", "amount"))
                slots[name] = amount.model_dump()
            else:
                slots[name] = value
            evidence = current_evidence(target, value, message)
            if name == "amount" and amount_start is not None:
                evidence.update(start=amount_start, end=amount_start + len(value))
            entities.append(evidence)
        classification = "BANKING"
        typed_slots = slot_model.model_validate(slots)
        old_slots = previous.slots if previous else None
        if raw_methods and method_evidence is not None and any(
            method_evidence in value or value in method_evidence
            for name, value in changes.items() if name != "transfer_method"
        ):
            raise TaskProposalError("Method evidence must be independent of other slot values.",
                                    "conflicting_slot_evidence", ("slots", "transfer_method"))
        if rejected_method is not None and "amount" in changes:
            amount = typed_slots.amount
            if amount.status == "INVALID" or amount.status == "MENTIONED" and amount.unit is None:
                raise TaskProposalError("An invalid amount cannot be accepted during method recovery.",
                                        "invalid_amount_evidence", ("slots", "amount"))
        if raw_methods and old_slots is not None and intent == "money_transfer":
            for name in changes:
                old_value, new_value = getattr(old_slots, name), getattr(typed_slots, name)
                was_resolved = old_value is not None and (name != "amount" or old_value.status == "RESOLVED")
                if kind == "CONTINUE" and was_resolved and (new_value != old_value or rejected_method is not None):
                    raise TaskProposalError("Use CORRECT to change resolved information.",
                                            "resolved_slot_requires_correction", ("slots", name))
                if kind == "CORRECT" and not was_resolved:
                    raise TaskProposalError("Use CONTINUE to supply missing or ambiguous information.",
                                            "unresolved_slot_requires_continuation", ("slots", name))
        validate_transfer_method(typed_slots, old_slots, [method_evidence] if method_evidence else [], message)
        decision = next_task_decision(intent, typed_slots, attempt, confirmation_enabled=confirmation_enabled)
        if (decision["type"] == "ASK_CONFIRMATION" and previous is not None
                and previous.status in ("READY", "AWAITING_CONFIRMATION") and typed_slots == previous.slots
                and (kind == "CORRECT" or previous.status == "READY") and intent in TRANSACTIONAL_TOOLS):
            decision = {"type": "ASK_CORRECTION"}
        update.update(operation="UPDATE_TASK" if previous else "CREATE_TASK", tool=intent, slots=slots)
        if previous:
            update["task_id"] = previous.task_id
        if report is not None:
            report["normalized_slot_updates"] = {name: slots[name] for name in changes}
        if rejected_method is not None:
            if decision["type"] != "ASK_CLARIFICATION":
                raise rejected_method
            if not changes:
                if previous is None or decision["slot"] != "transfer_method":
                    raise rejected_method
                update = {"expected_version": context.state.version, "operation": "NO_CHANGE"}
                intent = None
            elif typed_slots == old_slots:
                raise rejected_method
            if report is not None:
                report["semantic_validation"].update(
                    outcome="partial_acceptance" if changes else "clarification_without_update",
                    accepted_slots=list(changes), confirmation_or_execution_prevented=True,
                )
    if report is not None:
        report["derived_decision"] = decision
    return PlannerOutput.model_validate({
        "understanding": {"classification": classification, "banking_intent": intent},
        "entities": entities,
        "state_update": update,
        "decision": decision,
    })
