import unittest

from enterprise_agents import ChangeRequest, Decision, EnterpriseWorkflow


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


if __name__ == "__main__":
    unittest.main()
