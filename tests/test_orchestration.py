import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from enterprise_agents.cli import main as cli_main
from enterprise_agents.orchestration import (
    GateDecision,
    OrchestrationError,
    Orchestrator,
    PipelineStep,
    demo_orchestrator,
    demo_steps,
)
from enterprise_agents.registry import AgentDescriptor, AgentRegistry, LocalAgentAdapter

EXAMPLES = Path(__file__).resolve().parent.parent / "examples" / "requests"


def load_example(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def echo_registry():
    registry = AgentRegistry()
    for agent_id in ("zeta", "alpha"):
        registry.register(
            LocalAgentAdapter(
                AgentDescriptor(
                    agent_id=agent_id,
                    name=f"{agent_id} agent",
                    platform="local",
                    capabilities=("echo",),
                ),
                lambda payload, agent_id=agent_id: {"by": agent_id, **payload},
            )
        )
    return registry


class RoutingTests(unittest.TestCase):
    def test_routes_by_capability_deterministically(self):
        result = Orchestrator(echo_registry()).run([PipelineStep("say", "Echo")], {"x": 1})
        self.assertEqual(result.status, "completed")
        step = result.steps[0]
        self.assertEqual(step.agent_id, "alpha")
        self.assertEqual(step.candidates, ("alpha", "zeta"))
        self.assertEqual(result.outputs["say"], {"by": "alpha", "x": 1})

    def test_pinned_agent_must_declare_the_capability(self):
        orchestrator = Orchestrator(echo_registry())
        result = orchestrator.run(
            [PipelineStep("say", "echo", agent_id="zeta")], {}
        )
        self.assertEqual(result.steps[0].agent_id, "zeta")
        with self.assertRaisesRegex(OrchestrationError, "declares: echo"):
            orchestrator.run([PipelineStep("say", "translate", agent_id="zeta")], {})
        with self.assertRaisesRegex(OrchestrationError, "unregistered agent"):
            orchestrator.run([PipelineStep("say", "echo", agent_id="ghost")], {})

    def test_unknown_capability_lists_what_is_available(self):
        with self.assertRaisesRegex(
            OrchestrationError, "no registered agent declares it.*available.*echo"
        ):
            Orchestrator(echo_registry()).run([PipelineStep("say", "translate")], {})

    def test_routing_failure_runs_nothing(self):
        calls = []
        registry = AgentRegistry()
        registry.register(
            LocalAgentAdapter(
                AgentDescriptor("one", "One", "local", ("echo",)),
                lambda payload: calls.append(payload) or {},
            )
        )
        with self.assertRaises(OrchestrationError):
            Orchestrator(registry).run(
                [PipelineStep("first", "echo"), PipelineStep("second", "missing")], {}
            )
        self.assertEqual(calls, [])

    def test_rejects_empty_duplicate_and_bad_steps(self):
        orchestrator = Orchestrator(echo_registry())
        with self.assertRaisesRegex(OrchestrationError, "at least one step"):
            orchestrator.run([], {})
        with self.assertRaisesRegex(OrchestrationError, "duplicated: say"):
            orchestrator.run(
                [PipelineStep("say", "echo"), PipelineStep("say", "echo")], {}
            )
        with self.assertRaisesRegex(ValueError, "step name"):
            PipelineStep("Say It", "echo")
        with self.assertRaisesRegex(OrchestrationError, "JSON object"):
            orchestrator.run([PipelineStep("say", "echo")], ["not", "an", "object"])


class HandoffAndGateTests(unittest.TestCase):
    def test_payload_builder_receives_prior_outputs(self):
        steps = [
            PipelineStep("first", "echo"),
            PipelineStep(
                "second",
                "echo",
                build_payload=lambda ctx: {"heard": ctx.outputs["first"]["by"]},
            ),
        ]
        result = Orchestrator(echo_registry()).run(steps, {"x": 1})
        self.assertEqual(result.outputs["second"]["heard"], "alpha")
        self.assertIsNone(result.steps[0].received_from)
        self.assertEqual(result.steps[1].received_from, "first")

    def test_gate_block_skips_the_rest(self):
        gate = lambda step, ctx: (  # noqa: E731
            GateDecision.block("policy says no")
            if step.name == "second"
            else GateDecision.allow()
        )
        steps = [PipelineStep(name, "echo") for name in ("first", "second", "third")]
        result = Orchestrator(echo_registry(), gate=gate).run(steps, {})
        self.assertEqual(result.status, "blocked")
        self.assertEqual(
            [step.status for step in result.steps],
            ["completed", "blocked", "skipped"],
        )
        self.assertEqual(result.steps[1].detail, "policy says no")

    def test_approval_without_approver_pends_and_with_rejection_blocks(self):
        steps = [PipelineStep("say", "echo", requires_approval=True)]
        pending = Orchestrator(echo_registry()).run(steps, {})
        self.assertEqual(pending.status, "pending_approval")
        self.assertEqual(pending.outputs, {})

        rejected = Orchestrator(
            echo_registry(), approve=lambda step, ctx: False
        ).run(steps, {})
        self.assertEqual(rejected.status, "blocked")
        self.assertIn("rejected by approver", rejected.steps[0].detail)

        approved = Orchestrator(
            echo_registry(), approve=lambda step, ctx: True
        ).run(steps, {})
        self.assertEqual(approved.status, "completed")
        self.assertIn("approved by human reviewer", approved.steps[0].detail)

    def test_agent_failure_fails_the_run_and_skips_the_rest(self):
        registry = AgentRegistry()
        registry.register(
            LocalAgentAdapter(
                AgentDescriptor("boom", "Boom", "local", ("explode",)),
                lambda payload: (_ for _ in ()).throw(RuntimeError("kaput")),
            )
        )
        registry.register(
            LocalAgentAdapter(
                AgentDescriptor("echo", "Echo", "local", ("echo",)),
                lambda payload: payload,
            )
        )
        steps = [PipelineStep("go", "explode"), PipelineStep("after", "echo")]
        result = Orchestrator(registry).run(steps, {})
        self.assertEqual(result.status, "failed")
        self.assertEqual([step.status for step in result.steps], ["failed", "skipped"])
        self.assertIn("kaput", result.steps[0].detail)


class DemoPipelineTests(unittest.TestCase):
    def test_low_risk_request_completes_all_steps(self):
        result = demo_orchestrator().run(demo_steps(), load_example("low-risk.json"))
        self.assertEqual(result.status, "completed")
        self.assertEqual(
            [step.agent_id for step in result.steps],
            ["intake", "risk", "compliance", "planner", "reviewer"],
        )
        self.assertTrue(result.outputs["planner"]["plan"])

    def test_needs_approval_waits_before_planning(self):
        payload = load_example("needs-approval.json")
        pending = demo_orchestrator().run(demo_steps(), payload)
        self.assertEqual(pending.status, "pending_approval")
        statuses = {step.name: step.status for step in pending.steps}
        self.assertEqual(statuses["planner"], "pending_approval")
        self.assertEqual(statuses["reviewer"], "skipped")
        self.assertNotIn("planner", pending.outputs)

        approved = demo_orchestrator(approve=lambda step, ctx: True).run(
            demo_steps(), payload
        )
        self.assertEqual(approved.status, "completed")

    def test_blocked_request_never_reaches_the_planner(self):
        result = demo_orchestrator(approve=lambda step, ctx: True).run(
            demo_steps(), load_example("blocked.json")
        )
        self.assertEqual(result.status, "blocked")
        planner = next(step for step in result.steps if step.name == "planner")
        self.assertIn("Restricted data", planner.detail)
        self.assertNotIn("planner", result.outputs)


class CliTests(unittest.TestCase):
    def run_cli(self, argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli_main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_orchestrate_exit_codes(self):
        code, out, _ = self.run_cli(["orchestrate", "--demo"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["status"], "completed")

        code, out, _ = self.run_cli(
            ["orchestrate", str(EXAMPLES / "needs-approval.json")]
        )
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(out)["status"], "pending_approval")

        code, out, _ = self.run_cli(["orchestrate", str(EXAMPLES / "blocked.json")])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["status"], "blocked")


if __name__ == "__main__":
    unittest.main()
