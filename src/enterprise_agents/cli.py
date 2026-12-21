"""Command-line interface: ``enterprise-agents``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .evaluation import evaluate_cases, load_cases
from .models import ChangeRequest, Decision
from .workflow import EnterpriseWorkflow

DEMO_REQUEST = {
    "request_id": "REQ-1001",
    "title": "Publish quarterly service catalogue update",
    "description": "Refresh the public service catalogue with approved Q3 entries.",
    "requester": "service-owner@example.com",
    "data_classification": "public",
    "estimated_cost_eur": 250,
    "systems": ["catalogue"],
}


def _run(args: argparse.Namespace) -> int:
    payload = (
        DEMO_REQUEST
        if args.demo
        else json.loads(Path(args.request).read_text(encoding="utf-8"))
    )
    request = ChangeRequest.from_dict(payload)
    approve = (lambda _req, _risk: True) if args.approve else None
    result, trace = EnterpriseWorkflow(approve=approve).run(request)
    print(json.dumps(result.to_dict(), indent=2))
    if args.trace:
        Path(args.trace).write_text(trace.to_jsonl(), encoding="utf-8")
        print(f"trace written to {args.trace}", file=sys.stderr)
    return 0 if result.decision is not Decision.BLOCKED else 2


def _evaluate(args: argparse.Namespace) -> int:
    report = evaluate_cases(load_cases(args.cases))
    print(json.dumps(report.to_dict(), indent=2))
    return 0 if not report.failures else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="enterprise-agents",
        description="Enterprise multi-agent workflow reference implementation.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run one change request through the workflow")
    run.add_argument("request", nargs="?", help="path to a request JSON file")
    run.add_argument("--demo", action="store_true", help="run the built-in demo request")
    run.add_argument(
        "--approve",
        action="store_true",
        help="simulate a human approving when the policy gate asks",
    )
    run.add_argument("--trace", help="write JSONL trace events to this path")
    run.set_defaults(func=_run)

    evaluate = sub.add_parser("evaluate", help="run the evaluation dataset")
    evaluate.add_argument("cases", help="path to a JSONL evaluation file")
    evaluate.set_defaults(func=_evaluate)

    args = parser.parse_args(argv)
    if args.command == "run" and not args.demo and not args.request:
        parser.error("run needs a request file or --demo")
    try:
        return args.func(args)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
