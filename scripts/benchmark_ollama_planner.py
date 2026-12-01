"""Bounded synthetic comparison on a dedicated local Ollama daemon."""

import json
from dataclasses import replace
from time import perf_counter

from app.context_builder import ContextBuilder
from app.contracts import BalanceSlots, BalanceTask, ChatMessage, State, UserRequest
from app.ollama import OllamaConfig, OllamaRuntime, load_planner_config
from app.openrouter_smoke import SmokeError
from app.profiling import elapsed_ms
from app.state import SessionState


def cases():
    previous = SessionState(
        session_id="synthetic-benchmark",
        state=State(tasks=[BalanceTask(
            task_id="TASK_prior", request_id="REQ_prior", tool="balance", status="selected",
            slots=BalanceSlots(source="حساب آفتاب"),
        )]),
        messages=[ChatMessage(role="user", content="موجودی حساب آفتاب چنده؟"),
                  ChatMessage(role="assistant", content="balance")],
    )
    rows = [
        ("balance", "موجودی حساب اصلیم رو بگو", "balance", {"source": "حساب اصلیم"}),
        ("reported_card", "موجودی کارتم چقدره", "balance", {"source": "کارتم"}),
        ("balance_null", "چقد پول دارم؟", "balance", {"source": None}),
        ("installment", "قسط وام ازدواج رو بده", "installment_payment", {"destination": "وام ازدواج"}),
        ("transfer", "پنجاه هزار تومان بزن به علی", "money_transfer",
         {"amount": "پنجاه هزار تومان", "destination": "علی"}),
        ("transfer_null", "واسه رضا پول بزن", "money_transfer", {"amount": None, "destination": "رضا"}),
        ("greeting", "سلام، خوبی؟", None, None),
        ("negation", "به علی پول نزن، فقط دارم می‌پرسم", None, None),
        ("reference", "موجودی همون حساب رو بگو", "balance", {"source": "حساب آفتاب"}),
    ]
    for name, text, tool, args in rows:
        base = previous if name == "reference" else SessionState(session_id="synthetic-benchmark")
        context = ContextBuilder().build(base.stage_request(UserRequest(request_id=f"REQ_bench_{name}", message=text)))
        yield name, context, tool, args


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
                name, context, expected_tool, expected_args = row
                report = {}
                output = None
                started = perf_counter()
                try:
                    output = runtime.plan(context, report).model_dump()
                except SmokeError as error:
                    report["error"] = str(error)
                standalone_backend = elapsed_ms(started)
                native = report.get("native_response", {})
                actual_args = output.get("arguments") if output else None
                expected_type = "TOOL_REQUEST" if expected_tool else "FINAL_ANSWER"
                decision = output.get("type") if output else None
                matched = decision == "TOOL_REQUEST" and output.get("tool") == expected_tool
                resident = loaded_model(runtime)
                print(json.dumps({
                    "mode": mode, "few_shot": few_shot, "phase": phase, "case": name,
                    "schema_valid": report.get("schema_validation") == "passed",
                    "expected_type": expected_type, "decision_type": decision,
                    "decision_type_correct": decision == expected_type,
                    "expected_tool": expected_tool, "actual_tool": output.get("tool") if output else None,
                    "tool_correct": matched if expected_tool else None, "arguments": actual_args,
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
