"""Command-line interface: ``enterprise-agents``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .dashboard import demo_dashboard_state, make_dashboard_server, render_dashboard_html
from .evaluation import evaluate_cases, load_cases
from .models import ChangeRequest, Decision
from .orchestration import OrchestrationError, demo_orchestrator, demo_steps
from .registry import AdapterError, demo_registry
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


def _agents_list(args: argparse.Namespace) -> int:
    agents = demo_registry().describe(platform=args.platform, capability=args.capability)
    print(json.dumps(agents, indent=2))
    return 0


def _agents_health(_args: argparse.Namespace) -> int:
    report = demo_registry().health()
    print(json.dumps(report, indent=2))
    return 0 if all(item["status"] == "ok" for item in report) else 1


def _agents_invoke(args: argparse.Namespace) -> int:
    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("agent input must be a JSON object")
    result = demo_registry().invoke(args.agent_id, payload)
    print(json.dumps(result, indent=2))
    return 0


def _orchestrate(args: argparse.Namespace) -> int:
    payload = (
        DEMO_REQUEST
        if args.demo
        else json.loads(Path(args.request).read_text(encoding="utf-8"))
    )
    if not isinstance(payload, dict):
        raise ValueError("request must be a JSON object")
    # Validate before any agent runs, same contract as `run`.
    ChangeRequest.from_dict(payload)
    approve = (lambda _step, _ctx: True) if args.approve else None
    result = demo_orchestrator(approve=approve).run(demo_steps(), payload)
    print(json.dumps(result.to_dict(), indent=2))
    return {"completed": 0, "failed": 1, "blocked": 2, "pending_approval": 3}[
        result.status
    ]


def _dashboard(args: argparse.Namespace) -> int:
    state = demo_dashboard_state()
    if args.json:
        print(json.dumps(state, indent=2))
        return 0
    if args.output:
        Path(args.output).write_text(render_dashboard_html(state), encoding="utf-8")
        print(f"dashboard written to {args.output}", file=sys.stderr)
        return 0
    server = make_dashboard_server(host=args.host, port=args.port, state=state)
    host, port = server.server_address[:2]
    print(f"dashboard at http://{host}:{port}/ (Ctrl-C to stop)", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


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

    agents = sub.add_parser("agents", help="inspect and invoke registered agents")
    agents_sub = agents.add_subparsers(dest="agents_command", required=True)

    agents_list = agents_sub.add_parser("list", help="list registered agents")
    agents_list.add_argument("--platform", help="only agents on this platform")
    agents_list.add_argument("--capability", help="only agents with this capability")
    agents_list.set_defaults(func=_agents_list)

    agents_health = agents_sub.add_parser("health", help="report agent health")
    agents_health.set_defaults(func=_agents_health)

    agents_invoke = agents_sub.add_parser(
        "invoke", help="invoke one agent with a JSON object file"
    )
    agents_invoke.add_argument("agent_id", help="registered agent id, e.g. risk")
    agents_invoke.add_argument("input", help="path to a JSON object file")
    agents_invoke.set_defaults(func=_agents_invoke)

    orchestrate = sub.add_parser(
        "orchestrate",
        help="run the capability-routed pipeline (registry + policy gate)",
    )
    orchestrate.add_argument("request", nargs="?", help="path to a request JSON file")
    orchestrate.add_argument(
        "--demo", action="store_true", help="run the built-in demo request"
    )
    orchestrate.add_argument(
        "--approve",
        action="store_true",
        help="simulate a human approving when the policy gate asks",
    )
    orchestrate.set_defaults(func=_orchestrate)

    dashboard = sub.add_parser(
        "dashboard",
        help="serve the orchestration dashboard (demo agents and sample runs)",
    )
    dashboard.add_argument("--host", default="127.0.0.1", help="bind address")
    dashboard.add_argument("--port", type=int, default=8765, help="bind port")
    dashboard.add_argument(
        "--json", action="store_true", help="print the dashboard state as JSON and exit"
    )
    dashboard.add_argument(
        "--output", help="write a standalone HTML dashboard to this path and exit"
    )
    dashboard.set_defaults(func=_dashboard)

    evaluate = sub.add_parser("evaluate", help="run the evaluation dataset")
    evaluate.add_argument("cases", help="path to a JSONL evaluation file")
    evaluate.set_defaults(func=_evaluate)

    args = parser.parse_args(argv)
    if args.command in ("run", "orchestrate") and not args.demo and not args.request:
        parser.error(f"{args.command} needs a request file or --demo")
    try:
        return args.func(args)
    except (AdapterError, OrchestrationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
