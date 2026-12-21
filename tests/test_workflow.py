import io
import json
import math
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from enterprise_agents import ChangeRequest, Decision, EnterpriseWorkflow
from enterprise_agents.cli import main as cli_main
from enterprise_agents.models import DataClassification


def make_request(**overrides):
    payload = {
        "request_id": "REQ-1",
        "title": "Publish quarterly service catalogue update",
        "description": "Refresh the public service catalogue with approved entries.",
        "requester": "owner@example.com",
        "data_classification": "public",
        "estimated_cost_eur": 100,
        "systems": ["catalogue"],
    }
    payload.update(overrides)
    return ChangeRequest.from_dict(payload)


class WorkflowTests(unittest.TestCase):
    def test_low_risk_request_is_approved_with_plan(self):
        result, trace = EnterpriseWorkflow().run(make_request())
        self.assertIs(result.decision, Decision.APPROVED)
        self.assertGreaterEqual(len(result.plan), 4)
        self.assertTrue(trace.events)
        self.assertEqual(result.trace_id, trace.trace_id)

    def test_confidential_request_waits_for_human(self):
        result, _ = EnterpriseWorkflow().run(
            make_request(data_classification="confidential")
        )
        self.assertIs(result.decision, Decision.PENDING_APPROVAL)
        self.assertEqual(result.plan, [])

    def test_human_approval_unblocks_planning(self):
        workflow = EnterpriseWorkflow(approve=lambda _req, _risk: True)
        result, _ = workflow.run(make_request(data_classification="confidential"))
        self.assertIs(result.decision, Decision.APPROVED)
        self.assertTrue(any(f.rule == "HITL-001" for f in result.findings))

    def test_human_rejection_blocks(self):
        workflow = EnterpriseWorkflow(approve=lambda _req, _risk: False)
        result, _ = workflow.run(make_request(data_classification="confidential"))
        self.assertIs(result.decision, Decision.BLOCKED)

    def test_restricted_external_sharing_is_blocked(self):
        result, _ = EnterpriseWorkflow().run(
            make_request(data_classification="restricted", external_sharing=True)
        )
        self.assertIs(result.decision, Decision.BLOCKED)
        self.assertTrue(any(f.rule == "POL-001" for f in result.findings))

    def test_personal_data_without_lawful_basis_is_blocked(self):
        result, _ = EnterpriseWorkflow().run(
            make_request(data_classification="internal", contains_personal_data=True)
        )
        self.assertIs(result.decision, Decision.BLOCKED)

    def test_trace_contains_no_request_payload(self):
        _result, trace = EnterpriseWorkflow().run(make_request())
        rendered = trace.to_jsonl()
        self.assertNotIn("service catalogue", rendered)
        self.assertIn("policy.gate", rendered)


class ModelTests(unittest.TestCase):
    def test_missing_fields_raise(self):
        with self.assertRaises(ValueError):
            ChangeRequest.from_dict({"request_id": "X"})

    def test_unknown_classification_raises(self):
        with self.assertRaises(ValueError):
            make_request(data_classification="top-secret")

    def test_negative_cost_raises(self):
        with self.assertRaises(ValueError):
            make_request(estimated_cost_eur=-1)

    def test_unknown_field_raises_instead_of_bypassing_controls(self):
        with self.assertRaisesRegex(ValueError, "contains_personal_dat"):
            make_request(contains_personal_dat=True)

    def test_string_booleans_are_not_coerced(self):
        for field in ("contains_personal_data", "external_sharing"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                make_request(**{field: "false"})

    def test_cost_must_be_a_finite_number(self):
        for cost in ("100", True, math.nan, math.inf, -math.inf):
            with self.subTest(cost=cost), self.assertRaisesRegex(
                ValueError, "estimated_cost_eur"
            ):
                make_request(estimated_cost_eur=cost)

    def test_text_fields_must_be_strings(self):
        for field in ("request_id", "title", "description", "requester"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                make_request(**{field: 123})

    def test_lawful_basis_must_be_text_and_blank_means_missing(self):
        with self.assertRaisesRegex(ValueError, "lawful_basis"):
            make_request(contains_personal_data=True, lawful_basis=123)
        request = make_request(contains_personal_data=True, lawful_basis="  ")
        self.assertIsNone(request.lawful_basis)
        result, _ = EnterpriseWorkflow().run(request)
        self.assertIs(result.decision, Decision.BLOCKED)

    def test_systems_are_trimmed_and_deduplicated(self):
        request = make_request(systems=[" catalogue ", "catalogue", "crm"])
        self.assertEqual(request.systems, ("catalogue", "crm"))
        for systems in ("catalogue", [""], ["catalogue", 123]):
            with self.subTest(systems=systems), self.assertRaisesRegex(
                ValueError, "systems"
            ):
                make_request(systems=systems)

    def test_payload_must_be_an_object(self):
        with self.assertRaisesRegex(ValueError, "JSON object"):
            ChangeRequest.from_dict([])

    def test_direct_construction_is_validated_and_normalised(self):
        request = ChangeRequest(
            request_id=" REQ-2 ",
            title=" Publish quarterly service catalogue update ",
            description=" Refresh the public service catalogue with approved entries. ",
            requester=" owner@example.com ",
            data_classification=" Public ",
            estimated_cost_eur=100,
            systems=[" catalogue ", "catalogue"],
        )
        self.assertEqual(request.request_id, "REQ-2")
        self.assertIs(request.data_classification, DataClassification.PUBLIC)
        self.assertEqual(request.estimated_cost_eur, 100.0)
        self.assertEqual(request.systems, ("catalogue",))
        with self.assertRaisesRegex(ValueError, "estimated_cost_eur"):
            ChangeRequest(
                request_id="REQ-3",
                title="Publish quarterly service catalogue update",
                description="Refresh the public service catalogue with approved entries.",
                requester="owner@example.com",
                data_classification=DataClassification.PUBLIC,
                estimated_cost_eur=math.nan,
            )

    def test_cli_reports_invalid_request_without_traceback(self):
        payload = {
            "request_id": "REQ-4",
            "title": "Publish quarterly service catalogue update",
            "description": "Refresh the public service catalogue with approved entries.",
            "requester": "owner@example.com",
            "data_classification": "public",
            "contains_personal_dat": True,
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "request.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                exit_code = cli_main(["run", str(path)])
        self.assertEqual(exit_code, 2)
        self.assertIn("unknown fields: contains_personal_dat", stderr.getvalue())
        self.assertNotIn("Traceback", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
