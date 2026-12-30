"""Print the demo dashboard summary and write dashboard.html.

Run from the repository root:

    PYTHONPATH=src python examples/dashboard_demo.py

No credentials and no network: the five local demo agents run the demo
pipeline over three sample requests (completed, pending approval,
blocked). For a live page instead, use ``enterprise-agents dashboard``.
"""

from __future__ import annotations

import json
from pathlib import Path

from enterprise_agents import demo_dashboard_state, render_dashboard_html


def main() -> int:
    state = demo_dashboard_state()
    print(json.dumps(state["summary"], indent=2))
    for approval in state["approvals"]:
        print(
            f"waiting for approval: {approval['run_id']} step "
            f"'{approval['step']}' on {approval['agent_id']} "
            f"({approval['platform']}) - {approval['reason']}"
        )
    target = Path("dashboard.html")
    target.write_text(render_dashboard_html(state), encoding="utf-8")
    print(f"wrote {target} - open it in a browser")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
