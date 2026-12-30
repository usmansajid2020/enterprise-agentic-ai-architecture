import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from enterprise_agents.cli import main as cli_main
from enterprise_agents.dashboard import (
    DashboardRun,
    build_dashboard_state,
    demo_dashboard_state,
    make_dashboard_server,
    render_dashboard_html,
)
from enterprise_agents.orchestration import Orchestrator, PipelineStep
from enterprise_agents.registry import (
    AgentDescriptor,
    AgentRegistry,
    LocalAgentAdapter,
    demo_registry,
)


def echo_state():
    registry = AgentRegistry()
    registry.register(
        LocalAgentAdapter(
            AgentDescriptor(
                agent_id="echo",
                name="Echo <script>alert(1)</script>",
                platform="local",
                capabilities=("echo",),
            ),
            lambda payload: {"secret_output": payload.get("secret")},
        )
    )
    result = Orchestrator(registry).run(
        [PipelineStep("say", "echo")], {"secret": "do-not-show"}
    )
    return build_dashboard_state(registry, [DashboardRun("run-1", "Echo run", result)])


class DashboardStateTests(unittest.TestCase):
    def test_demo_state_covers_all_decision_paths(self):
        state = demo_dashboard_state()
        self.assertEqual(state["schema_version"], "1.0")
        summary = state["summary"]
        self.assertEqual(summary["agents"], 5)
        self.assertEqual(summary["agents_healthy"], 5)
        self.assertEqual(summary["platforms"], {"local": 5})
        self.assertEqual(summary["runs"], 3)
        self.assertEqual(
            summary["runs_by_status"],
            {"completed": 1, "failed": 0, "blocked": 1, "pending_approval": 1},
        )
        self.assertEqual(summary["pending_approvals"], 1)
        # Three runs of five steps each, whatever their outcome.
        self.assertEqual(len(state["traces"]), 15)
        self.assertEqual(sum(summary["steps_by_status"].values()), 15)

    def test_pending_approval_is_flattened_with_reason(self):
        state = demo_dashboard_state()
        (approval,) = state["approvals"]
        self.assertEqual(approval["run_id"], "REQ-1002")
        self.assertEqual(approval["step"], "planner")
        self.assertEqual(approval["agent_id"], "planner")
        self.assertEqual(approval["platform"], "local")
        self.assertTrue(approval["reason"])

    def test_step_outputs_are_never_in_the_state(self):
        state = echo_state()
        self.assertNotIn("do-not-show", json.dumps(state))
        self.assertNotIn("secret_output", json.dumps(state))
        self.assertNotIn("output", state["runs"][0]["steps"][0])

    def test_agent_activity_counts_steps_per_agent(self):
        state = demo_dashboard_state()
        activity = {item["agent_id"]: item for item in state["agent_activity"]}
        self.assertEqual(activity["intake"]["completed"], 3)
        self.assertEqual(activity["planner"]["pending_approval"], 1)
        self.assertEqual(activity["planner"]["blocked"], 1)
        self.assertEqual(activity["reviewer"]["skipped"], 2)

    def test_empty_registry_and_no_runs(self):
        state = build_dashboard_state(AgentRegistry())
        self.assertEqual(state["summary"]["agents"], 0)
        self.assertEqual(state["summary"]["runs_by_status"]["completed"], 0)
        self.assertEqual(state["approvals"], [])
        self.assertIn("No agents registered.", render_dashboard_html(state))

    def test_duplicate_run_ids_are_rejected(self):
        registry = demo_registry()
        run = DashboardRun("same", "t", Orchestrator(registry).run(
            [PipelineStep("intake", "intake-validation")],
            {
                "request_id": "REQ-1",
                "title": "t",
                "description": "d",
                "requester": "a@example.com",
                "data_classification": "public",
                "estimated_cost_eur": 1,
            },
        ))
        with self.assertRaisesRegex(ValueError, "duplicated: same"):
            build_dashboard_state(registry, [run, run])

    def test_dashboard_run_validates_its_labels(self):
        with self.assertRaisesRegex(ValueError, "run_id"):
            DashboardRun("  ", "t", None)
        with self.assertRaisesRegex(ValueError, "RunResult"):
            DashboardRun("run-1", "t", None)


class DashboardHtmlTests(unittest.TestCase):
    def test_html_has_all_sections_and_no_external_assets(self):
        page = render_dashboard_html(demo_dashboard_state())
        for heading in ("Agents", "Runs", "Pending approvals", "Step traces"):
            self.assertIn(f"<h2>{heading}</h2>", page)
        self.assertIn("REQ-1002", page)
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)
        self.assertNotIn("<script", page)

    def test_html_escapes_agent_names(self):
        page = render_dashboard_html(echo_state())
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)

    def test_html_rejects_a_state_that_is_not_dashboard_state(self):
        with self.assertRaisesRegex(ValueError, "missing 'summary'"):
            render_dashboard_html({})


class DashboardServerTests(unittest.TestCase):
    def test_server_routes(self):
        server = make_dashboard_server(port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
        try:
            with urllib.request.urlopen(base + "/") as response:
                self.assertIn("text/html", response.headers["Content-Type"])
                self.assertIn(b"Pending approvals", response.read())
            with urllib.request.urlopen(base + "/api/state.json") as response:
                state = json.loads(response.read())
            self.assertEqual(state["summary"]["pending_approvals"], 1)
            with urllib.request.urlopen(base + "/healthz") as response:
                self.assertEqual(response.read(), b"ok\n")
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(base + "/nope")
            self.assertEqual(ctx.exception.code, 404)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    def test_server_rejects_a_bad_port(self):
        with self.assertRaisesRegex(ValueError, "port"):
            make_dashboard_server(port=70000)


class DashboardCliTests(unittest.TestCase):
    def test_cli_json_prints_demo_state(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli_main(["dashboard", "--json"])
        self.assertEqual(code, 0)
        state = json.loads(out.getvalue())
        self.assertEqual(state["summary"]["runs"], 3)

    def test_cli_output_writes_standalone_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "dashboard.html"
            with redirect_stderr(io.StringIO()):
                code = cli_main(["dashboard", "--output", str(target)])
            self.assertEqual(code, 0)
            page = target.read_text(encoding="utf-8")
        self.assertIn("Agent orchestration dashboard", page)
        self.assertIn("REQ-1003", page)


if __name__ == "__main__":
    unittest.main()
