"""Workflow orchestration.

Pattern: sequential intake, concurrent risk/compliance assessment, a
deterministic policy gate, optional human approval, then planning and
review. The orchestration is deliberately explicit code — not a prompt — so
control flow can be tested and audited. See
``docs/orchestration-patterns.md`` for when to choose other patterns.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from .agents import ComplianceAgent, IntakeAgent, PlannerAgent, ReviewerAgent, RiskAgent
from .models import ChangeRequest, Decision, Finding, WorkflowResult
from .policy import PolicyEngine
from .tracing import TraceRecorder

ApprovalCallback = Callable[[ChangeRequest, int], bool]


class EnterpriseWorkflow:
    def __init__(
        self,
        policy: PolicyEngine | None = None,
        approve: ApprovalCallback | None = None,
    ) -> None:
        self.policy = policy or PolicyEngine()
        self.approve = approve
        self.intake = IntakeAgent()
        self.risk = RiskAgent()
        self.compliance = ComplianceAgent()
        self.planner = PlannerAgent()
        self.reviewer = ReviewerAgent()

    def run(self, request: ChangeRequest) -> tuple[WorkflowResult, TraceRecorder]:
        trace = TraceRecorder()
        findings: list[Finding] = []

        with trace.span("workflow", request_id=request.request_id):
            with trace.span("agent.intake"):
                intake = self.intake.run(request)
            findings.extend(intake.findings)

            # Independent assessments run concurrently; results are merged
            # in a fixed order so output is deterministic.
            with trace.span("agents.concurrent", agents=["risk", "compliance"]):
                with ThreadPoolExecutor(max_workers=2) as pool:
                    risk_future = pool.submit(self.risk.run, request)
                    compliance_future = pool.submit(self.compliance.run, request)
                    risk = risk_future.result()
                    compliance = compliance_future.result()
            findings.extend(risk.findings)
            findings.extend(compliance.findings)
            risk_score = max(risk.score, compliance.score, intake.score)

            with trace.span("policy.gate", risk_score=risk_score):
                outcome = self.policy.evaluate(request, risk_score)
            findings.extend(outcome.findings)
            decision = outcome.decision

            if decision is Decision.PENDING_APPROVAL and self.approve is not None:
                with trace.span("human.approval"):
                    approved = self.approve(request, risk_score)
                if approved:
                    decision = Decision.APPROVED
                    findings.append(
                        Finding(
                            "human",
                            "info",
                            "Approved by a human reviewer.",
                            "HITL-001",
                        )
                    )
                else:
                    decision = Decision.BLOCKED
                    findings.append(
                        Finding(
                            "human",
                            "blocker",
                            "Rejected by a human reviewer.",
                            "HITL-002",
                        )
                    )

            plan: list[str] = []
            if decision is Decision.APPROVED:
                with trace.span("agent.planner"):
                    plan = self.planner.run(request)
                with trace.span("agent.reviewer"):
                    review = self.reviewer.run(plan, findings)
                findings.extend(review.findings)

        summary = (
            f"{request.request_id}: {decision.value} "
            f"(risk {risk_score}/100, {len(findings)} findings)"
        )
        result = WorkflowResult(
            request_id=request.request_id,
            decision=decision,
            risk_score=risk_score,
            summary=summary,
            plan=plan,
            findings=findings,
            trace_id=trace.trace_id,
        )
        return result, trace
