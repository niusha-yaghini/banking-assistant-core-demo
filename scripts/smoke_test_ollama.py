"""Run built-in synthetic Planner cases against the configured local Ollama."""

import argparse
import json
import re
from uuid import uuid4

from app.context_builder import ContextBuilder
from app.contracts import UserRequest
from app.ollama import OllamaConfig, OllamaRuntime, load_planner_config
from app.openrouter_smoke import SmokeError, redact_diagnostic
from app.state import SessionState
from scripts.smoke_test_openrouter import CASES, synthetic_context


BALANCE_REPRO = "موجودی حساب اصلیم رو بگو"
BALANCE_EXPECTED = {"type": "TOOL_REQUEST", "tool": "balance", "arguments": {"source": "حساب اصلیم"}}


def _inspect_message(message: object) -> dict:
    def safe_text(value):
        if not isinstance(value, str):
            return None
        if re.search(r"(?i)</?(?:think|thinking|reasoning)\b|\b(?:authorization|credential|password|api[ _-]?key)\b", value):
            return "[redacted]"
        return redact_diagnostic(value, "")[:2000]

    if not isinstance(message, dict):
        return {"message_type": type(message).__name__}
    calls = message.get("tool_calls")
    inspection = {
        "content": safe_text(message.get("content")),
        "tool_calls_present": "tool_calls" in message,
        "tool_calls_type": type(calls).__name__,
        "tool_calls": None,
    }
    if isinstance(calls, list):
        inspection["tool_calls"] = []
        for call in calls[:10]:
            function = call.get("function") if isinstance(call, dict) else None
            if not isinstance(function, dict):
                inspection["tool_calls"].append({"call_type": type(call).__name__, "function_type": type(function).__name__})
                continue
            arguments = function.get("arguments")
            inspection["tool_calls"].append({
                "function": {
                    "name": safe_text(function.get("name")),
                    "arguments_type": type(arguments).__name__,
                    "arguments": {
                        key: safe_text(value) if isinstance(value, str) else
                        None if value is None else {"type": type(value).__name__}
                        for key, value in arguments.items() if key in {"source", "amount", "destination"}
                    } if isinstance(arguments, dict) else None,
                },
            })
    return inspection


def _diagnose_balance(runtime: OllamaRuntime, inspect_native: bool) -> int:
    request = UserRequest(request_id=f"REQ_{uuid4().hex}", message=BALANCE_REPRO)
    context = ContextBuilder().build(SessionState(session_id="synthetic-diagnostic").stage_request(request))
    all_match = True
    for balance_only in (False, True):
        report = {}
        native = {}
        output = None
        try:
            output = runtime.diagnose_balance(
                context, report, balance_only=balance_only,
                inspect=(lambda message: native.update(_inspect_message(message))) if inspect_native else None,
            ).model_dump()
        except SmokeError as error:
            report["error"] = str(error)
        matches = output == BALANCE_EXPECTED
        all_match = all_match and matches
        print(json.dumps({
            "case": "balance-reproduction",
            "wire_tools": ["balance"] if balance_only else [tool.name for tool in context.tools_catalog],
            "canonical_request_id": request.request_id,
            "expected": BALANCE_EXPECTED, "output": output, "exact_decision_match": matches,
            "diagnostics": report,
            **({"native_inspection": native} if inspect_native else {}),
        }, ensure_ascii=False), flush=True)
    return 0 if all_match else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--case", choices=CASES, default="balance")
    mode.add_argument("--all", action="store_true")
    mode.add_argument("--diagnose-balance", action="store_true", help="Compare full and balance-only native tools")
    parser.add_argument("--inspect-native", action="store_true", help="Show sanitized native content for the fixed synthetic diagnostic")
    args = parser.parse_args()
    if args.inspect_native and not args.diagnose_balance:
        parser.error("--inspect-native requires --diagnose-balance.")
    try:
        config = load_planner_config()
        if not isinstance(config, OllamaConfig):
            raise SmokeError("Set LLM_PROVIDER=ollama to run the local smoke test.")
    except SmokeError as error:
        print(str(error))
        return 1

    runtime = OllamaRuntime(config)
    success = True
    try:
        if args.diagnose_balance:
            return _diagnose_balance(runtime, args.inspect_native)
        for name in CASES if args.all else (args.case,):
            text, expected = CASES[name]
            report = {}
            output = None
            try:
                output = runtime.plan(synthetic_context(text), report).model_dump()
            except SmokeError as error:
                report["error"] = str(error)
            matches = output is not None and output["type"] == expected["type"] and (
                output.get("tool") == expected.get("tool")
            )
            success = success and matches
            print(json.dumps({
                "case": name, "expected": expected, "decision_matches": matches,
                "argument_exact_match": (
                    output.get("arguments") == expected["arguments"]
                    if matches and "arguments" in expected else None
                ),
                "output": output, "diagnostics": report,
            }, ensure_ascii=False))
    finally:
        runtime.close()
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
