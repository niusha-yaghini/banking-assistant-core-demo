"""Run built-in synthetic Planner cases against the configured local Ollama."""

import argparse
import json

from app.ollama import OllamaConfig, OllamaRuntime, load_planner_config
from app.openrouter_smoke import SmokeError
from scripts.smoke_test_openrouter import CASES, synthetic_context


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--case", choices=CASES, default="balance")
    mode.add_argument("--all", action="store_true")
    args = parser.parse_args()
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
