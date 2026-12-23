import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from enterprise_agents.cli import main as cli_main
from enterprise_agents.registry import (
    AdapterError,
    AgentDescriptor,
    AgentRegistry,
    LocalAgentAdapter,
    RegistryError,
    demo_registry,
)

REQUEST = {
    "request_id": "REQ-1",
    "title": "Publish quarterly service catalogue update",
    "description": "Refresh the public service catalogue with approved entries.",
    "requester": "owner@example.com",
    "data_classification": "confidential",
    "contains_personal_data": True,
    "systems": ["catalogue"],
}


def descriptor(**overrides):
    payload = {
        "agent_id": "echo",
        "name": "Echo agent",
        "platform": "local",
        "capabilities": ["echo"],
    }
    payload.update(overrides)
    return AgentDescriptor(**payload)


class DescriptorTests(unittest.TestCase):
    def test_normalises_platform_and_capabilities(self):
        item = descriptor(platform=" Local ", capabilities=["Echo", " echo ", "Ping"])
        self.assertEqual(item.platform, "local")
        self.assertEqual(item.capabilities, ("echo", "ping"))

    def test_rejects_bad_agent_id_and_platform(self):
        with self.assertRaisesRegex(ValueError, "agent_id"):
            descriptor(agent_id="Echo Agent")
        with self.assertRaisesRegex(ValueError, "platform must be one of"):
            descriptor(platform="somewhere-else")

    def test_rejects_empty_capabilities(self):
        with self.assertRaisesRegex(ValueError, "at least one capability"):
            descriptor(capabilities=[])

    def test_from_dict_is_strict(self):
        with self.assertRaisesRegex(ValueError, "unknown fields: endpoint"):
            AgentDescriptor.from_dict(
                {
                    "agent_id": "echo",
                    "name": "Echo",
                    "platform": "local",
                    "capabilities": ["echo"],
                    "endpoint": "https://example.invalid",
                }
            )
        with self.assertRaisesRegex(ValueError, "missing required fields: name"):
            AgentDescriptor.from_dict(
                {"agent_id": "echo", "platform": "local", "capabilities": ["echo"]}
            )

    def test_round_trip_through_dict(self):
        item = descriptor(description="Echoes its input.")
        self.assertEqual(AgentDescriptor.from_dict(item.to_dict()), item)


class RegistryTests(unittest.TestCase):
    def test_register_invoke_and_health(self):
        registry = AgentRegistry()
        registry.register(LocalAgentAdapter(descriptor(), lambda payload: payload))
        self.assertEqual(len(registry), 1)
        self.assertIn("echo", registry)
        self.assertEqual(registry.invoke("echo", {"a": 1}), {"a": 1})
        self.assertEqual(
            registry.health(),
            [{"agent_id": "echo", "status": "ok", "detail": "in-process"}],
        )

    def test_duplicate_registration_is_refused(self):
        registry = AgentRegistry()
        registry.register(LocalAgentAdapter(descriptor(), lambda payload: payload))
        with self.assertRaisesRegex(RegistryError, "already registered"):
            registry.register(LocalAgentAdapter(descriptor(), lambda payload: payload))

    def test_unknown_agent_names_the_registered_ones(self):
        registry = demo_registry()
        with self.assertRaisesRegex(RegistryError, "registered agents: compliance"):
            registry.get("nope")

    def test_unregister_allows_replacement(self):
        registry = AgentRegistry()
        registry.register(LocalAgentAdapter(descriptor(), lambda payload: {"v": 1}))
        registry.unregister("echo")
        registry.register(LocalAgentAdapter(descriptor(), lambda payload: {"v": 2}))
        self.assertEqual(registry.invoke("echo", {}), {"v": 2})
        with self.assertRaises(RegistryError):
            registry.unregister("missing")

    def test_filter_by_platform_and_capability(self):
        registry = demo_registry()
        self.assertEqual(len(registry.descriptors(platform="local")), 5)
        self.assertEqual(registry.descriptors(platform="sap"), [])
        by_capability = registry.descriptors(capability="Risk-Assessment")
        self.assertEqual([item.agent_id for item in by_capability], ["risk"])
        with self.assertRaisesRegex(RegistryError, "platform must be one of"):
            registry.descriptors(platform="moon")

    def test_health_reports_a_failing_adapter_instead_of_raising(self):
        class BrokenAdapter:
            descriptor = descriptor(agent_id="broken")

            def invoke(self, payload):
                return {}

            def health(self):
                raise RuntimeError("connection refused")

        registry = AgentRegistry()
        registry.register(BrokenAdapter())
        self.assertEqual(
            registry.health(),
            [
                {
                    "agent_id": "broken",
                    "status": "unavailable",
                    "detail": "connection refused",
                }
            ],
        )

    def test_register_rejects_objects_without_the_contract(self):
        with self.assertRaisesRegex(RegistryError, "AgentDescriptor"):
            AgentRegistry().register(object())


class LocalAdapterTests(unittest.TestCase):
    def test_refuses_to_serve_a_remote_platform(self):
        with self.assertRaisesRegex(ValueError, "needs an adapter for that platform"):
            LocalAgentAdapter(
                descriptor(platform="microsoft-foundry"), lambda payload: payload
            )

    def test_handler_failure_is_wrapped_with_the_agent_id(self):
        def handler(_payload):
            raise ValueError("bad input")

        adapter = LocalAgentAdapter(descriptor(), handler)
        with self.assertRaisesRegex(AdapterError, "agent 'echo' failed: bad input"):
            adapter.invoke({})

    def test_non_object_payload_and_result_are_refused(self):
        adapter = LocalAgentAdapter(descriptor(), lambda payload: ["not", "object"])
        with self.assertRaisesRegex(AdapterError, "expects a JSON object"):
            adapter.invoke(["not", "object"])
        with self.assertRaisesRegex(AdapterError, "expected a JSON object"):
            adapter.invoke({})


class DemoRegistryTests(unittest.TestCase):
    def test_demo_agents_are_all_local_and_sorted(self):
        described = demo_registry().describe()
        self.assertEqual(
            [item["agent_id"] for item in described],
            ["compliance", "intake", "planner", "reviewer", "risk"],
        )
        self.assertTrue(all(item["platform"] == "local" for item in described))

    def test_invoke_risk_and_planner_with_a_request_object(self):
        registry = demo_registry()
        risk = registry.invoke("risk", REQUEST)
        self.assertEqual(risk["agent"], "risk")
        self.assertGreater(risk["score"], 0)
        plan = registry.invoke("planner", REQUEST)["plan"]
        self.assertGreaterEqual(len(plan), 4)

    def test_invoke_reviewer_validates_its_payload(self):
        registry = demo_registry()
        result = registry.invoke("reviewer", {"plan": ["only one step"]})
        self.assertEqual(result["agent"], "reviewer")
        with self.assertRaisesRegex(AdapterError, "must be a list of strings"):
            registry.invoke("reviewer", {"plan": "not-a-list"})

    def test_invalid_request_fails_with_a_named_error(self):
        with self.assertRaisesRegex(AdapterError, "unknown fields"):
            demo_registry().invoke("risk", {**REQUEST, "contains_personal_dat": True})


class CliAgentsTests(unittest.TestCase):
    def run_cli(self, argv):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = cli_main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_agents_list_and_health(self):
        code, out, _ = self.run_cli(["agents", "list", "--capability", "planning"])
        self.assertEqual(code, 0)
        self.assertEqual([item["agent_id"] for item in json.loads(out)], ["planner"])

        code, out, _ = self.run_cli(["agents", "health"])
        self.assertEqual(code, 0)
        self.assertTrue(all(item["status"] == "ok" for item in json.loads(out)))

    def test_agents_invoke_from_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "request.json"
            path.write_text(json.dumps(REQUEST), encoding="utf-8")
            code, out, _ = self.run_cli(["agents", "invoke", "compliance", str(path)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["agent"], "compliance")

    def test_agents_invoke_unknown_agent_is_a_concise_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "request.json"
            path.write_text("{}", encoding="utf-8")
            code, _, err = self.run_cli(["agents", "invoke", "nope", str(path)])
        self.assertEqual(code, 2)
        self.assertIn("unknown agent 'nope'", err)


if __name__ == "__main__":
    unittest.main()
