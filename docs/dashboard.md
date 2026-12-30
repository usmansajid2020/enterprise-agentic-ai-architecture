# Orchestration dashboard

One read-only view over the agent registry and pipeline runs: which
agents are registered and healthy, what ran, where each step was
routed, how long it took, and which steps are waiting for a human
decision. It exists so an operator does not have to stitch that picture
together from CLI JSON by hand.

## Quick start

```bash
enterprise-agents dashboard              # serve on http://127.0.0.1:8765/
enterprise-agents dashboard --json       # print the state and exit
enterprise-agents dashboard --output dashboard.html
```

Without installing, from a checkout:

```bash
PYTHONPATH=src python -m enterprise_agents.cli dashboard --json
```

Demo mode needs no credentials and no network: the five local demo
agents run the demo pipeline over three sample requests — one completed,
one waiting for approval, one blocked — so every section has real data
in it.

## What it shows

| Section | Contents |
| --- | --- |
| Summary | Agents healthy/total, run count, pending approvals, total step time |
| Agents | Name, platform, capabilities, current health |
| Runs | Run id, title, status, step count, duration |
| Pending approvals | Every step held for a human decision, with the gate's reason |
| Step traces | One row per step: run, agent, platform, status, duration, handoff source |

The same data is available as JSON (`--json`, or `/api/state.json` when
serving) with a versioned shape (`schema_version: "1.0"`): `summary`
(counts by run/step status, zero-filled), `agents`, `runs`,
`approvals`, `traces` and per-agent `agent_activity`. Build it for your
own registry and runs in Python:

```python
from enterprise_agents import DashboardRun, build_dashboard_state, render_dashboard_html

state = build_dashboard_state(registry, [DashboardRun("REQ-1", "Title", result)])
html_page = render_dashboard_html(state)   # one standalone page, no assets
```

See `examples/dashboard_demo.py` for a runnable version.

## Limits, stated plainly

- **Read-only snapshot.** Approvals are shown, not taken: deciding
  still happens through the orchestrator's approval callback or
  `--approve`. There is no write route and no run store, so a run that
  is waiting cannot be resumed from the dashboard; re-run it with
  approval, as with the orchestration core itself.
- **No payloads.** Step outputs and request content are excluded by
  design, matching the tracing rule. If you need the output, read the
  `RunResult` in your own code.
- **No cost figures.** Nothing in the registry or orchestrator tracks
  cost yet, so the dashboard omits it rather than estimating.
- **No authentication.** The server binds to `127.0.0.1` by default.
  Only bind elsewhere (`--host`) behind something that provides
  authentication and TLS; the state still contains agent inventory and
  run metadata.
- **Local agents only, today.** Agents on Foundry, Copilot Studio, SAP,
  HTTP or MCP will appear here unchanged once adapters for those
  platforms exist, because the dashboard reads descriptors and step
  records, not platform APIs. Until then every row is `local`, and the
  dashboard does not pretend otherwise.
