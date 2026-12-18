import unittest
from pathlib import Path

from enterprise_agents.evaluation import evaluate_cases, load_cases
from enterprise_agents.foundry import FoundryConfig, agent_definition

ROOT = Path(__file__).resolve().parents[1]


class EvaluationTests(unittest.TestCase):
    def test_shipped_dataset_passes(self):
        report = evaluate_cases(load_cases(ROOT / "evals" / "cases.jsonl"))
        self.assertEqual(report.failures, [])
        self.assertEqual(report.accuracy, 1.0)

    def test_empty_dataset_is_an_error(self):
        empty = ROOT / "tests" / "empty.jsonl"
        empty.write_text("", encoding="utf-8")
        try:
            with self.assertRaises(ValueError):
                load_cases(empty)
        finally:
            empty.unlink()


class FoundryConfigTests(unittest.TestCase):
    def test_valid_config(self):
        config = FoundryConfig.from_env(
            {
                "AZURE_AI_PROJECT_ENDPOINT": "https://demo.services.ai.azure.com/api/projects/p1",
                "AZURE_AI_MODEL_DEPLOYMENT": "gpt-4o-mini",
            }
        )
        self.assertEqual(config.model_deployment, "gpt-4o-mini")

    def test_missing_endpoint_raises(self):
        with self.assertRaises(ValueError):
            FoundryConfig.from_env({})

    def test_non_azure_endpoint_raises(self):
        with self.assertRaises(ValueError):
            FoundryConfig.from_env(
                {
                    "AZURE_AI_PROJECT_ENDPOINT": "https://example.com/project",
                    "AZURE_AI_MODEL_DEPLOYMENT": "gpt-4o-mini",
                }
            )

    def test_agent_definition_requires_real_instructions(self):
        with self.assertRaises(ValueError):
            agent_definition("risk-agent", "be helpful")
        definition = agent_definition(
            "risk-agent",
            "Assess operational risk from structured signals and return findings only.",
        )
        self.assertEqual(definition["name"], "risk-agent")


if __name__ == "__main__":
    unittest.main()
