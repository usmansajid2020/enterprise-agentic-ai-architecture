"""Orchestration dashboard: one read-only view over agents and runs.

The dashboard answers the operator questions the registry and
orchestrator already have the data for: which agents are registered and
healthy, what ran, where each step was routed, how long it took, and
which steps are waiting for a human decision. It is a snapshot, not a
control plane: approvals are *shown* here but still happen through the
orchestrator's approval callback (or ``--approve`` on the CLI), and no
state is persisted between snapshots.

Two ways to consume it:

- :func:`build_dashboard_state` returns a JSON-ready dict (schema
  ``1.0``) from any registry plus the runs you want to show, and
  :func:`render_dashboard_html` turns that state into one standalone
  HTML page with no external assets.
- :func:`demo_dashboard_state` builds the same state from the local
  demo agents and three sample requests (completed, pending approval,
  blocked), so the dashboard works with no credentials and no network.
  :func:`make_dashboard_server` serves it over HTTP for local use.

Step outputs and request payloads are deliberately left out of the
state: the dashboard shows identifiers, routing, decisions and timings,
matching the tracing rule that observability must not become a data
leak. Cost is not shown because nothing in the registry or orchestrator
tracks it yet; inventing numbers would be worse than omitting them.
"""

from __future__ import annotations

import html
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .orchestration import RunResult, demo_orchestrator, demo_steps
from .registry import AgentRegistry, demo_registry

#: Version of the dashboard state dict returned by build_dashboard_state.
SCHEMA_VERSION = "1.0"

RUN_STATUSES = ("completed", "failed", "blocked", "pending_approval")
STEP_STATUSES = ("completed", "failed", "blocked", "pending_approval", "skipped")


@dataclass(frozen=True)
class DashboardRun:
    """One pipeline run as the dashboard shows it.

    ``run_id`` and ``title`` are operator-facing labels supplied by the
    caller (for example a request id and its title); the orchestrator
    itself does not assign run ids because it keeps no run store.
    """

    run_id: str
    title: str
    result: RunResult

    def __post_init__(self) -> None:
        if not isinstance(self.run_id, str) or not self.run_id.strip():
            raise ValueError("run_id must be a non-empty string")
        object.__setattr__(self, "run_id", self.run_id.strip())
        if not isinstance(self.title, str):
            raise ValueError("title must be a string")
        object.__setattr__(self, "title", self.title.strip())
        if not isinstance(self.result, RunResult):
            raise ValueError("result must be a RunResult from the orchestrator")


def _agent_rows(registry: AgentRegistry) -> list[dict[str, Any]]:
    health = {item["agent_id"]: item for item in registry.health()}
    rows = []
    for descriptor in registry.describe():
        item = health.get(descriptor["agent_id"], {})
        rows.append(
            {
                **descriptor,
                "health_status": item.get("status", "unavailable"),
                "health_detail": item.get("detail", ""),
            }
        )
    return rows


def _run_row(run: DashboardRun) -> dict[str, Any]:
    steps = []
    for step in run.result.steps:
        data = step.to_dict()
        # Outputs can carry request content; the dashboard never shows them.
        data.pop("output", None)
        steps.append(data)
    return {
        "run_id": run.run_id,
        "title": run.title,
        "status": run.result.status,
        "duration_ms": round(sum(step.duration_ms for step in run.result.steps), 3),
        "steps": steps,
    }


def build_dashboard_state(
    registry: AgentRegistry,
    runs: Sequence[DashboardRun] = (),
) -> dict[str, Any]:
    """JSON-ready dashboard state for a registry and a set of runs.

    Agents carry their descriptor plus current health; runs carry their
    step records (without outputs); ``approvals`` flattens every step
    waiting for a human decision across all runs; ``traces`` flattens
    every step into one routing/timing row. Summary counts always
    include every known status, zero-filled, so consumers never have to
    guess whether a missing key means zero or unknown.
    """
    if not isinstance(registry, AgentRegistry):
        raise ValueError("registry must be an AgentRegistry")
    run_ids = [run.run_id for run in runs]
    duplicates = sorted({run_id for run_id in run_ids if run_ids.count(run_id) > 1})
    if duplicates:
        raise ValueError(f"run ids must be unique; duplicated: {', '.join(duplicates)}")

    agents = _agent_rows(registry)
    run_rows = [_run_row(run) for run in runs]

    approvals = []
    traces = []
    for run in run_rows:
        for step in run["steps"]:
            traces.append(
                {
                    "run_id": run["run_id"],
                    "step": step["name"],
                    "capability": step["capability"],
                    "agent_id": step["agent_id"],
                    "platform": step["platform"],
                    "status": step["status"],
                    "duration_ms": step["duration_ms"],
                    "received_from": step["received_from"],
                    "detail": step["detail"],
                }
            )
            if step["status"] == "pending_approval":
                approvals.append(
                    {
                        "run_id": run["run_id"],
                        "run_title": run["title"],
                        "step": step["name"],
                        "agent_id": step["agent_id"],
                        "platform": step["platform"],
                        "reason": step["detail"],
                    }
                )

    per_agent: dict[str, dict[str, Any]] = {}
    for trace in traces:
        agent_id = trace["agent_id"]
        if agent_id is None:
            continue
        stats = per_agent.setdefault(
            agent_id,
            {
                "agent_id": agent_id,
                "steps": 0,
                "completed": 0,
                "failed": 0,
                "blocked": 0,
                "pending_approval": 0,
                "skipped": 0,
                "duration_ms": 0.0,
            },
        )
        stats["steps"] += 1
        if trace["status"] in STEP_STATUSES:
            stats[trace["status"]] += 1
        stats["duration_ms"] = round(stats["duration_ms"] + trace["duration_ms"], 3)

    run_counts = Counter(run["status"] for run in run_rows)
    step_counts = Counter(trace["status"] for trace in traces)
    return {
        "schema_version": SCHEMA_VERSION,
        "summary": {
            "agents": len(agents),
            "agents_healthy": sum(1 for a in agents if a["health_status"] == "ok"),
            "platforms": dict(sorted(Counter(a["platform"] for a in agents).items())),
            "runs": len(run_rows),
            "runs_by_status": {status: run_counts.get(status, 0) for status in RUN_STATUSES},
            "steps_by_status": {
                status: step_counts.get(status, 0) for status in STEP_STATUSES
            },
            "pending_approvals": len(approvals),
            "total_step_duration_ms": round(
                sum(trace["duration_ms"] for trace in traces), 3
            ),
        },
        "agents": agents,
        "runs": run_rows,
        "approvals": approvals,
        "traces": traces,
        "agent_activity": [per_agent[key] for key in sorted(per_agent)],
    }


#: Sample requests for demo mode: one per decision path, mirroring
#: examples/requests/*.json so the dashboard shows a completed run, a
#: run waiting for approval and a blocked run side by side.
_DEMO_REQUESTS = (
    {
        "request_id": "REQ-1001",
        "title": "Publish quarterly service catalogue update",
        "description": "Refresh the public service catalogue with approved Q3 entries.",
        "requester": "service-owner@example.com",
        "data_classification": "public",
        "estimated_cost_eur": 250,
        "systems": ["catalogue"],
    },
    {
        "request_id": "REQ-1002",
        "title": "Migrate customer correspondence archive",
        "description": "Move archived customer letters to the new document platform "
        "with retention rules applied.",
        "requester": "operations@example.com",
        "data_classification": "confidential",
        "estimated_cost_eur": 8500,
        "contains_personal_data": True,
        "lawful_basis": "contract",
        "systems": ["documents", "crm"],
    },
    {
        "request_id": "REQ-1003",
        "title": "Share restricted dataset with external partner",
        "description": "Send the restricted operational dataset to an external "
        "analytics partner.",
        "requester": "analytics@example.com",
        "data_classification": "restricted",
        "estimated_cost_eur": 1000,
        "external_sharing": True,
        "systems": ["warehouse"],
    },
)


def demo_dashboard_state() -> dict[str, Any]:
    """Dashboard state from the local demo agents and sample requests.

    Everything runs in process: the five demo agents, the demo pipeline
    and the deterministic policy gate. No credentials, no network, and
    the pending-approval run is shown exactly as an operator would see
    it before deciding.
    """
    orchestrator = demo_orchestrator()
    runs = [
        DashboardRun(
            run_id=request["request_id"],
            title=request["title"],
            result=orchestrator.run(demo_steps(), request),
        )
        for request in _DEMO_REQUESTS
    ]
    return build_dashboard_state(demo_registry(), runs)


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]], empty: str) -> str:
    if not rows:
        return f'<p class="empty">{_esc(empty)}</p>'
    head = "".join(f"<th>{_esc(header)}</th>" for header in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{_esc(cell)}</td>" for cell in row) + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def render_dashboard_html(state: Mapping[str, Any]) -> str:
    """One standalone HTML page for a dashboard state dict.

    Every value is escaped, there are no external assets and no
    scripts, and the page is a snapshot: reload or re-render for fresh
    data. Raises ``ValueError`` naming the missing section when the
    state does not look like :func:`build_dashboard_state` output.
    """
    for key in ("summary", "agents", "runs", "approvals", "traces"):
        if key not in state:
            raise ValueError(f"dashboard state is missing '{key}'; build it with "
                             "build_dashboard_state() or demo_dashboard_state()")
    summary = state["summary"]
    cards = [
        ("Agents", f"{summary.get('agents_healthy', 0)}/{summary.get('agents', 0)} healthy"),
        ("Runs", summary.get("runs", 0)),
        ("Pending approvals", summary.get("pending_approvals", 0)),
        ("Step time (ms)", summary.get("total_step_duration_ms", 0)),
    ]
    card_html = "".join(
        f'<div class="card"><span>{_esc(label)}</span><strong>{_esc(value)}</strong></div>'
        for label, value in cards
    )
    agents = _table(
        ["Agent", "Platform", "Capabilities", "Health"],
        [
            [
                f"{a['name']} ({a['agent_id']})",
                a["platform"],
                ", ".join(a["capabilities"]),
                a["health_status"],
            ]
            for a in state["agents"]
        ],
        "No agents registered.",
    )
    runs = _table(
        ["Run", "Title", "Status", "Steps", "Duration (ms)"],
        [
            [r["run_id"], r["title"], r["status"], len(r["steps"]), r["duration_ms"]]
            for r in state["runs"]
        ],
        "No runs yet.",
    )
    approvals = _table(
        ["Run", "Step", "Agent", "Platform", "Reason"],
        [
            [a["run_id"], a["step"], a["agent_id"], a["platform"], a["reason"]]
            for a in state["approvals"]
        ],
        "Nothing is waiting for approval.",
    )
    traces = _table(
        ["Run", "Step", "Agent", "Platform", "Status", "Duration (ms)", "Handoff from"],
        [
            [
                t["run_id"],
                t["step"],
                t["agent_id"],
                t["platform"],
                t["status"],
                t["duration_ms"],
                t["received_from"] or "-",
            ]
            for t in state["traces"]
        ],
        "No step traces yet.",
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Agent orchestration dashboard</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 2rem auto; max-width: 72rem;
  padding: 0 1rem; color: #1a1a1a; }}
.cards {{ display: flex; flex-wrap: wrap; gap: 1rem; }}
.card {{ border: 1px solid #ddd; border-radius: .5rem; padding: 1rem 1.25rem;
  min-width: 10rem; }}
.card span {{ display: block; color: #555; font-size: .85rem; }}
.card strong {{ font-size: 1.5rem; }}
table {{ border-collapse: collapse; width: 100%; margin: .5rem 0 1.5rem; }}
th, td {{ border-bottom: 1px solid #e5e5e5; padding: .45rem .6rem; text-align: left;
  vertical-align: top; }}
.empty {{ color: #555; }}
.note {{ color: #555; font-size: .9rem; }}
</style>
</head>
<body>
<h1>Agent orchestration dashboard</h1>
<div class="cards">{card_html}</div>
<h2>Agents</h2>
{agents}
<h2>Runs</h2>
{runs}
<h2>Pending approvals</h2>
{approvals}
<h2>Step traces</h2>
{traces}
<p class="note">Read-only snapshot. Approvals happen through the orchestrator's
approval callback or the CLI, not from this page. Step outputs and request
payloads are not shown.</p>
</body>
</html>
"""


def make_dashboard_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    state: Mapping[str, Any] | None = None,
) -> ThreadingHTTPServer:
    """HTTP server for the dashboard; call ``serve_forever()`` to run it.

    Routes: ``/`` (HTML), ``/api/state.json`` (the state dict) and
    ``/healthz``. With no ``state`` the demo state is built once at
    startup. There is no authentication and no write route, so bind to
    localhost (the default) unless the network around it provides both.
    Port ``0`` picks a free port, which is what the tests use.
    """
    if not isinstance(port, int) or isinstance(port, bool) or not 0 <= port <= 65535:
        raise ValueError("port must be an integer between 0 and 65535")
    snapshot = dict(state) if state is not None else demo_dashboard_state()
    page = render_dashboard_html(snapshot).encode("utf-8")
    payload = json.dumps(snapshot, indent=2).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
            routes = {
                "/": ("text/html; charset=utf-8", page),
                "/api/state.json": ("application/json", payload),
                "/healthz": ("text/plain; charset=utf-8", b"ok\n"),
            }
            route = routes.get(self.path.split("?", 1)[0])
            if route is None:
                self.send_error(404, "not found: try /, /api/state.json or /healthz")
                return
            content_type, body = route
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: Any) -> None:
            pass  # keep CLI output clean; this is a local demo server

    return ThreadingHTTPServer((host, port), Handler)
