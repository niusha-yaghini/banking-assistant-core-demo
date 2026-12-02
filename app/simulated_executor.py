"""Deterministic synthetic results. This module performs no external I/O."""

from pydantic import JsonValue

from .contracts import InstallmentPaymentTask, MoneyTransferTask, SimplifiedTransferSlots, Task


class SimulationFailure(Exception):
    pass


def simulate(task: Task) -> dict[str, JsonValue]:
    result: dict[str, JsonValue] = {"status": "SUCCESS", "execution_mode": "SIMULATED", "tool": task.tool}
    if isinstance(task, MoneyTransferTask) and task.slots.amount is not None:
        result["amount_rial"] = task.slots.amount.amount_rial
        if isinstance(task.slots, SimplifiedTransferSlots):
            result["transfer_method"] = task.slots.transfer_method
            result["recipient"] = task.slots.recipient
        elif task.slots.transfer_method == "recipient":
            result["recipient_name"] = task.slots.recipient_name
    elif not isinstance(task, InstallmentPaymentTask):
        raise SimulationFailure("Unsupported simulated tool.")
    return result
