"""Run one or more synthetic OpenRouter decisions without starting FastAPI."""

import argparse
import json
import logging
import sys
from uuid import uuid4

from app.amount_policy import interpret_amount
from app.contracts import PlannerInput, State, UserRequest
from app.openrouter_smoke import SmokeError, load_config, redact_diagnostic, run_smoke
from app.tools_catalog import TOOLS_CATALOG


CASES = {
    "balance": ("میشه بگی چقدر تو حساب اصلی پول دارم؟", {
        "type": "TOOL_REQUEST", "tool": "balance",
        "slots": {"source_type": "account", "source_reference": "حساب اصلی"},
    }),
    "installment": ("قسط وام ازدواجم رو پرداخت کن", {
        "type": "TOOL_REQUEST", "tool": "installment_payment",
        "slots": {"loan_reference": "وام ازدواجم", "installment_reference": None, "source_reference": None},
    }),
    "transfer": ("پنجاه هزار تومان بزن به علی", {
        "type": "ASK_CLARIFICATION", "slot": "amount.number",
        "slots": {"amount": interpret_amount("پنجاه هزار تومان").model_dump(),
                  "transfer_method": "recipient", "source_reference": None, "recipient_name": "علی",
                  "destination_reference": None},
    }),
    "no-tool": ("سلام، خوبی؟", {"type": "SOCIAL_RESPONSE", "response_id": "greeting"}),
}


def compare_output(output: dict, expected: dict) -> tuple[bool, bool | None]:
    decision = {key: value for key, value in expected.items() if key != "slots"}
    return (
        output["decision"] == decision,
        output["state_update"].get("slots") == expected["slots"] if "slots" in expected else None,
    )


def synthetic_context(message: str) -> PlannerInput:
    return PlannerInput(
        user_request=UserRequest(request_id=f"REQ_{uuid4().hex}", message=message),
        chat_history=[],
        state=State(),
        tools_catalog=[tool.model_copy(deep=True) for tool in TOOLS_CATALOG],
        tools_history=[],
        experiment=None,
    )


def sanitized_json(report: dict, key: str) -> str:
    return json.dumps(redact_diagnostic(report, key), ensure_ascii=False, indent=2)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--case", choices=CASES)
    mode.add_argument("--all", action="store_true")
    mode.add_argument("--message", help="Custom synthetic Persian message")
    args = parser.parse_args()
    if args.message is not None and not args.message.strip():
        parser.error("--message must not be blank")
    # Keep SDK and HTTP wire diagnostics out of this standalone report.
    for logger in ("openai", "httpx", "httpcore"):
        logging.getLogger(logger).setLevel(logging.CRITICAL)
    try:
        config = load_config()
    except SmokeError as error:
        print(str(error), file=sys.stderr)
        return 1

    if config.data_collection == "allow":
        if args.message is not None:
            parser.error("LLM_DATA_COLLECTION=allow requires a built-in synthetic smoke case.")
        print(
            "Development mode: the selected provider may retain or train on request data. "
            "Synthetic, non-confidential data only.",
            file=sys.stderr,
            flush=True,
        )

    cases = (
        CASES.items() if args.all else
        [("custom", (args.message, None))] if args.message is not None else
        [(args.case or "balance", CASES[args.case or "balance"])]
    )
    for label, (message, expected) in cases:
        report = {
            "case": label, "synthetic_user_request": message, "expected_decision": expected,
            "decision_matches": None, "slots_exact_match": None,
        }
        try:
            decision = run_smoke(synthetic_context(message), config, report)
        except SmokeError as error:
            report["error"] = str(error)
            print(sanitized_json(report, config.api_key))
            return 1
        actual = decision.model_dump()
        report["planner_output"] = actual
        if expected:
            matches, slots_match = compare_output(actual, expected)
            report["decision_matches"] = matches
            report["slots_exact_match"] = slots_match
        print(sanitized_json(report, config.api_key))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
