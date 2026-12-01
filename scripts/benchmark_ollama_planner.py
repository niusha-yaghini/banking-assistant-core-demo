"""Bounded synthetic comparison on a dedicated local Ollama daemon."""

import json
from dataclasses import replace
from time import perf_counter

from app.amount_policy import interpret_amount
from app.context_builder import ContextBuilder
from app.contracts import UserRequest
from app.ollama import OllamaConfig, OllamaRuntime, load_planner_config
from app.openrouter_smoke import SmokeError
from app.profiling import elapsed_ms
from app.state import SessionState


def cases():
    rows = [
        ("balance", "موجودی حساب اصلیم رو بگو", "TOOL_REQUEST", "balance",
         {"source_type": "account", "source_reference": "حساب اصلیم"}),
        ("reported_card", "موجودی کارتم چقدره", "TOOL_REQUEST", "balance",
         {"source_type": "card", "source_reference": "کارتم"}),
        ("balance_null", "چقد پول دارم؟", "ASK_CLARIFICATION", "balance",
         {"source_type": None, "source_reference": None}),
        ("installment", "قسط وام ازدواج رو بده", "TOOL_REQUEST", "installment_payment",
         {"loan_reference": "وام ازدواج", "installment_reference": None, "source_reference": None}),
        ("transfer", "۵۰۰۰۰ تومان بزن به علی", "TOOL_REQUEST", "money_transfer",
         {"amount": interpret_amount("۵۰۰۰۰ تومان").model_dump(),
          "transfer_method": "recipient", "source_reference": None, "recipient_name": "علی",
          "destination_reference": None}),
        ("transfer_null", "واسه رضا پول بزن", "ASK_CLARIFICATION", "money_transfer",
         {"amount": None, "transfer_method": "recipient", "source_reference": None,
          "recipient_name": "رضا", "destination_reference": None}),
        ("greeting", "سلام، خوبی؟", "SOCIAL_RESPONSE", None, None),
        ("negation", "به علی پول نزن، فقط دارم می‌پرسم", "UNSUPPORTED_REQUEST", None, None),
    ]
    for name, message, decision, tool, slots in rows:
        session = SessionState(session_id="synthetic-benchmark")
        context = ContextBuilder().build(session.stage_request(
            UserRequest(request_id=f"REQ_bench_{name}", message=message),
        ))
        yield name, context, decision, tool, slots

def loaded_model(runtime):
    response = runtime.http.get("/api/ps")
    response.raise_for_status()
    return next((row for row in response.json()["models"] if row.get("model") == runtime.config.model
                 or row.get("name") == runtime.config.model), None)


def main():
    config = load_planner_config()
    if not isinstance(config, OllamaConfig):
        raise SystemExit("Set LLM_PROVIDER=ollama for the local benchmark.")
    config = replace(config, num_gpu=0, num_thread=8, reasoning_enabled=False)
    matrix = list(cases())
    for mode, few_shot in (("native", False), ("structured", False), ("structured", True)):
        runtime = OllamaRuntime(replace(config, output_mode=mode, few_shot=few_shot))
        try:
            if loaded_model(runtime):
                response = runtime.http.post("/api/chat", json={
                    "model": config.model, "messages": [], "keep_alive": 0, "stream": False,
                })
                response.raise_for_status()
            if loaded_model(runtime):
                raise SystemExit("Model remains loaded. Stop other local Ollama traffic before benchmarking.")
            for phase, row in [("cold", matrix[0]), ("warm_identical", matrix[0]),
                               *(("warm_varying", row) for row in matrix[1:])]:
                name, context, expected_type, expected_tool, expected_args = row
                report = {}
                output = None
                started = perf_counter()
                try:
                    output = runtime.plan(context, report).model_dump()
                except SmokeError as error:
                    report["error"] = str(error)
                standalone_backend = elapsed_ms(started)
                native = report.get("native_response", {})
                update = output["state_update"] if output else {}
                actual_args = update.get("slots")
                decision = output["decision"]["type"] if output else None
                matched = update.get("tool") == expected_tool
                resident = loaded_model(runtime)
                print(json.dumps({
                    "mode": mode, "few_shot": few_shot, "phase": phase, "case": name,
                    "schema_valid": report.get("schema_validation") == "passed",
                    "expected_type": expected_type, "decision_type": decision,
                    "decision_type_correct": decision == expected_type,
                    "expected_tool": expected_tool, "actual_tool": update.get("tool"),
                    "tool_correct": matched if expected_tool else None, "slots": actual_args,
                    "exact_arguments": matched and actual_args == expected_args if expected_tool else None,
                    "placeholders": [
                        key for key, value in (actual_args or {}).items()
                        if isinstance(value, str) and value.strip().casefold() in {"none", "null", "undefined"}
                    ],
                    "usage": native.get("usage", {}), "ollama": report.get("ollama", {}),
                    "loaded_size_vram_bytes": resident.get("size_vram") if resident else None,
                    "standalone_backend_ms": standalone_backend,
                    "validation_failure": report.get("validation_failure"), "error": report.get("error"),
                }, ensure_ascii=False), flush=True)
        finally:
            runtime.close()


if __name__ == "__main__":
    main()
