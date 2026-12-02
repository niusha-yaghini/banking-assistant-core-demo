"""Project the canonical context into model-facing data without changing State."""

from .contracts import SimplifiedTransferSlots


def project_model_data(
    history: dict, mode: str, *, semantic_catalog: bool = False, simplified_transfer: bool = False,
) -> dict:
    request = history["user_request"]
    records = [
        {key: value for key, value in record.items() if key != "text" or record["request_id"] != request["request_id"]}
        for record in history["tools_history"]
    ]
    if mode == "full":
        data = {"request_id": request["request_id"], "locale": request["locale"],
                "state": history["state"], "tools_history": records}
    else:
        tasks = []
        for task in history["state"]["tasks"]:
            if task["status"] not in ("COLLECTING_SLOTS", "READY", "AWAITING_CONFIRMATION"):
                continue
            slots = {name: value for name, value in task["slots"].items() if value is not None}
            if amount := slots.get("amount"):
                fields = ("raw_text", "unit", "status", "normalized_amount") if amount["status"] == "RESOLVED" else (
                    "raw_text", "digit", "unit", "scale", "status",
                )
                slots["amount"] = {key: amount[key] for key in fields if amount[key] is not None}
            tasks.append({
                **{key: task[key] for key in ("task_id", "tool", "status", "missing_slots", "ambiguous_slots",
                                             "awaiting_clarification_slot")},
                "slots": slots,
            })
        data = {
            "locale": request["locale"], "state": {"tasks": tasks},
            "tools_catalog": [
                {"name": tool["name"], "description": tool["description"],
                 "slots": list(tool["parameters"]["properties"])}
                for tool in history["tools_catalog"]
            ],
        }
        if semantic_catalog:
            for entry in data["tools_catalog"]:
                del entry["description"]
                if entry["name"] == "money_transfer":
                    if simplified_transfer:
                        if "recipient" not in entry["slots"]:
                            entry["slots"] = list(SimplifiedTransferSlots.model_fields)
                    else:
                        entry["slots"].insert(entry["slots"].index("transfer_method") + 1, "transfer_method_evidence")
        if results := [
            {"tool": call["tool"], "result": call["result"]}
            for record in records for call in record["tool_calls"] if call["result"] is not None
        ]:
            data["tool_results"] = results
    if history["experiment"] is not None:
        data["experiment"] = history["experiment"]
    return data
