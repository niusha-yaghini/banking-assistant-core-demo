"""Translate a compact semantic proposal into the existing internal transaction."""

from .amount_policy import UNITS, interpret_amount, whole_amount_mention
from .contracts import CompactProposal, PlannerInput, PlannerOutput, TASK_SLOT_MODELS
from .task_policy import AMOUNT_TARGETS, TaskProposalError, slot_requirements, validate_new_task


def derive_output(proposal: CompactProposal, context: PlannerInput, attempt: dict | None = None) -> PlannerOutput:
    action = proposal.action
    request = context.user_request
    message = request.message if request else ""
    update = {"expected_version": context.state.version}
    entities = []
    intent = None
    supplied = proposal.model_dump(exclude_none=True, exclude={"question"})

    allowed = {
        "RESPOND": {"response"}, "CANCEL_TASK": {"task_id"},
        "ASK_USER": {"tool", "task_id", "slots", "target"},
        "CALL_TOOL": {"tool", "task_id", "slots"},
    }[action]
    if extra := supplied.keys() - allowed - {"action"}:
        raise TaskProposalError("The action does not accept this field.", "unexpected_action_field", (min(extra),))

    previous = next((task for task in context.state.tasks if task.task_id == proposal.task_id), None)
    if proposal.task_id is not None and (previous is None or previous.status not in ("COLLECTING_SLOTS", "READY")):
        raise TaskProposalError("The referenced task is unavailable or closed.", "invalid_task_reference", ("task_id",))

    if action == "RESPOND":
        if proposal.response is None:
            raise TaskProposalError("Choose a bounded response.", "missing_response", ("response",))
        social = proposal.response != "unsupported"
        classification = "SOCIAL" if social else "UNSUPPORTED"
        update["operation"] = "NO_CHANGE"
        decision = ({"type": "SOCIAL_RESPONSE", "response_id": proposal.response}
                    if social else {"type": "UNSUPPORTED_REQUEST"})
    elif action == "CANCEL_TASK":
        if previous is None:
            raise TaskProposalError("Cancellation requires an open task.", "invalid_task_reference", ("task_id",))
        classification = "CANCELLATION"
        update.update(operation="CANCEL_TASK", task_id=previous.task_id)
        decision = {"type": "CANCEL_TASK"}
    else:
        intent = previous.tool if previous else proposal.tool
        if intent not in {tool.name for tool in context.tools_catalog} or (
            previous and proposal.tool not in (None, previous.tool)
        ):
            raise TaskProposalError("A matching banking capability is required.", "invalid_capability", ("tool",))
        fields = TASK_SLOT_MODELS[intent].model_fields
        slots = previous.slots.model_dump() if previous else dict.fromkeys(fields)
        changes = proposal.slots.model_dump(exclude_unset=True) if proposal.slots else {}
        if extra := changes.keys() - fields.keys():
            raise TaskProposalError("The slot does not belong to this capability.", "invalid_slot", ("slots", min(extra)))
        isolated = message.strip().strip("؟?!،.").strip()
        if previous is None:
            validate_new_task(context.state, intent, message, changes.get("amount"))
        for name, value in changes.items():
            if value is None:
                continue
            if name in ("source_type", "transfer_method"):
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
            start = message.find(value) if message.count(value) == 1 else None
            entities.append({"slot": target, "source": "CURRENT_MESSAGE", "text": value, "start": start,
                             "end": start + len(value) if start is not None else None})
        classification = "BANKING"
        typed_slots = TASK_SLOT_MODELS[intent].model_validate(slots)
        _, missing, ambiguous = slot_requirements(intent, typed_slots)
        pending = [*ambiguous, *missing]
        if attempt is not None:
            attempt.update(missing_slots=missing, ambiguous_slots=ambiguous,
                           expected_targets=pending[:1] if intent == "money_transfer" else pending)
        update.update(operation="UPDATE_TASK" if previous else "CREATE_TASK", tool=intent, slots=slots)
        if previous:
            update["task_id"] = previous.task_id
        if action == "ASK_USER":
            if (proposal.target not in pending
                    or intent == "money_transfer" and pending and proposal.target != pending[0]):
                raise TaskProposalError("Choose an applicable unresolved target.", "invalid_clarification_target", ("target",))
            decision = {"type": "ASK_CLARIFICATION", "slot": proposal.target}
        else:
            if pending:
                raise TaskProposalError("Tool selection requires complete slots.", "incomplete_or_conflicting_action", ("action",))
            decision = {"type": "TOOL_REQUEST", "tool": intent}
    return PlannerOutput.model_validate({
        "understanding": {"classification": classification, "banking_intent": intent},
        "entities": entities,
        "state_update": update,
        "decision": decision,
    })
